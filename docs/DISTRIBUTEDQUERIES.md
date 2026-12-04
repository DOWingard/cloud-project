# Distributed Query Processing

The data is split across two databases, but the user only talks to one server. `web.py` checks that the text is one of the three supported questions (anything else gets rejected right there), sends the server the query id, and the server answers from its cache, which was filled from whichever database has each part of the data.

Since each house has a sum and a count tree for each kind of sensor, a query is just two lookups per house per time window. The average across both houses adds up the sums and counts first, so it's the actual average of every reading and not an average of the two houses' averages, and it works the same way for N houses.

Q3 on Dec 4:

```bash
  House A (Derek): 22.13 kWh (4320 readings)
  House B (Leon): 41.63 kWh (4079 readings)

House B (Leon) used more electricity than House A (Derek), by 19.50 kWh (88.2% more)
```

Every reply also shows how many readings each number is from, the data quality counts, and which database each house's data came from.
