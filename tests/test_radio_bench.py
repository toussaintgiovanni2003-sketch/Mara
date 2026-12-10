from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from mara.models import ReportInput
from mara.transport.meshtastic import FRAME_LIMIT, PRIVATE_APP, RadioBench
from mara.transport.peer import Peer
from mara.transport.trust import HouseholdPeer, fingerprint


class SerialFake:
    def __init__(self, node):
        self.node = node
        self.frames = []

    def sendData(self, frame, *, destinationId, portNum, wantAck, channelIndex, hopLimit):
        assert portNum == PRIVATE_APP
        assert wantAck is False
        assert hopLimit == 0
        self.frames.append({
            "from": self.node, "to": destinationId, "channel": channelIndex,
            "decoded": {"portnum": "PRIVATE_APP", "payload": frame},
        })


@pytest.fixture
def radios(tmp_path):
    household = uuid4()
    sender = HouseholdPeer(
        Peer(tmp_path / "sender.sqlite3", "sender"), household, Ed25519PrivateKey.generate(),
    )
    recipient = HouseholdPeer(
        Peer(tmp_path / "recipient.sqlite3", "recipient"), household, Ed25519PrivateKey.generate(),
    )
    for local, remote in ((sender, recipient), (recipient, sender)):
        key = remote.signing_key.public_key()
        local.enroll(remote.peer.identity, key, verified_fingerprint=fingerprint(key))
    return (
        RadioBench(sender, SerialFake(1), remote_peer="recipient", local_node=1, remote_node=2, channel=1),
        RadioBench(recipient, SerialFake(2), remote_peer="sender", local_node=2, remote_node=1, channel=1),
    )


def test_directed_check_in_retry_and_two_kinds_of_receipt(radios):
    sender, recipient = radios
    packet = sender.household.queue(
        "recipient", ReportInput(name="Sample Household", status="need_help", message="Fictional drill"),
        now=100, ttl=60,
    )
    sender.send(packet, now=100)
    assert sender.household.peer.delivery_state(packet.report_id, now=100) == "saved_locally"
    assert recipient.receive(sender.interface.frames[-1], now=101) == packet
    sender.send(packet, now=102)
    assert recipient.receive(sender.interface.frames[-1], now=103) == packet

    receipt, = recipient.household.peer.pending_receipts(now=103)
    recipient.send(receipt, now=103)
    sender.receive(recipient.interface.frames[-1], now=104)
    assert sender.household.peer.delivery_state(packet.report_id, now=104) == "stored_by_recipient"

    acknowledgement = recipient.household.peer.acknowledge(packet.report_id, now=105)
    recipient.send(acknowledgement, now=105)
    sender.receive(recipient.interface.frames[-1], now=106)
    sender.receive(recipient.interface.frames[-2], now=107)
    assert sender.household.peer.delivery_state(packet.report_id, now=107) == "acknowledged_by_person"


def test_radio_budget_counts_utf8_bytes_and_rejects_oversize(radios):
    sender, recipient = radios
    data = ReportInput(name="É", status="safe", message="水" * 34 + "..")
    exact = sender.household.queue("recipient", data, now=100, ttl=60)
    sender.send(exact, now=100)
    assert len(sender.interface.frames[-1]["decoded"]["payload"]) == FRAME_LIMIT
    assert recipient.receive(sender.interface.frames[-1], now=101) == exact

    oversize = exact.model_copy(update={"report": data.model_copy(update={"message": data.message + "x"})})
    with pytest.raises(ValueError, match="byte budget"):
        sender.send(oversize, now=101)
    assert len(sender.interface.frames) == 1


def test_wrong_route_and_tampered_frame_do_not_create_inbox_entry(radios):
    sender, recipient = radios
    packet = sender.household.queue(
        "recipient", ReportInput(name="Sample Household", status="sos"), now=100, ttl=10,
    )
    sender.send(packet, now=100)
    frame, = sender.interface.frames
    assert recipient.receive(frame | {"to": 10}, now=101) is None
    assert recipient.receive(frame | {"channel": 2}, now=101) is None

    raw = frame["decoded"]["payload"]
    tampered = dict(frame["decoded"], payload=raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(ValueError, match="signature"):
        recipient.receive(frame | {"decoded": tampered}, now=101)
    with pytest.raises(ValueError, match="expired"):
        recipient.receive(frame, now=110)
    assert recipient.household.peer.pending_receipts(now=101) == []
