import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4


def now():
    return datetime.now(UTC)


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class Conflict(ValueError):
    pass


class HubStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS evidence (
                    id TEXT PRIMARY KEY, source TEXT NOT NULL, external_id TEXT NOT NULL,
                    area TEXT NOT NULL, hazard TEXT NOT NULL, kind TEXT NOT NULL,
                    inserted_at TEXT NOT NULL, expires_at TEXT NOT NULL, payload TEXT NOT NULL,
                    decision TEXT NOT NULL DEFAULT 'pending', UNIQUE(source, external_id)
                );
                CREATE INDEX IF NOT EXISTS evidence_scope ON evidence(area, hazard, decision, inserted_at);
                CREATE TABLE IF NOT EXISTS briefs (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL,
                    decision TEXT NOT NULL DEFAULT 'pending'
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    id INTEGER PRIMARY KEY, target_kind TEXT NOT NULL, target_id TEXT NOT NULL,
                    decision TEXT NOT NULL, note TEXT NOT NULL, reviewer TEXT NOT NULL, created_at TEXT NOT NULL
                );
            """)

    def ingest(self, source, evidence):
        payload = packed(evidence.model_dump(mode="json"))
        with self.connect() as db:
            result = db.execute("""
                INSERT INTO evidence(id, source, external_id, area, hazard, kind, inserted_at, expires_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(source, external_id) DO NOTHING
            """, (uuid4().hex, source, evidence.external_id, evidence.area, evidence.hazard, evidence.kind,
                  now().isoformat(), evidence.expires_at.astimezone(UTC).isoformat(), payload))
            row = db.execute("SELECT * FROM evidence WHERE source = ? AND external_id = ?",
                             (source, evidence.external_id)).fetchone()
            if row["payload"] != payload:
                raise Conflict("Source reused an ID for different evidence")
            return self._decode(row), result.rowcount == 1

    def review(self, kind, target, decision, note, reviewer):
        table = "evidence" if kind == "evidence" else "briefs"
        stamp = now().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (target,)).fetchone()
            if row is None:
                raise KeyError(target)
            prior = "verified" if kind == "evidence" and decision == "withdrawn" else "pending"
            if row["decision"] != prior:
                raise Conflict("This review transition is no longer available")
            if kind == "evidence" and decision == "verified":
                if row["expires_at"] <= stamp:
                    raise Conflict("Expired evidence cannot be verified for current planning")
                observed = json.loads(row["payload"])["observed_at"]
                if observed and datetime.fromisoformat(observed) > datetime.fromisoformat(stamp):
                    raise Conflict("Future source timestamp needs correction")
            if kind == "brief" and decision == "approved_for_planning":
                brief = json.loads(row["payload"])
                evidence = brief["evidence"]
                if not (brief["suggestions"] or brief.get("options")) or not evidence:
                    raise Conflict("Draft has no planning options or current evidence")
                for item in evidence:
                    current = db.execute("SELECT decision, expires_at FROM evidence WHERE id = ?",
                                         (item["id"],)).fetchone()
                    if current is None or current["decision"] != "verified" or current["expires_at"] <= stamp:
                        raise Conflict("Draft evidence is no longer current. Create a fresh draft.")
                for procedure in brief["procedures"]:
                    end = procedure["valid_until"]
                    if end and datetime.fromisoformat(end) <= datetime.fromisoformat(stamp):
                        raise Conflict("Draft procedure has expired. Create a fresh draft.")
            db.execute(f"UPDATE {table} SET decision = ? WHERE id = ?", (decision, target))
            db.execute("""
                INSERT INTO reviews(target_kind, target_id, decision, note, reviewer, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (kind, target, decision, note, reviewer, stamp))
            return self._decode(db.execute(f"SELECT * FROM {table} WHERE id = ?", (target,)).fetchone())

    def verified(self, area, hazard, when: datetime):
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM evidence
                WHERE area = ? AND (hazard = ? OR kind = 'health' OR hazard = 'communications')
                  AND decision = 'verified' AND expires_at > ?
                ORDER BY inserted_at DESC, id DESC LIMIT 30
            """, (area, hazard, when.isoformat()))
            return [self._decode(row) for row in rows]

    def add_brief(self, payload):
        with self.connect() as db:
            identity = uuid4().hex
            db.execute("INSERT INTO briefs(id, created_at, payload) VALUES (?, ?, ?)",
                       (identity, now().isoformat(), packed(payload)))
            return self._decode(db.execute("SELECT * FROM briefs WHERE id = ?", (identity,)).fetchone())

    def dashboard(self):
        with self.connect() as db:
            return {
                "evidence": [self._decode(row) for row in db.execute(
                    "SELECT * FROM evidence ORDER BY inserted_at DESC, id DESC LIMIT 50"
                )],
                "briefs": [self._decode(row) for row in db.execute(
                    "SELECT * FROM briefs ORDER BY created_at DESC, id DESC LIMIT 25"
                )],
                "counts": [dict(row) for row in db.execute(
                    "SELECT kind, decision, COUNT(*) AS count FROM evidence GROUP BY kind, decision"
                )],
                "reviews": [dict(row) for row in db.execute("SELECT * FROM reviews ORDER BY id DESC LIMIT 50")],
            }

    @staticmethod
    def _decode(row):
        record = dict(row)
        record["payload"] = json.loads(record["payload"])
        return record
