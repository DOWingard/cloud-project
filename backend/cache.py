'''
In-memory cache of every house's sensor readings, and the federation rules that decide which
database each part of a house's data is read from.
'''
import os
import threading
import time
from datetime import datetime, timezone

from fenwick import fenwick

CACHE_REFRESH_MINUTES = 1           # how often new readings are pulled from the databases, the sensors send once a minute
MONTH_MINUTES = 30 * 24 * 60        # the longest query window is one month
SPARE_MINUTES = 7 * 24 * 60         # room for new minutes, the cache is rebuilt from scratch when it runs out

# Every house in the system: whose house it is, the environment variable holding its database url,
# and the names of its DataNiz tables. Adding a house is adding an entry here
HOUSES = {
    'House A': {'owner': 'Derek', 'url': 'NEON_DB_URL_DEREK', 'readings': 'iot_virtual', 'metadata': 'iot_metadata'},
    'House B': {'owner': 'Leon', 'url': 'NEON_DB_URL_LEON', 'readings': 'sensor_data_virtual', 'metadata': 'sensor_data_metadata'},
}
LOCAL_HOUSE = 'House A' # the house running this server, a teammate running their own server changes this

# Words that identify the kinds of sensor the queries use, matched against the sensor names in the
# metadata. Each house names its sensors differently, so the unit can't be trusted to tell them apart
KINDS = {'moisture': ['moist'], 'water': ['water', 'liter'], 'current': ['ammeter', 'current']}

# Shared units: every reading is stored as moisture in %, water in L and current in A. The unit
# labels each house writes in its metadata, shortened to one name each
UNIT_NAMES = {'%': '%', 'percentage': '%', 'v': 'V', 'volts': 'V', 'a': 'A', 'amperes': 'A',
              'l': 'L', 'liters': 'L', 'liters per minute': 'L/min'}
# (kind, unit) pairs that can be turned into the shared unit, see normalize(). Sensors with any other
# unit are left out of the cache
CONVERTIBLE = [('moisture', '%'), ('moisture', 'V'), ('water', 'L'), ('water', 'L/min'), ('current', 'A'), ('current', 'V')]
# Values outside these, in the shared unit, are physically impossible and are dropped: moisture is
# 0-100 %, water and current can't be negative, and a household circuit trips above 20 A
VALID = {'moisture': (0, 100), 'water': (0, float('inf')), 'current': (0, 20)}


def read(house: str, sql: str, params: tuple = ()) -> list:
    '''
    Runs one select on a house's own database

    Args:

        house  (string) : house whose database is read
        sql    (string) : the query, table names come from HOUSES and never from a user
        params (tuple)  : values for the %s placeholders

    Returns:

        list : every row the query returned
    '''
    import psycopg # imported here so the client VM, which never uses the database, doesn't need it installed
    with psycopg.connect(os.environ[HOUSES[house]['url']]) as conn: # closes the connection when done
        return conn.execute(sql, params).fetchall()


def sensor_kind(name: str) -> str:
    '''
    Finds which kind of sensor a sensor name is

    Args:

        name (string) : sensor name from the metadata

    Returns:

        string : 'moisture', 'water' or 'current', None if no query uses this sensor
    '''
    for kind in KINDS:
        for word in KINDS[kind]:
            if word in name.lower():
                return kind
    return None


def get_sensors(house: str) -> dict:
    '''
    Reads one house's DataNiz metadata: each device row holds its boards, and each board holds its
    sensors with their names, units and value ranges.

    Args:

        house (string) : house name

    Returns:

        dict : {board uid: [(payload key, kind, info)]}, info has the sensor's 'unit', 'max' and 'conversion'
    '''
    sensors = {}
    for (device,) in read(house, f'select "customAttributes" from {HOUSES[house]["metadata"]}'):
        extra = device.get('additionalMetadata', {})
        room = extra.get('location', extra.get('value')) # duplicated devices store the room under 'value'
        for board in device.get('children', []):
            for sensor in board['customAttributes'].get('children', []):
                info = sensor['customAttributes']
                kind = sensor_kind(info['name'])
                if kind is None: # e.g. temperature, no query uses it
                    continue
                if kind == 'moisture' and room != 'kitchen': # Q1 only asks about kitchen fridges
                    continue
                unit = UNIT_NAMES.get(info.get('unit', '').lower(), info.get('unit', ''))
                conversion = read_conversion(info)
                if (kind, unit) not in CONVERTIBLE or (kind == 'current' and unit == 'V' and conversion is None):
                    print(f"cache: {house} sensor '{info['name']}' left out, can't convert {unit} to the shared unit for {kind}")
                    continue
                # the range the sensor was set to generate, in its own unit. DataNiz still sends some readings
                # outside it, those are dropped in normalize(). Factory min/max is the fallback
                low = info.get('desiredMinValue', info.get('minValue'))
                high = info.get('desiredMaxValue', info.get('maxValue'))
                details = {'unit': unit, 'max': info.get('maxValue'), 'conversion': conversion, 'low': low, 'high': high}
                sensors.setdefault(board['assetUid'], []).append((info['name'], kind, details))
    return sensors


