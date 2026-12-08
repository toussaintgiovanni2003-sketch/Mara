# MaRa

MaRa is an ATLAS open-source disaster resilience project focused on family safety, community coordination and emergency communication when conventional telecommunications fail.

Stage 1 is a family safety check-in prototype. Safe, Need Help and SOS are report labels. Submitting a report saves it to SQLite on the server. Reports generate no alerts, and the prototype provides no emergency dispatch. Use synthetic data only.

## Run locally

Python 3.11 is required. From the repository root on macOS or Linux:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn mara.main:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell, create the environment with `py -3.11 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1`.

Visit [the check-in interface](http://127.0.0.1:8000/) or [interactive API documentation](http://127.0.0.1:8000/docs). The database defaults to `data/mara.sqlite3`. Set `MARA_DB_PATH` to use another file. The server needs write access to that file and its directory. Stage 1 has no account or household separation. Keep it local or behind a private preview and use fictional data.

## Reports API

| Method and path | Behavior |
| --- | --- |
| `POST /api/reports` | Stores a report and returns HTTP 201 with its ID and UTC timestamp |
| `GET /api/reports` | Lists reports newest first, with `limit` from 1–100 (default 25) and optional exclusive `before_id` cursor |

Example request body:

```json
{"name":"Sample Household","status":"need_help","message":"Synthetic check-in for a practice drill"}
```

Accepted statuses are `safe`, `need_help` and `sos`. Names are trimmed and must be 1–80 characters. Optional messages are trimmed and limited to 500 characters. Invalid payloads or query parameters return HTTP 422.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

See the [architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [development log](DEVELOPMENT_LOG.md) and [dependency licenses](THIRD_PARTY.md). The Stage 1 contribution proposes the [MIT license](LICENSE) for maintainer review.
