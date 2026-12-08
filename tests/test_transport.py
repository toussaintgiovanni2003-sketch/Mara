import pytest

from mara.models import ReportInput
from mara.transport.peer import Peer
from mara.transport.simulator import exchange, return_receipt


@pytest.fixture
def peers(tmp_path):
    sender = Peer(tmp_path / "sender.sqlite3", "sender")
    recipient = Peer(tmp_path / "recipient.sqlite3", "recipient")
    packet = sender.queue(
        recipient.identity,
        ReportInput(name="Sample Household", status="need_help", message="Fictional drill"),
        now=100,
        ttl=30,
    )
    return sender, recipient, packet


def test_lost_receipt_duplicate_and_restart(peers):
    sender, recipient, packet = peers
    exchange(sender, recipient, packet, now=101, drop_receipt=True)
    assert sender.delivery_state(packet.report_id, now=101) == "saved_locally"

    sender = Peer(sender.path, sender.identity)
    recipient = Peer(recipient.path, recipient.identity)
    assert sender.pending(now=102) == [packet]
    exchange(sender, recipient, sender.pending(now=102)[0], now=102)
    assert len(recipient.pending_receipts(now=102)) == 1
    assert sender.pending(now=102) == []
    assert sender.delivery_state(packet.report_id, now=102) == "stored_by_recipient"


def test_personal_acknowledgement_survives_restart_and_reordering(peers):
    sender, recipient, packet = peers
    earlier = recipient.receive(packet, from_peer=sender.identity, now=101)
    return_receipt(recipient, sender, earlier, now=101)
    recipient.acknowledge(packet.report_id, now=102)
    assert sender.delivery_state(packet.report_id, now=102) == "stored_by_recipient"

    recipient = Peer(recipient.path, recipient.identity)
    latest, = recipient.pending_receipts(now=103)
    return_receipt(recipient, sender, latest, now=103)
    return_receipt(recipient, sender, earlier, now=104)
    sender = Peer(sender.path, sender.identity)
    assert sender.delivery_state(packet.report_id, now=104) == "acknowledged_by_person"


def test_expired_report_stops_retrying_and_cannot_be_received(peers):
    sender, recipient, packet = peers
    assert sender.pending(now=130) == []
    assert sender.delivery_state(packet.report_id, now=130) == "expired_without_confirmation"
    with pytest.raises(ValueError, match="expired"):
        exchange(sender, recipient, packet, now=130)
    assert recipient.pending_receipts(now=130) == []


def test_rejects_unexpected_peer_and_changed_report(peers):
    sender, recipient, packet = peers
    with pytest.raises(ValueError, match="Unexpected sender"):
        recipient.receive(packet, from_peer="other", now=101)
    assert recipient.pending_receipts(now=101) == []

    receipt = recipient.receive(packet, from_peer=sender.identity, now=101)
    altered = packet.model_copy(update={"report": ReportInput(name="Other Sample", status="safe")})
    with pytest.raises(ValueError, match="another check-in"):
        recipient.receive(altered, from_peer=sender.identity, now=101)
    with pytest.raises(ValueError, match="Unexpected sender"):
        sender.accept_receipt(receipt, from_peer="other", now=101)
    altered_receipt = receipt.model_copy(update={"expires_at": 131})
    with pytest.raises(ValueError, match="does not match"):
        sender.accept_receipt(altered_receipt, from_peer=recipient.identity, now=101)
    assert sender.delivery_state(packet.report_id, now=101) == "saved_locally"


def test_peer_database_cannot_be_opened_under_another_identity(peers):
    _, recipient, _ = peers
    with pytest.raises(ValueError, match="different peer"):
        Peer(recipient.path, "other")
