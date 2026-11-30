import os
import socket
import sys
from datetime import datetime, timedelta, timezone

# The server address clients connect to comes from the SERVER_HOST environment variable
WILDCARD_BIND="0.0.0.0"
PORT=6767
END = b'\x00' # sent after every reply so the client knows the reply is done, long replies arrive in pieces

# The only three queries the server answers, the client sends the id (Q1, Q2 or Q3)
QUERIES = {
    'Q1': 'What is the average moisture inside our kitchen fridges in the past hours, week and month?',
    'Q2': 'What is the average water consumption per cycle across our smart dishwashers in the past hour, week and month?',
    'Q3': 'Which house consumed more electricity in the past 24 hours, and by how much?',
}
REJECT = 'Sorry, this query cannot be processed. Please try one of the supported queries.'

VOLTS = 120                                 # assumed US outlet voltage, watts = amps x volts
LITERS_TO_GALLONS = 0.264172                # 1 liter = 0.264172 US gallons
PST = timezone(timedelta(hours=-8), 'PST')  # fixed UTC-8, all results are shown in PST

# Environment variables holding each house's database url. House A is the house running
# this server, so a teammate running their own server swaps these two names
LOCAL_DB = 'NEON_DB_URL_DEREK' # House A
PEER_DB = 'NEON_DB_URL_LEON'   # House B


def connect(url: str):
    '''
    Opens a connection to a Postgres database

    Args:

        url (string) : postgres connection url, from the LOCAL_DB or PEER_DB environment variable

    Returns:

        psycopg.Connection : open connection, the caller closes it
    '''
    import psycopg # imported here so the client VM, which never uses the database, doesn't need it installed
    return psycopg.connect(url, autocommit=True) # autocommit so each select runs on its own


def to_pst(time: datetime) -> str:
    '''
    Formats a time in PST for the user

    Args:

        time (datetime) : any timezone aware time, the database returns UTC

    Returns:

        string : e.g. '2026-11-30 12:46 PM PST'
    '''
    return time.astimezone(PST).strftime('%Y-%m-%d %I:%M %p PST')


def get_sensors(conn, word: str, location: str = None) -> dict:
    '''
    Finds sensors using the DataNiz metadata. Each device row holds its boards, and each
    board holds its sensors, with the sensor's name, unit and value range.

    Args:

        conn     (Connection) : open database connection
        word     (string)     : part of the sensor name to match, e.g. 'moist', 'water', 'ammeter'
        location (string)     : only keep devices in this room, e.g. 'kitchen', None keeps all

    Returns:

        dict : {sensor name: {'device', 'location', 'max', 'unit'}}
    '''
    sensors = {}
    for (device,) in conn.execute('select "customAttributes" from iot_metadata').fetchall(): # one row per device
        extra = device['additionalMetadata']
        room = extra.get('location', extra.get('value')) # duplicated devices store the room under 'value'
        if location is not None and room != location: # skip devices in other rooms
            continue
        for board in device['children']:
            for sensor in board['customAttributes']['children']:
                info = sensor['customAttributes']
                if word in info['name'].lower(): # keep only the kind of sensor the query needs
                    sensors[info['name']] = {'device': device['name'], 'location': room,
                                             'max': info['maxValue'], 'unit': info['unit']}
    return sensors


def fetch(conn, topic: str, start: datetime, end: datetime, sensors: dict) -> list:
    '''
    Gets one house's readings from one database

    Args:

        conn    (Connection) : open database connection
        topic   (string)     : DataNiz topic of the house that owns the data
        start   (datetime)   : start of the time window, included
        end     (datetime)   : end of the time window, not included
        sensors (dict)       : sensors to read, from get_sensors()

    Returns:

        list : [(time, value, sensor info)] one tuple per reading
    '''
    rows = conn.execute('select payload from iot_virtual where topic = %s and time >= %s and time < %s',
                        (topic, start, end)).fetchall()
    readings = []
    for (payload,) in rows: # each payload is one message from one board
        for name in sensors:
            if name in payload: # the payload key is the sensor's name, its value is the reading
                time = datetime.fromtimestamp(int(payload['timestamp']), timezone.utc) # device time, unix seconds
                readings.append((time, float(payload[name]), sensors[name])) # values arrive as strings
    return readings


