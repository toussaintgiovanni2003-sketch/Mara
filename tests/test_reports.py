from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from mara.main import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "reports.sqlite3")) as test_client:
        yield test_client


def test_interface_and_assets(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "Family safety check-in" in page.text
    assert "No alerts are sent" in page.text
    for path in ("/static/style.css", "/static/app.js", "/openapi.json"):
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("status", ["safe", "need_help", "sos"])
def test_report_round_trip(client, status):
    assert client.get("/api/reports").json() == []
    response = client.post(
        "/api/reports",
        json={"name": " Sample Household ", "status": status, "message": " Fictional update "},
    )
    assert response.status_code == 201
    report = response.json()
    assert report["id"] > 0
    assert report["name"] == "Sample Household"
    assert report["status"] == status
    assert report["message"] == "Fictional update"
    assert datetime.fromisoformat(report["created_at"]).utcoffset() == timedelta(0)
    assert client.get("/api/reports").json() == [report]


@pytest.mark.parametrize("change", [
    {"name": " "}, {"name": "x" * 81}, {"status": "unknown"},
    {"message": "x" * 501}, {"message": None}, {"extra": True},
])
def test_invalid_report_is_rejected(client, change):
    report = {"name": "Sample Household", "status": "safe"} | change
    assert client.post("/api/reports", json=report).status_code == 422
    assert client.get("/api/reports").json() == []


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "before_id=-1", "before_id=9223372036854775808"])
def test_invalid_pagination_is_rejected(client, query):
    assert client.get(f"/api/reports?{query}").status_code == 422


def test_message_survives_restart_and_history_can_paginate(tmp_path):
    path = tmp_path / "nested" / "reports.sqlite3"
    with TestClient(create_app(path)) as first:
        reports = [
            first.post("/api/reports", json={"name": name, "status": "safe"}).json()
            for name in ("Sample A", "Sample B", "Sample C")
        ]
    with TestClient(create_app(path)) as second:
        page = second.get("/api/reports", params={"limit": 2}).json()
        assert page == reports[::-1][:2]
        assert page[0]["message"] == ""
        assert second.get("/api/reports", params={"before_id": page[-1]["id"]}).json() == reports[:1]
