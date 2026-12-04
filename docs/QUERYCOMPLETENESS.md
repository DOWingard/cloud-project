# Query Completeness

DataNiz sharing only goes forward, so once House B data is shared to House A's database, only the readings from then on get copied over and everything before that is still only in House B's database.

To find the split, the server looks for the first House B reading in House A's database, using House B's board IDs from its own metadata. That time is when sharing started: House B's data from before it comes from House B's database, and after it from the copy in House A's. The cache always covers the last 30 days and every query window fits inside that, so a query is complete as soon as the cache has loaded. If this is ran for 30 days after sharing is started, the cache refreshes from House A's database only.