def get_readings(start: datetime, end: datetime, word: str, location: str = None) -> tuple:
    '''
    Gets the readings of both houses between start and end.

    House A is this server's house and all of its data is in the local database.
    House B's data only gets copied into the local database from the moment House B
    shared its devices, older data is never copied. So if the window starts before
    sharing began, that part is fetched from House B's own database.

    Args:

        start    (datetime) : start of the time window
        end      (datetime) : end of the time window, usually now
        word     (string)   : part of the sensor name to match, passed to get_sensors()
        location (string)   : room to filter on, passed to get_sensors()

    Returns:

        tuple : (readings, notes)
                readings is {'House A': [(time, value, sensor info)], 'House B': [...]}
                notes is a list of lines saying which database each part came from
    '''
    local = connect(os.environ[LOCAL_DB])
    # each house has data from before sharing, so the oldest topic in a database belongs to its owner
    first_topic = 'select topic from iot_virtual order by time limit 1'
    my_topic = local.execute(first_topic).fetchone()[0]

    # House A: the local database always has all of it
    readings = {'House A': fetch(local, my_topic, start, end, get_sensors(local, word, location))}
    notes = ['Data sources:', f'  House A: {to_pst(start)} to {to_pst(end)} from the local database']

    if not os.environ.get(PEER_DB): # can't reach House B's history without its database
        readings['House B'] = []
        notes.append(f'  House B: MISSING, {PEER_DB} is not set')
        local.close()
        return readings, notes

    peer = connect(os.environ[PEER_DB])
    peer_topic = peer.execute(first_topic).fetchone()[0]
    peer_sensors = get_sensors(peer, word, location) # House B's own metadata describes its sensors
    # the first House B message in the local database marks when sharing began
    share_start = local.execute('select min(time) from iot_virtual where topic = %s', (peer_topic,)).fetchone()[0]

    if share_start is None: # not shared yet, the local database has none of House B's data
        readings['House B'] = fetch(peer, peer_topic, start, end, peer_sensors)
        notes.append(f'  House B: {to_pst(start)} to {to_pst(end)} from the House B database (sharing not active)')
    elif start >= share_start: # the whole window is after sharing began, the local copy has all of it
        readings['House B'] = fetch(local, peer_topic, start, end, peer_sensors)
        notes.append(f'  House B: {to_pst(start)} to {to_pst(end)} from the local database (shared copy, complete)')
    else: # the window starts before sharing, older part from House B, newer part from the local copy
        readings['House B'] = (fetch(peer, peer_topic, start, share_start, peer_sensors)
                               + fetch(local, peer_topic, share_start, end, peer_sensors))
        notes.append(f'  House B: {to_pst(start)} to {to_pst(share_start)} from the House B database (before sharing)')
        notes.append(f'  House B: {to_pst(share_start)} to {to_pst(end)} from the local database (shared copy)')

    local.close()
    peer.close()
    return readings, notes


def convert(value: float, info: dict) -> float:
    '''
    Converts a reading into the unit shown to the user

    Args:

        value (float) : raw reading
        info  (dict)  : sensor info from get_sensors(), has the unit and max value

    Returns:

        float : percent for moisture (volts), gallons for water (liters), unchanged otherwise
    '''
    if info['unit'] == 'Volts': # moisture meter: 0 V is dry, the sensor's max volts is fully wet
        return value / info['max'] * 100
    if info['unit'] == 'L':
        return value * LITERS_TO_GALLONS
    return value


def average(values: list, unit: str) -> str:
    '''
    Averages a list of numbers for display

    Args:

        values (list)   : numbers to average
        unit   (string) : unit added after the number

    Returns:

        string : e.g. '1.92 gal', or 'no data' if the list is empty
    '''
    if len(values) == 0:
        return 'no data'
    return f'{sum(values) / len(values):.2f} {unit}'


