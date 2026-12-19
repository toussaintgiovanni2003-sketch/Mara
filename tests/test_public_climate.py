from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mara.hub.api import Config, create_app
from mara.hub.public_climate import PublicClimateAssessment, PublicClimateMap
from mara.hub.vulnerability import ResidentConfig

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "coordination"


def test_public_climate_map_uses_only_approved_configuration(tmp_path, monkeypatch):
    config = Config.model_validate_json((EXAMPLE / "config.json").read_bytes())
    config.procedure_file = EXAMPLE / "procedures.json"
    config.model = None
    config.resident = ResidentConfig(areas={"demo-assessment": "Fictional assessed area"}, photo_location_enabled=True)
    config.public_climate = PublicClimateMap.model_validate({
        "kind": "demo",
        "areas": {
            "demo-assessment": {
                "label": "Fictional assessed area", "latitude": 10.56789, "longitude": -61.01234,
                "vulnerability": {
                    "level": "high", "source": "Fictional public assessment", "as_of": "2026-01-15",
                    "source_url": "https://example.org/assessment",
                },
            },
            "demo-unassessed": {
                "label": "Fictional area awaiting assessment", "latitude": 11.21, "longitude": -60.71,
            },
        },
    })
    for name in (config.reviewer_token_env, config.privacy_key_env,
                 *(source.token_env for source in config.sources.values()),
                 *(reviewer.token_env for reviewer in config.reviewers.values())):
        monkeypatch.setenv(name, name + "-fictional-source-value" * 2)

    with TestClient(create_app(config, tmp_path / "test.sqlite")) as client:
        response = client.get("/api/public/climate-vulnerability")
        assert response.status_code == 200
        assert response.json() == {
            "kind": "demo", "area_resolution": "coarse", "areas": [
                {"id": "demo-assessment", "label": "Fictional assessed area",
                 "latitude": 10.57, "longitude": -61.01, "vulnerability": {
                     "state": "assessed", "level": "high", "source": "Fictional public assessment",
                     "source_url": "https://example.org/assessment", "as_of": "2026-01-15",
                 }},
                {"id": "demo-unassessed", "label": "Fictional area awaiting assessment",
                 "latitude": 11.21, "longitude": -60.71, "vulnerability": {
                     "state": "unassessed", "level": None, "source": None,
                     "source_url": None, "as_of": None,
                 }},
            ],
        }
        assert client.get("/api/map").status_code == 401
        assert client.get("/api/terrain/example-district").status_code == 401
        assert client.post("/api/resident/location", json={"latitude": 10.57, "longitude": -61.01}).json() == {
            "area": "demo-assessment", "source": "map_pin",
        }
        assert client.post("/api/resident/location", json={"latitude": 11.21, "longitude": -60.71}).json()["area"] is None


@pytest.mark.parametrize("link", [
    "http://example.org/report", "https://private@example.org/report",
    "https://example.org/report?key=fixture-secret",
])
def test_public_climate_assessment_rejects_non_public_citation_shapes(link):
    with pytest.raises(ValueError, match="public HTTPS citation"):
        PublicClimateAssessment(level="moderate", source="Fictional source",
                                source_url=link, as_of="2026-01-15")


def test_public_climate_map_defaults_to_no_published_areas():
    assert PublicClimateMap().payload() == {
        "kind": "demo", "area_resolution": "coarse", "areas": [],
    }
