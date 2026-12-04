'''
Checks the Fenwick tree cache against brute force sums, and that readings are routed, converted
and reported correctly. No database is needed, the cache is filled with made up messages.
'''
import random
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'backend'))

import cache
import network
from fenwick import fenwick

NOW = 29_000_000 # a time in minutes since 1970, in 2025

def info(unit: str, maximum: float = 100, conversion: dict = None) -> dict:
    '''sensor info as get_sensors() builds it'''
    return {'unit': unit, 'max': maximum, 'conversion': conversion}


# two houses: A has a volt moisture sensor, B a percent one, a flow meter in L/min and an ammeter
SENSORS = {
    'House A': {'a-fridge': [('moist', 'moisture', info('V', 40)), ('amps', 'current', info('A'))],
                'a-dish': [('water', 'water', info('L'))]},
    'House B': {'b-fridge': [('moist %', 'moisture', info('%')), ('current_a', 'current', info('A'))],
                'b-dish': [('flow', 'water', info('L/min'))]},
}


def message(board: str, minute: int, key: str, value) -> dict:
    '''builds one DataNiz style message with one reading'''
    return {'asset_uid': board, 'timestamp': str(minute * 60), key: str(value)}


class FenwickTest(unittest.TestCase):

    def test_ranges_match_brute_force_with_gaps_and_out_of_order(self):
        random.seed(1)
        tree = fenwick(2000)
        points = []
        for bucket in range(2000):
            if random.random() > 0.2: # about 20% of minutes are missing
                points.append((bucket, random.uniform(0, 40)))
        random.shuffle(points) # readings arrive out of order
        for bucket, value in points:
            tree.add(bucket, value)
        for trial in range(300):
            start = random.randint(0, 2000)
            end = random.randint(start, 2000)
            total = 0.0
            count = 0
            for bucket, value in points:
                if start <= bucket < end:
                    total += value
                    count += 1
            got_total, got_count = tree.range(start, end)
            self.assertEqual(got_count, count)
            self.assertAlmostEqual(got_total, total, places=6)


