'''Network side: saves House B moisture readings once (for the offline structure benchmark), then times the slim month fetch
split into 1, 2 and 4 time chunks run in parallel on already-open (warm) connections. 3 rounds, alternating.'''
import json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
import numpy as np
import psycopg

load_dotenv(sys.argv[1])
OUT = sys.argv[2]
TABLE = 'sensor_data_virtual'
KEYS = ['moisture_pct', 'moisture_pct 3 3161c5d3-c8d1-47cb-b326-e462c7caa4b2']
SQL = f'''select extract(epoch from time)::bigint, coalesce(payload->>%s, payload->>%s)::float from {TABLE}
          where topic = %s and time >= %s and time < %s and (payload::jsonb ? %s or payload::jsonb ? %s) order by time'''

url = os.environ['NEON_DB_URL_LEON']
conns = [psycopg.connect(url, autocommit=True) for _ in range(4)]  # opened up front: warm, off the timed path
(topic,) = conns[0].execute(f'select topic from {TABLE} limit 1').fetchone()
end = datetime(2026, 11, 30, 7, tzinfo=timezone.utc)
start = end - timedelta(days=30)

def chunk(i, k):
    lo = start + (end - start) * i / k
    hi = start + (end - start) * (i + 1) / k
    return conns[i].execute(SQL, (KEYS[0], KEYS[1], topic, lo, hi, KEYS[0], KEYS[1])).fetchall()

def run(k):
    t = time.perf_counter()
    with ThreadPoolExecutor(k) as pool:
        parts = list(pool.map(lambda i: chunk(i, k), range(k)))
    dt = time.perf_counter() - t
    return dt, [r for p in parts for r in p]

results = {1: [], 2: [], 4: []}
for r in range(3):
    for k in (1, 2, 4):
        dt, rows = run(k)
        results[k].append(dt)
        print(f'round {r + 1} chunks={k}: {dt * 1000:.0f} ms, {len(rows)} rows')

_, rows = run(1)
ts = np.array([r[0] for r in rows], dtype=np.int64)
vs = np.array([r[1] for r in rows], dtype=np.float64)
np.savez(os.path.join(OUT, 'house_b_moisture.npz'), ts=ts, vs=vs)
json.dump({str(k): v for k, v in results.items()}, open(os.path.join(OUT, 'net_results.json'), 'w'))
print(f'saved {len(ts)} readings, {ts[0]} -> {ts[-1]}, sorted: {bool(np.all(np.diff(ts) >= 0))}')
for c in conns:
    c.close()
