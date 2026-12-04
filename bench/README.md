# Benchmarks

Where a query's time goes, and which in-memory structure fits the Q1-Q3 windows. Measured on House B's
Neon database (Nov 20-30 history, 130k rows) from a dev PC on Dec 2 2026. Charts and raw results are in
`docs/bench/`.

## Query time (one house, median of measured runs)

| Path | Connect | Fetch | Compute | Total |
|---|---|---|---|---|
| Reconnect every query, whole payload, flat list | 456 ms | 1186 ms | ~44 ms | ~1690 ms |
| Reconnect, fetch only the needed field | 456 ms | 444 ms | <1 ms | ~900 ms |
| Warm connection, refetch the month | 0 | 444 ms | <1 ms | ~444 ms |
| Warm connection, fetch only rows with a new id | 0 | 72 ms | <1 ms | ~72 ms |

- The network is the cost, not the math. A bare `select 1` round trip is 77 ms, so the new-id fetch is one round trip.
- Splitting the month fetch into 1, 2 or 4 parallel chunks didn't help (~860 ms each): the table only has an index on
  `id`, so every chunk scans all rows. Server side execution was ~350 ms of each query (`explain.py`).
- Fetching rows by `id` uses the primary key index, which is why the cache refreshes by "id above the last one read".

## Structures (per query: add the last minute, drop > 30 days, average hour/week/month)

| Structure | At our size (~29k readings) | At 1M readings |
|---|---|---|
| Flat list, scanned per window | 3.5 ms | 135 ms |
| Sorted array + binary search | 0.28 ms | 13.6 ms |
| Ring buffer + prefix sums | 0.010 ms | 0.022 ms |
| Hashmap of minute buckets | 2.5 ms | 4.0 ms |
| Fenwick tree of minute buckets | 0.007 ms | 0.031 ms |
| SortedList (tree-like) | 1.4 ms | 44 ms |

All six return identical averages. Fenwick and the ring buffer stay flat as n grows; Fenwick also takes late
readings in O(log n) and uses ~4 MB at any size, which is why the server cache uses it.

## Running them

Needs `uv`. `<env>` is a `.env` file with `NEON_DB_URL_LEON`, `<out>` a folder for results.

```
uv run --no-project --with "psycopg[binary]" --with python-dotenv --with numpy python bench/bench_net.py <env> <out>
uv run --no-project --with "psycopg[binary]" --with python-dotenv --with numpy python bench/bench_incr.py <env> <out>
uv run --no-project --with "psycopg[binary]" --with python-dotenv python bench/explain.py <env>
uv run --no-project --with numpy --with sortedcontainers python bench/bench_ds.py <out>
uv run --no-project --with matplotlib --with numpy python bench/chart.py <out> docs/bench
```

`bench_net.py` saves the readings `bench_ds.py` uses. The scripts are read-only against the database.
