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
|  3333333     3:::::3 2:::::2       22222    7::::7           |
|  3::::::33333::::::3 2::::::2222222::::2   7::::7            |
|  3:::::::::::::::33  2:::::::::::::::::2  7::::7             |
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


## System Design

The browser only talks to `web.py`, and `web.py` only talks to the server over TCP. The server is the only part that connects to the databases, and it answers every query from its in-memory cache.

```mermaid
flowchart LR
    user(["User's browser"])

    subgraph gcp["GCP Windows VMs"]
        subgraph clientvm["Client VM: cloud-web service"]
            web["web.py<br/>serves the page on port 80<br/>matches the text to Q1, Q2 or Q3<br/>rejects anything else"]
        end
        subgraph servervm["Server VM: cloud-server service"]
            server["server.py / network.py<br/>answers Q1, Q2, Q3 on port 6767"]
            cache["cache.py<br/>Fenwick sum and count trees<br/>per house: moisture, water, current<br/>1-minute buckets, past 30 days<br/>loads at startup, new rows every minute"]
        end
    end

    subgraph neon["Neon Postgres"]
        dbA[("Derek's database<br/>iot_virtual, iot_metadata")]
        dbB[("Leon's database<br/>sensor_data_virtual, sensor_data_metadata")]
    end

    subgraph dataniz["DataNiz virtual devices"]
        devA["House A: 2 fridges, dishwasher"]
        devB["House B: 2 fridges, dishwasher"]
    end

    user -- "HTTP" --> web
    web -- "TCP, query id" --> server
    server -- "reads" --> cache
    dbA -- "metadata, House A readings,<br/>House B's shared copy" --> cache
    dbB -- "metadata, House B readings<br/>from before sharing started" --> cache
    devA --> dbA
    devB --> dbB
    devB -. "DataNiz sharing, forward-only, since Dec 4" .-> dbA

    gh["GitHub Actions<br/>push to main"]
    gh -. "install-server.ps1, DB URLs from secrets" .-> servervm
    gh -. "install-client.ps1, SERVER_HOST" .-> clientvm
```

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

## System Design

## Further Documentation
* [Data Retrieval](docs/DATARETRIEVAL.md)
* [Distributed Queries](docs/DISTRIBUTEDQUERIES.md)
* [Metadata & Sharing](docs/METADATA&SHARING.md)
* [Query Completeness](docs/QUERYCOMPLETENESS.md)