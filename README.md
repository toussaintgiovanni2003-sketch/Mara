# MaRa

MaRa is an ATLAS open-source disaster resilience project focused on family safety, community coordination and emergency communication when conventional telecommunications fail.

MaRa is currently a family safety check-in prototype. Safe, Need Help and SOS are report labels. Submitting a report saves it to SQLite on the server. Reports generate no alerts, and the prototype provides no emergency dispatch. Use synthetic data only.

## Run locally

Python 3.11 is required. From the repository root on macOS or Linux:

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn mara.main:app --host 127.0.0.1 --port 8000
```

On Windows PowerShell, create the environment with `py -3.11 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1`.

Visit [the check-in interface](http://127.0.0.1:8000/) or [interactive API documentation](http://127.0.0.1:8000/docs). The database defaults to `data/mara.sqlite3`. Set `MARA_DB_PATH` to use another file. The server needs write access to that file and its directory. The prototype has no account or household separation. Keep it local or behind a private preview and use fictional data.

## Disaster coordination hub

The private [coordination hub](COORDINATION_HUB.md) accepts weather, aggregate health, and community evidence. It supports operator verification, scoped procedure retrieval, local AI-assisted drafting, and planning review alongside the MaRa receiver. The [OpenEMR reporting module](integrations/openemr/oe-module-mara-health/README.md) prepares weekly clinic totals for the MaRa Health queue.

Use the [full demo checklist](DEMO_READINESS.md) to run the public climate map, community checks, resident reporting and reviewer workspaces with synthetic data.

## Community handoff beta

The offline exercise CLI sorts fictional reports and drafts follow-up checks from a versioned synthetic playbook. See the [Caribbean research, framework and beta instructions](COMMUNITY_BETA.md) and the [RESILIENT-TT competition proposal and dashboard](RESILIENT_TT.md).

## Android practice app

The standalone Android build saves fictional reports and runs the advisory classifier on one phone. See the [APK build instructions and phone drill](android/README.md).

## Reports API

| Method and path | Behavior |
| --- | --- |
| `POST /api/reports` | Stores a report and returns HTTP 201 with its ID and UTC timestamp. Accepts an optional UUID in the `Idempotency-Key` header. |
| `GET /api/reports` | Lists reports newest first, with `limit` from 1–100 (default 25) and optional exclusive `before_id` cursor |

Example request body:

```json
{"name":"Sample Household","status":"need_help","message":"Synthetic check-in for a practice drill"}
```

Accepted statuses are `safe`, `need_help` and `sos`. Names are trimmed and must be 1–80 characters. Optional messages are trimmed and limited to 500 characters. Invalid payloads or query parameters return HTTP 422.

Repeated requests with the same key and validated fields return the original report with HTTP 200. Reusing a key with different fields returns HTTP 409.

## Try offline sync and AI suggestions

1. Open the check-in page while connected over HTTPS or localhost. This lets the browser cache the app for offline reopening.
2. Disconnect, reload the page, and save a fictional check-in, such as “Need bottled water and food supplies.” It appears under **Pending sync**.
3. Reconnect. The browser retries automatically while the app is open, and **Sync now** retries manually. A server confirmation removes the pending entry and makes the report visible to other devices connected to the same server.

Pending reports are stored in that browser profile. Clearing site data or discarding a pending item removes the local copy. Recent server history and AI suggestions require a connection to the MaRa server. Offline use depends on browser storage and a successful first visit. There is no background delivery when the page is closed.

The server runs an advisory, English-language Naive Bayes classifier trained on a small set of synthetic examples in this repository. It can suggest check-in, supplies, shelter, transport or health, and abstains on sparse or ambiguous input. Suggestions leave the submitted safety status intact. They are unvalidated for real emergencies. Set `MARA_CLASSIFICATION=0` to disable suggestions. No external AI service, model download or API key is required.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

See the [architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [development log](DEVELOPMENT_LOG.md) and [dependency licenses](THIRD_PARTY.md). The Stage 1 contribution proposes the [MIT license](LICENSE) for maintainer review.
