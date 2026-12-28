# Equipment Monitor

[![CI](https://github.com/grayryan547/equipment-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/grayryan547/equipment-monitor/actions/workflows/ci.yml)

A service that collects sensor readings from HVAC equipment, spots problems and shows them on a live dashboard. Built with Python, FastAPI, SQLAlchemy and PostgreSQL.

![Dashboard showing a rooftop unit that needs attention above two machines running normally](docs/dashboard.png)

## Run it

With Docker:

```
docker compose up --build
```

Open http://localhost:8000. A simulator sends readings for three machines and gives one a fault every few minutes, so alerts open and close while you watch. The interactive API docs are at http://localhost:8000/docs.

Without Docker (uses SQLite):

```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export API_KEY=dev-key
uvicorn app.main:app &
python simulator.py
```

## How it works

```
sensors / simulator --POST /api/readings--> FastAPI --> alert rules --> PostgreSQL
                                               ^                            |
                                 dashboard ----+--------- reads ------------+
```

A rule watches one metric on one machine and is one of three kinds:

| Condition | Fires when a reading is |
| --- | --- |
| `above` / `below` | past a fixed limit |
| `anomaly` | more than N standard deviations from that machine's recent average |

```
curl -X POST localhost:8000/api/equipment/1/rules \
  -H "X-API-Key: dev-key" -H "Content-Type: application/json" \
  -d '{"metric": "supply_temp_f", "condition": "above", "threshold": 60, "consecutive": 3}'
```

## Design decisions

- **Alerts need several bad readings in a row, and several good ones to clear.** A value hovering around a limit would otherwise open and close alerts constantly.
- **One open alert per rule is enforced by the database**, with a partial unique index, so simultaneous requests cannot create duplicates.
- **Batches load history once per sensor**, not once per reading. Up to 1,000 readings can be sent in one request.
- **Late readings are stored but never change alert state**, because old data says nothing about the machine now.
- **Alert logic is plain functions** in [`app/alerts.py`](app/alerts.py) with no database or web code, so the rules can be tested directly.

## Tests

```
pytest
```

CI runs the suite on both SQLite and PostgreSQL, checks linting and formatting, and builds the Docker image.

## Limits and next steps

- During a long fault, the anomaly baseline slowly learns the faulty values. Pairing it with a fixed limit covers that case.
- Tables are created at startup. Changing the schema on a live system would need migrations (Alembic).
- One API key protects all writes, and reads are open. Separate keys per device would be the next step for real use.