def average_report(title: str, unit: str, word: str, location: str = None) -> str:
    '''
    Builds the reply for Q1 and Q2: the average per house and for both houses together,
    over the past hour, week and month

    Args:

        title    (string) : first line of the reply, says what is measured and how
        unit     (string) : unit shown after each average
        word     (string) : part of the sensor name to match, passed to get_sensors()
        location (string) : room to filter on, passed to get_sensors()

    Returns:

        string : reply text for the client
    '''
    now = datetime.now(timezone.utc)
    readings, notes = get_readings(now - timedelta(days=30), now, word, location) # fetch the month once

    lines = [title, 'As of ' + to_pst(now), '']
    for label, span in [('Past hour', timedelta(hours=1)), ('Past week', timedelta(days=7)), ('Past month', timedelta(days=30))]:
        both = [] # values from both houses for the combined average
        line = label + ':'
        for house in readings:
            values = []
            for time, value, info in readings[house]:
                if time >= now - span: # keep only readings inside this window
                    values.append(convert(value, info))
            both += values
            line += f'  {house} {average(values, unit)} |'
        lines.append(line + f'  Both houses {average(both, unit)}')
    return '\n'.join(lines + [''] + notes)


def electricity_report() -> str:
    '''
    Builds the reply for Q3: electricity used by each house in the past 24 hours.
    For each device, kWh = average amps x 120 V x 24 h / 1000, and a house's total is
    the sum over its devices.

    Returns:

        string : reply text for the client, per device, per house, and the difference
    '''
    now = datetime.now(timezone.utc)
    readings, notes = get_readings(now - timedelta(hours=24), now, 'ammeter')

    lines = ['Electricity used in the past 24 hours (kWh = average amps x 120 V x 24 h / 1000)', '']
    kwh = {}
    for house in readings:
        amps_per_device = {} # group the readings by device
        for time, amps, info in readings[house]:
            amps_per_device.setdefault(info['device'], []).append(amps)
        kwh[house] = 0
        for device in amps_per_device:
            amps = amps_per_device[device]
            device_kwh = sum(amps) / len(amps) * VOLTS * 24 / 1000 # average watts x hours / 1000 = kWh
            kwh[house] += device_kwh
            lines.append(f'  {house} {device}: {device_kwh:.2f} kWh')
        lines.append(f'{house} total: {kwh[house]:.2f} kWh')

    if kwh['House A'] > 0 and kwh['House B'] > 0: # only compare if both houses have data
        more, less = 'House A', 'House B'
        if kwh['House B'] > kwh['House A']:
            more, less = 'House B', 'House A'
        diff = kwh[more] - kwh[less]
        lines.append(f'\n{more} used more electricity, by {diff:.2f} kWh ({diff / kwh[less] * 100:.1f}% more)')
    else:
        lines.append('\nCannot compare, one house has no electricity data')
    return '\n'.join(lines + [''] + notes)


