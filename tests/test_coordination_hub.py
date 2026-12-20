from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mara.hub.api import Config, create_app
from mara.hub.connectors import open_meteo_records
from mara.hub.models import Procedure, Weather
from mara.hub.planner import retrieve
from mara.hub.receiver import radio_record
from mara.models import ReportInput
from mara.transport.protocol import CheckIn

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "coordination"


@pytest.fixture
def client(tmp_path, monkeypatch):
    config = Config.model_validate_json((EXAMPLE / "config.json").read_bytes())
    config.procedure_file = EXAMPLE / "procedures.json"
    config.model = None
    for env in [config.privacy_key_env, config.reviewer_token_env, *(source.token_env for source in config.sources.values()),
                *(account.token_env for account in config.reviewers.values())]:
        monkeypatch.setenv(env, env + "x" * 40)
    with TestClient(create_app(config, tmp_path / "hub.sqlite3")) as test_client:
        yield test_client


def headers(name):
    return {"Authorization": "Bearer " + name + "x" * 40}


REVIEWER = headers("MARA_REVIEWER_TOKEN")
COMMUNITY = headers("MARA_COMMUNITY_TOKEN")
HEALTH = headers("MARA_HEALTH_TOKEN")


def common(external_id="fictional-001"):
    stamp = datetime.now(UTC)
    return {
        "external_id": external_id, "area": "example-district", "hazard": "flood",
        "observed_at": stamp.isoformat(), "expires_at": (stamp + timedelta(hours=2)).isoformat(),
    }


def test_source_scope_and_replay(client):
    report = common() | {"kind": "community", "topic": "access", "text": "Fictional route closure"}
    path = "/api/ingest/community-example"
    assert client.post(path, json=report, headers=HEALTH).status_code == 401
    first = client.post(path, json=report, headers=COMMUNITY)
    second = client.post(path, json=report, headers=COMMUNITY)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert client.post(path, json=report | {"text": "Changed fixture"}, headers=COMMUNITY).status_code == 409
    assert client.get("/api/dashboard", headers=COMMUNITY).status_code == 401
    assert client.post("/api/ingest/health-example", json=report, headers=HEALTH).status_code == 403


def test_source_verification_brief_and_planning_approval_are_separate(client):
    report = common() | {"kind": "community", "topic": "access", "text": "Synthetic blocked route"}
    response = client.post("/api/ingest/community-example", json=report, headers=COMMUNITY)
    identity = response.json()["id"]
    query = {"area": "example-district", "hazard": "flood"}
    pending = client.post("/api/briefs", headers=REVIEWER, json=query).json()
    assert pending["payload"]["suggestions"] == []
    assert client.post(f"/api/briefs/{pending['id']}/review", headers=REVIEWER,
                       json={"decision": "approved_for_planning", "note": "No evidence"}).status_code == 409
    verification = {"decision": "verified", "note": "Fictional source confirmed"}
    assert client.post(f"/api/evidence/{identity}/review", json=verification, headers=REVIEWER).status_code == 200
    assert client.post(f"/api/evidence/{identity}/review", json=verification, headers=REVIEWER).status_code == 409
    draft = client.post("/api/briefs", headers=REVIEWER, json=query).json()
    assert draft["payload"]["suggestions"][0]["evidence_ids"] == [identity]
    assert draft["payload"]["procedures"][0]["id"] == "exercise-access-review-v1"
    assert draft["decision"] == "pending"
    reviewed = client.post(f"/api/briefs/{draft['id']}/review", headers=REVIEWER,
                           json={"decision": "approved_for_planning", "note": "Synthetic exercise plan only"})
    assert reviewed.status_code == 200
    assert client.get("/api/dashboard", headers=REVIEWER).json()["reviews"][0]["decision"] == "approved_for_planning"


def test_small_counts_and_invalid_payload_details(client):
    data = common() | {
        "kind": "health", "indicator": "fictional-fever", "case_definition": "exercise-v1",
        "reporting_period": "2026-W50", "state": "reported", "count": 2,
    }
    path = "/api/ingest/health-example"
    rejected = client.post(path, json=data | {"private": "sensitive-example"}, headers=HEALTH)
    assert rejected.status_code == 422
    assert "sensitive-example" not in rejected.text
    assert client.post(path, json=data | {"state": "suppressed", "count": None}, headers=HEALTH).status_code == 201


def test_weather_adapter_normalizes_source_forecast():
    timestamp = datetime(2026, 12, 10, 12, tzinfo=UTC)
    data = {
        "utc_offset_seconds": 0,
        "hourly_units": {"temperature_2m": "°C", "precipitation": "mm"},
        "hourly": {"time": ["2026-12-10T12:00"], "temperature_2m": [30], "precipitation": [0.5]},
    }
    temperature, rain = open_meteo_records(data, "example-district", timestamp)
    assert (temperature.metric, rain.metric) == ("air_temperature_c", "rainfall_mm")
    assert rain.report_type == "forecast"
    assert rain.external_id == list(open_meteo_records(data, "example-district", timestamp))[1].external_id


@pytest.mark.parametrize("times, temperatures", [
    (["2026-12-10T12:00+04:00"], [30]),
    (["2026-12-10T12:15"], [30]),
    (["2026-12-10T12:00", "2026-12-10T12:00"], [30, 31]),
    (["2026-12-10T12:00"], [True]),
])
def test_weather_adapter_rejects_malformed_time_or_value(times, temperatures):
    payload = {
        "utc_offset_seconds": 0,
        "hourly_units": {"temperature_2m": "°C", "precipitation": "mm"},
        "hourly": {"time": times, "temperature_2m": temperatures, "precipitation": [0.5] * len(times)},
    }
    with pytest.raises(ValueError):
        list(open_meteo_records(payload, "example-district", datetime(2026, 12, 10, 12, tzinfo=UTC)))


def test_radio_preserves_id_without_inventing_observed_at():
    packet = CheckIn(
        report_id=uuid4(), source="sender", destination="receiver", expires_at=20000,
        report=ReportInput(name="Synthetic location", status="need_help", message="Fictional lost service"),
    )
    record = radio_record(packet, "example-district")
    assert record.external_id == str(packet.report_id)
    assert record.observed_at is None
    assert record.reported_status == "need_help"


