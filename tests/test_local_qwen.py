"""Opt-in integration test against a running Qwen3-4B Ollama process."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mara.hub.api import Config, create_app
from mara.hub.privacy import local_privacy_flags

pytestmark = pytest.mark.skipif(
    os.environ.get("MARA_RUN_QWEN_SMOKE") != "1",
    reason="Run explicitly with Ollama and qwen3:4b installed",
)

FIXTURES = Path(__file__).resolve().parents[1] / "examples" / "coordination"


def test_local_qwen_hub_workflow(tmp_path, monkeypatch):
    config = Config.model_validate_json((FIXTURES / "config.json").read_bytes())
    config.procedure_file = FIXTURES / "procedures.json"
    for variable in (config.privacy_key_env, config.reviewer_token_env,
                     *(source.token_env for source in config.sources.values()),
                     *(account.token_env for account in config.reviewers.values())):
        monkeypatch.setenv(variable, uuid4().hex + uuid4().hex)

    def auth(variable):
        return {"Authorization": "Bearer " + os.environ[variable]}

    with TestClient(create_app(config, tmp_path / "qwen-smoke.sqlite3")) as client:
        reviewer = auth(config.reviewer_token_env)
        installed = client.get("/api/model", headers=reviewer).json()
        assert installed["state"] == "installed"
        assert installed["model"] == "qwen3:4b"
        observed = datetime.now(UTC) - timedelta(minutes=1)
        common = {
            "area": "example-district", "hazard": "flood",
            "observed_at": observed.isoformat(), "expires_at": (observed + timedelta(hours=2)).isoformat(),
        }
        entries = {
            "community-example": common | {
                "kind": "community", "external_id": "exercise-access",
                "topic": "access", "text": "Fictional field team reports that the only bridge is blocked.",
            },
            "weather-example": common | {
                "kind": "weather", "external_id": "exercise-rain",
                "metric": "rainfall_mm", "value": 24, "report_type": "forecast", "accumulation_minutes": 60,
                "valid_at": (observed + timedelta(minutes=30)).isoformat(),
            },
            "health-example": common | {
                "kind": "health", "external_id": "exercise-aggregate", "hazard": "dengue",
                "indicator": "fictional-fever-reports", "case_definition": "training-v1",
                "reporting_period": "fictional-week-10", "state": "reported", "count": 15,
            },
        }
        identities = {}
        for source, payload in entries.items():
            result = client.post(f"/api/ingest/{source}", headers=auth(config.sources[source].token_env), json=payload)
            assert result.status_code == 201
            identity = result.json()["id"]
            identities[source] = identity
            verification = client.post(f"/api/evidence/{identity}/review", headers=reviewer,
                                       json={"decision": "verified", "note": "Checked fictional evidence"})
            assert verification.status_code == 200

        start = perf_counter()
        response = client.post("/api/briefs", headers=reviewer, json={
            "area": "example-district", "hazard": "flood", "options": [{
                "label": "Stage a fictional kit at the community hall",
                "access": "blocked", "power": "unknown", "backhaul": "unknown", "staffing": "unknown",
                "compatibility": "unknown", "evidence_ids": [identities["community-example"]],
            }],
        })
        elapsed = perf_counter() - start
        assert response.status_code == 201
        item = response.json()
        brief = item["payload"]
        assert brief["method"] == "local-model:qwen3:4b"
        assert brief["suggestions"]
        assert any(suggestion["action"] == "verify_access" and suggestion["origin"] == "local-model" and
                   identities["community-example"] in suggestion["evidence_ids"]
                   for suggestion in brief["suggestions"])
        assert {"verify_access", "review_forecast", "review_health_trend"} <= {
            suggestion["action"] for suggestion in brief["suggestions"]
        }
        assert brief["options"][0]["assessment"] == "blocked"
        assert item["decision"] == "pending"
        assert client.post(f"/api/briefs/{item['id']}/review", headers=reviewer, json={
            "decision": "approved_for_planning", "note": "Human reviewed the fictional exercise brief.",
        }).status_code == 200
        print(f"Qwen3-4B planning brief: {elapsed:.1f}s, {len(brief['suggestions'])} cited suggestions, human approval recorded.")


def test_local_qwen_privacy_flags():
    flags = local_privacy_flags("qwen3:4b", "My email is example@example.test. The radio signal went down.")
    assert "possible_contact" in flags
    print("Qwen3-4B privacy check: returned a controlled contact-risk flag.")
