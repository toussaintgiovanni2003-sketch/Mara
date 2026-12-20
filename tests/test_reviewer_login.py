from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mara.hub import api

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "coordination"


def secret(environment_key):
    return environment_key + "-fictional-credential-" * 3


def bearer(token):
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def session_client(tmp_path, monkeypatch):
    config = api.Config.model_validate_json((EXAMPLE / "config.json").read_bytes())
    config.procedure_file = EXAMPLE / "procedures.json"
    config.model = None
    env_keys = [
        config.privacy_key_env, config.reviewer_token_env,
        *(source.token_env for source in config.sources.values()),
        *(account.token_env for account in config.reviewers.values()),
    ]
    for key in env_keys:
        monkeypatch.setenv(key, secret(key))
    clock = [datetime(2026, 12, 18, 15, 30, tzinfo=UTC)]
    monkeypatch.setattr(api, "now", lambda: clock[0])
    with TestClient(api.create_app(config, tmp_path / "hub.sqlite3")) as client:
        yield client, clock


def test_reviewer_login_issues_an_expiring_session_with_the_same_scope(session_client):
    client, clock = session_client
    password = secret("MARA_HEALTH_REVIEWER_TOKEN")
    response = client.post("/api/auth/login", json={"username": "health-reviewer", "password": password})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert password not in response.text
    login = response.json()
    assert login["expires_in"] == 28800
    token = login["token"]
    dashboard = client.get("/api/dashboard", headers=bearer(token))
    assert dashboard.status_code == 200
    assert dashboard.json()["account"] == {"name": "health-reviewer", "stream": "health"}
    assert client.get("/api/health/facility-profiles", headers=bearer(token)).status_code == 200
    assert client.get("/api/coordination", headers=bearer(token)).status_code == 403
    assert client.get("/api/terrain/example-district", headers=bearer(token)).status_code == 403
    terrain = client.get(
        "/api/terrain/example-district", headers=bearer(secret("MARA_CLIMATE_REVIEWER_TOKEN")),
    )
    assert terrain.status_code == 200 and terrain.json()["terrain"]["elevation_m"] == 12.4

    forged = token[:-1] + ("a" if token[-1] != "a" else "b")
    assert client.get("/api/dashboard", headers=bearer(forged)).status_code == 401
    clock[0] += timedelta(seconds=login["expires_in"])
    assert client.get("/api/dashboard", headers=bearer(token)).status_code == 401
    assert client.get("/api/dashboard", headers=bearer(password)).status_code == 200


@pytest.mark.parametrize("username, password", [
    ("health-reviewer", secret("MARA_REVIEWER_TOKEN")),
    ("health-reviewer", secret("MARA_HEALTH_TOKEN")),
    ("unknown-reviewer", secret("MARA_HEALTH_REVIEWER_TOKEN")),
])
def test_login_rejects_mismatched_usernames_and_nonreviewer_secrets(session_client, username, password):
    client, _ = session_client
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid credentials"}


def test_login_validation_does_not_echo_submitted_fields(session_client):
    client, _ = session_client
    response = client.post("/api/auth/login", json={"username": "health-reviewer", "password": {
        "exercise": "private-fixture-sentinel",
    }})
    assert response.status_code == 422
    assert response.json() == {"detail": "Enter a username and password"}