def test_retrieval_excludes_expired_and_wrong_jurisdiction():
    stamp = datetime.now(UTC)
    fields = {
        "version": "v1", "jurisdiction": "test", "hazard": "flood", "title": "Flood test",
        "issuer": "Fixture", "reference": "Reference", "excerpt": "Verify access",
        "valid_from": stamp - timedelta(days=2),
    }
    eligible = Procedure(id="eligible", **fields)
    expired = Procedure(id="expired", valid_until=stamp - timedelta(days=1), **fields)
    other = Procedure(id="elsewhere", **(fields | {"jurisdiction": "other"}))
    assert retrieve([expired, other, eligible], "test", "flood", [], stamp) == [eligible]


def test_resource_assessment_preserves_blockers_and_unknowns(client):
    data = common() | {"kind": "community", "topic": "access", "text": "Fictional road closure"}
    item = client.post("/api/ingest/community-example", json=data, headers=COMMUNITY).json()["id"]
    client.post(f"/api/evidence/{item}/review", headers=REVIEWER,
                json={"decision": "verified", "note": "Exercise contact confirmed the closure"})
    option = {
        "label": "Fictional shelter staging", "access": "blocked", "power": "unknown",
        "backhaul": "unknown", "staffing": "unknown", "compatibility": "unknown", "evidence_ids": [item],
    }
    spec = {"area": "example-district", "hazard": "flood", "options": [option]}
    draft = client.post("/api/briefs", headers=REVIEWER, json=spec).json()["payload"]
    assert draft["options"][0]["assessment"] == "blocked"
    assert draft["options"][0]["blockers"] == ["access"]
    assert "power" in draft["options"][0]["unknowns"]
    option["evidence_ids"] = []
    assert client.post("/api/briefs", headers=REVIEWER, json=spec).status_code == 422


def test_invalid_model_response_falls_back_without_unverified_citations(monkeypatch):
    import io
    import json
    from mara.hub import planner

    evidence = [{"id": "valid", "kind": "community", "payload": {"topic": "access"}}]
    result = {"suggestions": [{
        "action": "verify_access", "rationale": "Invalid fixture", "evidence_ids": ["invented"],
    }]}
    response = {"message": {"content": json.dumps(result)}}
    monkeypatch.setattr(planner.no_redirect, "open", lambda *args, **kwargs: io.BytesIO(json.dumps(response).encode()))

    suggestions, method, _ = planner.plan("local-example", evidence, [])
    assert method == "rules:model_unavailable_or_invalid"
    assert suggestions[0]["evidence_ids"] == ["valid"]

    result["suggestions"][0]["evidence_ids"] = ["E1"]
    response["message"]["content"] = json.dumps(result)
    suggestions, method, _ = planner.plan("local-example", evidence, [])
    assert method == "local-model:local-example"
    assert suggestions[0]["evidence_ids"] == ["valid"]


def test_withdrawal_blocks_approval_of_existing_draft(client):
    report = common() | {"kind": "community", "topic": "access", "text": "Fictional route information"}
    identity = client.post("/api/ingest/community-example", json=report, headers=COMMUNITY).json()["id"]
    review = f"/api/evidence/{identity}/review"
    assert client.post(review, headers=REVIEWER, json={"decision": "verified", "note": "Initially confirmed"}).status_code == 200
    query = {"area": "example-district", "hazard": "flood"}
    draft = client.post("/api/briefs", headers=REVIEWER, json=query).json()
    assert client.post(review, headers=REVIEWER, json={"decision": "withdrawn", "note": "Report was corrected"}).status_code == 200
    assert client.post(f"/api/briefs/{draft['id']}/review", headers=REVIEWER,
                       json={"decision": "approved_for_planning", "note": "Stale reference"}).status_code == 409
    assert client.post("/api/briefs", headers=REVIEWER, json=query).json()["payload"]["evidence"] == []


def test_receiver_can_recover_persisted_checkins_after_restart(tmp_path):
    from mara.transport.peer import Peer

    path = tmp_path / "receiver.sqlite3"
    packet = CheckIn(
        report_id=uuid4(), source="sender", destination="receiver", expires_at=20000,
        report=ReportInput(name="Synthetic site", status="safe", message="Fictional check-in"),
    )
    Peer(path, "receiver").receive(packet, from_peer="sender", now=100)
    reopened = Peer(path, "receiver")
    assert reopened.incoming(now=101) == [packet]
    assert reopened.incoming(now=20000) == []


def test_chia_minimization_precedes_persistence_and_aliases_source_ids(client):
    data = common("8685550134") | {
        "kind": "community", "topic": "other",
        "text": "My name is Fictional Alia. Write to alias@example.test about the road closure at 17 Fiction Lane.",
    }
    path = "/api/ingest/community-example"
    first = client.post(path, json=data, headers=COMMUNITY)
    assert first.status_code == 201
    snapshot = client.get("/api/dashboard", headers=REVIEWER)
    for token in ("Fictional Alia", "alias@example.test", "8685550134", "Fiction Lane", "input_digest"):
        assert token not in snapshot.text
    row, = snapshot.json()["evidence"]
    assert row["payload"]["text"] == "Access observation reported. Original free text excluded."
    assert row["payload"]["observed_at"][14:19] == "00:00"
    assert "possible_contact" in row["privacy"]["flags"]
    assert client.post(path, json=data, headers=COMMUNITY).status_code == 200
    assert client.post(path, json=data | {"text": data["text"] + " Changed."}, headers=COMMUNITY).status_code == 409
    assert client.post(path, json=data | {"area": "17-fiction-lane"}, headers=COMMUNITY).status_code == 403


def test_source_watch_uses_states_without_exposing_source_payload(client):
    watch = "/api/watch"
    assert client.get(watch, headers=COMMUNITY).status_code == 401
    assert all(entry["state"] == "no_record" for entry in client.get(watch, headers=REVIEWER).json())
    data = common() | {"kind": "community", "topic": "access", "text": "Synthetic location cover"}
    client.post("/api/ingest/community-example", json=data, headers=COMMUNITY)
    result = client.get(watch, headers=REVIEWER)
    community = next(row for row in result.json() if row["source"] == "community-example")
    assert community["state"] == "pending"
    assert "Synthetic location cover" not in result.text


