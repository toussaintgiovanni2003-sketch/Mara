from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from mara.models import ReportInput
from mara.transport.peer import Peer
from mara.transport.trust import HouseholdPeer, SignedPacket, fingerprint


def enroll(peer, identity, key):
    public = key.public_key()
    peer.enroll(identity, public, verified_fingerprint=fingerprint(public))


@pytest.fixture
def household(tmp_path):
    group = uuid4()
    alice_key = Ed25519PrivateKey.generate()
    bob_key = Ed25519PrivateKey.generate()
    alice = HouseholdPeer(Peer(tmp_path / "a.sqlite3", "alice"), group, alice_key)
    bob = HouseholdPeer(Peer(tmp_path / "b.sqlite3", "bob"), group, bob_key)
    enroll(alice, "bob", bob_key)
    enroll(bob, "alice", alice_key)
    return alice, bob


def report(alice):
    return alice.queue("bob", ReportInput(name="Sample household", status="safe"), now=100, ttl=30)


def test_verified_device_storage_and_personal_acknowledgement(household):
    alice, bob = household
    packet = report(alice)
    device_receipt = bob.receive(alice.encode(packet), now=101)
    alice.receive(bob.encode(device_receipt), now=101)
    assert alice.peer.delivery_state(packet.report_id, now=101) == "stored_by_recipient"

    reopened = HouseholdPeer(Peer(bob.peer.path, "bob"), bob.household, bob.signing_key)
    acknowledgement = reopened.peer.acknowledge(packet.report_id, now=102)
    alice.receive(reopened.encode(acknowledgement), now=102)
    assert alice.peer.delivery_state(packet.report_id, now=102) == "acknowledged_by_person"


def test_wrong_fingerprint_and_unknown_destination(household):
    alice, _ = household
    key = Ed25519PrivateKey.generate().public_key()
    with pytest.raises(ValueError, match="fingerprint"):
        alice.enroll("other", key, verified_fingerprint="incorrect")
    with pytest.raises(ValueError, match="not enrolled"):
        alice.queue("other", ReportInput(name="Fixture", status="safe"), now=100, ttl=30)


def test_tampered_signature_and_different_household(household, tmp_path):
    alice, bob = household
    packet = report(alice)
    original = SignedPacket.model_validate_json(alice.encode(packet))
    altered = original.model_copy(update={"payload": original.payload.replace("Sample household", "Changed")})
    with pytest.raises(ValueError, match="verification failed"):
        bob.receive(altered.model_dump_json().encode(), now=101)
    assert bob.peer.pending_receipts(now=101) == []

    other = HouseholdPeer(Peer(tmp_path / "other.sqlite3", "bob"), uuid4(), bob.signing_key)
    enroll(other, "alice", alice.signing_key)
    with pytest.raises(ValueError, match="verification failed"):
        other.receive(alice.encode(packet), now=101)


def test_local_revocation_persists_and_rejects_a_previous_packet(household):
    alice, bob = household
    raw = alice.encode(report(alice))
    bob.revoke("alice")
    reopened = HouseholdPeer(Peer(bob.peer.path, "bob"), bob.household, bob.signing_key)
    with pytest.raises(ValueError, match="verification failed"):
        reopened.receive(raw, now=101)
    assert reopened.peer.pending_receipts(now=101) == []
