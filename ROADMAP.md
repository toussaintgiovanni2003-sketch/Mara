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

## Future stages

1. Validate a Meshtastic adapter with synthetic fixtures and controlled device tests.
2. Evaluate classification on a larger independent synthetic dataset with human review.
3. Prototype incident clustering with reproducible inputs and human review.
