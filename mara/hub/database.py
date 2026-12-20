import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from .chia_flows import HEALTH_QUESTIONNAIRES
from .models import Evidence
from .privacy import VERSION
from .surveillance import week_start

EVIDENCE = TypeAdapter(Evidence)
LOCAL_TIME = timezone(timedelta(hours=-4), "AST")
MINIMUM_CHIA_CELL = 11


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
                CREATE TABLE IF NOT EXISTS chia_checkins (
                    reference TEXT PRIMARY KEY, day TEXT NOT NULL, area TEXT NOT NULL,
                    questionnaire TEXT NOT NULL, answers TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS whatsapp_reply_claims (
                    reference TEXT PRIMARY KEY, expires_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS whatsapp_reply_expiry ON whatsapp_reply_claims(expires_at);
                CREATE TABLE IF NOT EXISTS reviews (
                    id INTEGER PRIMARY KEY, target_kind TEXT NOT NULL, target_id TEXT NOT NULL,
                    decision TEXT NOT NULL, note TEXT NOT NULL, reviewer TEXT NOT NULL, created_at TEXT NOT NULL
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            for table, columns in {
                "evidence": {"privacy": "TEXT", "input_digest": "TEXT", "followup": "TEXT"},
                "briefs": {"privacy_version": "TEXT", "stream": "TEXT"},
                "chia_checkins": {"utc_week": "TEXT"},
            }.items():
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    def ingest(self, source, evidence, *, privacy=None, input_digest=None):
        payload = packed(evidence.model_dump(mode="json"))
        with self.connect() as db:
            result = db.execute("""
                INSERT INTO evidence(id, source, external_id, area, hazard, kind, inserted_at,
                                     expires_at, payload, privacy, input_digest)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(source, external_id) DO NOTHING
            """, (uuid4().hex, source, evidence.external_id, evidence.area, evidence.hazard, evidence.kind,
                  now().isoformat(), evidence.expires_at.astimezone(UTC).isoformat(), payload,
                  packed(privacy) if privacy else None, input_digest))
            row = db.execute("SELECT * FROM evidence WHERE source = ? AND external_id = ?",
                             (source, evidence.external_id)).fetchone()
            if input_digest:
                same = row["input_digest"] == input_digest
            elif row["payload"] == payload:
                same = True
            else:
                try:
                    same = EVIDENCE.validate_json(row["payload"]) == evidence
                except ValidationError:
                    same = False
            if not same:
                raise Conflict("Source reused an ID for different evidence")
            return self._decode(row), result.rowcount == 1

    def add_chia_checkin(self, reference, observed, answers):
        day = observed.astimezone(LOCAL_TIME).date().isoformat()
        utc_week = observed.astimezone(UTC).strftime("%G-W%V")
        payload = answers.model_dump(mode="json", exclude={"area", "questionnaire", "consent"})
        with self.connect() as db:
            cutoff = (now().astimezone(LOCAL_TIME).date() - timedelta(days=30)).isoformat()
            db.execute("DELETE FROM chia_checkins WHERE day < ?", (cutoff,))
            return db.execute("""
                INSERT INTO chia_checkins(reference, day, area, questionnaire, answers, utc_week)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(reference) DO NOTHING
            """, (reference, day, answers.area, answers.questionnaire, packed(payload), utc_week)).rowcount == 1

    def claim_whatsapp_reply(self, reference, expires_at, stamp):
        with self.connect() as db:
            db.execute("DELETE FROM whatsapp_reply_claims WHERE expires_at <= ?", (stamp.isoformat(),))
            return db.execute("""
                INSERT INTO whatsapp_reply_claims(reference, expires_at)
                VALUES (?, ?) ON CONFLICT(reference) DO NOTHING
            """, (reference, expires_at.isoformat())).rowcount == 1

    def chia_summary(self, stamp):
        groups = defaultdict(list)
        # Finalize a day after the 24-hour delivery window has elapsed.
        closed_before = stamp.astimezone(LOCAL_TIME).date() - timedelta(days=1)
        cutoff = closed_before - timedelta(days=29)
        with self.connect() as db:
            rows = db.execute("""
                SELECT day, area, questionnaire, answers FROM chia_checkins
                WHERE day >= ? AND day < ? AND questionnaire LIKE '%test_v3'
                ORDER BY day DESC, area, questionnaire
            """, (cutoff.isoformat(), closed_before.isoformat()))
            for row in rows:
                groups[(row["day"], row["area"], row["questionnaire"])].append(json.loads(row["answers"]))
        return [{"day": day, "area": area, "questionnaire": questionnaire, **summary}
                for (day, area, questionnaire), rows in groups.items()
                if (summary := self._symptom_counts(rows)) is not None]

    @staticmethod
    def _symptom_counts(rows):
        eligible = [row for row in rows if "skip" not in row["symptoms"]]
        total = len(eligible)
        if total < MINIMUM_CHIA_CELL:
            return None
        counts = Counter(symptom for row in eligible for symptom in row["symptoms"])
        return {"responses": total, "symptoms": {key: value for key, value in sorted(counts.items())
                                                if min(value, total - value) >= MINIMUM_CHIA_CELL}}

    def health_context(self, stamp):
        """Line up released surveys and facility summaries by UTC ISO week, area and context."""
        day = stamp.astimezone(UTC).date() - timedelta(days=1)
        closed_before = day - timedelta(days=day.weekday())
        first_week = (closed_before - timedelta(weeks=4)).strftime("%G-W%V")
        end_week = closed_before.strftime("%G-W%V")
        questionnaire_context = {identifier: context for context, identifier in HEALTH_QUESTIONNAIRES.items()}
        surveys = defaultdict(list)
        clinical = defaultdict(list)
        with self.connect() as db:
            rows = db.execute("""
                SELECT utc_week, area, questionnaire, answers FROM chia_checkins
                WHERE utc_week >= ? AND utc_week < ? AND questionnaire IN (?, ?, ?)
            """, (first_week, end_week, *questionnaire_context))
            for row in rows:
                key = (row["utc_week"], row["area"], questionnaire_context[row["questionnaire"]])
                surveys[key].append(json.loads(row["answers"]))
            rows = db.execute("""
                SELECT id, area, source, payload FROM evidence
                WHERE kind = 'health' AND decision = 'verified'
                  AND json_extract(payload, '$.reporting_period') >= ?
                  AND json_extract(payload, '$.reporting_period') < ?
                  AND json_extract(payload, '$.survey_context') IS NOT NULL
                ORDER BY source, id
            """, (first_week, end_week))
            for row in rows:
                payload = json.loads(row["payload"])
                week = payload["reporting_period"]
                start = week_start(week)
                if start is None or datetime.fromisoformat(payload["observed_at"]).astimezone(UTC).date() < start + timedelta(days=7):
                    continue
                key = (week, row["area"], payload["survey_context"])
                clinical[key].append({
                    **{field: payload.get(field) for field in ("state", "indicator", "care_setting", "measure_type",
                       "count", "encounters", "reporting_sites", "expected_sites", "case_definition", "cohort_version")},
                    "source": row["source"], "evidence_id": row["id"],
                })

        groups = []
        for week, area, context in sorted(surveys.keys() | clinical.keys(), reverse=True):
            key = (week, area, context)
            community = self._symptom_counts(surveys.get(key, ()))
            facilities = clinical.get(key, [])
            if community or facilities:
                groups.append({"week": week, "area": area, "context": context,
                               "community": community, "facilities": facilities})
        return groups

    def review(self, kind, target, decision, note, reviewer, stream=None):
        table = "evidence" if kind == "evidence" else "briefs"
        stamp = now().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (target,)).fetchone()
            if row is None or (kind == "evidence" and row["kind"] == "community" and not row["privacy"]) or (
                kind == "brief" and row["privacy_version"] != VERSION
            ):
                raise KeyError(target)
            if stream and row["kind" if kind == "evidence" else "stream"] != stream:
                raise KeyError(target)
            prior = "verified" if kind == "evidence" and decision == "withdrawn" else "pending"
            if row["decision"] != prior:
                raise Conflict("This review transition is no longer available")
            if kind == "evidence" and decision == "verified":
                payload = json.loads(row["payload"])
                if (row["kind"] != "health" and payload.get("report_type") != "historical_estimate"
                        and row["expires_at"] <= stamp):
                    raise Conflict("Expired evidence cannot be verified for current planning")
                observed = payload["observed_at"]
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

    def assign_followup(self, identity, owner, reviewer):
        stamp = now().isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT * FROM evidence WHERE id = ? AND kind = 'community' AND privacy IS NOT NULL
            """, (identity,)).fetchone()
            if row is None:
                raise KeyError(identity)
            if row["followup"]:
                if json.loads(row["followup"])["owner"] == owner:
                    return self._decode(row)
                raise Conflict("This report already has an assigned follow-up")
            if row["decision"] not in {"pending", "verified"} or row["expires_at"] <= stamp:
                raise Conflict("Follow-up requires a current pending or verified report")
            record = {"owner": owner, "assigned_by": reviewer, "assigned_at": stamp}
            db.execute("UPDATE evidence SET followup = ? WHERE id = ?", (packed(record), identity))
            db.execute("""
                INSERT INTO reviews(target_kind, target_id, decision, note, reviewer, created_at)
                VALUES ('evidence', ?, 'followup_assigned', ?, ?, ?)
            """, (identity, owner, reviewer, stamp))
            return self._decode(db.execute("SELECT * FROM evidence WHERE id = ?", (identity,)).fetchone())

    def verified(self, area, hazard, when: datetime, stream=None):
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM evidence
                WHERE area = ? AND (hazard = ? OR kind = 'health' OR hazard = 'communications')
                  AND decision = 'verified' AND expires_at > ? AND (? IS NULL OR kind = ?)
                  AND COALESCE(json_extract(payload, '$.report_type'), '') <> 'historical_estimate'
                  AND (kind <> 'community' OR privacy IS NOT NULL)
                ORDER BY inserted_at DESC, id DESC LIMIT 30
            """, (area, hazard, when.isoformat(), stream, stream))
            return [self._decode(row) for row in rows]

    def add_brief(self, payload, stream=None):
        with self.connect() as db:
            identity = uuid4().hex
            db.execute("INSERT INTO briefs(id, created_at, payload, privacy_version, stream) VALUES (?, ?, ?, ?, ?)",
                       (identity, now().isoformat(), packed(payload), VERSION, stream))
            return self._decode(db.execute("SELECT * FROM briefs WHERE id = ?", (identity,)).fetchone())

    def get_evidence(self, identity):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM evidence WHERE id = ? AND (kind <> 'community' OR privacy IS NOT NULL)",
                (identity,),
            ).fetchone()
            return self._decode(row) if row is not None else None

    def surveillance_rows(self, area, kind, limit, *, active_at=None):
        active_since = active_at.astimezone(UTC).isoformat() if active_at is not None else None
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM evidence WHERE area = ? AND kind = ?
                AND decision NOT IN ('rejected', 'withdrawn')
                AND (? IS NULL OR expires_at > ?)
                AND COALESCE(json_extract(payload, '$.report_type'), '') <> 'historical_estimate'
                ORDER BY inserted_at DESC, id DESC LIMIT ?
            """, (area, kind, active_since, active_since, limit))
            return [self._decode(row) for row in rows]

    def activation_rows(self, rule, stamp, limit):
        cutoff = stamp.astimezone(UTC)
        horizon = timedelta(minutes=rule.max_age_minutes)
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM evidence
                WHERE area = ? AND source = ? AND kind = 'weather' AND expires_at > ?
                  AND json_extract(payload, '$.metric') = ?
                  AND json_extract(payload, '$.report_type') = ?
                  AND json_extract(payload, '$.accumulation_minutes') IS ?
                  AND julianday(json_extract(payload, '$.valid_at')) BETWEEN julianday(?) AND julianday(?)
                  AND julianday(json_extract(payload, '$.observed_at')) BETWEEN julianday(?) AND julianday(?)
                ORDER BY inserted_at DESC, id DESC LIMIT ?
            """, (rule.area, rule.source, cutoff.isoformat(), rule.metric, rule.report_type,
                  rule.window_minutes, (cutoff - horizon).isoformat(), (cutoff + horizon).isoformat(),
                  (cutoff - horizon).isoformat(), cutoff.isoformat(), limit))
            return [self._decode(row) for row in rows]

    def watch(self, sources):
        stamp = now()
        output = []
        with self.connect() as db:
            for source, age_minutes in sources.items():
                latest = db.execute("""
                    SELECT inserted_at, expires_at, decision FROM evidence WHERE source = ?
                    AND (kind <> 'community' OR privacy IS NOT NULL)
                    ORDER BY inserted_at DESC, id DESC LIMIT 1
                """, (source,)).fetchone()
                state = "no_record"
                if latest:
                    received = datetime.fromisoformat(latest["inserted_at"])
                    expired = datetime.fromisoformat(latest["expires_at"]) <= stamp
                    stale = stamp - received > timedelta(minutes=age_minutes)
                    state = "stale_or_expired" if stale or expired else latest["decision"]
                output.append({
                    "source": source, "state": state,
                    "last_ingested_at": latest["inserted_at"] if latest else None,
                })
        return output

    def map_coverage(self, configured, stream=None):
        with self.connect() as db:
            rows = db.execute("""
                SELECT area, kind, COUNT(*) AS received,
                       SUM(decision = 'verified' AND expires_at > ?) AS current,
                       SUM(decision = 'pending' AND expires_at > ?) AS pending
                FROM evidence WHERE (kind <> 'community' OR privacy IS NOT NULL)
                    AND decision IN ('pending', 'verified') AND (? IS NULL OR kind = ?)
                GROUP BY area, kind
            """, (now().isoformat(),) * 2 + (stream, stream))
            areas = {key: {"id": key, **area.model_dump(), "streams": {}} for key, area in configured.items()}
            for row in rows:
                entry = areas.setdefault(row["area"], {"id": row["area"], "label": row["area"], "streams": {}})
                entry["streams"][row["kind"]] = {key: row[key] for key in ("received", "current", "pending")}
            return list(areas.values())

    def warning_context(self, identity, stamp, stream=None):
        with self.connect() as db:
            row = db.execute("""
                SELECT * FROM briefs WHERE id = ? AND privacy_version = ? AND (? IS NULL OR stream = ?)
            """, (identity, VERSION, stream, stream)).fetchone()
            if row is None:
                raise KeyError(identity)
            brief = self._decode(row)
            if brief["decision"] != "approved_for_planning":
                raise Conflict("Approve the brief for planning before preparing a warning draft")
            snapshot = brief["payload"]
            for record in snapshot["evidence"]:
                current = db.execute("SELECT decision, expires_at FROM evidence WHERE id = ?",
                                     (record["id"],)).fetchone()
                if not current or current["decision"] != "verified" or current["expires_at"] <= stamp.isoformat():
                    raise Conflict("Brief evidence has expired or been withdrawn. Create a fresh brief.")
            if any(p["valid_until"] and datetime.fromisoformat(p["valid_until"]) <= stamp
                   for p in snapshot["procedures"]):
                raise Conflict("A brief procedure has expired. Create a fresh brief.")
            return snapshot

    def pending_coordination_briefs(self):
        with self.connect() as db:
            return [self._decode(row) for row in db.execute("""
                SELECT * FROM briefs WHERE privacy_version = ? AND stream IS NULL AND decision = 'pending'
                ORDER BY created_at DESC, id DESC LIMIT 25
            """, (VERSION,))]

    def dashboard(self, stream=None):
        visible = "(kind <> 'community' OR privacy IS NOT NULL) AND (? IS NULL OR kind = ?)"
        brief_scope = "privacy_version = ? AND (? IS NULL OR stream = ?)"
        scope = (stream, stream)
        with self.connect() as db:
            def recent(kind, historical=False):
                if stream and stream != kind:
                    return []
                return [self._decode(row) for row in db.execute(
                    f"""SELECT * FROM evidence WHERE {visible} AND kind = ?
                    AND (COALESCE(json_extract(payload, '$.report_type'), '') = 'historical_estimate') = ?
                    ORDER BY inserted_at DESC, id DESC LIMIT 50""",
                    (*scope, kind, historical),
                )]

            return {
                "evidence": [self._decode(row) for row in db.execute(
                    f"SELECT * FROM evidence WHERE {visible} ORDER BY inserted_at DESC, id DESC LIMIT 50", scope
                )],
                "weather_evidence": recent("weather"),
                "historical_rainfall": recent("weather", historical=True),
                "health_evidence": recent("health"),
                "community_evidence": recent("community"),
                "briefs": [self._decode(row) for row in db.execute(
                    f"SELECT * FROM briefs WHERE {brief_scope} ORDER BY created_at DESC, id DESC LIMIT 25",
                    (VERSION, *scope),
                )],
                "counts": [dict(row) for row in db.execute(
                    f"SELECT kind, decision, COUNT(*) AS count FROM evidence WHERE {visible} GROUP BY kind, decision",
                    scope,
                )],
                "reviews": [dict(row) for row in db.execute(f"""
                    SELECT id, target_kind, target_id, decision, reviewer, created_at FROM reviews
                    WHERE (target_kind = 'evidence' AND target_id IN (
                        SELECT id FROM evidence WHERE {visible}
                    )) OR (target_kind = 'brief' AND target_id IN (SELECT id FROM briefs WHERE {brief_scope}))
                    ORDER BY id DESC LIMIT 50
                """, (*scope, VERSION, *scope))],
            }

    @staticmethod
    def _decode(row):
        record = dict(row)
        record["payload"] = json.loads(record["payload"])
        record.pop("input_digest", None)
        if record.get("followup"):
            record["followup"] = json.loads(record["followup"])
        if record.get("privacy"):
            record["privacy"] = json.loads(record["privacy"])
        return record
