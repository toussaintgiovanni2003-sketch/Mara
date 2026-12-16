from datetime import UTC, datetime, timedelta

import pytest

from mara.hub.health_exports import AggregateProfile, aql_aggregates, fhir_summary
from mara.hub.surveillance import SyndromeRule, calibration_pairs, quality_report, screen

STAMP = datetime(2026, 1, 12, 12, tzinfo=UTC)
PROFILE = AggregateProfile(area="example-district", indicator="fictional-fever",
                           case_definition="exercise-v1", cohort_version="cohort-v1",
                           hazard="other", fhir_measure="https://example.invalid/Measure/example")
RULE = SyndromeRule(
    version="exercise-v1", source="health-example", area=PROFILE.area, indicator=PROFILE.indicator,
    case_definition=PROFILE.case_definition, cohort_version=PROFILE.cohort_version,
    baseline_weeks=3, min_coverage=0.8, min_rate_per_1000=30, baseline_ratio=1.5,
)


def health_rows():
    rows = []
    for offset, count in enumerate((50, 20, 22, 18)):
        issue = STAMP - timedelta(weeks=offset, hours=2)
        year, week, _ = (issue - timedelta(weeks=1)).isocalendar()
        rows.append({
            "id": f"record-{offset}", "source": RULE.source, "decision": "verified",
            "kind": "health", "area": RULE.area, "expires_at": (issue + timedelta(days=2)).isoformat(),
            "payload": {
                "indicator": RULE.indicator, "case_definition": RULE.case_definition,
                "cohort_version": RULE.cohort_version, "reporting_period": f"{year}-W{week:02d}",
                "observed_at": issue.isoformat(), "state": "reported",
                "count": count, "encounters": 1000, "reporting_sites": 4, "expected_sites": 5,
            },
        })
    return rows


def test_threshold_uses_verified_closed_weeks_and_median():
    rows = health_rows()
    result = screen(RULE, rows, STAMP)
    assert result["state"] == "review_signal"
    assert result["baseline_per_1000"] == 20
    assert result["threshold_per_1000"] == 30
    assert result["rate_per_1000"] == 50
    assert result["evidence_ids"] == [row["id"] for row in rows]


@pytest.mark.parametrize("problem, reason", [
    ("duplicate", "conflicting_period_versions"), ("low_coverage", "unverified_suppressed_or_incomplete_period"),
    ("suppression", "unverified_suppressed_or_incomplete_period"), ("expired", "current_period_expired"),
    ("wrong_cohort", "missing_period"), ("pending", "unverified_suppressed_or_incomplete_period"),
])
def test_threshold_withholds_when_data_quality_is_insufficient(problem, reason):
    rows = health_rows()
    if problem == "duplicate":
        rows.append(rows[0] | {"id": "second-version"})
    elif problem == "low_coverage":
        rows[0]["payload"]["reporting_sites"] = 2
    elif problem == "suppression":
        rows[0]["payload"].update(count=None, encounters=None, state="suppressed")
    elif problem == "expired":
        rows[0]["expires_at"] = STAMP.isoformat()
    elif problem == "wrong_cohort":
        rows[2]["payload"]["cohort_version"] = "new-cohort"
    elif problem == "pending":
        rows[0]["decision"] = "pending"
    assert screen(RULE, rows, STAMP)["reason"] == reason


def weather(identity, source, value, interval=60):
    return {
        "id": identity, "source": source, "area": RULE.area, "kind": "weather", "decision": "verified",
        "expires_at": (STAMP + timedelta(hours=2)).isoformat(),
        "payload": {
            "metric": "rainfall_mm", "valid_at": STAMP.isoformat(),
            "observed_at": (STAMP - timedelta(hours=1)).isoformat(),
            "report_type": "forecast", "value": value, "accumulation_minutes": interval,
        },
    }


def test_weather_quality_compares_only_matching_forecast_windows_and_flags_revisions():
    base = weather("first", "weather-a", 5)
    comparable = weather("second", "weather-b", 20)
    different_window = weather("third", "weather-c", 25, 360)
    issues = quality_report([base, comparable, different_window], STAMP)
    assert len(issues) == 1
    assert issues[0]["issues"] == ["comparable_weather_feeds_disagree"]
    assert issues[0]["evidence_ids"] == ["first", "second"]

    revision = weather("revision", "weather-a", 19)
    issues = quality_report([base, revision, comparable], STAMP)
    assert [item["issues"] for item in issues] == [["conflicting_weather_revisions"]]


def test_fhir_summary_suppresses_small_counts_and_disallows_patient_reference():
    report = {
        "resourceType": "MeasureReport", "type": "summary", "status": "complete",
        "measure": PROFILE.fhir_measure, "date": "2026-01-12T10:00:00Z",
        "period": {"start": "2026-01-05", "end": "2026-01-11"},
        "group": [{"population": [
            {"code": {"coding": [{"code": "numerator"}]}, "count": 3},
            {"code": {"coding": [{"code": "denominator"}]}, "count": 100},
        ]}],
    }
    result = fhir_summary(report, PROFILE, reporting_sites=4, expected_sites=5)
    assert result.state == "suppressed" and result.count is None and result.encounters is None
    assert result.reporting_period == "2026-W02"
    assert result.export_format == "fhir-measure-report"
    with pytest.raises(ValueError, match="record-level references"):
        fhir_summary(report | {"subject": {"reference": "Patient/fixture"}}, PROFILE, 4, 5)


def test_openehr_aql_accepts_exact_aggregate_columns():
    data = {
        "columns": [{"name": field} for field in (
            "reporting_period", "issued_at", "count", "encounters", "reporting_sites", "expected_sites",
        )],
        "rows": [["2026-W02", "2026-01-12T10:00:00Z", 24, 300, 4, 5]],
    }
    record, = aql_aggregates(data, PROFILE)
    assert record.export_format == "openehr-aql"
    assert record.cohort_version == RULE.cohort_version
    assert record.count == 24
    with pytest.raises(ValueError, match="patient fields"):
        aql_aggregates(data | {"columns": [*data["columns"], {"name": "ehr_id"}]}, PROFILE)


def test_calibration_uses_latest_compatible_pre_event_forecast():
    earlier = weather("earlier", "weather-a", 5)
    later = weather("later", "weather-a", 12)
    later["payload"]["observed_at"] = (STAMP - timedelta(minutes=30)).isoformat()
    gauge = weather("gauge", "station", 8)
    gauge["payload"].update(report_type="observation", observed_at=STAMP.isoformat())
    wrong_window = weather("other-window", "station", 9, interval=180)
    wrong_window["payload"]["report_type"] = "observation"
    records = [earlier, later, gauge, wrong_window]
    pair, = calibration_pairs(records, quality_report(records, STAMP))
    assert pair["forecast_minus_observation"] == 4
    assert pair["evidence_ids"] == ["later", "gauge"]
    later["decision"] = "pending"
    assert calibration_pairs(records, quality_report(records, STAMP)) == []
    later["decision"] = "verified"
    gauge["area"] = "different-area"
    assert calibration_pairs(records, quality_report(records, STAMP)) == []
