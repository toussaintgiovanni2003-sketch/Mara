"""Area-level terrain and flood assessments supplied in the operator's configuration."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, StringConstraints, field_validator, model_validator

from .models import Key, StrictShape

SourceLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
FloodHazard = Literal["river_flood", "urban_flood", "coastal_flood"]
FloodLevel = Literal["very_low", "low", "moderate", "high", "very_high"]


class TerrainCitation(StrictShape):
    source: SourceLabel
    source_url: HttpUrl | None = None
    as_of: date

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, url):
        if url is not None and (url.scheme != "https" or url.username is not None
                                or url.password is not None or url.query is not None):
            raise ValueError("Use an HTTPS citation without credentials or a query")
        return url


class TerrainMeasurements(TerrainCitation):
    elevation_m: Annotated[float, Field(strict=True, ge=-500, le=9000)] | None = None
    slope_degrees: Annotated[float, Field(strict=True, ge=0, le=90)] | None = None
    resolution_m: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)] | None = None
    basis: Literal["sample_point", "area_summary"] = "sample_point"

    @model_validator(mode="after")
    def require_measurement(self):
        if self.elevation_m is None and self.slope_degrees is None:
            raise ValueError("Provide at least one terrain measurement")
        return self


class FloodSusceptibility(TerrainCitation):
    hazard: FloodHazard
    level: FloodLevel


class AreaTerrainContext(StrictShape):
    terrain: TerrainMeasurements | None = None
    flood_susceptibility: list[FloodSusceptibility] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_unique_hazards(self):
        hazards = [assessment.hazard for assessment in self.flood_susceptibility]
        if len(hazards) != len(set(hazards)):
            raise ValueError("Use one approved assessment per flood hazard and area")
        return self


class TerrainContext(StrictShape):
    kind: Literal["demo", "approved"] = "demo"
    areas: dict[Key, AreaTerrainContext] = Field(default_factory=dict, max_length=100)

    def area_payload(self, area_id: str) -> dict:
        area = self.areas.get(area_id)
        context = area.model_dump(mode="json") if area is not None else {
            "terrain": None, "flood_susceptibility": [],
        }
        return {"area": area_id, "kind": self.kind, **context}
