# Architecture

MaRa Stage 1 is a single FastAPI process backed by a SQLite file. The same origin serves static HTML, CSS and JavaScript plus the JSON API. Assets ship with the repository and use system fonts. The browser can queue reports offline. Server history and confirmation require a connection to MaRa.

| Component | Responsibility |
| --- | --- |
| `mara/main.py` | App initialization, static routes, validated API routes and response statuses |
| `mara/models.py` | Status vocabulary, input validation and stored-report representation |
| `mara/storage.py` | SQLite schema, committed inserts and cursor-based history reads |
| `mara/static/` | Check-in form, save feedback and recent history |

A submission flows from the browser through FastAPI validation to a parameterized SQLite insert. Each operation uses its own connection. The transaction commits before HTTP 201 is returned. Reports contain a server-local integer ID, display name, status, message and timezone-aware UTC timestamp. The browser renders report text via DOM text nodes. Browser submissions are saved to local storage before posting and carry a UUID in the `Idempotency-Key` header. A unique SQLite index lets concurrent retries return the same committed row. Existing databases gain a nullable request ID inside a startup transaction. A service worker caches the application shell after the first successful visit. It leaves API responses uncached.

The classifier scores message text on the server at read time and returns advisory metadata with the model version. Model output lives outside the stored report fields, so changes to the model may change suggestions shown for older messages. The submitted safety status remains the source of record.

## Peer transport simulator

The Phase 1 simulator runs two peers with separate SQLite databases. It serializes a check-in envelope, commits it on the intended peer, and emits a separate receipt only after that commit. On replay, the report's UUID and original envelope ensure the inbox retains one row. Explicit acknowledgement is recorded separately from storage and survives a restart. The sender updates its evidence from return messages, and a delayed storage receipt cannot erase a human acknowledgement. The simulator supplies endpoint identity; production authentication, radio transport, and browser integration are later phases. See the [transport plan](TRANSPORT_PLAN.md).

## Future boundaries

- **Meshtastic** can use a transport adapter with explicit payload encoding, size limits and separate relay acknowledgements. Preserve the original report identity during retransmission.
- **Classification evaluation** can add independent synthetic benchmarks and reviewed, versioned predictions if an auditable history is needed.
- **Incident clustering** can consume stored reports and classification metadata through a read interface and persist cluster membership separately.

Before a multi-user pilot, design access and household isolation, retention, migrations, and authentication. Keep Stage 1 to private practice environments.