class nodes:
    '''
    Class for client-server functionality. Can be used to build either side of the application
    '''

    def __init__(self, serverIP: str, serverPort: int):
        '''
        class constructor

        Args:
            serverIP   (str) : IPv4 address, throws if not a string
            serverPort (int) : Forwarded port number, throws if not integer
        '''
        self._errorHandler(serverIP, str)
        self._errorHandler(serverPort, int)

        self.bufSize = 4096 # reasonable for server response
        self.serverIP = serverIP
        self.serverPort = serverPort


            

    def server(self) -> None :
        '''
        network class instance of the server.
        '''
        if not os.environ.get(LOCAL_DB):
            print(f'{LOCAL_DB} environment variable is not set')
            sys.exit(1)

        # ensures its closed after, 'with' binds to __enter__ then calls __exit__ when
        # the 'with' block exits
        # socket defines __exit__ such that it calls close()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                TCPsocket.bind((self.serverIP, self.serverPort))
            except OSError as e:
                print(f"Server failed to bind to {self.serverIP}:{self.serverPort}: {e}")
                sys.exit(1)
            print(f"Bind to {self.serverIP}:{self.serverPort} successful\n")
            TCPsocket.listen(5)
            isUp = True

            while isUp:                                    # outer loop: one iteration per client
                incomingSocket, incomingAddress = TCPsocket.accept()
                print(f"Client connected: {incomingAddress}")
                with incomingSocket:                       # closes the connection when the block ends
                    try:
                        while True:                        # inner loop: one iteration per message
                            data = incomingSocket.recv(self.bufSize)
                            if not data:                   # empty bytes = client closed the connection
                                print(f"Client disconnected: {incomingAddress}")
                                break
                            userMessage = data.decode('utf-8').strip()
                            print(userMessage)
                            if userMessage == 'exit':
                                incomingSocket.sendall(b'shutting down the server' + END)
                                isUp = False
                                break
                            incomingSocket.sendall(self._processMessage(userMessage).encode('utf-8') + END)
                    except OSError as e:
                        print(f"Connection error with {incomingAddress}: {e}")

            print("Process finished with exit code 0")


    def client(self) -> None:
        '''
        network class instance of the client
        sends any number of messages, one connection per message, until the server confirms it is shutting down 
        or the user interrupts.
        '''

        while True:
            try:
                message = input("type a message to send to the server:\n\n")
            except (EOFError, KeyboardInterrupt):
                print("\nClient stopped")
                break

            if not message.strip():   # the server sends no reply to a blank message
                continue

            try:
                response = self.send_msg(message)
            except OSError as e:
                print(f"Could not reach server at {self.serverIP}:{self.serverPort}: {e}")
                continue

            print(response)
            if response == 'shutting down the server':
                break


    def send_msg(self, message: str, timeout: float = 30.0) -> str:
        '''
        Sends a single message instead of terminal implementation in client

        Args:

            message (string) : message to send
            timeout (float)  : timeout before throws no response

        returns:

            decoded reply from server
        '''

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as TCPsocket:
            TCPsocket.settimeout(timeout)
            TCPsocket.connect((self.serverIP, self.serverPort))
            TCPsocket.sendall((message + "\n").encode('utf-8'))
            reply = b''
            while not reply.endswith(END): # a long reply arrives in several chunks
                chunk = TCPsocket.recv(self.bufSize)
                if not chunk:
                    raise ConnectionError("server closed the connection without replying")
                reply += chunk
        return reply[:-len(END)].decode('utf-8')


    # process message string
    @staticmethod
    def _processMessage(message: str) -> str:
        '''
        Processes the client message for the server response

        Args:

            message (string) : incoming client message

        Returns:

            string : query result, or the rejection message for anything but a query id
        '''
        message = message.strip().upper() # accepts q1 as well as Q1
        try:
            if message == 'Q1':
                return average_report('Average moisture in our kitchen fridges (% = volts / max volts x 100)', '%', 'moist', 'kitchen')
            if message == 'Q2':
                return average_report('Average water per dishwasher cycle (each reading is one cycle, liters x 0.264172 = gallons)', 'gal', 'water')
            if message == 'Q3':
                return electricity_report()
            return REJECT # anything that isn't one of the three query ids
        except Exception as e: # e.g. a database is unreachable, reply with the error instead of crashing
            print(f'query {message} failed: {e}')
            return f'The server could not answer this query: {e}'





    # Error handler     
    @staticmethod
    def _errorHandler(varToCheck, targetType: type) -> None:
        '''
        Checks if the variable is the correct type and throws if not

        We only need: int, string

        Args: 

            varsToCheck (any)  : any input variable to typecheck
            targetType  (type) : target type

        Returns:

            None : only throws on type mismatch 
        '''
        if not isinstance(varToCheck, targetType):
            raise TypeError(f"{varToCheck} must be {targetType} type")


    

            
        
        