def seconds(text: str) -> float:
    '''
    Turns an ISO time from the metadata into unix seconds

    Args:

        text (string) : e.g. '2026-12-03T06:11:00Z'

    Returns:

        float : seconds since 1970
    '''
    return datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def read_conversion(info: dict) -> dict:
    '''
    Reads a volts to amps conversion note from a sensor's metadata, as written for an ACS712:
    I = (V - zero_current_v) / sensitivity_v_per_a for readings from volts_since on, amps before
    that, and nothing during skip_window

    Args:

        info (dict) : the sensor's customAttributes

    Returns:

        dict : {'zero', 'per_amp', 'since', 'skip_from', 'skip_to'} with times in unix seconds,
               None if the sensor has no such note
    '''
    note = info.get('conversion')
    if not note or 'zero_current_v' not in note: # other notes only describe the data, they don't change it
        return None
    try:
        skip = note.get('skip_window', [note['volts_since'], note['volts_since']])
        return {'zero': float(note['zero_current_v']), 'per_amp': float(note['sensitivity_v_per_a']),
                'since': seconds(note['volts_since']), 'skip_from': seconds(skip[0]), 'skip_to': seconds(skip[1])}
    except (KeyError, IndexError, TypeError, ValueError) as e:
        print(f"cache: conversion note on '{info.get('name')}' can't be read ({e}), treating the sensor as unconvertible")
        return None


def in_range(value: float, info: dict, time_sent: float) -> bool:
    '''
    Checks a raw reading against the range its sensor was set to generate in the metadata
    (desiredMinValue to desiredMaxValue). This is the operating range half of QARTOD's gross range
    test: a reading outside it is flagged SUSPECT, kept in the averages and counted in the replies.
    An ammeter that switched to volts is only checked from the switch on, its metadata range is in
    volts and its older readings are amps

    Args:

        value     (float) : raw reading, in the sensor's own unit
        info      (dict)  : sensor info from get_sensors()
        time_sent (float) : when the device sent it, unix seconds

    Returns:

        bool : False if the reading is outside the range, True otherwise or if the sensor has no range
    '''
    low, high = info.get('low'), info.get('high')
    if low is None or high is None:
        return True
    note = info.get('conversion')
    if note is not None and time_sent < note['since']:
        return True
    return low <= value <= high


def normalize(kind: str, value: float, info: dict, time_sent: float) -> float:
    '''
    Converts a reading into its kind's shared unit: moisture %, water L, current A. A value outside
    VALID is physically impossible, the sensor spec half of QARTOD's gross range test: it is flagged
    FAIL and left out of the averages

    Args:

        kind      (string) : 'moisture', 'water' or 'current'
        value     (float)  : raw reading
        info      (dict)   : sensor info from get_sensors()
        time_sent (float)  : when the device sent it, unix seconds

    Returns:

        float : the reading in the shared unit, None if it can't be used
    '''
    note = info['conversion']
    if kind == 'moisture' and info['unit'] == 'V': # 0 V is dry, the sensor's max volts is fully wet
        value = value / info['max'] * 100
    # water in L/min needs no change: one reading a minute, so L/min x 1 min = L
    if note is not None: # an ammeter that switched from sending amps to sending volts
        if note['skip_from'] <= time_sent < note['skip_to']: # readings during the switch can't be trusted
            return None
        if time_sent >= note['since']:
            value = (value - note['zero']) / note['per_amp']
    low, high = VALID[kind]
    if value < low or value > high: # physically impossible, e.g. a negative current
        return None
    return value


