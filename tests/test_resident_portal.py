import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mara.hub import api
from mara.hub.privacy import observation_topic
from mara.hub.vulnerability import TOPICS, ResidentConfig

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "coordination"
OPENEMR = ROOT / "integrations" / "openemr" / "oe-module-mara-health"


def auth(name):
    return {"Authorization": "Bearer " + name + "-fixture-" * 4}


@pytest.fixture
def portal(tmp_path, monkeypatch):
    config = api.Config.model_validate_json((EXAMPLES / "config.json").read_bytes())
    config.procedure_file = EXAMPLES / "procedures.json"
    config.model = None
    config.resident = ResidentConfig(
        whatsapp_number="15550101234", areas={"example-district": "Exercise area", "another-area": "Exercise area two"},
        report_source="resident-example", meshtastic_source="mesh-receiver",
    )
    config.sources["resident-example"] = api.Source(kind="community", token_env="FIXTURE_RESIDENT_SOURCE",
                                                    allowed_areas=["example-district", "another-area"])
    for name in [config.reviewer_token_env, config.privacy_key_env,
                 *(value.token_env for value in config.reviewers.values()),
                 *(value.token_env for value in config.sources.values())]:
        monkeypatch.setenv(name, name + "-fixture-" * 4)
    clock = [datetime(2026, 12, 10, 12, tzinfo=UTC)]
    monkeypatch.setattr(api, "now", lambda: clock[0])
    with TestClient(api.create_app(config, tmp_path / "portal.sqlite3")) as client:
        yield client, clock


@pytest.mark.parametrize("topic", ["water_service_disruption", "waste_dumping"])
def test_resident_reporting_is_coarse_pending_retry_safe_and_role_scoped(portal, topic):
    client, clock = portal
    assert client.get("/resident").status_code == 200
    public = client.get("/api/resident/config").json()
    assert public["areas"] == [{"id": "example-district", "label": "Exercise area"},
                              {"id": "another-area", "label": "Exercise area two"}]
    assert public["whatsapp_number"] is None
    assert public["whatsapp_areas"] == []
    assert public["whatsapp_health_enabled"] is False
    assert public["meshtastic_areas"] == ["example-district"]
    assert "mesh-receiver" not in str(public)
    assert public["web_reporting"] is True
    assert "token_env" not in str(public)
    assert {key: observation_topic(value[1]) for key, value in TOPICS.items()} == {key: key for key in TOPICS}
    (waste,) = [item for item in public["topics"] if item["id"] == "waste_dumping"]
    assert waste["team"] == "ema" and waste["agency"] == "Environmental Management Authority"
    assert waste["agency_url"] == "https://www.ema.co.tt/our-environment/make-a-complaint/"

    payload = {"id": str(uuid4()), "area": "example-district", "topic": topic}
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
    assert report["privacy"]["channel"] == "web"
    assert report["external_id"] != payload["id"]
    assert report["payload"]["topic"] == topic
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth("MARA_HEALTH_REVIEWER_TOKEN")).status_code == 404
    assert client.get("/api/dashboard", headers=auth("MARA_COMMUNITY_REVIEWER_TOKEN")).json()["meshtastic_source"] == "mesh-receiver"
    assert client.get("/api/dashboard", headers=auth("MARA_HEALTH_REVIEWER_TOKEN")).json()["meshtastic_source"] is None


def test_facility_upload_is_health_only_and_keeps_source_and_actor(portal):
    client, _ = portal
    health = auth("MARA_HEALTH_REVIEWER_TOKEN")
    weather = auth("MARA_CLIMATE_REVIEWER_TOKEN")
    endpoint = "/api/health/facility-upload"
    profile, = client.get("/api/health/facility-profiles", headers=health).json()
    assert profile["id"] == "openemr-example" and profile["source"] == "health-example"
    payload = {
        "profile": profile["id"], "reporting_sites": 4, "expected_sites": 5,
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
    assert record["payload"]["measure_type"] == "symptom_encounters"
    assert client.post(endpoint, json=payload, headers=health).status_code == 200


def test_fhir_file_exported_by_openemr_enters_health_review(portal):
    php = shutil.which("php")
    if php is None:
        pytest.skip("PHP CLI is needed for the OpenEMR interoperability test")

    client, clock = portal
    form = {"period": "2026-W49", "issued_at": "2026-12-07T09:00", "state": "reported",
            "count": "18", "encounters": "120", "reporting_sites": "4", "expected_sites": "5"}
    output = subprocess.run([
        php, "-r", r"""
use MaRa\OpenEMR\WeeklyReport;
require $argv[1] . '/src/WeeklyReport.php';
$profile = WeeklyReport::readProfile($argv[1] . '/config/exercise-profile.json');
$fields = json_decode($argv[2], true, 16, JSON_THROW_ON_ERROR);
$release = WeeklyReport::fromForm($fields, $profile, new DateTimeImmutable($argv[3]));
echo json_encode(WeeklyReport::fhir($release, $profile), JSON_THROW_ON_ERROR);
""", str(OPENEMR), json.dumps(form), clock[0].isoformat(),
    ], check=True, capture_output=True, timeout=5)

    headers = auth("MARA_HEALTH_REVIEWER_TOKEN")
    endpoint = "/api/health/facility-upload"
    payload = {"profile": "openemr-example", "reporting_sites": 4, "expected_sites": 5,
               "report": json.loads(output.stdout)}
    response = client.post(endpoint, json=payload, headers=headers)
    assert response.status_code == 201 and response.json()["decision"] == "pending"
    evidence_id = response.json()["id"]
    record = client.get(f"/api/evidence/{evidence_id}", headers=headers).json()["payload"]
    assert record["export_format"] == "fhir-measure-report"
    assert (record["reporting_period"], record["count"], record["encounters"]) == ("2026-W49", 18, 120)
    assert (record["reporting_sites"], record["expected_sites"]) == (4, 5)
    assert client.post(endpoint, json=payload, headers=headers).json()["id"] == evidence_id
