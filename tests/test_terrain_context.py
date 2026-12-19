import pytest
from pydantic import ValidationError

from mara.hub.terrain_context import TerrainContext


def test_terrain_keeps_cited_measurements_and_flood_assessments_separate():
    measurements = {
        "elevation_m": 8.5, "slope_degrees": 0, "resolution_m": 30,
        "basis": "area_summary", "source": "Fictional elevation model",
        "source_url": "https://example.org/terrain", "as_of": "2026-01-15",
    }
    river = {"hazard": "river_flood", "level": "moderate", "source": "Fictional river flood inventory",
             "source_url": "https://example.org/river-flood", "as_of": "2026-01-16"}
    coastal = {"hazard": "coastal_flood", "level": "very_low", "source": "Fictional coastal flood inventory",
               "source_url": None, "as_of": "2026-01-17"}
    context = TerrainContext.model_validate({
        "kind": "demo",
        "areas": {"fictional-area": {"terrain": measurements, "flood_susceptibility": [river, coastal]}},
    })
    assert context.area_payload("fictional-area") == {
        "area": "fictional-area", "kind": "demo", "terrain": measurements,
        "flood_susceptibility": [river, coastal],
    }
    assert context.area_payload("unassessed-area") == {
        "area": "unassessed-area", "kind": "demo", "terrain": None, "flood_susceptibility": [],
    }


@pytest.mark.parametrize("fields", [
    {},
    {"elevation_m": "5"},
    {"elevation_m": float("inf")},
    {"slope_degrees": -1},
    {"slope_degrees": 91},
    {"slope_degrees": 20, "resolution_m": 0},
    {"elevation_m": 5, "source_url": "http://example.org/terrain"},
    {"elevation_m": 5, "source_url": "https://operator@example.org/terrain"},
    {"elevation_m": 5, "source_url": "https://example.org/terrain?token=fictional"},
])
def test_terrain_rejects_missing_or_invalid_measurements_and_citations(fields):
    with pytest.raises(ValidationError):
        TerrainContext.model_validate({
            "areas": {"fictional-area": {"terrain": {
                "source": "Fictional terrain model", "as_of": "2026-01-15", **fields,
            }}},
        })


def test_flood_susceptibility_requires_unique_hazard_and_citation():
    river = {"hazard": "river_flood", "level": "high", "source": "Fictional inventory",
             "as_of": "2026-01-15"}
    for assessments in ([river, river], [{key: value for key, value in river.items() if key != "source"}]):
        with pytest.raises(ValidationError):
            TerrainContext.model_validate({
                "areas": {"fictional-area": {"flood_susceptibility": assessments}},
            })
