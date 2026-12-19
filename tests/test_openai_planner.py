import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.error import URLError

import pytest
from fastapi.testclient import TestClient

from mara.hub import api, openai_provider, planner
from mara.hub.models import Procedure

KEY = "fictional-api-key"
MODEL = "gpt-4.1-mini"
EVIDENCE = [
    {"id": "internal-report-id", "kind": "community", "source": "private-source", "payload": {
        "topic": "road_blockage", "hazard": "other", "area": "private-area", "text": "Private note about Casey",
        "external_id": "private-external-id", "reported_status": None,
    }},
    {"id": "weather-id", "kind": "weather", "source": "private-station", "payload": {
        "hazard": "flood", "report_type": "forecast", "metric": "rainfall_mm", "value": 30.0,
        "valid_at": "2026-12-15T12:00:00Z", "accumulation_minutes": 60,
    }},
    {"id": "health-id", "kind": "health", "source": "private-hospital", "payload": {
        "hazard": "heat", "state": "reported", "measure_type": "emergency_visits", "count": 20,
        "encounters": 130, "reporting_sites": 4, "expected_sites": 5, "indicator": "private-indicator",
    }},
]
PROCEDURE = Procedure(
    id="private-procedure-id", version="v1", jurisdiction="fixture", hazard="other",
    valid_from="2026-01-01T00:00:00Z", title="Private procedure name", issuer="Fixture issuer",
    reference="Private reference", excerpt="Private procedure excerpt",
)
ADVICE = {
    "action": "verify_access", "rationale": "Check access with the responsible team.",
    "evidence_ids": ["E1"], "procedure_id": None,
}


def response(content, status="completed"):
    return {
        "status": status,
        "output": [{"type": "reasoning"}, {
            "type": "message", "role": "assistant", "status": "completed", "content": content,
        }],
    }


def output_text(suggestions):
    return {"type": "output_text", "text": json.dumps({"suggestions": suggestions})}


def test_openai_drafts_from_deidentified_verified_fields(monkeypatch):
    def mock_open(request, timeout):
        assert request.full_url == openai_provider.RESPONSES_URL
        assert request.method == "POST"
        assert request.get_header("Authorization") == "Bearer " + KEY
        assert timeout == 20
        assert request.data is not None
        payload = json.loads(request.data)
        assert payload["model"] == MODEL
        assert payload["store"] is False
        assert "tools" not in payload
        schema = payload["text"]["format"]
        assert schema["type"] == "json_schema" and schema["strict"] is True
        root = schema["schema"]
        assert root["additionalProperties"] is False and root["required"] == ["suggestions"]
        suggestion_schema = root["properties"]["suggestions"]["items"]
        assert suggestion_schema["additionalProperties"] is False
        assert suggestion_schema["required"] == ["action", "rationale", "evidence_ids", "procedure_id"]
        fields = suggestion_schema["properties"]
        assert fields["evidence_ids"]["items"]["enum"] == ["E1", "E2", "E3"]
        assert fields["procedure_id"] == {"type": "null"}
        assert b"private-" not in request.data and b"Private " not in request.data
        assert b"internal-report-id" not in request.data and KEY.encode() not in request.data
        case = json.loads(payload["input"])
        assert [item["kind"] for item in case["evidence"]] == ["community", "weather", "health"]
        assert case["evidence"][1]["value"] == 30.0 and case["evidence"][2]["count"] == 20
        assert case["resource_options"] == [{"assessment": "blocked", "blockers": ["access"], "unknowns": []}]
        return BytesIO(json.dumps(response([output_text([ADVICE])])).encode())

    monkeypatch.setattr(openai_provider.no_redirect, "open", mock_open)
    options = [{"label": "Private shelter name", "assessment": "blocked", "blockers": ["access"], "unknowns": []}]
    suggestions, method, procedures = planner.plan(MODEL, EVIDENCE, [PROCEDURE], options,
                                                   provider="openai", api_key=KEY)
    assert method == "openai:gpt-4.1-mini"
    assert procedures == [PROCEDURE.model_dump(mode="json")]
    access, weather, health = suggestions
    assert access == ADVICE | {"evidence_ids": ["internal-report-id"], "origin": "openai"}
    assert weather["origin"] == health["origin"] == "rules"


