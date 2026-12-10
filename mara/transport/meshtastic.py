"""Directed Meshtastic bench transport for synthetic MaRa packets."""

from struct import Struct
from uuid import UUID

from ..models import ReportInput, Status
from .protocol import CheckIn, Receipt
from .trust import HouseholdPeer

PRIVATE_APP = 256
FRAME_LIMIT = 200
SIGNATURE_SIZE = 64
HEADER = Struct("!4sB16sQ")
MAGIC = b"MRA1"
STATUSES = (Status.SAFE, Status.NEED_HELP, Status.SOS)


def _body(packet: CheckIn | Receipt) -> bytes:
    if isinstance(packet, Receipt):
        return b""
    name = packet.report.name.encode("utf-8")
    message = packet.report.message.encode("utf-8")
    if HEADER.size + 1 + len(name) + len(message) + SIGNATURE_SIZE > FRAME_LIMIT:
        raise ValueError("Check-in exceeds the radio byte budget")
    return bytes([len(name)]) + name + message


class RadioBench:
    """A manually clocked one-to-one radio adapter. SDK ACKs are transport-only."""

    def __init__(
        self, household: HouseholdPeer, interface, *, remote_peer: str,
        local_node: int, remote_node: int, channel: int,
    ):
        if not (0 < local_node < 0xffffffff and 0 < remote_node < 0xffffffff and local_node != remote_node):
            raise ValueError("Configure two distinct unicast radio node numbers")
        if not 1 <= channel <= 7:
            raise ValueError("Use a dedicated secondary test channel")
        self.household = household
        self.interface = interface
        self.remote_peer = remote_peer
        self.local_node = local_node
        self.remote_node = remote_node
        self.channel = channel

    def send(self, packet: CheckIn | Receipt, *, now: int):
        if packet.source != self.household.peer.identity or packet.destination != self.remote_peer:
            raise ValueError("Packet does not match the configured radio peer")
        if packet.expires_at <= now or packet.expires_at >= 2**64:
            raise ValueError("Packet expiry is outside the valid send window")
        kind = (4 if packet.acknowledged else 3) if isinstance(packet, Receipt) else STATUSES.index(packet.report.status)
        frame = HEADER.pack(MAGIC, kind, packet.report_id.bytes, packet.expires_at) + _body(packet)
        signature = self.household.sign_radio(self.remote_peer, frame)
        self.interface.sendData(
            frame + signature, destinationId=self.remote_node, portNum=PRIVATE_APP,
            wantAck=False, channelIndex=self.channel, hopLimit=0,
        )

    def receive(self, packet: dict, *, now: int) -> CheckIn | Receipt | None:
        event = self.decode(packet)
        if isinstance(event, Receipt):
            self.household.peer.accept_receipt(event, from_peer=self.remote_peer, now=now)
        elif isinstance(event, CheckIn):
            self.household.peer.receive(event, from_peer=self.remote_peer, now=now)
        return event

    def decode(self, packet: dict) -> CheckIn | Receipt | None:
        """Verify route and signature before returning an in-memory envelope."""
        if (packet.get("from"), packet.get("to"), packet.get("channel")) != (
            self.remote_node, self.local_node, self.channel,
        ):
            return None
        decoded = packet.get("decoded") or {}
        if decoded.get("portnum") != "PRIVATE_APP":
            return None
        raw = decoded.get("payload")
        if not isinstance(raw, bytes) or not HEADER.size + SIGNATURE_SIZE <= len(raw) <= FRAME_LIMIT:
            raise ValueError("Invalid radio frame length")
        frame, signature = raw[:-SIGNATURE_SIZE], raw[-SIGNATURE_SIZE:]
        magic, kind, identity, expires_at = HEADER.unpack_from(frame)
        if magic != MAGIC:
            return None
        self.household.verify_radio(self.remote_peer, frame, signature)
        body = frame[HEADER.size:]
        fields = {
            "report_id": UUID(bytes=identity), "source": self.remote_peer,
            "destination": self.household.peer.identity, "expires_at": expires_at,
        }
        if kind in (3, 4) and not body:
            return Receipt(**fields, acknowledged=kind == 4)
        if kind >= len(STATUSES) or not body or not 0 < body[0] < len(body):
            raise ValueError("Invalid radio frame body")
        end = 1 + body[0]
        report = ReportInput(
            name=body[1:end].decode("utf-8"), status=STATUSES[kind], message=body[end:].decode("utf-8"),
        )
        return CheckIn(**fields, report=report)
