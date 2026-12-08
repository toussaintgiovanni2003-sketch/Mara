# Architecture

MaRa Stage 1 is a single FastAPI process backed by a SQLite file. The same origin serves static HTML, CSS and JavaScript plus the JSON API. Assets ship with the repository and use system fonts. A browser still needs a connection to the MaRa server to save and read reports.

| Component | Responsibility |
| --- | --- |
| `mara/main.py` | App initialization, static routes, validated API routes and response statuses |
| `mara/models.py` | Status vocabulary, input validation and stored-report representation |
| `mara/storage.py` | SQLite schema, committed inserts and cursor-based history reads |
| `mara/static/` | Check-in form, save feedback and recent history |

A submission flows from the browser through FastAPI validation to a parameterized SQLite insert. Each operation uses its own connection. The transaction commits before HTTP 201 is returned. Reports contain a server-local integer ID, display name, status, message and timezone-aware UTC timestamp. The browser renders report text via DOM text nodes. A failed or interrupted response may leave the browser unsure whether a write committed, so the UI tells the user to refresh before retrying.

## Future boundaries

- **Offline messaging** can add a client-side outbox with durable client-generated IDs and server-side deduplication. Define sync acknowledgements and retries independently of successful local writes.
- **Meshtastic** can use a transport adapter with explicit payload encoding, size limits and separate relay acknowledgements. Preserve the original report identity during retransmission.
- **AI classification** can process stored reports asynchronously and write model output with provenance as separate metadata. Keep the submitted status authoritative.
- **Incident clustering** can consume stored reports and classification metadata through a read interface and persist cluster membership separately.

Before a multi-user pilot, design access and household isolation, retention, migrations, and authentication. Keep Stage 1 to private practice environments.