def test_receiver_spools_minimized_signed_checkin_and_rejects_legacy_inbox(tmp_path):
    from mara.hub.receiver import private_check_in, protect_receiver_database
    from mara.transport.peer import Peer

    packet = CheckIn(
        report_id=uuid4(), source="sender", destination="receiver", expires_at=20000,
        report=ReportInput(name="Fictional Name", status="need_help",
                           message="Contact test@example.test about the power loss"),
    )
    path = tmp_path / "private.sqlite3"
    peer = Peer(path, "receiver")
    protect_receiver_database(peer)
    peer.receive(private_check_in(packet), from_peer="sender", now=100)
    protect_receiver_database(Peer(path, "receiver"))
    row, = peer.incoming(now=101)
    assert row.report_id == packet.report_id
    assert row.report.name == "Radio site"
    assert radio_record(row, "example-district").topic == "power"
    assert b"test@example.test" not in path.read_bytes()
    assert b"Fictional Name" not in path.read_bytes()

    legacy = Peer(tmp_path / "legacy.sqlite3", "receiver")
    legacy.receive(packet, from_peer="sender", now=100)
    with pytest.raises(ValueError, match="new receiver database"):
        protect_receiver_database(legacy)


def test_privacy_model_rejects_arbitrary_content(monkeypatch):
    import json
    from mara.hub import planner
    from mara.hub.privacy import local_privacy_flags

    monkeypatch.setattr(planner, "call_local_model", lambda _: json.dumps({"flags": ["private text"]}))
    with pytest.raises(ValueError):
        local_privacy_flags("qwen3:4b", "Synthetic private text")

    monkeypatch.setattr(planner, "call_local_model", lambda _: json.dumps({"flags": ["possible_health_detail"]}))
    assert local_privacy_flags("qwen3:4b", "Synthetic private text") == ["possible_health_detail"]


def test_legacy_raw_data_is_not_returned_to_new_dashboard(tmp_path):
    from mara.hub.database import HubStore
    from mara.hub.models import Community

    store = HubStore(tmp_path / "legacy.sqlite3")
    store.initialize()
    raw = Community.model_validate(common() | {"kind": "community", "topic": "access", "text": "Synthetic private name"})
    legacy, _ = store.ingest("legacy-source", raw)
    with store.connect() as db:
        db.execute("UPDATE evidence SET decision = 'verified' WHERE id = ?", (legacy["id"],))
    assert store.dashboard()["evidence"] == []
    assert store.verified("example-district", "flood", datetime.now(UTC)) == []
    assert store.watch({"legacy-source": 30})[0]["state"] == "no_record"
    with pytest.raises(KeyError):
        store.review("evidence", legacy["id"], "withdrawn", "Legacy test", "test-reviewer")


def test_reviewer_model_status_is_authenticated_and_reports_config(client):
    assert client.get("/api/model", headers=COMMUNITY).status_code == 401
    assert client.get("/api/model", headers=REVIEWER).json() == {"model": None, "state": "disabled"}


def test_ollama_status_distinguishes_missing_model_from_unreachable_service(monkeypatch):
    import io
    from mara.hub import planner

    monkeypatch.setattr(planner.no_redirect, "open",
                        lambda *args, **kwargs: io.BytesIO(b'{"models":[{"name":"other"}]}'))
    assert planner.ollama_status("qwen3:4b")["state"] == "not_installed"

    def unreachable(*args, **kwargs):
        raise OSError("Synthetic unavailable service")

    monkeypatch.setattr(planner.no_redirect, "open", unreachable)
    assert planner.ollama_status("qwen3:4b")["state"] == "unavailable"


def test_surveillance_dashboard_is_private_and_explains_missing_baseline(client):
    path = "/api/surveillance/example-district"
    assert client.get(path, headers=COMMUNITY).status_code == 401
    report = client.get(path, headers=REVIEWER).json()
    assert report["exercise_only"] is True
    assert report["signals"][0]["state"] == "insufficient_data"
    assert report["signals"][0]["reason"] == "missing_period"


def test_reviewer_can_verify_expired_health_for_history_but_not_live_planning(client):
    past = datetime.now(UTC) - timedelta(days=42)
    data = common("archive-example") | {
        "kind": "health", "indicator": "fictional-fever", "case_definition": "exercise-v1",
        "reporting_period": "2026-W01", "state": "reported", "count": 13,
        "observed_at": past.isoformat(), "expires_at": (past + timedelta(days=7)).isoformat(),
    }
    record = client.post("/api/ingest/health-example", json=data, headers=HEALTH).json()
    review = client.post(f"/api/evidence/{record['id']}/review", headers=REVIEWER,
                         json={"decision": "verified", "note": "Synthetic archive checked"})
    assert review.status_code == 200
    brief = client.post("/api/briefs", headers=REVIEWER,
                        json={"area": "example-district", "hazard": "flood"}).json()
    assert brief["payload"]["evidence"] == []


def test_verified_implausible_weather_is_flagged_and_excluded_from_planning(client):
    stamp = datetime.now(UTC)
    record = common("implausible-weather") | {
        "kind": "weather", "metric": "rainfall_mm", "value": 1000, "report_type": "forecast",
        "accumulation_minutes": 60, "valid_at": (stamp + timedelta(minutes=30)).isoformat(),
    }
    data = client.post("/api/ingest/weather-example", json=record,
                       headers=headers("MARA_WEATHER_TOKEN")).json()
    response = client.post(f"/api/evidence/{data['id']}/review", headers=REVIEWER,
                           json={"decision": "verified", "note": "Source confirmed for exercise"})
    assert response.status_code == 200
    brief = client.post("/api/briefs", headers=REVIEWER,
                        json={"area": "example-district", "hazard": "flood"}).json()
    assert brief["payload"]["evidence"] == []
    assert brief["payload"]["weather_quality"][0]["issues"] == ["outside_exercise_plausibility_band"]


