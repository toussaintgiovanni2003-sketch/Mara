import hmac
import json
import sqlite3
from contextlib import closing, nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from mara.hub import api, whatsapp_handoff
from mara.hub.whatsapp import WhatsAppConfig

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "coordination"
STAMP = datetime(2026, 12, 17, 12, tzinfo=UTC)
SENDER = "15550101001"
LOCAL_USER = "TT.FictionalRecipient123"
APP_SECRET = "fixture-signing-secret-" * 3
HANDOFF = {
    "public_origin": "https://mara.example.org", "support_url": "https://support.example.org/contact",
    "access_token_env": "TEST_MARA_WHATSAPP_SEND", "flow_ids": {"heat": "12340000001"},
}


def message(identity, text, **fields):
    entry = {"id": identity, "type": "text", "from": SENDER, "timestamp": str(int(STAMP.timestamp())),
             "text": {"body": text}}
    return entry | fields


def post_event(client, messages, *, phone_id="12345", valid=True):
    body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": phone_id}, "messages": messages,
    }}]}]}).encode()
    digest = hmac.digest(APP_SECRET.encode(), body, "sha256").hex() if valid else "bad-fixture-signature"
    return client.post("/api/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": "sha256=" + digest})


def hub_config(monkeypatch, *, handoff):
    config = api.Config.model_validate_json((EXAMPLES / "config.json").read_bytes())
    config.procedure_file = EXAMPLES / "procedures.json"
    config.model = None
    config.whatsapp = WhatsAppConfig(source="community-example", phone_number_id="12345",
        app_secret_env="TEST_APP_SECRET", verify_token_env="TEST_VERIFY_TOKEN",
        health_flows_enabled=True, health_flow_areas=["example-district"], handoff=handoff)
    for key in (config.reviewer_token_env, config.privacy_key_env, "TEST_VERIFY_TOKEN", HANDOFF["access_token_env"],
                *(source.token_env for source in config.sources.values()),
                *(reviewer.token_env for reviewer in config.reviewers.values())):
        monkeypatch.setenv(key, key + "-fixture-only-" * 4)
    monkeypatch.setenv("TEST_APP_SECRET", APP_SECRET)
    monkeypatch.setattr(api, "now", lambda: STAMP)
    return config


def test_handoff_links_and_static_flow_launches_are_replay_safe(tmp_path, monkeypatch):
    config = hub_config(monkeypatch, handoff=HANDOFF)
    calls = []
    monkeypatch.setattr(api, "send_reply", lambda phone_id, token, address, content: calls.append((address, content)))
    path = tmp_path / "test.sqlite3"
    entries = [message("synthetic-menu", "  menu "), message("synthetic-profile", "PROFILE"),
               message("synthetic-hazard", "HAZARD"), message("synthetic-heat", "HEAT", **{"from": None, "from_user_id": LOCAL_USER}),
               message("synthetic-unpublished", "RAIN"), message("synthetic-report", "example-district | clogged drain")]
    with TestClient(api.create_app(config, path)) as client:
        public = client.get("/api/resident/config").json()
        assert public["whatsapp_health_menu"] is True
        assert "12340000001" not in str(public)
        result = post_event(client, entries)
        assert result.status_code == 200 and result.json() == {"accepted": 1}
        assert len(calls) == 4
        menu, profile, hazard, heat = [content for _, content in calls]
        assert "https://mara.example.org/resident#profile" in menu["text"]["body"]
        assert "https://support.example.org/contact" in menu["text"]["body"]
        assert "Reply HEAT" in menu["text"]["body"] and "Reply RAIN" not in menu["text"]["body"]
        assert "https://mara.example.org/resident#profile" in profile["text"]["body"]
        assert "https://mara.example.org/resident#vulnerability" in hazard["text"]["body"]
        assert heat["interactive"]["action"]["parameters"] == {
            "flow_message_version": "3", "flow_id": "12340000001", "flow_cta": "Heat check-in",
            "mode": "published", "flow_action": "navigate",
        }
        assert calls[-1][0] == {"recipient": LOCAL_USER}
        assert calls[0][0] == {"to": SENDER}
    with TestClient(api.create_app(config, path)) as client:
        assert post_event(client, entries).json() == {"accepted": 0}
        assert len(calls) == 4
    with closing(sqlite3.connect(path)) as db:
        claims = db.execute("SELECT reference FROM whatsapp_reply_claims").fetchall()
        assert len(claims) == 4 and all(len(value) == 64 for value, in claims)
    for private in (SENDER, LOCAL_USER, "synthetic-profile"):
        assert private.encode() not in path.read_bytes()


