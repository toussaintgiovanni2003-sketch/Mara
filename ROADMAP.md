# Roadmap

## Stage 1 · Family safety prototype

- [x] Python 3.11, FastAPI and SQLite foundation
- [x] Responsive reporting and history for Safe, Need Help and SOS
- [x] Validated JSON API and persistent messages
- [x] Automated tests, GitHub Actions workflow and contributor documentation

## Stage 2 · Offline check-ins and advisory classification

- [x] Browser outbox, offline app shell and sync on reconnect
- [x] UUID report retries and duplicate protection in SQLite
- [x] Local advisory classification with synthetic training examples and model version
- [ ] Physical-device and cross-browser testing
- [ ] Household access and data isolation before wider trials

## Transport and field validation

See the [five-phase implementation plan](TRANSPORT_PLAN.md) for exit conditions.

1. Simulate transport with durable recipient and human receipts.
2. Add household membership and verified device pairing.
3. Verify the Meshtastic adapter with two radios and synthetic reports.
4. Validate the phone workflow and relay interruptions in a controlled drill.
5. Benchmark advisory AI and prototype reviewed incident grouping.

## Photo reports and reviewed learning

- [x] Run local image classification as an advisory command.
- [ ] Draft an incident from a photo and caption. Keep what the photo visibly supports separate from the resident's account. Ask the resident to confirm the issue and observation time where needed.
- [ ] Extract a public road or landmark from the caption. Match it against a local place list for the pilot corridor. Offer an optional Google Maps lookup for permitted public-place queries when online. Present candidate locations and require confirmation before mapping a report.
- [ ] Keep a separate opt-in queue for training examples. Prioritize model disagreements, reviewer corrections and missed hazards. Review labels and remove identifying details before retaining examples. Evaluate each batch-trained model on held-out scenes and keep a rollback version.