def test_evidence_details_requires_reviewer_and_returns_minimized_evidence(client):
    data = common("synthetic-view") | {
        "kind": "community", "topic": "access",
        "text": "Fictional Cedar Road report from someone@example.test",
    }
    identity = client.post("/api/ingest/community-example", json=data, headers=COMMUNITY).json()["id"]
    path = "/api/evidence/" + identity
    assert client.get(path, headers=COMMUNITY).status_code == 401
    response = client.get(path, headers=REVIEWER)
    assert response.status_code == 200
    assert response.json()["payload"]["text"] == "Access observation reported. Original free text excluded."
    assert "someone@example.test" not in response.text
    assert client.get("/api/evidence/not-found", headers=REVIEWER).status_code == 404


def test_openemr_summary_reaches_health_inbox_and_map(client):
    from mara.hub.health_exports import AggregateProfile, fhir_summary

    profile = AggregateProfile.model_validate_json((EXAMPLE / "health-profile.json").read_bytes())
    report = {
        "resourceType": "MeasureReport", "type": "summary", "status": "complete",
        "measure": profile.fhir_measure, "date": datetime.now(UTC).isoformat(),
        "period": {"start": "2026-11-30", "end": "2026-12-06"},
        "group": [{"population": [
            {"code": {"coding": [{"code": "numerator"}]}, "count": 5},
            {"code": {"coding": [{"code": "denominator"}]}, "count": 150},
        ]}],
    }
    health = fhir_summary(report, profile, 2, 3).model_dump(mode="json")
    path = "/api/ingest/health-example"
    assert client.post(path, json=health | {"area": "unapproved"}, headers=HEALTH).status_code == 403
    posted = client.post(path, json=health, headers=HEALTH)
    assert posted.status_code == 201
    row, = client.get("/api/dashboard", headers=REVIEWER).json()["health_evidence"]
    assert row["id"] == posted.json()["id"]
    assert row["payload"]["count"] is None
    assert row["payload"]["encounters"] is None
    assert row["payload"]["export_format"] == "fhir-measure-report"
    assert client.get("/api/map", headers=HEALTH).status_code == 401
    areas = {area["id"]: area for area in client.get("/api/map", headers=REVIEWER).json()}
    assert areas["example-district"]["streams"]["health"] == {"current": 0, "pending": 1, "received": 1}
    assert areas["example-tobago"]["streams"] == {}


def test_calibration_and_warning_follow_verified_evidence(client):
    stamp = datetime.now(UTC)
    valid_at = stamp - timedelta(minutes=10)
    weather = common() | {
        "kind": "weather", "metric": "rainfall_mm", "valid_at": valid_at.isoformat(),
        "accumulation_minutes": 60,
    }
    ids = []
    for role, value in [("forecast", 28), ("observation", 24)]:
        issue_at = valid_at - timedelta(hours=2) if role == "forecast" else valid_at
        record = weather | {"report_type": role, "value": value, "external_id": role,
                            "observed_at": issue_at.isoformat()}
        posted = client.post("/api/ingest/weather-example", json=record, headers=headers("MARA_WEATHER_TOKEN"))
        assert posted.status_code == 201
        identity = posted.json()["id"]
        ids.append(identity)
        reviewed = client.post(f"/api/evidence/{identity}/review", headers=REVIEWER,
                               json={"decision": "verified", "note": "Fictional source checked"})
        assert reviewed.status_code == 200
    result = client.get("/api/surveillance/example-district", headers=REVIEWER).json()
    pair, = result["calibration"]
    assert pair["forecast_minus_observation"] == 4
    assert pair["evidence_ids"] == ids

    brief = client.post("/api/briefs", headers=REVIEWER,
                        json={"area": "example-district", "hazard": "flood"}).json()
    path = f"/api/briefs/{brief['id']}/warning-draft"
    assert client.get(path, headers=REVIEWER).status_code == 409
    approved = client.post(f"/api/briefs/{brief['id']}/review", headers=REVIEWER,
                           json={"decision": "approved_for_planning", "note": "Exercise review"})
    assert approved.status_code == 200
    warning = client.get(path, headers=REVIEWER).json()
    assert warning["status"] == "requires_authorization"
    assert warning["message"].startswith("DRAFT")
    assert warning["utf8_bytes"] == len(warning["message"].encode())
    withdrawn = client.post(f"/api/evidence/{ids[0]}/review", headers=REVIEWER,
                            json={"decision": "withdrawn", "note": "Exercise correction"})
    assert withdrawn.status_code == 200
    assert client.get(path, headers=REVIEWER).status_code == 409


def test_stream_accounts_isolate_reads_writes_and_plans(client):
    climate = headers("MARA_CLIMATE_REVIEWER_TOKEN")
    health_account = headers("MARA_HEALTH_REVIEWER_TOKEN")
    community_account = headers("MARA_COMMUNITY_REVIEWER_TOKEN")
    assert client.get("/api/dashboard", headers=COMMUNITY).status_code == 401
    data = common() | {"kind": "community", "topic": "other", "text": "Fictional road blocked"}
    item = client.post("/api/ingest/community-example", headers=COMMUNITY, json=data).json()["id"]
    for account in (climate, health_account):
        assert client.get(f"/api/evidence/{item}", headers=account).status_code == 404
        assert not client.get("/api/dashboard", headers=account).json()["evidence"]
        assert all(not area["streams"] for area in client.get("/api/map", headers=account).json())
        assert all(row["kind"] != "community" for row in client.get("/api/watch", headers=account).json())
    decision = {"decision": "verified", "note": "Synthetic reviewer note"}
    path = f"/api/evidence/{item}/review"
    assert client.post(path, headers=climate, json=decision).status_code == 404
    assert client.post(path, headers=community_account, json=decision).status_code == 200
    assert not client.get("/api/dashboard", headers=climate).json()["reviews"]
    admin = client.get("/api/dashboard", headers=REVIEWER).json()
    assert admin["reviews"][0]["reviewer"] == "community-reviewer"
    assert admin["community_evidence"][0]["payload"]["topic"] == "road_blockage"
    plan_input = {"area": "example-district", "hazard": "flood"}
    plan = client.post("/api/briefs", headers=community_account, json=plan_input).json()
    assert {row["id"] for row in plan["payload"]["evidence"]} == {item}
    assert not client.get("/api/dashboard", headers=climate).json()["briefs"]
    assert client.get("/api/dashboard", headers=REVIEWER).json()["briefs"][0]["id"] == plan["id"]
    wrong_review = client.post(f"/api/briefs/{plan['id']}/review", headers=climate,
                               json={"decision": "rejected", "note": "Fictional decision"})
    assert wrong_review.status_code == 404
    assert client.get(f"/api/briefs/{plan['id']}/warning-draft", headers=community_account).status_code == 403