@pytest.mark.parametrize("body", [
    b"partial-response",
    json.dumps(response([output_text([ADVICE])], "incomplete")).encode(),
    json.dumps(response([{"type": "refusal", "refusal": "Fixture"}])).encode(),
    json.dumps(response([output_text([ADVICE | {"evidence_ids": ["E4"]}])])).encode(),
    json.dumps(response([output_text([ADVICE | {"procedure_id": "P1"}])])).encode(),
    json.dumps(response([output_text([{key: item for key, item in ADVICE.items() if key != "procedure_id"}])])).encode(),
    json.dumps(response([output_text([ADVICE | {"action": "allocate_resource"}])])).encode(),
])
def test_openai_returns_rules_on_invalid_or_refused_advice(monkeypatch, body):
    monkeypatch.setattr(openai_provider.no_redirect, "open", lambda request, timeout: BytesIO(body))
    advice, method, _ = planner.plan(MODEL, EVIDENCE, [], provider="openai", api_key=KEY)
    assert method == "rules:model_unavailable_or_invalid"
    assert advice == planner.baseline(EVIDENCE)


def test_openai_fallback_and_offline_status_check(monkeypatch):
    calls = []

    def unavailable(request, timeout):
        calls.append((request.full_url, timeout))
        raise URLError("Synthetic service failure")

    monkeypatch.setattr(openai_provider.no_redirect, "open", unavailable)
    assert planner.openai_status(MODEL, KEY) == {"provider": "openai", "model": MODEL, "state": "configured"}
    assert planner.openai_status(MODEL, " ")["state"] == "missing_key"
    assert planner.openai_status(None, KEY)["state"] == "disabled"
    assert planner.plan(MODEL, EVIDENCE, [], provider="openai")[1] == "rules:model_unavailable_or_invalid"
    assert planner.plan(MODEL, [], [], provider="openai", api_key=KEY)[1] == "rules"
    assert not calls
    assert planner.plan(MODEL, EVIDENCE, [], provider="openai", api_key=KEY)[1] == "rules:model_unavailable_or_invalid"
    assert len(calls) == 1


def test_openai_provider_uses_server_key_for_verified_draft_only(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "coordination"
    config = api.Config.model_validate_json((example / "config.json").read_bytes())
    config.model = MODEL
    config.model_provider = "openai"
    config.procedure_file = example / "procedures.json"
    for name in [config.reviewer_token_env, config.privacy_key_env,
                 *(source.token_env for source in config.sources.values()),
                 *(account.token_env for account in config.reviewers.values())]:
        monkeypatch.setenv(name, name + "-fixture-" * 4)
    monkeypatch.setenv("MARA_OPENAI_API_KEY", KEY)
    calls = []

    def mock_open(request, timeout):
        assert request.get_header("Authorization") == "Bearer " + KEY
        calls.append(request.full_url)
        return BytesIO(json.dumps(response([output_text([ADVICE])])).encode())

    monkeypatch.setattr(openai_provider.no_redirect, "open", mock_open)

    def auth(name):
        return {"Authorization": "Bearer " + name + "-fixture-" * 4}

    operator = auth(config.reviewer_token_env)
    source = auth(config.sources["community-example"].token_env)
    stamp = datetime.now(UTC)
    evidence = {
        "kind": "community", "external_id": "synthetic-road", "area": "example-district", "hazard": "other",
        "observed_at": stamp.isoformat(), "expires_at": (stamp + timedelta(hours=1)).isoformat(),
        "topic": "road_blockage", "text": "Synthetic road blocked",
    }
    conditions = {"area": evidence["area"], "hazard": evidence["hazard"]}
    with TestClient(api.create_app(config, tmp_path / "hub.sqlite3")) as client:
        assert client.get("/api/model").status_code == 401
        status = client.get("/api/model", headers=operator)
        assert status.json() == {"provider": "openai", "model": MODEL, "state": "configured"}
        assert KEY not in status.text and not calls
        report = client.post("/api/ingest/community-example", headers=source, json=evidence)
        assert report.status_code == 201
        identity = report.json()["id"]
        pending = client.post("/api/briefs", headers=operator, json=conditions)
        assert pending.json()["payload"]["method"] == "rules" and not calls
        review = client.post(f"/api/evidence/{identity}/review", headers=operator, json={
            "decision": "verified", "note": "Synthetic verification",
        })
        assert review.status_code == 200
        draft = client.post("/api/briefs", headers=operator, json=conditions)
        assert draft.status_code == 201 and draft.json()["decision"] == "pending"
        assert draft.json()["payload"]["method"] == "openai:" + MODEL
        assert draft.json()["payload"]["suggestions"][0]["evidence_ids"] == [identity]
        assert KEY not in draft.text
        assert calls == [openai_provider.RESPONSES_URL]
