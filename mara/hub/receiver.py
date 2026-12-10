"""Receive signed MaRa Meshtastic check-ins and submit them to a local coordination hub."""

import argparse
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from ..transport.meshtastic import RadioBench
from ..transport.peer import Peer
from ..transport.protocol import CheckIn
from ..transport.trust import HouseholdPeer
from .connectors import HubConnector
from .models import Community
from .privacy import projected_text


def private_check_in(event: CheckIn) -> CheckIn:
    _, summary, _ = projected_text(event.report.message)
    return event.model_copy(update={
        "report": event.report.model_copy(update={"name": "Radio site", "message": summary})
    })


def protect_receiver_database(peer: Peer):
    with closing(sqlite3.connect(peer.path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        marker = db.execute("SELECT name FROM sqlite_master WHERE name = 'minimized_receiver'").fetchone()
        if marker is None:
            if db.execute("SELECT 1 FROM peer_reports LIMIT 1").fetchone():
                raise ValueError("Use a new receiver database; this inbox predates privacy filtering")
            db.execute("CREATE TABLE minimized_receiver (policy TEXT NOT NULL)")
            db.execute("INSERT INTO minimized_receiver VALUES ('community-minimization-v1')")


def radio_record(event: CheckIn, area):
    topic, summary, _ = projected_text(event.report.message)
    return Community(
        kind="community", external_id=str(event.report_id), area=area, hazard="communications",
        observed_at=None, expires_at=datetime.fromtimestamp(event.expires_at, UTC),
        topic=topic, text=summary,
        reported_status=event.report.status,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("hub", "source", "area", "serial", "identity", "remote-peer", "remote-public-key", "fingerprint"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--token-env", default="MARA_SOURCE_TOKEN")
    parser.add_argument("--channel", required=True, type=int)
    parser.add_argument("--remote-node", required=True, type=lambda value: int(value, 0))
    parser.add_argument("--household", required=True, type=UUID)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    args = parser.parse_args()

    try:
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub
    except ImportError as error:
        raise SystemExit("Install requirements-bench.txt for USB radio support.") from error

    hub = HubConnector(args.hub, args.source, os.environ[args.token_env])
    signer = Ed25519PrivateKey.from_private_bytes(args.key.read_bytes())
    peer = HouseholdPeer(Peer(args.database, args.identity), args.household, signer)
    peer.enroll(args.remote_peer, Ed25519PublicKey.from_public_bytes(bytes.fromhex(args.remote_public_key)),
                verified_fingerprint=args.fingerprint)
    protect_receiver_database(peer.peer)
    interface = SerialInterface(devPath=args.serial, timeout=15)
    topic = "meshtastic.receive.data.PRIVATE_APP"

    def receive(packet, interface):
        if interface is not adapter.interface:
            return
        try:
            event = adapter.decode(packet)
            if isinstance(event, CheckIn):
                peer.peer.receive(private_check_in(event), from_peer=adapter.remote_peer,
                                  now=int(datetime.now(UTC).timestamp()))
        except ValueError:
            print("Rejected a radio packet.", flush=True)

    try:
        adapter = RadioBench(
            peer, interface, remote_peer=args.remote_peer, local_node=interface.myInfo.my_node_num,
            remote_node=args.remote_node, channel=args.channel,
        )
        pub.subscribe(receive, topic)
        print("Receiver listening. Press Ctrl+C to stop.", flush=True)
        forwarded = set()
        rejected = set()
        try:
            while True:
                pending = peer.peer.incoming(now=int(datetime.now(UTC).timestamp()))
                active = {item.report_id for item in pending}
                forwarded.intersection_update(active)
                rejected.intersection_update(active)
                for event in pending:
                    if event.source != args.remote_peer or event.report_id in forwarded | rejected:
                        continue
                    try:
                        hub.submit(radio_record(event, args.area))
                    except HTTPError as error:
                        if error.code in (409, 422):
                            rejected.add(event.report_id)
                            print(f"Hub rejected report {event.report_id}. The original remains in the local inbox.",
                                  flush=True)
                            continue
                        print("Hub forwarding unavailable. The local inbox will retry.", flush=True)
                        break
                    except (ValueError, URLError, OSError):
                        print("Hub forwarding unavailable. The local inbox will retry.", flush=True)
                        break
                    forwarded.add(event.report_id)
                sleep(5)
        except KeyboardInterrupt:
            pass
        finally:
            pub.unsubscribe(receive, topic)
    finally:
        interface.close()


if __name__ == "__main__":
    main()