def test_signed_whatsapp_intake_minimizes_reports_and_ignores_other_numbers(tmp_path, monkeypatch):
    import hmac
    import json

    from mara.hub.api import WhatsAppConfig
    from mara.hub.vulnerability import ResidentConfig

    config = Config.model_validate_json((EXAMPLE / "config.json").read_bytes())
    config.procedure_file = EXAMPLE / "procedures.json"
    config.whatsapp = WhatsAppConfig(source="community-example", phone_number_id="123",
                                     app_secret_env="FIXTURE_META_SECRET", verify_token_env="FIXTURE_META_VERIFY",
                                     hazard_flows_enabled=True, media_token_env="FIXTURE_META_MEDIA")
    config.resident = ResidentConfig(whatsapp_number="15550101234", areas={
        "example-district": "Example district", "unapproved": "Unapproved for WhatsApp",
    })
    envs = (config.privacy_key_env, config.reviewer_token_env, "FIXTURE_META_SECRET", "FIXTURE_META_VERIFY",
            "FIXTURE_META_MEDIA",
            *(item.token_env for item in config.sources.values()),
            *(item.token_env for item in config.reviewers.values()))
    for env in envs:
        monkeypatch.setenv(env, env + "x" * 40)
    path = "/api/webhooks/whatsapp"
    params = {"hub.mode": "subscribe", "hub.challenge": "fictional", "hub.verify_token": "unknown"}
    stamp = str(int(datetime.now(UTC).timestamp()))
    messages = [
        {"id": f"fixture-{index}", "from": "5555555555", "timestamp": stamp,
         "type": "text", "text": {"body": body}}
        for index, body in enumerate([
            "example-district | clogged drain near the fictional library",
            "example-district | street blocked, contact demo@example.invalid",
            "unapproved | blocked road",
            "example-district | road is not blocked",
            "My health profile",
        ])
    ]
    answers = {"questionnaire": "chia_hazard_v1", "area": "example-district", "issue": "wildfire",
               "site_type": "other", "observed_when": "just_now", "flow_token": "fixture-flow-token",
               "photos": [{"id": "5678"}]}
    messages.extend({"id": f"flow-{index}", "from": "5555555555", "timestamp": stamp,
                     "type": "interactive", "interactive": {"type": "nfm_reply", "nfm_reply": {
                         "response_json": json.dumps(answer),
                     }}}
                    for index, answer in enumerate([answers, answers | {"area": "unapproved"},
                        answers | {"questionnaire": "chia_hazard_test_v2"},
                        answers | {"health_profile": "Private profile values"}]))
    value = {"metadata": {"phone_number_id": "123"}, "messages": messages}

    def signed(payload):
        body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [
            {"field": "messages", "value": payload}
        ]}]}).encode()
        signature = hmac.digest(("FIXTURE_META_SECRET" + "x" * 40).encode(), body, "sha256").hex()
        return body, {"X-Hub-Signature-256": "sha256=" + signature}

    database = tmp_path / "whatsapp.sqlite3"
    with TestClient(create_app(config, database)) as client:
        public = client.get("/api/resident/config").json()
        assert public["whatsapp_number"] == "15550101234"
        assert public["whatsapp_areas"] == ["example-district"]
        assert public["whatsapp_health_enabled"] is False
        assert client.get(path, params=params).status_code == 403
        params["hub.verify_token"] = "FIXTURE_META_VERIFY" + "x" * 40
        assert client.get(path, params=params).text == "fictional"
        body, signature = signed(value)
        assert client.post(path, content=body).status_code == 403
        wrong, wrong_signature = signed(value | {"metadata": {"phone_number_id": "456"}})
        assert client.post(path, content=wrong, headers=wrong_signature).json() == {"accepted": 0}
        assert client.post(path, content=body, headers=signature).json() == {"accepted": 3}
        assert client.post(path, content=body, headers=signature).json() == {"accepted": 0}
        community = headers("MARA_COMMUNITY_REVIEWER_TOKEN")
        records = client.get("/api/dashboard", headers=community).json()["community_evidence"]
        assert {record["payload"]["topic"] for record in records} == {"drainage", "road_blockage", "wildfire"}
        assert {record["decision"] for record in records} == {"pending"}
        assert {record["privacy"]["channel"] for record in records} == {"whatsapp"}
        (wildfire,) = [record for record in records if record["payload"]["topic"] == "wildfire"]
        photo = f"/api/evidence/{wildfire['id']}/whatsapp-photo"
        monkeypatch.setattr("mara.hub.api.fetch_photo", lambda *args: (b"fictional-image", "image/png"))
        assert client.get(photo, headers=headers("MARA_HEALTH_REVIEWER_TOKEN")).status_code == 403
        image = client.get(photo, headers=community)
        assert image.content == b"fictional-image"
        assert image.headers["cache-control"] == "no-store"
        config.whatsapp.flows_pilot_enabled = True
        config.whatsapp.hazard_flows_enabled = False
        assert client.get(photo, headers=community).status_code == 404
    for private in (b"5555555555", b"demo@example.invalid", b"fictional library", b"fixture-0",
                    b"fixture-flow-token", b"Private profile values"):
        assert private not in database.read_bytes()


