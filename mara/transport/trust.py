"""Signed simulator packets for a manually verified household roster."""

from contextlib import closing
from hashlib import sha256
import sqlite3
from typing import Annotated
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from ..models import ReportInput
from .peer import Peer, peer_id
from .protocol import CheckIn, Receipt

SIGNATURE_CONTEXT = b"MaRa household simulator v1\x00"
MAX_SIMULATOR_PACKET = 8192
PACKET = TypeAdapter(Annotated[CheckIn | Receipt, Field(discriminator="kind")])


class SignedPacket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: str
    signature: str


def fingerprint(public_key: Ed25519PublicKey) -> str:
    return sha256(public_key.public_bytes_raw()).hexdigest()


class HouseholdPeer:
    def __init__(self, peer: Peer, household: UUID, signing_key: Ed25519PrivateKey):
        self.peer = peer
        self.household = household
        self.signing_key = signing_key
        with closing(sqlite3.connect(peer.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS household_identity (slot INTEGER PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO household_identity VALUES (1, ?)", (str(household),))
            if db.execute("SELECT value FROM household_identity WHERE slot = 1").fetchone()[0] != str(household):
                raise ValueError("Peer database belongs to another household")
            db.execute("""
                CREATE TABLE IF NOT EXISTS household_devices (
                    id TEXT PRIMARY KEY, public_key BLOB NOT NULL UNIQUE
                )
            """)

    def enroll(self, identity: str, key: Ed25519PublicKey, *, verified_fingerprint: str):
        identity = peer_id.validate_python(identity)
        if identity == self.peer.identity or key.public_bytes_raw() == self.signing_key.public_key().public_bytes_raw():
            raise ValueError("Cannot enroll this device as another peer")
        if fingerprint(key) != verified_fingerprint:
            raise ValueError("Device fingerprint did not match the verified fingerprint")
        with closing(sqlite3.connect(self.peer.path)) as db, db:
            public = key.public_bytes_raw()
            try:
                db.execute(
                    "INSERT INTO household_devices VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
                    (identity, public),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("Key already enrolled for another device") from error
            if db.execute("SELECT public_key FROM household_devices WHERE id = ?", (identity,)).fetchone()[0] != public:
                raise ValueError("Device already enrolled with another key")

    def revoke(self, identity: str):
        with closing(sqlite3.connect(self.peer.path)) as db, db:
            db.execute("DELETE FROM household_devices WHERE id = ?", (identity,))

    def queue(self, destination: str, report: ReportInput, *, now: int, ttl: int) -> CheckIn:
        self._public_key(destination)
        return self.peer.queue(destination, report, now=now, ttl=ttl)

    def encode(self, packet: CheckIn | Receipt) -> bytes:
        if packet.source != self.peer.identity:
            raise ValueError("Cannot sign for another device")
        self._public_key(packet.destination)
        payload = packet.model_dump_json()
        signature = self.signing_key.sign(self._signed_bytes(payload))
        return SignedPacket(payload=payload, signature=signature.hex()).model_dump_json().encode()

    def receive(self, raw: bytes, *, now: int) -> Receipt | None:
        if len(raw) > MAX_SIMULATOR_PACKET:
            raise ValueError("Simulator packet is too large")
        try:
            signed = SignedPacket.model_validate_json(raw)
            packet = PACKET.validate_json(signed.payload)
            public_key = self._public_key(packet.source)
            public_key.verify(bytes.fromhex(signed.signature), self._signed_bytes(signed.payload))
        except (InvalidSignature, ValidationError, ValueError) as error:
            raise ValueError("Household packet verification failed") from error

        if isinstance(packet, CheckIn):
            return self.peer.receive(packet, from_peer=packet.source, now=now)
        self.peer.accept_receipt(packet, from_peer=packet.source, now=now)
        return None

    def sign_radio(self, destination: str, frame: bytes) -> bytes:
        self._public_key(destination)
        return self.signing_key.sign(self._radio_bytes(self.peer.identity, destination, frame))

    def verify_radio(self, source: str, frame: bytes, signature: bytes):
        try:
            self._public_key(source).verify(signature, self._radio_bytes(source, self.peer.identity, frame))
        except InvalidSignature as error:
            raise ValueError("Radio packet signature failed") from error

    def _radio_bytes(self, source: str, destination: str, frame: bytes) -> bytes:
        return b"MaRa radio v1\x00" + self.household.bytes + source.encode() + b"\x00" + destination.encode() + b"\x00" + frame

    def _public_key(self, identity: str) -> Ed25519PublicKey:
        with closing(sqlite3.connect(self.peer.path)) as db:
            row = db.execute("SELECT public_key FROM household_devices WHERE id = ?", (identity,)).fetchone()
        if row is None:
            raise ValueError("Device is not enrolled in this household")
        return Ed25519PublicKey.from_public_bytes(row[0])

    def _signed_bytes(self, payload: str) -> bytes:
        return SIGNATURE_CONTEXT + self.household.bytes + payload.encode()
