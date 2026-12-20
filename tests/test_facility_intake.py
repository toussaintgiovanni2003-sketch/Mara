from copy import deepcopy
from datetime import UTC, datetime

import pytest

from mara.hub.facility_intake import FacilityUpload, FacilityUploadProfile, normalize_facility_upload

NOW = datetime(2026, 12, 14, 13, 30, tzinfo=UTC)


@pytest.fixture
def profile():
    return FacilityUploadProfile.model_validate({
        "source": "hospital-exercise",
        "profile": {
            "area": "example-district",
            "indicator": "fictional-heat-encounters",
            "case_definition": "exercise-v1",
            "cohort_version": "hospital-cohort-v1",
            "hazard": "heat",
            "fhir_measure": "https://example.invalid/Measure/heat-encounters",
            "care_setting": "hospital",
            "measure_type": "emergency_visits",
            "survey_context": "heat",
            "minimum_release": 12,
        },
    })


@pytest.fixture
def payload(profile):
    return {
        "profile": "hospital-heat",
        "reporting_sites": 4,
        "expected_sites": 5,
        "report": {
            "resourceType": "MeasureReport",
            "status": "complete",
            "type": "summary",
            "measure": profile.profile.fhir_measure,
            "date": "2026-12-14T13:00:00Z",
            "period": {"start": "2026-12-07", "end": "2026-12-13"},
            "group": [{"population": [
                {"code": {"coding": [{"code": "numerator"}]}, "count": 18},
                {"code": {"coding": [{"code": "denominator"}]}, "count": 120},
            ]}],
        },
    }


def test_facility_upload_projects_the_configured_aggregate_and_replays(profile, payload):
    record = normalize_facility_upload(FacilityUpload.model_validate(payload), profile, now=NOW)
    assert (record.count, record.encounters, record.reporting_sites, record.expected_sites) == (18, 120, 4, 5)
    assert (record.area, record.care_setting, record.measure_type, record.survey_context) == (
        "example-district", "hospital", "emergency_visits", "heat",
    )
    assert record.reporting_period == "2026-W50" and record.export_format == "fhir-measure-report"
    payload["report"]["date"] = "2026-12-14T09:00:00-04:00"
    payload["report"]["group"][0]["population"].reverse()
    retry = normalize_facility_upload(FacilityUpload.model_validate(payload), profile, now=NOW)
    assert retry == record


def test_facility_upload_suppresses_counts_before_release_and_hash(profile, payload):
    population = payload["report"]["group"][0]["population"]
    population[0]["count"] = 11
    record = normalize_facility_upload(FacilityUpload.model_validate(payload), profile, now=NOW)
    assert record.state == "suppressed" and record.count is None and record.encounters is None
    population[0]["count"] = 10
    population[1]["count"] = 110
    assert normalize_facility_upload(FacilityUpload.model_validate(payload), profile, now=NOW) == record


@pytest.mark.parametrize("path, field, value", [
    ((), "source", "unapproved-source"),
    ((), "reporting_sites", True),
    ((), "reporting_sites", 6),
    (("report",), "subject", {"reference": "Patient/exercise"}),
    (("report",), "text", {"div": "Untrusted narrative"}),
    (("report", "group", 0), "stratifier", []),
    (("report", "group", 0, "population", 0), "count", 18.0),
    (("report", "group", 0, "population", 0, "code", "coding", 0), "extension", [{"valueString": "exercise"}]),
])
def test_facility_upload_rejects_unknown_fields_and_wrong_types(payload, path, field, value):
    obj = payload
    for step in path:
        obj = obj[step]
    obj[field] = value
    with pytest.raises(ValueError):
        FacilityUpload.model_validate(payload)


@pytest.mark.parametrize("field, value", [
    ("measure", "https://example.invalid/Measure/unapproved"),
    ("date", "2026-12-14T14:00:00Z"),
    ("date", "2026-12-13T22:00:00Z"),
    ("period", {"start": "2026-12-07", "end": "2026-12-12"}),
])
def test_facility_upload_requires_the_approved_measure_and_closed_week(profile, payload, field, value):
    payload["report"][field] = value
    with pytest.raises(ValueError):
        normalize_facility_upload(FacilityUpload.model_validate(payload), profile, now=NOW)


def test_facility_configuration_requires_clinical_classification(profile):
    config = profile.model_dump(mode="json")
    invalid = deepcopy(config)
    del invalid["profile"]["care_setting"]
    with pytest.raises(ValueError):
        FacilityUploadProfile.model_validate(invalid)
    invalid = deepcopy(config)
    invalid["profile"]["measure_type"] = "immunizations"
    with pytest.raises(ValueError):
        FacilityUploadProfile.model_validate(invalid)