def test_coordination_and_follow_up_enforce_roles(client):
    climate = headers("MARA_CLIMATE_REVIEWER_TOKEN")
    health = headers("MARA_HEALTH_REVIEWER_TOKEN")
    community = headers("MARA_COMMUNITY_REVIEWER_TOKEN")
    report = common() | {"kind": "community", "topic": "access", "text": "Fictional road blocked"}
    posted = client.post("/api/ingest/community-example", json=report, headers=COMMUNITY)
    identity = posted.json()["id"]
    path = f"/api/evidence/{identity}/follow-up"
    owner = {"owner": "exercise-dmu"}
    for role in (climate, health, community):
        assert client.get("/api/coordination", headers=role).status_code == 403
    assert client.get("/api/coordination", headers=REVIEWER).json() == {"suggestion": None}
    for role in (climate, health):
        assert client.post(path, headers=role, json=owner).status_code == 403
    assert client.post(path, headers=COMMUNITY, json=owner).status_code == 401
    result = client.post(path, headers=community, json=owner)
    assert result.json()["followup"]["assigned_by"] == "community-reviewer"
    assert result.json()["decision"] == "pending"
    assert client.post(path, headers=REVIEWER, json=owner).json()["followup"] == result.json()["followup"]
    assert client.post(path, headers=REVIEWER, json={"owner": "different-owner"}).status_code == 409
    assert client.get("/api/evidence/" + identity, headers=climate).status_code == 404
    review = client.post(f"/api/evidence/{identity}/review", headers=community,
                         json={"decision": "verified", "note": "Fictional field check"})
    assert review.status_code == 200
    result = client.post("/api/briefs", headers=REVIEWER, json={"area": "example-district", "hazard": "flood"})
    assert result.status_code == 201
    overview = client.get("/api/coordination", headers=REVIEWER).json()
    assert overview["suggestion"]["evidence_ids"] == [identity]


def test_chia_flows_route_signed_replies_and_gate_activation(tmp_path, monkeypatch):
    import hmac
    import json

    from mara.hub import api
    from mara.hub.chia_flows import ActivationRule
    from mara.hub.database import LOCAL_TIME

    config = Config.model_validate_json((EXAMPLE / "config.json").read_bytes())
    config.procedure_file = EXAMPLE / "procedures.json"
    config.whatsapp = api.WhatsAppConfig(
        source="community-example", phone_number_id="123", app_secret_env="FIXTURE_META_SECRET",
        verify_token_env="FIXTURE_META_VERIFY", flows_pilot_enabled=True, media_token_env="FIXTURE_MEDIA_TOKEN",
    )
    config.chia_activation_rules = [
        ActivationRule(source="weather-example", area="example-district", metric=metric,
                       report_type="observation", threshold=15, window_minutes=window)
        for metric, window in (("air_temperature_c", None), ("rainfall_mm", 60), ("pm25_ug_m3", 1440))
    ]
    for env in (config.privacy_key_env, config.reviewer_token_env, "FIXTURE_META_SECRET", "FIXTURE_META_VERIFY",
                "FIXTURE_MEDIA_TOKEN", *(item.token_env for item in config.sources.values()),
                *(item.token_env for item in config.reviewers.values())):
        monkeypatch.setenv(env, env + "x" * 40)
    clock = [datetime(2026, 12, 9, 15, tzinfo=LOCAL_TIME)]
    monkeypatch.setattr(api, "now", lambda: clock[0])
    from mara.hub import database as hub_database
    monkeypatch.setattr(hub_database, "now", lambda: clock[0])
    health = headers("MARA_HEALTH_REVIEWER_TOKEN")
    community = headers("MARA_COMMUNITY_REVIEWER_TOKEN")
    hazard = {"questionnaire": "chia_hazard_test_v2", "area": "example-district", "site_type": "school",
              "observed_when": "earlier_today", "issue": "drainage",
              "photos": [{"id": "5678", "file_name": "fictional private name.png"}]}
    heat = {"questionnaire": "chia_heat_test_v3", "area": "example-district", "alert_seen": "yes",
            "exposure": "three_hours_or_more", "symptoms": ["headache", "dizziness"],
            "symptom_onset": "last_24_hours", "activity_impact": "slowed"}
    none = heat | {"symptoms": ["none"], "symptom_onset": "not_applicable", "activity_impact": "not_applicable"}

    def submit(client, *answers):
        messages = [{"id": f"fixture-{i}", "from": "5555555555", "timestamp": str(int(clock[0].timestamp())),
                     "type": "interactive", "interactive": {"type": "nfm_reply", "nfm_reply": {
                         "response_json": json.dumps(answer | {"flow_token": "fictional-secret-token"})}}}
                    for i, answer in enumerate(answers)]
        body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages",
            "value": {"metadata": {"phone_number_id": "123"}, "messages": messages}}]}]}).encode()
        signature = hmac.digest(("FIXTURE_META_SECRET" + "x" * 40).encode(), body, "sha256").hex()
        return client.post("/api/webhooks/whatsapp", content=body,
                           headers={"X-Hub-Signature-256": "sha256=" + signature})

    database = tmp_path / "chia.sqlite3"
    with TestClient(create_app(config, database)) as client:
        weather_secret = headers("MARA_WEATHER_TOKEN")
        climate = headers("MARA_CLIMATE_REVIEWER_TOKEN")
        for metric, hazard_name, window in (
            ("air_temperature_c", "heat", None), ("rainfall_mm", "flood", 60), ("pm25_ug_m3", "other", 1440),
        ):
            timestamp = clock[0].isoformat()
            record = {"kind": "weather", "external_id": metric, "area": "example-district",
                      "hazard": hazard_name, "observed_at": timestamp, "valid_at": timestamp,
                      "expires_at": (clock[0] + timedelta(hours=3)).isoformat(), "metric": metric,
                      "value": 35, "report_type": "observation", "accumulation_minutes": window}
            result = client.post("/api/ingest/weather-example", json=record, headers=weather_secret)
            identity = result.json()["id"]
            before = client.get("/api/chia/activations", headers=climate).json()["ready"]
            assert client.post(f"/api/evidence/{identity}/review", headers=climate,
                               json={"decision": "verified", "note": "Fictional source check"}).status_code == 200
            assert len(client.get("/api/chia/activations", headers=climate).json()["ready"]) == len(before) + 1
        # Retained rows used to consume the current-reading limit before the rule was evaluated.
        store = hub_database.HubStore(database)
        previous = clock[0] - timedelta(days=2)
        for index in range(151):
            store.ingest("weather-example", Weather(
                kind="weather", external_id=f"expired-{index}", area="example-district", hazard="flood",
                metric="rainfall_mm", value=35, report_type="observation", accumulation_minutes=60,
                observed_at=previous, valid_at=previous, expires_at=previous + timedelta(hours=1),
            ))
        weather_quality = client.get("/api/surveillance/example-district", headers=climate).json()
        assert not weather_quality["weather_window_limited"]
        active = client.get("/api/chia/activations", headers=climate).json()["ready"]
        assert {row["questionnaire"] for row in active} == {
            "chia_heat_test_v3", "chia_rainfall_test_v3", "chia_air_quality_test_v3"
        }
        clock[0] += timedelta(minutes=1)
        impossible = Weather(
            kind="weather", external_id="impossible-revision", area="example-district", hazard="flood",
            metric="rainfall_mm", value=900, report_type="observation", accumulation_minutes=60,
            observed_at=clock[0], valid_at=clock[0], expires_at=clock[0] + timedelta(hours=1),
        )
        result = client.post("/api/ingest/weather-example", json=impossible.model_dump(mode="json"),
                             headers=weather_secret)
        identity = result.json()["id"]
        assert client.post(f"/api/evidence/{identity}/review", headers=climate,
                           json={"decision": "verified", "note": "Fictional provenance check"}).status_code == 200
        ready = client.get("/api/chia/activations", headers=climate).json()["ready"]
        assert {row["metric"] for row in ready} == {"air_temperature_c", "pm25_ug_m3"}
        assert client.get("/api/chia/activations", headers=community).status_code == 403
        rain = heat | {"questionnaire": "chia_rainfall_test_v3", "exposure": "nearby", "symptoms": ["skin_irritation"]}
        air = heat | {"questionnaire": "chia_air_quality_test_v3", "exposure": "outdoors", "symptoms": ["cough"]}
        answers = [hazard, *([heat] * 11), *([none] * 11), rain, air, heat | {"symptoms": ["none", "dizziness"]}]
        assert submit(client, *answers).json() == {"accepted": 25}
        assert submit(client, *answers).json() == {"accepted": 0}
        assert client.get("/api/chia/symptom-summary", headers=health).json()["days"] == []
        clock[0] += timedelta(days=2)
        days = client.get("/api/chia/symptom-summary", headers=health).json()["days"]
        assert len(days) == 1
        assert days[0]["responses"] == 22
        assert days[0]["symptoms"] == {"dizziness": 11, "headache": 11, "none": 11}
        assert client.get("/api/chia/symptom-summary", headers=community).status_code == 403
        account = client.get("/api/dashboard", headers=community).json()
        evidence, = account["community_evidence"]
        assert evidence["privacy"]["flow"] == {
            "media_id": "5678", "observed_when": "earlier_today", "site_type": "school"
        }
        path = f"/api/evidence/{evidence['id']}/whatsapp-photo"
        assert client.get(path, headers=health).status_code == 403
        monkeypatch.setattr(api, "fetch_photo", lambda *args: (b"fictional-image", "image/png"))
        assert client.get(path, headers=community).content == b"fictional-image"
    for private in (b"5555555555", b"fictional-secret-token", b"fictional private name"):
        assert private not in database.read_bytes()


