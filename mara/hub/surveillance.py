"""Deterministic data quality and exercise-only screening over retained surveillance aggregates."""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
import re
from statistics import median
from typing import Annotated

from pydantic import Field

from .models import CareSetting, ClinicalMeasure, Key, StrictShape


class SyndromeRule(StrictShape):
    version: Key
    source: Key
    area: Key
    indicator: Key
    case_definition: Key
    cohort_version: Key
    care_setting: CareSetting | None = None
    measure_type: ClinicalMeasure | None = None
    baseline_weeks: Annotated[int, Field(ge=3, le=12)]
    min_coverage: Annotated[float, Field(gt=0, le=1)]
    min_rate_per_1000: Annotated[float, Field(gt=0, le=1000)]
    baseline_ratio: Annotated[float, Field(gt=1, le=10)]


def week_start(value):
    if not re.fullmatch(r"\d{4}-W\d{2}", value):
        return None
    year, week = value.split("-W")
    try:
        return date.fromisocalendar(int(year), int(week), 1)
    except ValueError:
        return None


def weather_value_plausible(metric, value, interval):
    if metric == "air_temperature_c":
        return -40 <= value <= 65
    if metric == "rainfall_mm" and interval == 60:
        return 0 <= value <= 500
    return True


def quality_report(rows, stamp):
    issues = []
    comparison = defaultdict(list)
    for row in rows:
        data = row["payload"]
        codes = []
        observed = datetime.fromisoformat(data["observed_at"])
        if observed > stamp:
            codes.append("future_source_timestamp")
        if datetime.fromisoformat(row["expires_at"]) <= stamp:
            codes.append("record_expired")
        if row["kind"] == "weather":
            if data["metric"] == "rainfall_mm" and not data.get("accumulation_minutes"):
                codes.append("rainfall_interval_unknown")
            if not weather_value_plausible(data["metric"], data["value"], data.get("accumulation_minutes")):
                codes.append("outside_exercise_plausibility_band")
            if not codes:
                key = (row["area"], data["metric"], data["report_type"],
                       datetime.fromisoformat(data["valid_at"]).astimezone(UTC), data.get("accumulation_minutes"))
                comparison[key].append(row)
        else:
            if week_start(data["reporting_period"]) is None:
                codes.append("invalid_iso_reporting_week")
            if data["state"] != "reported":
                codes.append("count_" + data["state"])
            elif data.get("encounters") is None:
                codes.append("encounter_denominator_missing")
            if data.get("expected_sites") is None:
                codes.append("coverage_unknown")
            if data.get("cohort_version") is None:
                codes.append("cohort_version_missing")
        if codes:
            issues.append({"area": row["area"], "source": row["source"], "evidence_ids": [row["id"]], "issues": codes})

    for (area, metric, _, _, interval), records in comparison.items():
        # Check revisions separately from provider disagreement.
        by_source = defaultdict(list)
        for row in records:
            by_source[row["source"]].append(row)
        current = []
        for source, group in by_source.items():
            latest = max(datetime.fromisoformat(item["payload"]["observed_at"]) for item in group)
            revisions = [item for item in group if datetime.fromisoformat(item["payload"]["observed_at"]) == latest]
            if len({item["payload"]["value"] for item in revisions}) > 1:
                issues.append({"area": area, "source": source, "evidence_ids": [item["id"] for item in revisions],
                               "issues": ["conflicting_weather_revisions"]})
                continue
            current.append(revisions[0])
        if len(current) < 2:
            continue
        tolerance = 3 if metric == "air_temperature_c" else 10 if metric == "rainfall_mm" and interval == 60 else None
        values = [row["payload"]["value"] for row in current]
        if tolerance is not None and max(values) - min(values) > tolerance:
            issues.append({
                "area": area, "source": "cross-feed", "evidence_ids": [row["id"] for row in current],
                "issues": ["comparable_weather_feeds_disagree"], "range": [min(values), max(values)],
                "exercise_tolerance": tolerance, "metric": metric,
            })
    return issues


