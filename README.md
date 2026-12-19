[GitHub repository](https://github.com/Zuhriddin07-01/ShipFast-Week2)

# ShipFast Logistics · Week 2

This pipeline converts versioned shipment exports and tracking events into validated shipments, delivery metrics and a carrier report in USD. PostgreSQL loading is optional. See [TASKS.md](TASKS.md) for the interfaces and [DATASET.md](DATASET.md) for the rules.

## Run on Windows (CMD)

Use Python 3.11 or newer. Work in the directory containing this README. Copy the original course data folder here if you are using the small archive.

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest -q
python -X utf8 mock_api/server.py
```

Leave the server running. In a second CMD terminal in the same directory run

```bat
.venv\Scripts\activate
python -m shipfast.main --data data --out out --api-url http://127.0.0.1:8000 --api-key dev-key
```

For a local PostgreSQL instance, start Docker Desktop, run `docker compose up -d` and wait for the database to be ready. Append `--dsn postgresql://shipfast:shipfast@localhost:5433/shipfast` to the pipeline command. These credentials belong to the local demo only. The database test is optional and requires a disposable database.

```bat
set SHIPFAST_TEST_DSN=postgresql://shipfast:shipfast@localhost:5433/shipfast
python -m pytest -q
```

## Design and verification

- T1–T3 convert strings to Decimal amounts, dates, local timestamps, kilograms and phone numbers.
- T4 selects each latest version before validation. Equal timestamps favor the later input row.
- T5–T6 read tracking files in name order and keep the first valid event per ID. The earliest eligible delivery determines transit time.
- T7 retries transient failures and looks up rates up to seven days back. Cached dates keep the original publication date.
- T8 excludes cancellations and includes carriers with zero shipments. Revenue is rounded after summing.
- T9 updates existing shipments only when the incoming timestamp is strictly newer.
- T10 writes clean_shipments.csv, rejects.csv, delivery_metrics.csv, carrier_report.csv and summary.json to the output folder.

Public dataset check on Python 3.12 with PostgreSQL 16 and the supplied mock API. 35,680 rows read, 28,068 accepted, 1,970 rejected and 5,642 older versions discarded. 109,537 distinct valid events and 2,500 customers. Repeating the load retained 28,068 unique IDs.

Implementation and tests prepared with AI assistance.
