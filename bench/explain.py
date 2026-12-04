'''Server-side execution time and plan of the slim fetch, plus existing indexes. Read-only.'''
import os, sys, time
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
import psycopg

load_dotenv(sys.argv[1])
conn = psycopg.connect(os.environ['NEON_DB_URL_LEON'], autocommit=True)
TABLE = 'sensor_data_virtual'
K = ['moisture_pct', 'moisture_pct 3 3161c5d3-c8d1-47cb-b326-e462c7caa4b2']
(topic,) = conn.execute(f'select topic from {TABLE} limit 1').fetchone()
end = datetime(2026, 11, 30, 7, tzinfo=timezone.utc); start = end - timedelta(days=30)
print('indexes:', conn.execute("select indexdef from pg_indexes where tablename=%s", (TABLE,)).fetchall())
q = f'''select extract(epoch from time)::bigint, coalesce(payload->>%s, payload->>%s)::float from {TABLE}
        where topic = %s and time >= %s and time < %s and (payload::jsonb ? %s or payload::jsonb ? %s) order by time'''
args = (K[0], K[1], topic, start, end, K[0], K[1])
for r in range(3):
    t = time.perf_counter(); rows = conn.execute(q, args).fetchall(); wall = time.perf_counter() - t
    plan = [l for (l,) in conn.execute('explain (analyze, buffers) ' + q, args).fetchall()]
    exe = [l for l in plan if 'Execution Time' in l][0]
    print(f'round {r + 1}: client wall {wall * 1000:.0f} ms | server {exe.strip()}')
print('\n'.join(plan))
conn.close()
