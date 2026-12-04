# Cloud Web Service

```text
+--------------------------------------------------------------+
|   333333333333333     222222222222222    77777777777777777   |
|  3:::::::::::::::33  2:::::::::::::::22  7::::::::::::::::7  |
|  3::::::33333::::::3 2::::::222222:::::2 7::::::::::::::::7  |
|  3333333     3:::::3 2222222     2:::::2 777777777777:::::7  |
|              3:::::3             2:::::2            7::::7   |
|              3:::::3             2:::::2           7::::7    |
|      33333333:::::3       2222222:::::2           7::::7     |
|      3:::::::::::3     222:::::::::::2           7::::7      |
|      33333333:::::3   2::::::22222222           7::::7       |
|              3:::::3 2::::::2                  7::::7        |
|              3:::::3 2:::::2                  7::::7         |
|              3:::::3 2:::::2                 7::::7          |
|  3333333     3:::::3 2:::::2       222222   7::::7           |
|  3::::::33333::::::3 2::::::2222222:::::2  7::::7            |
|  3:::::::::::::::33  2::::::::::::::::::  7::::7             |
|   333333333333333    2222222222222222222 777777              |
+--------------------------------------------------------------+
```

## How to access the public Web Page

**Public IP with web page**
```bash
35.224.55.138
```

You can run it locally if you update the host IP in ```backend/client.py```, but the web page will be live for the duration of the course.

If you swap host IP, you will need to set the database URL's via 
```bash
cp .env.example .env
```
where the two variables are `NEON_DB_URL_DEREK` and `NEON_DB_URL_LEON`, then.

This method is not scalable, but we wanted to do query federation as opposed to using the replicated data in one database and backfilling to store all prior data. In practice, the latter is preferable so scaling to N houses does not mean N database connections, though there would likely not be multiple databases to begin with if we are assuming a startup company beginning to scale.


## Running Locally

After copying the `cp .env.example .env`, you can set this up locally using 2 terminals with the venv active (or running them as background processes from the same terminal with the active venv) via:

```bash
# Linux/mac
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd backend && python server.py # process/terminal 1 
cd backend && python web.py    # process/terminal 2

# Windows 
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt 
cd backend; python server.py    # process/terminal 1
cd backend; python web.py       # process/terminal 2
```

## Further Documentation
* [Data Retrieval](docs/DATARETRIEVAL.md)
* [Distributed Queries](docs/DISTRIBUTEDQUERIES.md)
* [Metadata & Sharing](docs/METADATA&SHARING.md)
* [Query Completeness](docs/QUERYCOMPLETENESS.md)