class CacheTest(unittest.TestCase):

    def setUp(self):
        self.store = cache.sensor_cache()
        self.store.setup(SENSORS, NOW)

    def test_readings_go_to_the_owner_in_shared_units(self):
        self.store.add(message('a-fridge', NOW, 'moist', 20))
        self.store.add(message('b-fridge', NOW, 'moist %', 55))
        self.store.add(message('b-fridge', NOW, 'current_a', 3))
        self.store.add(message('a-dish', NOW, 'water', 10))
        self.store.add(message('b-dish', NOW, 'flow', 2))
        self.assertEqual(self.store.window('House A', 'moisture', 60), (50.0, 1)) # 20 V of 40 V
        self.assertEqual(self.store.window('House B', 'moisture', 60), (55.0, 1)) # already percent
        self.assertEqual(self.store.window('House A', 'water', 60), (10.0, 1))    # liters
        self.assertEqual(self.store.window('House B', 'water', 60), (2.0, 1))     # 2 L/min for one minute = 2 L
        self.assertEqual(self.store.window('House B', 'current', 60), (3.0, 1))   # amps

    def test_volt_ammeter_uses_its_conversion_note(self):
        note = cache.read_conversion({'name': 'ACS712', 'conversion': {
            'zero_current_v': 2.5, 'sensitivity_v_per_a': 0.1, 'volts_since': '2025-02-20T09:30:00Z',
            'skip_window': ['2025-02-20T09:26:00Z', '2025-02-20T09:30:00Z']}})
        since = int(note['since']) // 60 # the minute the sensor switched to volts
        store = cache.sensor_cache()
        store.setup({'House B': {'b': [('current_a', 'current', info('V', 85, note))]}}, since + 10)
        store.add(message('b', since - 10, 'current_a', 3))    # before the skip window: already amps
        store.add(message('b', since - 2, 'current_a', 3))     # inside the skip window: dropped
        store.add(message('b', since + 1, 'current_a', 2.8))   # volts: (2.8 - 2.5) / 0.1 = 3 A
        store.add(message('b', since + 2, 'current_a', -32))   # volts: a negative current, dropped
        total, count = store.window('House B', 'current', 60)
        self.assertEqual(count, 2)
        self.assertAlmostEqual(total, 6.0)
        self.assertEqual(store.skipped, 2)

    def test_impossible_values_are_dropped(self):
        self.store.add(message('b-fridge', NOW, 'current_a', -14))  # negative current
        self.store.add(message('b-fridge', NOW, 'current_a', 25))   # more than a household circuit carries
        self.store.add(message('b-fridge', NOW, 'moist %', 120))    # over 100 %
        self.assertEqual(self.store.skipped, 3)
        self.assertEqual(self.store.window('House B', 'current', 60), (0.0, 0))

    def test_readings_outside_the_metadata_range_are_suspect_and_kept(self):
        ranged = dict(info('%'), low=20, high=80) # the sensor was set to generate 20-80 %
        store = cache.sensor_cache()
        store.setup({'House B': {'b': [('moist %', 'moisture', ranged)]}}, NOW)
        store.add(message('b', NOW, 'moist %', 50))   # inside: pass
        store.add(message('b', NOW, 'moist %', 95))   # possible moisture, outside what the sensor generates: suspect, kept
        store.add(message('b', NOW, 'moist %', 20))   # on the edge: pass
        store.add(message('b', NOW, 'moist %', 120))  # impossible: fail, left out
        self.assertEqual(store.window('House B', 'moisture', 60), (165.0, 3))
        self.assertEqual(store.quality('House B', 'moisture', 60), (1, 1))
        self.assertEqual(store.flag_totals(), {'House B': {'moisture': (1, 1)}})

    def test_volt_ammeter_range_only_applies_after_the_switch(self):
        note = cache.read_conversion({'name': 'ACS712', 'conversion': {
            'zero_current_v': 2.5, 'sensitivity_v_per_a': 0.1, 'volts_since': '2025-02-20T09:30:00Z'}})
        since = int(note['since']) // 60
        ranged = dict(info('V', 85, note), low=2.5, high=3.3) # metadata range is in volts
        store = cache.sensor_cache()
        store.setup({'House B': {'b': [('current_a', 'current', ranged)]}}, since + 10)
        store.add(message('b', since - 10, 'current_a', 6))   # amps before the switch, outside 2.5-3.3 but not suspect
        store.add(message('b', since + 1, 'current_a', 3.0))  # volts: 5 A
        store.add(message('b', since + 2, 'current_a', 4.4))  # volts, outside 2.5-3.3: 19 A, suspect but kept
        total, count = store.window('House B', 'current', 60)
        self.assertEqual(count, 3)
        self.assertAlmostEqual(total, 30.0)
        self.assertEqual(store.quality('House B', 'current', 60), (1, 0))

    def test_replies_report_the_flags(self):
        ranged = dict(info('%'), low=20, high=80)
        store = cache.sensor_cache()
        store.setup({'House B': {'b': [('moist %', 'moisture', ranged)]}}, NOW)
        store.add(message('b', NOW, 'moist %', 95))
        store.add(message('b', NOW - 100, 'moist %', -5))
        reply = network.average_report(store, 'title', '%', 'moisture')
        self.assertIn('Data quality, past month', reply)
        self.assertIn('House B (Leon): 1 suspect, 1 fail', reply)

    def test_background_refresh_calls_update(self):
        calls = []
        self.store.update = lambda: calls.append(1)
        sleeps = []
        def fake_sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) > 2:
                raise SystemExit # ends the thread's loop after two refreshes
        with unittest.mock.patch('cache.time.sleep', fake_sleep), unittest.mock.patch('cache.threading.Thread') as thread:
            self.store.start_background_refresh()
            self.store.start_background_refresh() # a second call doesn't start a second thread
            self.assertEqual(thread.call_count, 1)
            loop = thread.call_args.kwargs['target']
            with self.assertRaises(SystemExit):
                loop()
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps[0], cache.CACHE_REFRESH_MINUTES * 60)

    def test_bad_messages_are_skipped(self):
        self.store.add(message('nobody', NOW, 'moist', 1))                                  # unknown board
        self.store.add(message('a-fridge', NOW - cache.MONTH_MINUTES - 1, 'moist', 1))      # older than a month
        self.store.add(message('a-fridge', NOW + cache.SPARE_MINUTES, 'moist', 1))          # past the last bucket
        self.store.add(message('a-fridge', NOW, 'moist', 'n/a'))                            # not a number
        self.assertEqual(self.store.skipped, 4)
        self.assertEqual(self.store.window('House A', 'moisture', cache.MONTH_MINUTES), (0.0, 0))

    def test_windows_only_count_their_minutes(self):
        self.store.add(message('a-fridge', NOW, 'moist', 40))      # in every window
        self.store.add(message('a-fridge', NOW - 60, 'moist', 0))  # just outside the hour
        self.assertEqual(self.store.window('House A', 'moisture', 60), (100.0, 1))
        self.assertEqual(self.store.window('House A', 'moisture', 61), (100.0, 2))

    def test_reports_read_the_cache(self):
        for minute in range(NOW - 1439, NOW + 1):
            self.store.add(message('a-fridge', minute, 'moist', 20))
            self.store.add(message('a-fridge', minute, 'amps', 1))
            self.store.add(message('b-fridge', minute, 'moist %', 60))
            self.store.add(message('b-fridge', minute, 'current_a', 2))
        q1 = network.average_report(self.store, 'title', '%', 'moisture')
        self.assertIn('Past hour:  House A (Derek) 50.00 % (60 readings) |  House B (Leon) 60.00 % (60 readings) |  All houses 55.00 % (120 readings)', q1)
        self.assertIn("House A (Derek): Derek's database, the house running this server", q1)
        self.assertIn("House B (Leon): Leon's database (not shared into Derek's database yet)", q1)
        self.store.add(message('a-dish', NOW, 'water', 10))
        q2 = network.average_report(self.store, 'title', 'gal', 'water', network.LITERS_TO_GALLONS)
        self.assertIn('House A (Derek) 2.64 gal (1 readings)', q2) # 10 L shown in gallons
        q3 = network.electricity_report(self.store)
        self.assertIn('House A (Derek): 2.88 kWh (1440 readings)', q3) # 1440 minutes x 1 A x 120 V x 1/60 h / 1000
        self.assertIn('House B (Leon) used more electricity than House A (Derek), by 2.88 kWh (100.0% more)', q3)


if __name__ == '__main__':
    unittest.main()
