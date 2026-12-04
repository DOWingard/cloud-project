# Data Retrieval

Each house's DataNiz data is in its own Neon database, and only the server connects to them. The web page (`web.py`) sends the server `Q1`, `Q2` or `Q3` over TCP on port 6767 and gets text back, so the client never needs a database URL.

The URLs come from `NEON_DB_URL_DEREK` and `NEON_DB_URL_LEON` (GitHub secrets on the VM, `.env` locally), and each house's table names are in `HOUSES` in `backend/cache.py`. When the server starts it loads the past 30 days from both databases before it starts listening, then a background thread pulls only the rows with a higher id than the last one it read, once a minute. Startup takes about 6 s and a refresh about 1 s, mostly just opening the connections.

The readings are converted to the same units and stored in memory in Fenwick trees (a sum and a count tree per house for moisture, water and current, in one-minute buckets), so queries are answered from memory in under a millisecond instead of going to Neon every time, which took 1.3s for House A database and 2.6s for House B.