def test_starter_dataset_archive_and_complete_pm25_windows(client, tmp_path, monkeypatch):
    from mara.hub import datasets

    stamp = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    times = [(stamp + timedelta(hours=offset)).replace(tzinfo=None).isoformat(timespec="minutes")
             for offset in range(-23, 3)]
    samples = {"utc_offset_seconds": 0, "hourly_units": {"pm2_5": "μg/m³"},
               "hourly": {"time": times, "pm2_5": [24.0] * 26}}
    modeled = list(datasets.air_quality_records(samples, "example-district", stamp))
    assert len(modeled) == 3
    assert all(record.value == 24 and record.accumulation_minutes == 1440 and
               record.report_type == "forecast" for record in modeled)
    samples["hourly"]["pm2_5"][0] = None
    assert len(list(datasets.air_quality_records(samples, "example-district", stamp))) == 2

    samples["hourly"]["pm2_5"] = [0.0] + [0.1] * 25
    first, *_ = datasets.air_quality_records(samples, "example-district", stamp)
    assert first.value == pytest.approx(2.3 / 24)
    from mara.hub.chia_flows import ActivationRule
    rule = ActivationRule(source="weather-example", area="example-district", metric="pm25_ug_m3",
                          report_type="forecast", threshold=0.096, window_minutes=1440)
    candidate = {"source": rule.source, "area": rule.area, "decision": "verified",
                 "id": "first-window", "payload": first.model_dump(mode="json")}
    assert rule.match([candidate], stamp) is None
    rule.threshold = 0.09
    assert rule.match([candidate], stamp)["state"] == "ready_for_review"
    candidate["payload"]["observed_at"] = (stamp - timedelta(hours=4)).isoformat()
    assert rule.match([candidate], stamp) is None

    raster = tmp_path / "chirps-v2.0.2024.07.01.tif"
    raster.touch()
    from types import SimpleNamespace
    monkeypatch.setattr(datasets.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout="19.75\n"))
    archived = datasets.chirps_daily_record(raster, "example-district", 10.65, -61.51, stamp)
    climate = headers("MARA_CLIMATE_REVIEWER_TOKEN")
    auth = headers("MARA_WEATHER_TOKEN")
    path = "/api/ingest/weather-example"
    data = archived.model_dump(mode="json")
    result = client.post(path, json=data, headers=auth)
    assert result.status_code == 201
    identity = result.json()["id"]
    assert client.post(path, json=data, headers=auth).status_code == 200
    assert client.post(f"/api/evidence/{identity}/review", headers=climate,
                       json={"decision": "verified", "note": "Fictional archive provenance"}).status_code == 200
    dashboard = client.get("/api/dashboard", headers=climate).json()
    assert dashboard["weather_evidence"] == []
    assert dashboard["historical_rainfall"][0]["payload"]["value"] == 19.75
    assert client.get("/api/dashboard", headers=headers("MARA_HEALTH_REVIEWER_TOKEN")).json()["historical_rainfall"] == []
    brief = client.post("/api/briefs", headers=climate, json={"area": "example-district", "hazard": "flood"}).json()
    assert brief["payload"]["evidence"] == []


