import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from .models import Report, ReportInput


class ReportConflict(Exception):
    pass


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
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('safe', 'need_help', 'sos')),
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    request_id TEXT
                )
            """)
            columns = connection.execute("PRAGMA table_info(reports)")
            if "request_id" not in {column["name"] for column in columns}:
                connection.execute("ALTER TABLE reports ADD COLUMN request_id TEXT")
            connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS reports_request_id ON reports(request_id)")

    def add(self, report: ReportInput, request_id: UUID | None = None) -> tuple[Report, bool]:
        key = str(request_id) if request_id else None
        with self._connect() as connection:
            result = connection.execute(
                """
                INSERT INTO reports (name, status, message, created_at, request_id)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(request_id) DO NOTHING
                """,
                (report.name, report.status.value, report.message, datetime.now(UTC).isoformat(), key),
            )
            created = result.rowcount == 1
            if created:
                row = connection.execute(
                    "SELECT id, name, status, message, created_at FROM reports WHERE id = ?",
                    (result.lastrowid,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT id, name, status, message, created_at FROM reports WHERE request_id = ?",
                    (key,),
                ).fetchone()
            stored = Report.model_validate(dict(row))
            if not created and report.model_dump() != stored.model_dump(include=set(ReportInput.model_fields)):
                raise ReportConflict
            return stored, created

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
