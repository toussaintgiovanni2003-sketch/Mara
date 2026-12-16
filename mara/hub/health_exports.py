"""Source-side normalizers for explicitly configured aggregate exports."""

from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field

from .models import CLINICAL_PROFILE_FIELDS, CareSetting, ClinicalMeasure, Health, Key, StrictShape, SurveyContext, Text
from .surveillance import week_start


class AggregateProfile(StrictShape):
    area: Key
    indicator: Key
    case_definition: Key
    cohort_version: Key
    hazard: Literal["dengue", "heat", "other"]
    fhir_measure: Text | None = None
    care_setting: CareSetting | None = None
    measure_type: ClinicalMeasure | None = None
    survey_context: SurveyContext | None = None
    minimum_release: Annotated[int, Field(ge=11, le=1000)] = 11
    validity_days: Annotated[int, Field(ge=1, le=42)] = 14


class AggregateRow(StrictShape):
    reporting_period: Key
    issued_at: datetime
    state: Literal["reported", "missing", "suppressed"] = "reported"
    count: Annotated[int, Field(strict=True, ge=0)] | None
    encounters: Annotated[int, Field(strict=True, ge=0)] | None
    reporting_sites: Annotated[int, Field(strict=True, ge=0)]
    expected_sites: Annotated[int, Field(strict=True, ge=1)]


def normal_record(row, profile, export_format):
    if week_start(row.reporting_period) is None:
        raise ValueError("Use an ISO year/week for a complete closed reporting period")
    if row.issued_at.utcoffset() is None:
        raise ValueError("The export issue timestamp needs an explicit UTC offset")
    if row.state == "reported" and (row.count is None or row.encounters is None or row.count > row.encounters):
        raise ValueError("Reported exports need a valid count and encounter denominator")
    if row.state != "reported" and (row.count is not None or row.encounters is not None):
        raise ValueError("Missing or suppressed exports must omit the count and denominator")
    state = row.state
    if state == "reported" and row.count < profile.minimum_release:
        state = "suppressed"
    issue_time = row.issued_at.astimezone(UTC)
    record = Health(
        kind="health", external_id="temporary", area=profile.area, hazard=profile.hazard,
        observed_at=issue_time, expires_at=issue_time + timedelta(days=profile.validity_days),
        indicator=profile.indicator, case_definition=profile.case_definition, cohort_version=profile.cohort_version,
        export_format=export_format, care_setting=profile.care_setting,
        measure_type=profile.measure_type, survey_context=profile.survey_context,
        reporting_period=row.reporting_period, state=state,
        count=row.count if state == "reported" else None,
        encounters=row.encounters if state == "reported" else None,
        reporting_sites=row.reporting_sites, expected_sites=row.expected_sites,
    )
    optional = {field for field in CLINICAL_PROFILE_FIELDS if getattr(record, field) is None}
    identity = sha256(record.model_dump_json(exclude={"external_id"} | optional).encode()).hexdigest()
    return record.model_copy(update={"external_id": identity})


def _coding(concept):
    codes = [row["code"] for row in concept["coding"]]
    if len(codes) != 1:
        raise ValueError("Each aggregate population must use one agreed code")
    return codes[0]


def fhir_summary(report, profile, reporting_sites, expected_sites):
    if (report.get("resourceType") != "MeasureReport" or report.get("type") != "summary" or
            report.get("status") != "complete" or not profile.fhir_measure or
            report.get("measure") != profile.fhir_measure):
        raise ValueError("Expected a completed summary MeasureReport for the approved measure")
    if {"subject", "evaluatedResource", "contained", "reporter"} & report.keys():
        raise ValueError("Remove subject, reporter, and record-level references at the source")
    group, = report["group"]
    if group.get("stratifier"):
        raise ValueError("Release one unstratified aggregate for the approved area")
    populations = [(_coding(population["code"]), population["count"]) for population in group["population"]]
    counts = dict(populations)
    if len(populations) != 2 or set(counts) != {"numerator", "denominator"}:
        raise ValueError("The approved measure must define one numerator and denominator")
    start = date.fromisoformat(report["period"]["start"])
    end = date.fromisoformat(report["period"]["end"])
    if start.weekday() != 0 or end != start + timedelta(days=6):
        raise ValueError("Report period must use Monday through Sunday as inclusive dates")
    year, week, _ = start.isocalendar()
    row = AggregateRow(
        reporting_period=f"{year}-W{week:02d}", issued_at=report["date"],
        count=counts["numerator"], encounters=counts["denominator"],
        reporting_sites=reporting_sites, expected_sites=expected_sites,
    )
    return normal_record(row, profile, "fhir-measure-report")


def aql_aggregates(result, profile):
    allowed = {"reporting_period", "issued_at", "count", "encounters", "reporting_sites", "expected_sites"}
    columns = [item["name"] for item in result["columns"]]
    if len(columns) != len(allowed) or set(columns) != allowed:
        raise ValueError("Use only the approved aggregate columns; patient fields are forbidden")
    return [
        normal_record(AggregateRow.model_validate(dict(zip(columns, row, strict=True))), profile, "openehr-aql")
        for row in result["rows"]
    ]
