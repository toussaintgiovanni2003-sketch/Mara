import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .models import Report, ReportInput


class SQLiteReports:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            yield connection

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('safe', 'need_help', 'sos')),
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

    def add(self, report: ReportInput) -> Report:
        created_at = datetime.now(UTC)
        with self._connect() as connection:
            result = connection.execute(
                "INSERT INTO reports (name, status, message, created_at) VALUES (?, ?, ?, ?)",
                (report.name, report.status.value, report.message, created_at.isoformat()),
            )
            return Report(id=result.lastrowid, created_at=created_at, **report.model_dump())

    def list_recent(self, limit: int, before_id: int | None) -> list[Report]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, name, status, message, created_at FROM reports
                WHERE ? IS NULL OR id < ?
                ORDER BY id DESC LIMIT ?
                """,
                (before_id, before_id, limit),
            )
            return [Report.model_validate(dict(row)) for row in rows]
