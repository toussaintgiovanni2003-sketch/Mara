"""Public vulnerability map sourced solely from an operator's published area inventory."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, StringConstraints, field_validator

from .models import Key, StrictShape

PublicLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Level = Literal["low", "moderate", "high", "very_high"]


class PublicClimateAssessment(StrictShape):
    level: Level
    source: PublicLabel
    source_url: HttpUrl | None = None
    as_of: date

    @field_validator("source_url")
    @classmethod
    def validate_public_link(cls, url):
        if url is not None and (url.scheme != "https" or url.username is not None
                                or url.password is not None or url.query is not None):
            raise ValueError("Use a public HTTPS citation link without credentials or a query")
        return url


class PublicClimateArea(StrictShape):
    label: PublicLabel
    latitude: Annotated[float, Field(ge=9.99, le=11.45)]
    longitude: Annotated[float, Field(ge=-62.05, le=-60.28)]
    vulnerability: PublicClimateAssessment | None = None


class PublicClimateMap(StrictShape):
    kind: Literal["demo", "published"] = "demo"
    areas: dict[Key, PublicClimateArea] = Field(default_factory=dict, max_length=100)

    def payload(self):
        areas = []
        for area_id, area in self.areas.items():
            assessment = area.vulnerability
            if assessment is None:
                vulnerability = {"state": "unassessed", "level": None, "source": None,
                                 "source_url": None, "as_of": None}
            else:
                vulnerability = {"state": "assessed", **assessment.model_dump(mode="json")}
            areas.append({
                "id": area_id, "label": area.label,
                "latitude": round(area.latitude, 2), "longitude": round(area.longitude, 2),
                "vulnerability": vulnerability,
            })
        return {"area_resolution": "coarse", "kind": self.kind, "areas": areas}
