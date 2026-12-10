"""Offline, exercise-only report classification and playbook drafting."""

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from .classifier import classify
from .models import Status

Category = Literal["check_in", "supplies", "shelter", "transport", "health", "communications", "review"]
Channel = Literal["paper", "voice", "lora-simulated", "local-app"]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,40}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ExerciseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SiteReport(ExerciseModel):
    id: Identifier
    site: Identifier
    observed_at: AwareDatetime
    channel: Channel
    status: Status
    text: ShortText


class Exercise(ExerciseModel):
    mode: Literal["exercise"]
    as_of: AwareDatetime
    expected_sites: Annotated[list[Identifier], Field(max_length=100)] = Field(default_factory=list)
    reports: Annotated[list[SiteReport], Field(max_length=200)]


class Rule(ExerciseModel):
    role: ShortText
    checklist: Annotated[list[ShortText], Field(min_length=1, max_length=8)]


class Playbook(ExerciseModel):
    mode: Literal["exercise"]
    version: Identifier
    stale_minutes: Annotated[int, Field(ge=1, le=1440)]
    rules: dict[Category, Rule]


class Draft(ExerciseModel):
    report_id: Identifier
    site: Identifier
    channel: Channel
    status: Status
    evidence: str
    source_reports: list[SiteReport]
    observed_at: datetime
    category: Category
    suggested_category: Category | None
    classification_method: str
    flags: list[str]
    playbook_version: Identifier
    suggested_role: str
    checklist: list[str]
    state: Literal["human_review_required"] = "human_review_required"


COMMUNICATIONS = re.compile(r"\b(radio|repeater|network|signal|connectivity)\b", re.IGNORECASE)
ACCESS = re.compile(r"\b(road|bridge|route)\b.{0,24}\b(blocked|closed|impassable)\b", re.IGNORECASE)
SHELTER = re.compile(r"\b(shelter|centre|center)\b.{0,24}\b(full|capacity|beds|spaces)\b", re.IGNORECASE)


def _category(message: str) -> tuple[Category, str]:
    matched = [
        category for category, pattern in (
            ("communications", COMMUNICATIONS), ("transport", ACCESS), ("shelter", SHELTER),
        ) if pattern.search(message)
    ]
    if len(matched) > 1:
        return "review", "multiple_operational_signals"
    if matched:
        return matched[0], "structured_keyword_rule"
    result = classify(message)
    if result is None:
        return "review", "model_abstained"
    return result.category, result.model_version


def draft_exercise(exercise: Exercise, playbook: Playbook) -> list[Draft]:
    groups: dict[str, list[SiteReport]] = defaultdict(list)
    for report in exercise.reports:
        groups[report.id].append(report)

    drafts = []
    for reports in groups.values():
        report = reports[0]
        # A transport can change across retries while the original report remains identical.
        variants = {item.model_dump_json(exclude={"channel"}) for item in reports}
        flags = []
        if len(variants) > 1:
            flags.append("conflicting_report_id")
        if len(variants) == 1 and len(reports) > 1:
            flags.append("duplicate_ignored")
        if report.observed_at > exercise.as_of:
            flags.append("observation_in_future")
        if exercise.as_of - report.observed_at > timedelta(minutes=playbook.stale_minutes):
            flags.append("stale_observation")

        category, method = _category(report.text)
        if any(flag != "duplicate_ignored" for flag in flags):
            category, method = "review", "evidence_requires_verification"
        rule = playbook.rules.get(category)
        if rule is None:
            raise ValueError(f"Exercise playbook has no rule for {category}")
        checklist = list(rule.checklist)
        if any(item.status == Status.SOS for item in reports):
            flags.append("operator_attention")
            checklist.insert(0, "Ask the exercise supervisor to review the reported SOS immediately.")
        evidence = " | ".join(dict.fromkeys(item.text for item in reports))
        drafts.append(Draft(
            report_id=report.id, site=report.site, channel=report.channel, status=report.status,
            evidence=evidence, source_reports=reports, observed_at=report.observed_at, category=category,
            suggested_category=None if category == "review" else category,
            classification_method=method, flags=flags, playbook_version=playbook.version,
            suggested_role=rule.role, checklist=checklist,
        ))
    return drafts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--playbook", type=Path, required=True)
    parser.add_argument("--format", choices=("json", "html"), default="json")
    args = parser.parse_args()
    exercise = Exercise.model_validate_json(args.reports.read_bytes())
    playbook = Playbook.model_validate_json(args.playbook.read_bytes())
    drafts = draft_exercise(exercise, playbook)
    if args.format == "html":
        from .community_dashboard import render_dashboard

        print(render_dashboard(exercise, drafts))
    else:
        print(json.dumps([draft.model_dump(mode="json") for draft in drafts], indent=2))


if __name__ == "__main__":
    main()
