# Working on MaRa

- Use Python 3.11. Install `requirements-dev.txt` and run `python -m pytest -q` before submitting a change.
- Use fictional names and synthetic messages in fixtures, screenshots, demos and documentation.
- Treat a successful POST as confirmation of a SQLite write only. Preserve interface wording that makes this clear for all statuses, including SOS.
- Keep request validation and persistence separate from the UI. Add future transport and analysis adapters through documented boundaries.
- Keep credentials, runtime databases and generated environments outside version control.
- Update DEVELOPMENT_LOG.md with decisions, verified results and pending work. Review Stage 1 before starting additional functionality.
