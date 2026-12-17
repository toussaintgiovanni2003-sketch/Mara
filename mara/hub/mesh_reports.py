"""Receive Meshtastic reporting-channel text and queue community observations for MaRa."""

import argparse
import hmac
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError

from pydantic import TypeAdapter

from .connectors import HubConnector
from .models import Community, Key
from .privacy import observation_topic
from .vulnerability import TOPICS

BROADCAST = 0xffffffff
REPORT_TTL = timedelta(hours=24)
PACKET_TOPIC = "meshtastic.receive.text"
TEXT_BYTES = 200
AREA_CODE = TypeAdapter(Key)


def community_record(packet, *, channel, nodes, areas, alias_key, received_at):
    sender, destination, packet_id, index = (packet.get(field) for field in ("from", "to", "id", "channel"))
    if (any(type(value) is not int for value in (sender, destination, packet_id, index))
            or index != channel or destination != BROADCAST or sender not in nodes
            or not 0 < packet_id <= BROADCAST or packet.get("viaMqtt")):
        return None
    decoded = packet.get("decoded")
    if not isinstance(decoded, dict) or decoded.get("portnum") != "TEXT_MESSAGE_APP":
        return None
    payload = decoded.get("payload")
    if not isinstance(payload, bytes) or not 1 <= len(payload) <= TEXT_BYTES:
        return None
    try:
        name, separator, description = payload.decode("utf-8").partition("|")
    except UnicodeDecodeError:
        return None
    area = areas.get(name.strip().casefold())
    topic = observation_topic(description)
    if not separator or area is None or topic not in TOPICS:
        return None
    label, _, _, _, _, hazard = TOPICS[topic]
    alias = hmac.digest(alias_key, f"mesh-text-v1:{channel}:{sender}:{packet_id}".encode(), "sha256").hex()
    return Community(
        kind="community", external_id=alias, area=area, hazard=hazard, topic=topic,
        text=f"{label} reported through Meshtastic.", observed_at=None, expires_at=received_at + REPORT_TTL,
    )


class ReportSpool:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS mesh_reports (
                    id TEXT PRIMARY KEY, expires_at TEXT NOT NULL, record TEXT NOT NULL,
                    handled INTEGER NOT NULL DEFAULT 0
                )
            """)

    def enqueue(self, evidence):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                INSERT INTO mesh_reports (id, expires_at, record) VALUES (?, ?, ?)
                ON CONFLICT(id) DO NOTHING
            """, (evidence.external_id, evidence.expires_at.isoformat(), evidence.model_dump_json()))

    def pending(self, stamp):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM mesh_reports WHERE expires_at <= ?", (stamp.isoformat(),))
            rows = db.execute("""
                SELECT record FROM mesh_reports WHERE handled = 0 ORDER BY expires_at, id LIMIT 50
            """).fetchall()
        return [Community.model_validate_json(record) for (record,) in rows]

    def finish(self, evidence):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE mesh_reports SET handled = 1 WHERE id = ?", (evidence.external_id,))


def forward_pending(spool, hub, stamp):
    for evidence in spool.pending(stamp):
        try:
            hub.submit(evidence)
        except HTTPError as error:
            if error.code not in (409, 422):
                return False
            print("Hub declined a queued radio report.", flush=True)
        except (ValueError, URLError, OSError):
            return False
        spool.finish(evidence)
    return True


def parse_node(value):
    node = int(value[1:], 16) if value.startswith("!") else int(value, 0)
    if not 0 < node < BROADCAST:
        raise argparse.ArgumentTypeError("Use a unicast radio node ID")
    return node


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("hub", "source", "serial"):
        parser.add_argument("--" + option, required=True)
    parser.add_argument("--node", required=True, action="append", type=parse_node, help="Enrolled radio node ID. Repeat for each radio.")
    parser.add_argument("--area", required=True, action="append", help="Approved coarse reporting area. Repeat for each area.")
    parser.add_argument("--channel", required=True, type=int, choices=range(1, 8), help="Dedicated secondary channel index.")
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--token-env", default="MARA_SOURCE_TOKEN")
    parser.add_argument("--alias-key-env", default="MARA_MESH_ALIAS_KEY")
    args = parser.parse_args()

    try:
        alias_key = bytes.fromhex(os.environ.get(args.alias_key_env, ""))
        areas = {area.casefold(): AREA_CODE.validate_python(area) for area in args.area}
        hub = HubConnector(args.hub, args.source, os.environ[args.token_env])
    except (ValueError, KeyError):
        parser.error("Check the source token, hub origin, area codes and hexadecimal alias key")
    if len(alias_key) != 32 or len(areas) != len(args.area):
        parser.error("Use a 32-byte alias key and distinct reporting areas")

    try:
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub
    except ImportError as error:
        raise SystemExit("Install requirements-bench.txt for USB radio support.") from error

    spool = ReportSpool(args.database)
    enrolled = set(args.node)
    radio = SerialInterface(devPath=args.serial, timeout=15)

    def receive(packet, interface):
        if interface is not radio:
            return
        evidence = community_record(packet, channel=args.channel, nodes=enrolled, areas=areas,
                                    alias_key=alias_key, received_at=datetime.now(UTC))
        if evidence:
            try:
                spool.enqueue(evidence)
            except sqlite3.Error:
                print("The local receiver could not store a radio report.", flush=True)

    try:
        pub.subscribe(receive, PACKET_TOPIC)
        print("Listening on the reporting channel. Press Ctrl+C to stop.", flush=True)
        available = True
        while True:
            was_available = available
            available = forward_pending(spool, hub, datetime.now(UTC))
            if was_available and not available:
                print("Hub forwarding unavailable. The local queue will retry.", flush=True)
            sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        pub.unsubscribe(receive, PACKET_TOPIC)
        radio.close()


if __name__ == "__main__":
    main()
