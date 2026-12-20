import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from mara.hub.api import Config, create_app
from mara.hub.models import HazardReportTopic, Suggestion
from mara.hub.planner import baseline
from mara.hub.privacy import minimize, observation_topic
from mara.hub.whatsapp import reports


DISASTER_CASES = [
    ("No running water. Contact Casey.", "water_service_disruption", "water_service_disruption",
     "verify_water_service"),
    ("Bushfire near the fictional field. Contact Casey.", "wildfire", "wildfire", "verify_wildfire_report"),
    ("School closed due to extreme heat. Contact Casey.", "heat_impact", "heat", "verify_observation"),
    ("Landslide near the fictional field. Contact Casey.", "landslide", "landslide", "verify_observation"),
    ("Coastal erosion near the fictional field. Contact Casey.", "coastal_erosion", "coastal_erosion",
     "verify_observation"),
    ("Solid waste dumped near 123 Fictional Road. Contact Casey.", "waste_dumping", "other", "verify_observation"),
]
STAMP = datetime(2026, 12, 16, 18, 30, tzinfo=UTC)
AREA = "example-district"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "coordination"


def event(message):
    message = {
        **message, "id": "fictional-message", "timestamp": str(int(STAMP.timestamp())), "from": "fictional-sender",
    }
    return json.dumps({
        "object": "whatsapp_business_account",
        "entry": [{"changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": "123"}, "messages": [message],
        }}]}],
    })


@pytest.mark.parametrize("message,topic,hazard,action", DISASTER_CASES)
def test_disaster_reports_are_minimized_and_become_advisory_checks(message, topic, hazard, action):
    text_body = event({"type": "text", "text": {"body": f"{AREA} | {message}"}})
    flow_body = event({"type": "interactive", "interactive": {
        "type": "nfm_reply", "nfm_reply": {"response_json": json.dumps({
            "questionnaire": "chia_hazard_test_v2", "issue": topic, "area": AREA,
            "site_type": "other", "observed_when": "earlier_today",
        })},
    }})
    for body in (text_body, flow_body):
        (report, metadata, _), = reports(body, "123", [AREA], STAMP, flows_enabled=True)
        assert report.topic == topic
        assert report.hazard == hazard
        minimized, _ = minimize(report, "fictional-alias")
        assert minimized.area == AREA
        assert "Casey" not in minimized.model_dump_json()
        assert "123 Fictional Road" not in minimized.model_dump_json()
        assert "fictional-message" not in minimized.model_dump_json()
        assert "fictional-sender" not in minimized.model_dump_json()
        assert minimize(minimized.model_copy(update={"topic": "other"}), "second-alias")[0].topic == topic
        suggestions = baseline([{"id": "evidence", "kind": "community", "payload": minimized.model_dump()}])
        suggestion, = suggestions
        assert Suggestion.model_validate({k: v for k, v in suggestion.items() if k != "origin"}).action == action
        assert suggestion["evidence_ids"] == ["evidence"]
    assert metadata == {"site_type": "other", "observed_when": "earlier_today"}


@pytest.mark.parametrize("message", [
    "No wildfire near the road", "No water service disruption", "No heat-related closure",
    "Road flooding and a landslide", "Need water", "No visible solid waste dumping",
    "No illegal dumping", "Flooding and waste dumping", "Waste collection was late",
])
def test_disaster_text_intake_skips_negated_ambiguous_or_unrelated_topics(message):
    assert observation_topic(message) is None


@pytest.mark.parametrize("flow_name,questionnaire,pilot,enabled", [
    ("chia-hazard-pilot.flow.json", "chia_hazard_test_v2", True, False),
    ("chia-hazard-report.flow.json", "chia_hazard_v1", False, True),
])
def test_hazard_flow_choices_match_parser(flow_name, questionnaire, pilot, enabled):
    flow = EXAMPLES / "flows" / flow_name
    components = json.loads(flow.read_text())["screens"][0]["layout"]["children"][0]["children"]
    issue = next(item for item in components if item.get("name") == "issue")
    assert {item["id"] for item in issue["data-source"]} == set(get_args(HazardReportTopic))
    footer = next(item for item in components if item["type"] == "Footer")
    payload = footer["on-click-action"]["payload"]
    assert payload["questionnaire"] == questionnaire
    answer = {**payload, "area": AREA, "site_type": "other", "issue": "waste_dumping",
              "observed_when": "just_now", "photos": []}
    body = event({"type": "interactive", "interactive": {
        "type": "nfm_reply", "nfm_reply": {"response_json": json.dumps(answer)},
    }})
    (report, _, _), = reports(body, "123", [AREA], STAMP, pilot, hazard_flows_enabled=enabled)
    assert report.topic == "waste_dumping"
    assert not list(reports(body, "123", [AREA], STAMP, not pilot, hazard_flows_enabled=not enabled))


def test_reviewed_disaster_report_reaches_only_matching_brief(tmp_path, monkeypatch):
    config = Config.model_validate_json((EXAMPLES / "config.json").read_bytes())
    config.procedure_file = EXAMPLES / "procedures.json"
    config.model = None
    source_env = config.sources["community-example"].token_env
    envs = (config.privacy_key_env, config.reviewer_token_env,
            *(source.token_env for source in config.sources.values()),
            *(account.token_env for account in config.reviewers.values()))
    for env in envs:
        monkeypatch.setenv(env, env + "x" * 40)
    source = {"Authorization": "Bearer " + source_env + "x" * 40}
    reviewer = {"Authorization": "Bearer " + config.reviewer_token_env + "x" * 40}
    stamp = datetime.now(UTC)
    report = {
        "kind": "community", "external_id": "fictional-disruption", "area": AREA,
        "hazard": "other", "topic": "other", "text": "Fictional water supply interruption. Contact Casey.",
        "observed_at": stamp.isoformat(), "expires_at": (stamp + timedelta(hours=2)).isoformat(),
    }
    with TestClient(create_app(config, tmp_path / "hub.sqlite3")) as client:
        response = client.post("/api/ingest/community-example", json=report, headers=source)
        assert response.status_code == 201
        evidence_id = response.json()["id"]
        params = {"area": AREA, "hazard": "water_service_disruption"}
        pending = client.post("/api/briefs", json=params, headers=reviewer)
        assert pending.json()["payload"]["suggestions"] == []
        reviewed = client.post(f"/api/evidence/{evidence_id}/review",
                               json={"decision": "verified", "note": "Fictional fixture"}, headers=reviewer)
        assert reviewed.status_code == 200
        brief = client.post("/api/briefs", json=params, headers=reviewer)
        suggestion, = brief.json()["payload"]["suggestions"]
        assert suggestion["action"] == "verify_water_service"
        assert suggestion["evidence_ids"] == [evidence_id]
        assert "Casey" not in brief.text
        other = client.post("/api/briefs", json=params | {"hazard": "wildfire"}, headers=reviewer)
        assert other.json()["payload"]["suggestions"] == []
