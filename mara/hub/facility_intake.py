"""Normalize compact, unstratified facility summaries from Health reviewer uploads."""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .health_exports import AggregateProfile, fhir_summary
from .models import Health, Key, StrictShape, Text

Day = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
IssuedAt = Annotated[str, StringConstraints(
    pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
            r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00))$",
)]
PopulationCode = Literal["numerator", "denominator"]
POPULATION_SYSTEM = "http://terminology.hl7.org/CodeSystem/measure-population"


class FacilityUploadProfile(StrictShape):
    source: Key
    profile: AggregateProfile

    @model_validator(mode="after")
    def check_profile(self):
        profile = self.profile
        if not profile.fhir_measure or not profile.care_setting or not profile.measure_type:
            raise ValueError("Facility intake requires an approved measure and facility classification")
        if profile.survey_context and profile.measure_type == "immunizations":
            raise ValueError("Immunization reports cannot be assigned to a symptom survey")
        return self


class MeasureCoding(StrictShape):
    code: PopulationCode
    system: Literal["http://terminology.hl7.org/CodeSystem/measure-population"] = POPULATION_SYSTEM


class MeasureConcept(StrictShape):
    coding: Annotated[list[MeasureCoding], Field(min_length=1, max_length=1)]


class MeasurePopulation(StrictShape):
    code: MeasureConcept
    count: Annotated[int, Field(strict=True, ge=0, le=999_999_999)]


class MeasureGroup(StrictShape):
    population: Annotated[list[MeasurePopulation], Field(min_length=2, max_length=2)]


class MeasurePeriod(StrictShape):
    start: Day
    end: Day


class CompactMeasureReport(StrictShape):
    resourceType: Literal["MeasureReport"]
    status: Literal["complete"]
    type: Literal["summary"]
    measure: Text
    date: IssuedAt
    period: MeasurePeriod
    group: Annotated[list[MeasureGroup], Field(min_length=1, max_length=1)]


class FacilityUpload(StrictShape):
    profile: Key
    reporting_sites: Annotated[int, Field(strict=True, ge=1, le=999_999_999)]
    expected_sites: Annotated[int, Field(strict=True, ge=1, le=999_999_999)]
    report: CompactMeasureReport

    @model_validator(mode="after")
    def check_coverage(self):
        if self.reporting_sites > self.expected_sites:
            raise ValueError("Reporting sites cannot exceed expected sites")
        return self


def normalize_facility_upload(
    payload: FacilityUpload, configured: FacilityUploadProfile, *, now: datetime | None = None,
) -> Health:
    stamp = now or datetime.now(UTC)
    try:
        issued = datetime.fromisoformat(payload.report.date).astimezone(UTC)
        end = date.fromisoformat(payload.report.period.end)
        if issued.date() <= end or issued > stamp:
            raise ValueError("Use a release time after the reporting week closed and at or before now")
        return fhir_summary(
            payload.report.model_dump(mode="json"), configured.profile,
            payload.reporting_sites, payload.expected_sites,
        )
    except OverflowError as error:
        raise ValueError("The reporting dates are outside the supported range") from error