class sensor_cache:
    '''
    The past month of every house's readings. Each house gets one Fenwick tree pair for moisture, one
    for water and one for current, each with all of the house's sensors of that kind added together.

    Each house only shares forward: once it starts sharing, its new readings are also copied into
    the local database, older ones stay only in its own database. So for every other house the cache
    reads [month start, sharing start) from that house's database and the rest from the local copy.

    A background thread refreshes it every CACHE_REFRESH_MINUTES. The lock keeps a query from reading
    while a refresh or rebuild is changing the trees.
    '''

    def __init__(self):
        '''
        class constructor, the cache stays empty until load()
        '''
        self.lock = threading.RLock() # reentrant: update() holds it while refresh() may call load()
        self.refreshing = False       # True once the background thread runs

    def setup(self, sensors: dict, now_minute: int) -> None:
        '''
        Makes empty trees for every house's sensors

        Args:

            sensors    (dict) : {house: {board uid: [(payload key, kind, info)]}} from get_sensors()
            now_minute (int)  : current time in minutes since 1970

        Returns:

            None : the cache is reset
        '''
        self.size = MONTH_MINUTES + SPARE_MINUTES
        self.start_minute = now_minute - MONTH_MINUTES # minute of bucket 0
        self.now_minute = now_minute                   # queries end at this minute
        self.refreshed_at = time.time()
        self.sensors = sensors
        self.owner = {}       # board uid -> house
        self.trees = {}       # house -> {'moisture': fenwick, 'water': fenwick, 'current': fenwick}
        self.share_start = {} # house -> time its data started arriving in the local database, None if not yet
        self.last_id = {}     # house -> highest row id read from that house's database
        self.skipped = 0      # messages that couldn't be cached
        # house -> {kind -> {'suspect': [buckets], 'fail': [buckets]}}, the minute of each flagged reading. Flags are rare,
        # so a list of them is far smaller than a Fenwick tree with a slot for every minute of the month
        self.flags = {}
        for house in sensors:
            self.trees[house] = {'moisture': fenwick(self.size), 'water': fenwick(self.size), 'current': fenwick(self.size)}
            self.flags[house] = {}
            for kind in self.trees[house]:
                self.flags[house][kind] = {'suspect': [], 'fail': []}
            for board in sensors[house]:
                self.owner[board] = house

    def add(self, payload: dict) -> None:
        '''
        Adds the readings in one DataNiz message to the trees of the house that owns its board

        Args:

            payload (dict) : one message, 'asset_uid' is the board and the sensor names are keys

        Returns:

            None : the trees are updated in place
        '''
        board = payload.get('asset_uid')
        house = self.owner.get(board)
        if house is None: # a board no house lists in its metadata
            self.skipped += 1
            return
        try:
            time_sent = float(payload['timestamp']) # device time, unix seconds
            bucket = int(time_sent) // 60 - self.start_minute
            if bucket < 0 or bucket >= self.size: # older than a month, or a bad clock
                self.skipped += 1
                return
            for key, kind, info in self.sensors[house][board]:
                if key in payload:
                    raw = float(payload[key]) # values arrive as strings
                    value = normalize(kind, raw, info, time_sent)
                    if value is None: # FAIL: physically impossible, or sent during a sensor's unit switch
                        self.skipped += 1
                        self.flags[house][kind]['fail'].append(bucket)
                        continue
                    self.trees[house][kind].add(bucket, value)
                    if not in_range(raw, info, time_sent): # SUSPECT: possible, but outside the sensor's own range
                        self.flags[house][kind]['suspect'].append(bucket)
        except (KeyError, TypeError, ValueError, ZeroDivisionError): # no timestamp, or a value that isn't a number
            self.skipped += 1

    def add_rows(self, house: str, rows: list) -> None:
        '''
        Adds (id, payload) rows read from a house's database and remembers the highest id read

        Args:

            house (string) : house whose database the rows came from
            rows  (list)   : [(id, payload)]

        Returns:

            None : the trees are updated in place
        '''
        for row_id, payload in rows:
            self.add(payload)
            if row_id > self.last_id.get(house, 0):
                self.last_id[house] = row_id

    def load(self) -> None:
        '''
        Reads every house's past month from the right database, from scratch

        Returns:

            None : the cache is rebuilt
        '''
        started = time.time()
        sensors = {}
        for house in HOUSES: # each house's own metadata lists its own boards
            sensors[house] = get_sensors(house)
        self.setup(sensors, int(time.time()) // 60)
        since = datetime.fromtimestamp(self.start_minute * 60, timezone.utc)
        local_table = HOUSES[LOCAL_HOUSE]['readings']

        for house in HOUSES: # a house's first reading copied into the local database is when it started sharing
            if house != LOCAL_HOUSE:
                self.share_start[house] = read(LOCAL_HOUSE, f"select min(time) from {local_table} where payload->>'asset_uid' = any(%s)",
                                               (list(sensors[house]),))[0][0]

        # the local database: this house, plus the copies of houses that are sharing
        self.add_rows(LOCAL_HOUSE, read(LOCAL_HOUSE, f'select id, payload from {local_table} where time >= %s', (since,)))

        for house in HOUSES: # other houses' own databases, only for what the local database doesn't have
            if house == LOCAL_HOUSE:
                continue
            table = HOUSES[house]['readings']
            boards = list(sensors[house])
            if self.share_start[house] is None: # not sharing yet, all of it comes from its own database
                rows = read(house, f"select id, payload from {table} where payload->>'asset_uid' = any(%s) and time >= %s", (boards, since))
            else: # only the readings from before it started sharing
                rows = read(house, f"select id, payload from {table} where payload->>'asset_uid' = any(%s) and time >= %s and time < %s",
                            (boards, since, self.share_start[house]))
            self.add_rows(house, rows)
        print(f'cache: loaded in {time.time() - started:.2f} s, skipped {self.skipped} messages, flags this month {self.flag_totals()}')

    def refresh(self) -> None:
        '''
        Adds the rows stored since the last refresh. Row ids only grow, so the rows above the last id
        read are exactly the new ones. Rebuilds the cache instead when it runs out of buckets or a
        house starts sharing, because that house's data then comes from a different database

        Returns:

            None : the cache is updated
        '''
        started = time.time()
        now_minute = int(time.time()) // 60
        if now_minute - self.start_minute >= self.size:
            print('cache: no buckets left for new minutes, rebuilding')
            self.load()
            return

        new_rows = {}
        for house in HOUSES:
            table = HOUSES[house]['readings']
            if house == LOCAL_HOUSE:
                new_rows[house] = read(house, f'select id, payload from {table} where id > %s', (self.last_id.get(house, 0),))
            elif self.share_start[house] is None: # not sharing yet, its new readings are only in its own database
                new_rows[house] = read(house, f"select id, payload from {table} where id > %s and payload->>'asset_uid' = any(%s)",
                                       (self.last_id.get(house, 0), list(self.sensors[house])))

        for row_id, payload in new_rows[LOCAL_HOUSE]:
            house = self.owner.get(payload.get('asset_uid'))
            if house in self.share_start and self.share_start[house] is None:
                print(f'cache: {house} started sharing, rebuilding')
                self.load()
                return

        self.now_minute = now_minute
        for house in new_rows:
            self.add_rows(house, new_rows[house])
        print(f'cache: refreshed in {time.time() - started:.2f} s, skipped {self.skipped} messages, flags this month {self.flag_totals()}')

    def update(self) -> None:
        '''
        Refreshes the cache if it is older than CACHE_REFRESH_MINUTES, called before answering a
        query. If the refresh fails the query is answered from the older data

        Returns:

            None : the cache is updated
        '''
        with self.lock: # the background thread and a query can both get here
            if time.time() - self.refreshed_at < CACHE_REFRESH_MINUTES * 60:
                return
            self.refreshed_at = time.time() # set first, so a failing database is retried next interval, not on every query
            try:
                self.refresh()
            except Exception as e:
                print(f'cache: refresh failed, answering from the older data: {e}')

    def start_background_refresh(self) -> None:
        '''
        Starts a daemon thread that calls update() every CACHE_REFRESH_MINUTES, so queries are answered
        from fresh data without waiting for a database. Queries still call update() themselves, which
        only does work if this thread has fallen behind

        Returns:

            None : the thread runs until the server exits
        '''
        if self.refreshing:
            return
        self.refreshing = True

        def loop():
            while True:
                time.sleep(CACHE_REFRESH_MINUTES * 60)
                self.update()

        threading.Thread(target=loop, name='cache-refresh', daemon=True).start()

    def window(self, house: str, kind: str, minutes: int) -> tuple:
        '''
        Sum and count of one house's readings of one kind over the last few minutes

        Args:

            house   (string) : house name
            kind    (string) : 'moisture', 'water' or 'current'
            minutes (int)    : window length, ending at now_minute

        Returns:

            tuple : (sum, count)
        '''
        with self.lock: # a rebuild replaces the trees, don't read halfway through one
            end = self.now_minute - self.start_minute + 1
            return self.trees[house][kind].range(end - minutes, end)

    def quality(self, house: str, kind: str, minutes: int) -> tuple:
        '''
        How many of one house's readings of one kind were flagged over the last few minutes

        Args:

            house   (string) : house name
            kind    (string) : 'moisture', 'water' or 'current'
            minutes (int)    : window length, ending at now_minute

        Returns:

            tuple : (suspect, fail), suspect readings are in window()'s averages, failed ones aren't
        '''
        with self.lock:
            end = self.now_minute - self.start_minute + 1
            counts = []
            for flag in ('suspect', 'fail'):
                count = 0
                for bucket in self.flags[house][kind][flag]: # one pass over the flagged minutes, there are few of them
                    if end - minutes <= bucket < end:
                        count += 1
                counts.append(count)
            return counts[0], counts[1]

    def flag_totals(self) -> dict:
        '''
        Flagged readings over the past month for every house and kind, for the server log

        Returns:

            dict : {house: {kind: (suspect, fail)}}, kinds with nothing flagged are left out
        '''
        totals = {}
        for house in self.flags:
            for kind in self.flags[house]:
                suspect, fail = self.quality(house, kind, MONTH_MINUTES)
                if suspect or fail:
                    totals.setdefault(house, {})[kind] = (suspect, fail)
        return totals