def test_hospital_and_whatsapp_releases_compare_by_utc_week_and_context(tmp_path, monkeypatch):
    import hmac
    import json

    from mara.hub import api
    from mara.hub import database as hub_database

    config = Config.model_validate_json((EXAMPLE / "config.json").read_bytes())
    config.procedure_file = EXAMPLE / "procedures.json"
    config.model = None
    config.sources["hospital-reporting"] = api.Source(kind="health", token_env="FIXTURE_HOSPITAL_TOKEN",
                                                     allowed_areas=["example-district"])
    config.whatsapp = api.WhatsAppConfig(
        source="community-example", phone_number_id="123", app_secret_env="FIXTURE_META_SECRET",
        verify_token_env="FIXTURE_META_VERIFY", health_flows_enabled=True, health_flow_areas=["example-district"],
    )
    config.chia_activation_rules = [api.ActivationRule(
        mode="health", source="weather-example", area="example-district",
        metric="air_temperature_c", report_type="observation", threshold=30,
    )]
    for env in (config.privacy_key_env, config.reviewer_token_env, "FIXTURE_META_SECRET", "FIXTURE_META_VERIFY",
                *(item.token_env for item in config.sources.values()),
                *(item.token_env for item in config.reviewers.values())):
        monkeypatch.setenv(env, env + "x" * 40)
    clock = [datetime(2026, 12, 6, 22, tzinfo=UTC)]
    monkeypatch.setattr(api, "now", lambda: clock[0])
    monkeypatch.setattr(hub_database, "now", lambda: clock[0])
    health = headers("MARA_HEALTH_REVIEWER_TOKEN")
    climate = headers("MARA_CLIMATE_REVIEWER_TOKEN")
    answer = {"questionnaire": "chia_heat_v1", "area": "example-district", "consent": True, "alert_seen": "yes",
              "exposure": "three_hours_or_more", "symptoms": ["headache"],
              "symptom_onset": "last_24_hours", "activity_impact": "slowed"}
    none = answer | {"symptoms": ["none"], "symptom_onset": "not_applicable", "activity_impact": "not_applicable"}

    def post_surveys(client, entries):
        messages = [{"id": identity, "from": "5555555555", "timestamp": str(int(clock[0].timestamp())),
                     "type": "interactive", "interactive": {"type": "nfm_reply", "nfm_reply": {
                         "response_json": json.dumps(answers | {"flow_token": "fictional-reference"})}}}
                    for identity, answers in entries]
        body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages",
            "value": {"metadata": {"phone_number_id": "123"}, "messages": messages}}]}]}).encode()
        signature = hmac.digest(("FIXTURE_META_SECRET" + "x" * 40).encode(), body, "sha256").hex()
        return client.post("/api/webhooks/whatsapp", content=body,
                           headers={"X-Hub-Signature-256": "sha256=" + signature}).json()

    path = "/api/health/context"
    data_path = tmp_path / "facility.sqlite3"
    with TestClient(create_app(config, data_path)) as client:
        records = [(f"week49-{index}", answer if index < 11 else none) for index in range(22)]
        records += [("pilot-only", answer | {"questionnaire": "chia_heat_test_v3"}),
                    ("unapproved-area", answer | {"area": "example-tobago"}), ("not-consented", answer | {"consent": False})]
        assert post_surveys(client, records) == {"accepted": 22}
        assert post_surveys(client, records) == {"accepted": 0}
        # This is still Sunday in Trinidad, but belongs to week 50 in the UTC comparison.
        clock[0] = datetime(2026, 12, 7, 0, 30, tzinfo=UTC)
        assert post_surveys(client, [("week50", answer)]) == {"accepted": 1}
        assert client.get(path, headers=health).json()["weeks"] == []
        clock[0] += timedelta(days=2)
        record = {
            "external_id": "fixture-hospital-49", "kind": "health", "area": "example-district",
            "hazard": "heat", "observed_at": clock[0].isoformat(),
            "expires_at": (clock[0] + timedelta(days=14)).isoformat(),
            "indicator": "fixture-heat-admission", "case_definition": "facility-definition-v1",
            "cohort_version": "hospital-network-v1", "reporting_period": "2026-W49",
            "care_setting": "hospital", "measure_type": "admissions", "survey_context": "heat",
            "state": "reported", "count": 18, "encounters": 120, "reporting_sites": 4, "expected_sites": 5,
        }
        posted = client.post("/api/ingest/hospital-reporting", json=record, headers=headers("FIXTURE_HOSPITAL_TOKEN"))
        assert posted.status_code == 201
        identity = posted.json()["id"]
        assert client.get(path, headers=health).json()["weeks"][0]["facilities"] == []
        assert client.post(f"/api/evidence/{identity}/review", headers=health,
                           json={"decision": "verified", "note": "Source confirmed for fixture"}).status_code == 200
        selected, = client.get(path, headers=health).json()["weeks"]
        assert selected["week"] == "2026-W49"
        assert selected["community"] == {"responses": 22, "symptoms": {"headache": 11, "none": 11}}
        facility, = selected["facilities"]
        assert (facility["source"], facility["measure_type"], facility["count"], facility["encounters"]) == (
            "hospital-reporting", "admissions", 18, 120,
        )
        assert client.get(path, headers=climate).status_code == 403
        assert client.get("/api/chia/symptom-summary", headers=health).json()["days"] == []
        reading = client.post("/api/ingest/weather-example", headers=headers("MARA_WEATHER_TOKEN"), json={
            "external_id": "fixture-heat-reading", "kind": "weather", "area": "example-district", "hazard": "heat",
            "observed_at": clock[0].isoformat(), "valid_at": clock[0].isoformat(),
            "expires_at": (clock[0] + timedelta(hours=1)).isoformat(), "metric": "air_temperature_c",
            "value": 34, "report_type": "observation",
        })
        assert reading.status_code == 201
        assert client.post(f"/api/evidence/{reading.json()['id']}/review", headers=climate,
                           json={"decision": "verified", "note": "Source confirmed for fixture"}).status_code == 200
        activation = client.get("/api/chia/activations", headers=climate).json()
        assert activation["exercise_only"] is False
        assert activation["ready"][0]["questionnaire"] == "chia_heat_v1"
    assert b"5555555555" not in data_path.read_bytes()
    assert b"fictional-reference" not in data_path.read_bytes()
