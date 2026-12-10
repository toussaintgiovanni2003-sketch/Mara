import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from ..models import ReportInput
from .protocol import CheckIn, PeerID, Receipt

peer_id = TypeAdapter(PeerID)


class Peer:
    """A durable inbox and outbox for a single simulated MaRa peer."""

    def __init__(self, path: Path, identity: str):
        self.path = path
        self.identity = peer_id.validate_python(identity)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS peer_identity (slot INTEGER PRIMARY KEY, name TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO peer_identity VALUES (1, ?)", (self.identity,))
            if db.execute("SELECT name FROM peer_identity WHERE slot = 1").fetchone()["name"] != self.identity:
                raise ValueError("Database belongs to a different peer")
            db.execute("""
                CREATE TABLE IF NOT EXISTS peer_reports (
                    id TEXT PRIMARY KEY,
                    envelope TEXT NOT NULL,
                    received INTEGER NOT NULL DEFAULT 0,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                )
            """)

    @contextmanager
    def _connection(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def queue(self, destination: str, report: ReportInput, *, now: int, ttl: int) -> CheckIn:
        if destination == self.identity or ttl <= 0:
            raise ValueError("Queue requires a different destination and positive lifetime")
        packet = CheckIn(
            report_id=uuid4(),
            source=self.identity,
            destination=destination,
            expires_at=now + ttl,
            report=report,
        )
        with self._connection() as db:
            db.execute("INSERT INTO peer_reports (id, envelope) VALUES (?, ?)",
                       (str(packet.report_id), packet.model_dump_json()))
        return packet

    def pending(self, *, now: int) -> list[CheckIn]:
        with self._connection() as db:
            packets = [
                CheckIn.model_validate_json(row["envelope"])
                for row in db.execute("SELECT envelope FROM peer_reports WHERE received = 0 ORDER BY rowid")
            ]
        return [packet for packet in packets if packet.source == self.identity and packet.expires_at > now]

    def incoming(self, *, now: int) -> list[CheckIn]:
        with self._connection() as db:
            rows = db.execute("SELECT envelope FROM peer_reports WHERE received = 1 ORDER BY rowid")
            packets = [CheckIn.model_validate_json(row["envelope"]) for row in rows]
        return [packet for packet in packets if packet.destination == self.identity and packet.expires_at > now]

    def pending_receipts(self, *, now: int) -> list[Receipt]:
        with self._connection() as db:
            rows = db.execute("SELECT envelope, acknowledged FROM peer_reports WHERE received = 1")
            receipts = []
            for row in rows:
                packet = CheckIn.model_validate_json(row["envelope"])
                if packet.destination == self.identity and packet.expires_at > now:
                    receipts.append(self._receipt(packet, bool(row["acknowledged"])))
            return receipts

    def _check_incoming(self, packet: CheckIn | Receipt, from_peer: str, now: int):
        if packet.source != from_peer or packet.source == self.identity or packet.destination != self.identity:
            raise ValueError("Unexpected sender or destination")
        if packet.expires_at <= now:
            raise ValueError("Packet expired")

    def receive(self, packet: CheckIn, *, from_peer: str, now: int) -> Receipt:
        self._check_incoming(packet, from_peer, now)
        with self._connection() as db:
            db.execute(
                "INSERT INTO peer_reports (id, envelope, received) VALUES (?, ?, 1) ON CONFLICT(id) DO NOTHING",
                (str(packet.report_id), packet.model_dump_json()),
            )
            stored, row = self._get(db, packet.report_id)
            if stored != packet:
                raise ValueError("Report ID already belongs to another check-in")
            acknowledged = bool(row["acknowledged"])
        # Receipt evidence is emitted only after the durable inbox commit.
        return self._receipt(packet, acknowledged)

    def acknowledge(self, report_id: UUID, *, now: int) -> Receipt:
        with self._connection() as db:
            packet, _ = self._get(db, report_id)
            if packet.destination != self.identity or packet.expires_at <= now:
                raise ValueError("Only an unexpired incoming report can be acknowledged")
            db.execute("UPDATE peer_reports SET acknowledged = 1 WHERE id = ?", (str(report_id),))
        return self._receipt(packet, True)

    def accept_receipt(self, receipt: Receipt, *, from_peer: str, now: int):
        self._check_incoming(receipt, from_peer, now)
        with self._connection() as db:
            packet, _ = self._get(db, receipt.report_id)
            if packet.source != self.identity or packet.destination != from_peer or packet.expires_at != receipt.expires_at:
                raise ValueError("Receipt does not match the original check-in")
            db.execute(
                "UPDATE peer_reports SET received = 1, acknowledged = MAX(acknowledged, ?) WHERE id = ?",
                (int(receipt.acknowledged), str(receipt.report_id)),
            )

    def delivery_state(self, report_id: UUID, *, now: int) -> str:
        with self._connection() as db:
            packet, row = self._get(db, report_id)
        if packet.source != self.identity:
            raise ValueError("Delivery state applies only to an outgoing check-in")
        if row["acknowledged"]:
            return "acknowledged_by_person"
        if row["received"]:
            return "stored_by_recipient"
        if packet.expires_at <= now:
            return "expired_without_confirmation"
        return "saved_locally"

    def _receipt(self, packet: CheckIn, acknowledged: bool) -> Receipt:
        return Receipt(
            report_id=packet.report_id,
            source=self.identity,
            destination=packet.source,
            expires_at=packet.expires_at,
            acknowledged=acknowledged,
        )

    @staticmethod
    def _get(db: sqlite3.Connection, report_id: UUID) -> tuple[CheckIn, sqlite3.Row]:
        row = db.execute("SELECT * FROM peer_reports WHERE id = ?", (str(report_id),)).fetchone()
        if row is None:
            raise ValueError("Unknown report ID")
        return CheckIn.model_validate_json(row["envelope"]), row
