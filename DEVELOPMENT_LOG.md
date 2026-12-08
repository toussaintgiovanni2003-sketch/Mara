# Stage 1 development log

## Completed

- Inspected the initial `main` commit (`05944a0`) and implemented the Python 3.11, FastAPI and SQLite prototype on a review branch.
- Built a responsive interface for Safe, Need Help and SOS with persistent messages and recent report history.
- Added data validation, cursor pagination, a GitHub Actions test workflow and contributor documentation.

## Technical decisions

- The server stores data in SQLite and serves the UI from the same origin. The UI confirms a successful database write and explicitly describes practice mode.
- The API keeps data validation and SQLite persistence in separate modules. Future offline, transport and analysis work has documented integration points.
- The repository had no license. This change proposes MIT for maintainer review and records third-party licenses.

## Verification

- Python 3.11.18, fresh dependency installation, and `python -m pytest -q` passed all 15 tests.
- Headless Chromium checked widths of 320, 390, 768 and 1440 pixels without horizontal overflow. A synthetic SOS submission appeared in history after reload and markup in the message displayed as plain text.
- The private Cloud preview responded on port 3000 with the check-in interface.
- An isolated phone-sized browser session saved a synthetic Safe report and saw it after reload. An isolated desktop session saw that report after refresh, saved a synthetic Need Help report, and the phone-sized session saw the second report after refresh. Both sessions used the same MaRa server. Physical devices and offline synchronization still need separate validation.
- The Stage 1 pull request opened successfully and its initial GitHub Actions test run passed.

## Outstanding and next steps

- Review the license proposal and Stage 1 pull request.
- Review Stage 1 before starting the next stage. Prioritize household access and offline deduplication before wider trials.