def screen(rule: SyndromeRule, rows, stamp):
    cohorts = defaultdict(list)
    for row in rows:
        data = row["payload"]
        if (row["source"], row["area"], data["indicator"], data["case_definition"], data.get("cohort_version")) != (
            rule.source, rule.area, rule.indicator, rule.case_definition, rule.cohort_version,
        ):
            continue
        if (rule.care_setting is not None and data.get("care_setting") != rule.care_setting
                or (data.get("measure_type") or "symptom_encounters") !=
                    (rule.measure_type or "symptom_encounters")):
            continue
        week = week_start(data["reporting_period"])
        if week:
            cohorts[week].append(row)

    today = stamp.astimezone(UTC).date()
    open_week = today - timedelta(days=today.weekday())
    current_week = open_week - timedelta(weeks=1)
    intervals = [current_week - timedelta(weeks=offset) for offset in range(rule.baseline_weeks + 1)]
    year, week, _ = current_week.isocalendar()
    result = {
        "source": rule.source, "area": rule.area, "indicator": rule.indicator,
        "case_definition": rule.case_definition, "cohort_version": rule.cohort_version, "rule_version": rule.version,
        "reporting_period": f"{year}-W{week:02d}", "state": "insufficient_data", "evidence_ids": [],
        "criteria": rule.model_dump(exclude={"source", "area", "indicator", "case_definition", "cohort_version", "version"}),
    }
    rates = []
    for interval in intervals:
        records = cohorts.get(interval, [])
        if len(records) != 1:
            result["reason"] = "missing_period" if not records else "conflicting_period_versions"
            result["evidence_ids"].extend(row["id"] for row in records)
            return result
        record, = records
        result["evidence_ids"].append(record["id"])
        data = record["payload"]
        observed = datetime.fromisoformat(data["observed_at"])
        if observed > stamp or observed.astimezone(UTC).date() < interval + timedelta(weeks=1):
            result["reason"] = "aggregate_issue_time_outside_closed_period"
            return result
        if interval == current_week and datetime.fromisoformat(record["expires_at"]) <= stamp:
            result["reason"] = "current_period_expired"
            return result
        if (record["decision"] != "verified" or data["state"] != "reported" or data.get("encounters") is None or
            data.get("expected_sites") is None or data["reporting_sites"] / data["expected_sites"] < rule.min_coverage):
            result["reason"] = "unverified_suppressed_or_incomplete_period"
            return result
        rates.append(1000 * data["count"] / data["encounters"])

    baseline = median(rates[1:])
    threshold = max(rule.min_rate_per_1000, baseline * rule.baseline_ratio)
    result.update(
        state="review_signal" if rates[0] >= threshold else "below_exercise_threshold",
        rate_per_1000=round(rates[0], 2), baseline_per_1000=round(baseline, 2),
        threshold_per_1000=round(threshold, 2),
    )
    return result


def calibration_pairs(rows, issues):
    """Expose compatible, verified forecast/observation pairs for manual calibration."""
    flagged = {identity for issue in issues for identity in issue["evidence_ids"]}
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        data = row["payload"]
        report_type = data["report_type"]
        if report_type not in {"forecast", "observation"}:
            continue
        valid_at = datetime.fromisoformat(data["valid_at"]).astimezone(UTC)
        if report_type == "forecast" and datetime.fromisoformat(data["observed_at"]) >= valid_at:
            continue
        key = (row["area"], data["metric"], valid_at, data.get("accumulation_minutes"))
        groups[key][report_type].append(row)

    def latest_verified(candidates):
        if len({row["source"] for row in candidates}) != 1:
            return None
        latest = max(datetime.fromisoformat(row["payload"]["observed_at"]) for row in candidates)
        current = [row for row in candidates if datetime.fromisoformat(row["payload"]["observed_at"]) == latest]
        if any(row["decision"] != "verified" or row["id"] in flagged for row in current):
            return None
        if len({row["payload"]["value"] for row in current}) != 1:
            return None
        return min(current, key=lambda row: row["id"])

    pairs = []
    for (_, metric, valid_at, interval), group in sorted(groups.items(), key=lambda item: item[0][2], reverse=True):
        forecast = latest_verified(group["forecast"])
        observation = latest_verified(group["observation"])
        if forecast is None or observation is None:
            continue
        forecast_value, observed_value = (row["payload"]["value"] for row in (forecast, observation))
        pairs.append({"metric": metric, "valid_at": valid_at.isoformat(), "accumulation_minutes": interval,
                      "forecast": forecast_value, "observation": observed_value,
                      "forecast_minus_observation": round(forecast_value - observed_value, 3),
                      "evidence_ids": [forecast["id"], observation["id"]]})
    return pairs
