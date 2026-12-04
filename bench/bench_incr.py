'''Times the incremental fetch on a warm connection: only rows with id above the last one seen (uses the primary key index).
Simulates 1 minute and 1 hour of new rows. 5 rounds each, alternating. Usage: bench_incr.py <.env> <out dir>, writes incr_results.json.'''
import json, os, sys, time
from dotenv import load_dotenv
import numpy as np
import psycopg

load_dotenv(sys.argv[1])
TABLE = 'sensor_data_virtual'
K = ['moisture_pct', 'moisture_pct 3 3161c5d3-c8d1-47cb-b326-e462c7caa4b2']
conn = psycopg.connect(os.environ['NEON_DB_URL_LEON'], autocommit=True)
(max_id,) = conn.execute(f'select max(id) from {TABLE}').fetchone()
rows_per_min = 130367 / (10 * 24 * 60)  # all boards, measured row count over the 10 days
q = f'''select id, extract(epoch from time)::bigint, coalesce(payload->>%s, payload->>%s)::float from {TABLE}
        where id > %s and (payload::jsonb ? %s or payload::jsonb ? %s) order by id'''
res = {'1 min': [], '1 hour': [], 'select 1': []}
for r in range(5):
    for label, minutes in [('1 min', 1), ('1 hour', 60)]:
        mark = max_id - int(rows_per_min * minutes)
        t = time.perf_counter(); rows = conn.execute(q, (K[0], K[1], mark, K[0], K[1])).fetchall(); dt = time.perf_counter() - t
        res[label].append(dt)
        print(f'round {r + 1} new rows since {label:6s}: {dt * 1000:6.0f} ms, {len(rows)} readings')
    t = time.perf_counter(); conn.execute('select 1').fetchone(); res['select 1'].append(time.perf_counter() - t)
plan = [l for (l,) in conn.execute('explain ' + q, (K[0], K[1], max_id - 9, K[0], K[1])).fetchall()]
print('\n'.join(plan))
print({k: f'{np.median(v) * 1000:.0f} ms median' for k, v in res.items()})
json.dump(res, open(os.path.join(sys.argv[2], 'incr_results.json'), 'w'))
conn.close()
