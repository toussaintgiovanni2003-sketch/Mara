"""Operator-driven two-radio drill. Every transmission is explicitly requested."""

import argparse
import os
from pathlib import Path
from time import time
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from ..models import ReportInput
from .meshtastic import RadioBench
from .peer import Peer
from .protocol import CheckIn
from .trust import HouseholdPeer, fingerprint


def _init_key(path: Path):
    key = Ed25519PrivateKey.generate()
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        file.write(key.private_bytes_raw())
    public = key.public_key()
    print("Public key:", public.public_bytes_raw().hex())
    print("Fingerprint:", fingerprint(public))


def _run(args):
    try:
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub
    except ImportError as error:
        raise SystemExit("Install requirements-bench.txt before opening the radio.") from error

    key = Ed25519PrivateKey.from_private_bytes(args.key.read_bytes())
    roster = HouseholdPeer(Peer(args.database, args.identity), args.household, key)
    roster.enroll(
        args.remote_peer, Ed25519PublicKey.from_public_bytes(bytes.fromhex(args.remote_public_key)),
        verified_fingerprint=args.verified_fingerprint,
    )
    interface = SerialInterface(devPath=args.serial, timeout=15)
    topic = "meshtastic.receive.data.PRIVATE_APP"

    def received(packet, interface):
        if interface is not radio.interface:
            return
        try:
            event = radio.receive(packet, now=int(time()))
            if isinstance(event, CheckIn):
                print(f"Stored incoming fictional check-in {event.report_id} ({event.report.status.value}).")
            elif event is not None:
                state = roster.peer.delivery_state(event.report_id, now=int(time()))
                print(f"{event.report_id}: {state}")
        except ValueError:
            print("Rejected a radio packet.")

    subscribed = False
    try:
        radio = RadioBench(
            roster, interface, remote_peer=args.remote_peer, local_node=interface.myInfo.my_node_num,
            remote_node=args.remote_node, channel=args.channel,
        )
        pub.subscribe(received, topic)
        subscribed = True
        print("Commands: new, retry UUID, receipts, receipt UUID, acknowledge UUID, status UUID, quit")
        while True:
            try:
                parts = input("MaRa bench> ").split()
            except (EOFError, KeyboardInterrupt):
                break
            if not parts:
                continue
            command, *values = parts
            now = int(time())
            try:
                if command == "quit" and not values:
                    break
                if command == "new" and not values:
                    packet = roster.queue(
                        args.remote_peer,
                        ReportInput(name="Sample Household", status="need_help", message="Fictional drill: need water"),
                        now=now, ttl=900,
                    )
                    print(f"{packet.report_id}: saved_locally")
                    radio.send(packet, now=now)
                    continue
                if command == "receipts" and not values:
                    for receipt in roster.peer.pending_receipts(now=now):
                        print(receipt.report_id, "acknowledged" if receipt.acknowledged else "stored")
                    continue
                if command not in {"retry", "receipt", "acknowledge", "status"} or len(values) != 1:
                    print("Unknown command or wrong number of arguments.")
                    continue
                report_id = UUID(values[0])
                if command == "status":
                    print(roster.peer.delivery_state(report_id, now=now))
                elif command == "acknowledge":
                    radio.send(roster.peer.acknowledge(report_id, now=now), now=now)
                else:
                    pending = roster.peer.pending(now=now) if command == "retry" else roster.peer.pending_receipts(now=now)
                    packet = next((candidate for candidate in pending if candidate.report_id == report_id), None)
                    if packet is None:
                        print("No unexpired packet to send for that ID.")
                    else:
                        radio.send(packet, now=now)
            except ValueError as error:
                print(error)
    finally:
        if subscribed:
            pub.unsubscribe(received, topic)
        interface.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    key = commands.add_parser("init-key")
    key.add_argument("path", type=Path)
    run = commands.add_parser("run")
    for flag in ("identity", "remote-peer", "serial", "remote-public-key", "verified-fingerprint"):
        run.add_argument("--" + flag, required=True)
    run.add_argument("--remote-node", type=lambda value: int(value, 0), required=True)
    run.add_argument("--channel", type=int, required=True)
    run.add_argument("--household", type=UUID, required=True)
    run.add_argument("--database", type=Path, required=True)
    run.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "init-key":
        _init_key(args.path)
    else:
        _run(args)


if __name__ == "__main__":
    main()
