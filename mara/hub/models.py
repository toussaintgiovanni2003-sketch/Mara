from datetime import datetime
from typing import Annotated, Literal

from ..models import Status

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,96}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Hazard = Literal["flood", "heat", "dengue", "communications", "wildfire", "water_service_disruption",
                 "landslide", "coastal_erosion", "other"]
Kind = Literal["weather", "health", "community"]
DisasterTopic = Literal["water_service_disruption", "wildfire", "heat_impact", "landslide", "coastal_erosion", "waste_dumping"]
HazardReportTopic = Literal["drainage", "road_blockage", "flooding", DisasterTopic]
DISASTER_TOPIC_HAZARDS: dict[DisasterTopic, Hazard] = {
    "water_service_disruption": "water_service_disruption",
    "wildfire": "wildfire",
    "heat_impact": "heat",
    "landslide": "landslide",
    "coastal_erosion": "coastal_erosion",
    "waste_dumping": "other",
}
CareSetting = Literal["hospital", "health_center"]
ClinicalMeasure = Literal["symptom_encounters", "emergency_visits", "admissions", "immunizations"]
SurveyContext = Literal["heat", "rainfall", "air_quality"]
CLINICAL_PROFILE_FIELDS = {"care_setting", "measure_type", "survey_context"}


class StrictShape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceBase(StrictShape):
    external_id: Key
    area: Key
    hazard: Hazard
    observed_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def check_time_window(self):
        if self.observed_at is not None and self.expires_at <= self.observed_at:
            raise ValueError("Expiry must be after the observation or forecast issue time")
        return self


class Weather(EvidenceBase):
    kind: Literal["weather"]
    metric: Literal["air_temperature_c", "rainfall_mm", "pm25_ug_m3"]
    value: Annotated[float, Field(allow_inf_nan=False, strict=True)]
    valid_at: AwareDatetime
    report_type: Literal["forecast", "observation", "historical_estimate"]
    accumulation_minutes: Annotated[int, Field(strict=True, ge=1, le=1440)] | None = None
    dataset: Literal["open-meteo-cams-global", "chirps-v2-daily"] | None = None

    @model_validator(mode="after")
    def check_metric(self):
        if self.metric != "air_temperature_c" and self.value < 0:
            raise ValueError("Rainfall and PM2.5 cannot be negative")
        if self.hazard != {"air_temperature_c": "heat", "rainfall_mm": "flood", "pm25_ug_m3": "other"}[self.metric]:
            raise ValueError("Metric and hazard must agree")
        if self.report_type == "historical_estimate" and (
            self.metric != "rainfall_mm" or self.accumulation_minutes != 1440
            or self.valid_at != self.observed_at or (self.expires_at - self.observed_at).total_seconds() != 86400
        ):
            raise ValueError("Historical estimates use a complete daily rainfall interval")
        if self.valid_at >= self.expires_at:
            raise ValueError("Validity time must precede expiry")
        if self.report_type == "observation" and self.valid_at > self.observed_at:
            raise ValueError("Observation valid time cannot follow its observation time")
        if self.metric == "air_temperature_c" and self.accumulation_minutes is not None:
            raise ValueError("Window applies to rainfall and PM2.5")
        if self.metric == "pm25_ug_m3" and self.accumulation_minutes is None:
            raise ValueError("PM2.5 needs an averaging window")
        return self


class Health(EvidenceBase):
    kind: Literal["health"]
    indicator: Key
    case_definition: Key
    cohort_version: Key | None = None
    reporting_period: Key
    state: Literal["reported", "suppressed", "missing"]
    count: Annotated[int, Field(strict=True, ge=11)] | None = None
    encounters: Annotated[int, Field(strict=True, ge=11)] | None = None
    reporting_sites: Annotated[int, Field(strict=True, ge=0)] | None = None
    expected_sites: Annotated[int, Field(strict=True, ge=1)] | None = None
    export_format: Literal["normalized", "fhir-measure-report", "openehr-aql"] = "normalized"
    care_setting: CareSetting | None = None
    measure_type: ClinicalMeasure | None = None
    survey_context: SurveyContext | None = None

    @model_validator(mode="after")
    def check_release(self):
        if (self.care_setting is None) != (self.measure_type is None):
            raise ValueError("Clinical reports require both care setting and measure type")
        if self.survey_context and (self.measure_type is None or self.measure_type == "immunizations"):
            raise ValueError("Survey comparison requires a relevant clinical encounter measure")
        if (self.state == "reported") != (self.count is not None):
            raise ValueError("Reported aggregates need a count of at least 11; other states have no count")
        if self.state != "reported" and self.encounters is not None:
            raise ValueError("Suppressed or missing groups cannot include an encounter denominator")
        if self.encounters is not None and self.count is not None and self.count > self.encounters:
            raise ValueError("Symptom count cannot exceed eligible encounters")
        if (self.reporting_sites is None) != (self.expected_sites is None):
            raise ValueError("Provide both reporting and expected sites or neither")
        if self.reporting_sites is not None and self.reporting_sites > self.expected_sites:
            raise ValueError("Reporting sites cannot exceed expected sites")
        if self.state == "reported" and self.reporting_sites == 0:
            raise ValueError("A reported aggregate needs at least one contributing site")
        return self


class Community(EvidenceBase):
    kind: Literal["community"]
    observed_at: AwareDatetime | None
    reported_status: Status | None = None
    topic: Literal["access", "power", "communications", "shelter", "supplies", HazardReportTopic, "other"]
    text: Text


Evidence = Annotated[Weather | Health | Community, Field(discriminator="kind")]


class Procedure(StrictShape):
    id: Key
    version: Key
    jurisdiction: Key
    hazard: Hazard
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None = None
    title: Text
    issuer: Text
    reference: Text
    excerpt: Text

    @model_validator(mode="after")
    def check_effective_window(self):
        if self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("Procedure end must follow its start")
        return self


class ResourceOption(StrictShape):
    label: Text
    access: Literal["confirmed", "blocked", "unknown"]
    power: Literal["confirmed", "blocked", "unknown"]
    backhaul: Literal["confirmed", "blocked", "unknown"]
    staffing: Literal["confirmed", "blocked", "unknown"]
    compatibility: Literal["confirmed", "blocked", "unknown"]
    evidence_ids: Annotated[list[Key], Field(max_length=12)] = Field(default_factory=list)


class BriefRequest(StrictShape):
    area: Key
    hazard: Hazard
    options: Annotated[list[ResourceOption], Field(max_length=10)] = Field(default_factory=list)


class Review(StrictShape):
    decision: Literal["verified", "rejected", "withdrawn"]
    note: Text


class DraftReview(StrictShape):
    decision: Literal["approved_for_planning", "rejected"]
    note: Text


class Suggestion(StrictShape):
    action: Literal["verify_access", "verify_site_power", "verify_connectivity", "verify_shelter", "verify_supplies",
                    "verify_water_service", "verify_wildfire_report", "review_health_trend", "review_forecast",
                    "verify_observation"]
    rationale: Text
    evidence_ids: Annotated[list[Key], Field(min_length=1, max_length=8)]
    procedure_id: Key | None = None


class ModelOutput(StrictShape):
    suggestions: Annotated[list[Suggestion], Field(max_length=6)]


class FollowUp(StrictShape):
    owner: Key
