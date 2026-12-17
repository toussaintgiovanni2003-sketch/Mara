import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from mara.hub.api import Config, create_app
from mara.hub.mesh_reports import BROADCAST, ReportSpool, community_record, forward_pending
from mara.hub.vulnerability import TOPICS

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "coordination"
AREA = "example-district"
NODE = 0x7453AB12
STAMP = datetime(2026, 12, 16, 13, 0, tzinfo=UTC)


def packet(text=b"example-district | clogged drain", **fields):
    return {"from": NODE, "to": BROADCAST, "channel": 1, "id": 1234,
            "decoded": {"portnum": "TEXT_MESSAGE_APP", "payload": text}, **fields}


def record(message, stamp=STAMP):
    return community_record(message, channel=1, nodes={NODE}, areas={AREA: AREA},
                            alias_key=b"synthetic-test-key" * 2, received_at=stamp)


@pytest.mark.parametrize("topic", TOPICS)
def test_mesh_accepts_the_same_controlled_examples_as_whatsapp(topic):
    _, prompt, _, _, _, hazard = TOPICS[topic]
    evidence = record(packet(f"{AREA} | {prompt}".encode()))
    assert (evidence.area, evidence.topic, evidence.hazard) == (AREA, topic, hazard)
    assert evidence.observed_at is None
    assert evidence.expires_at == STAMP + timedelta(hours=24)


@pytest.mark.parametrize("message", [
    packet(channel=0), packet(to=1), packet(id=0), packet(id=True), packet(viaMqtt=True),
    packet(**{"from": NODE + 1}), packet(decoded={"portnum": "POSITION_APP", "payload": b"position"}),
    packet(b"another-area | wildfire"), packet(b"clogged drain"), packet(b"example-district | no wildfire"),
    packet(b"example-district | road flooding and a landslide"),
    packet(b"example-district | wildfire" + b" " * 200), packet(b"\xff"),
])
def test_mesh_ignores_unapproved_route_or_unsupported_text(message):
    assert record(message) is None


def test_mesh_outage_recovery_uses_same_pending_hub_receipt(tmp_path, monkeypatch):
    now = datetime.now(UTC)
    path = tmp_path / "mesh.sqlite3"
    incoming = packet(b"EXAMPLE-DISTRICT | clogged drain. Contact Casey.", rxTime=1,
                      fromId="fictional-node", position={"latitude": 1, "longitude": 2})
    evidence = record(incoming, now)
    ReportSpool(path).enqueue(evidence)
    spool = ReportSpool(path)
    repeat = record(incoming, now + timedelta(minutes=1))
    assert repeat.external_id == evidence.external_id
    assert record(packet(id=1235), now).external_id != evidence.external_id
    spool.enqueue(repeat)
    assert spool.pending(now) == [evidence]

    config = Config.model_validate_json((EXAMPLES / "config.json").read_bytes())
    config.procedure_file = EXAMPLES / "procedures.json"
    config.model = None
    source_env = config.sources["mesh-receiver"].token_env
    reviewer_env = next(account.token_env for account in config.reviewers.values() if account.stream == "community")
    envs = (config.privacy_key_env, config.reviewer_token_env,
            *(source.token_env for source in config.sources.values()),
            *(account.token_env for account in config.reviewers.values()))
    for env in envs:
        monkeypatch.setenv(env, env + "x" * 40)
    source = {"Authorization": "Bearer " + source_env + "x" * 40}
    reviewer = {"Authorization": "Bearer " + reviewer_env + "x" * 40}

    with TestClient(create_app(config, tmp_path / "hub.sqlite3")) as client:
        class Relay:
            offline = True
            receipts = []

            def submit(self, report):
                if self.offline:
                    raise URLError("fixture connection failure")
                response = client.post("/api/ingest/mesh-receiver", json=report.model_dump(mode="json"), headers=source)
                assert response.status_code in (200, 201)
                self.receipts.append(response.json())

        relay = Relay()
        assert not forward_pending(spool, relay, now)
        assert spool.pending(now) == [evidence]
        relay.offline = False
        # The hub may commit before forwarding receives a receipt.
        relay.submit(evidence)
        assert forward_pending(ReportSpool(path), relay, now)
        saved, retry = relay.receipts
        assert saved["id"] == retry["id"] and retry["replay"] is True
        result = client.get("/api/dashboard", headers=reviewer)
        entry, = result.json()["community_evidence"]
        assert entry["source"] == "mesh-receiver"
        assert entry["decision"] == "pending"
        assert entry["payload"]["topic"] == "drainage"
        for private in ("Casey", "fictional-node", "latitude"):
            assert private not in result.text

    assert spool.pending(now) == []
    with closing(sqlite3.connect(path)) as db:
        stored, = db.execute("SELECT record FROM mesh_reports").fetchone()
        for private in ("Casey", "fictional-node", str(NODE), "latitude"):
            assert private not in stored
    spool.pending(evidence.expires_at)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM mesh_reports").fetchone() == (0,)
