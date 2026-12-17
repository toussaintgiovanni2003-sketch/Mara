from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mara.hub import api
from mara.hub.facility_intake import FacilityUploadProfile
from mara.hub.privacy import observation_topic
from mara.hub.vulnerability import TOPICS, ResidentConfig

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "coordination"


def auth(name):
    return {"Authorization": "Bearer " + name + "-fixture-" * 4}


@pytest.fixture
def portal(tmp_path, monkeypatch):
    config = api.Config.model_validate_json((EXAMPLES / "config.json").read_bytes())
    config.procedure_file = EXAMPLES / "procedures.json"
    config.model = None
    config.resident = ResidentConfig(
        whatsapp_number="15550101234", areas={"example-district": "Exercise area"},
        report_source="resident-example",
    )
    config.sources["resident-example"] = api.Source(kind="community", token_env="FIXTURE_RESIDENT_SOURCE",
                                                    allowed_areas=["example-district"])
    config.facility_upload_profiles["weekly"] = FacilityUploadProfile.model_validate({
        "source": "health-example",
        "profile": {
            "area": "example-district", "indicator": "fixture-visit", "case_definition": "fixture-v1",
            "cohort_version": "fixture-cohort", "hazard": "heat", "care_setting": "hospital",
            "measure_type": "emergency_visits", "survey_context": "heat",
            "fhir_measure": "https://example.invalid/Measure/fixture-visit",
        },
    })
    for name in [config.reviewer_token_env, config.privacy_key_env,
                 *(value.token_env for value in config.reviewers.values()),
                 *(value.token_env for value in config.sources.values())]:
        monkeypatch.setenv(name, name + "-fixture-" * 4)
    clock = [datetime(2026, 12, 10, 12, tzinfo=UTC)]
    monkeypatch.setattr(api, "now", lambda: clock[0])
    with TestClient(api.create_app(config, tmp_path / "portal.sqlite3")) as client:
        yield client, clock


def test_resident_reporting_is_coarse_pending_retry_safe_and_role_scoped(portal):
    client, clock = portal
    assert client.get("/resident").status_code == 200
    public = client.get("/api/resident/config").json()
    assert public["areas"] == [{"id": "example-district", "label": "Exercise area"}]
    assert public["web_reporting"] is True
    assert "token_env" not in str(public)
    assert {key: observation_topic(value[1]) for key, value in TOPICS.items()} == {key: key for key in TOPICS}

    payload = {"id": str(uuid4()), "area": "example-district", "topic": "water_service_disruption"}
    url = "/api/resident/report"
    assert client.post(url, json=payload | {"notes": "private profile data"}).status_code == 422
    assert client.post(url, json=payload | {"area": "example-tobago"}).status_code == 422
    response = client.post(url, json=payload)
    assert response.status_code == 201 and response.json()["decision"] == "pending"
    identity = response.json()["id"]
    clock[0] += timedelta(hours=2)
    retry = client.post(url, json=payload)
    assert retry.status_code == 200 and retry.json()["id"] == identity and retry.json()["replay"]
    assert client.post(url, json=payload | {"topic": "wildfire"}).status_code == 409
    path = f"/api/evidence/{identity}"
    report = client.get(path, headers=auth("MARA_COMMUNITY_REVIEWER_TOKEN")).json()
    assert report["source"] == "resident-example"
    assert report["external_id"] != payload["id"]
    assert report["payload"]["topic"] == "water_service_disruption"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth("MARA_HEALTH_REVIEWER_TOKEN")).status_code == 404


def test_facility_upload_is_health_only_and_keeps_source_and_actor(portal):
    client, _ = portal
    health = auth("MARA_HEALTH_REVIEWER_TOKEN")
    weather = auth("MARA_CLIMATE_REVIEWER_TOKEN")
    endpoint = "/api/health/facility-upload"
    profile, = client.get("/api/health/facility-profiles", headers=health).json()
    assert profile["id"] == "weekly" and profile["source"] == "health-example"
    payload = {
        "profile": "weekly", "reporting_sites": 4, "expected_sites": 5,
        "report": {
            "resourceType": "MeasureReport", "status": "complete", "type": "summary",
            "measure": profile["measure"], "date": "2026-12-07T09:00:00Z",
            "period": {"start": "2026-11-30", "end": "2026-12-06"},
            "group": [{"population": [
                {"code": {"coding": [{"code": "numerator"}]}, "count": 18},
                {"code": {"coding": [{"code": "denominator"}]}, "count": 120},
            ]}],
        },
    }
    assert client.post(endpoint, json=payload).status_code == 401
    assert client.post(endpoint, json=payload, headers=weather).status_code == 403
    personal = payload | {"report": payload["report"] | {"subject": {"reference": "Patient/fixture"}}}
    assert client.post(endpoint, json=personal, headers=health).status_code == 422
    response = client.post(endpoint, json=payload, headers=health)
    assert response.status_code == 201 and response.json()["decision"] == "pending"
    record = client.get("/api/evidence/" + response.json()["id"], headers=health).json()
    assert record["source"] == "health-example"
    assert record["privacy"]["uploaded_by"] == "health-reviewer"
    assert record["payload"]["measure_type"] == "emergency_visits"
    assert client.post(endpoint, json=payload, headers=health).status_code == 200