def test_handoff_requires_enabled_valid_fresh_command_and_keeps_intake_on_send_failure(tmp_path, monkeypatch):
    config = hub_config(monkeypatch, handoff=HANDOFF)
    calls = []

    def fail(*args):
        calls.append(args[2])
        raise URLError("synthetic provider timeout")

    monkeypatch.setattr(api, "send_reply", fail)
    old = str(int((STAMP - timedelta(hours=24)).timestamp()))
    future = str(int((STAMP + timedelta(seconds=2)).timestamp()))
    with TestClient(api.create_app(config, tmp_path / "test.sqlite3")) as client:
        assert post_event(client, [message("signed", "MENU")], valid=False).status_code == 403
        assert post_event(client, [message("wrong", "MENU")], phone_id="999").status_code == 200
        entries = [message("old", "MENU", timestamp=old), message("future", "MENU", timestamp=future),
                   message("invalid-sender", "MENU", **{"from": "555"}), message("private", "PROFILE my data"),
                   message("interactive", "MENU", type="interactive")]
        assert post_event(client, entries).status_code == 200 and calls == []
        batch = [message("network-failure", "MENU"), message("valid-hazard", "example-district | wildfire")]
        assert post_event(client, batch).json() == {"accepted": 1}
        assert post_event(client, batch).json() == {"accepted": 0}
        assert calls == [{"to": SENDER}]
    config.whatsapp = config.whatsapp.model_copy(update={"handoff": None})
    with TestClient(api.create_app(config, tmp_path / "disabled.sqlite3")) as client:
        assert post_event(client, [message("disabled", "MENU")]).json() == {"accepted": 0}
    assert len(calls) == 1


def test_graph_request_and_handoff_config(monkeypatch):
    requests = []

    def capture(request, *, timeout):
        requests.append(request)
        assert timeout == 5
        return nullcontext()

    monkeypatch.setattr(whatsapp_handoff.no_redirect, "open", capture)
    handoff = whatsapp_handoff.HandoffConfig(**(HANDOFF | {"flow_ids": {"hazard": "12340000002"}}))
    payload = whatsapp_handoff.reply_content("HAZARD", handoff)
    whatsapp_handoff.send_reply("12345", "fixture-send-token", {"recipient": LOCAL_USER}, payload)
    request, = requests
    assert request.full_url == "https://graph.facebook.com/v25.0/12345/messages" and request.method == "POST"
    assert request.headers["Authorization"] == "Bearer fixture-send-token"
    data = json.loads(request.data)
    assert data["messaging_product"] == "whatsapp" and data["recipient"] == LOCAL_USER and "to" not in data
    assert data["interactive"]["action"]["parameters"]["flow_id"] == "12340000002"
    with pytest.raises(ValueError, match="public HTTPS origin"):
        whatsapp_handoff.HandoffConfig(**(HANDOFF | {"public_origin": "https://mara.example.org/?account=sample"}))
    with pytest.raises(ValueError, match="Enable health Flow intake"):
        WhatsAppConfig(source="test", phone_number_id="1", app_secret_env="APP_SECRET", verify_token_env="WA_VERIFY",
                       handoff=HANDOFF)
