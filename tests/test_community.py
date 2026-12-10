from pathlib import Path

import pytest
from pydantic import ValidationError

from mara.community import Exercise, Playbook, SiteReport, draft_exercise
from mara.models import Status

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def drill():
    exercise = Exercise.model_validate_json((EXAMPLES / "community-exercise.json").read_bytes())
    playbook = Playbook.model_validate_json((EXAMPLES / "community-playbook.json").read_bytes())
    return exercise, playbook


def test_exercise_retains_sources_and_routes_drafts_for_review(drill):
    exercise, playbook = drill
    result = draft_exercise(exercise, playbook)
    assert len(exercise.reports) == 7
    assert [draft.category for draft in result] == [
        "supplies", "shelter", "transport", "communications", "review", "review"
    ]
    assert all(draft.state == "human_review_required" for draft in result)
    assert all(draft.playbook_version == playbook.version for draft in result)
    assert result[0].flags == ["duplicate_ignored"]
    assert result[0].classification_method == "mara-synthetic-nb-v1"
    assert [source.channel for source in result[0].source_reports] == ["lora-simulated", "voice"]
    assert result[4].flags == ["stale_observation"]
    assert result[5].status == "sos"
    assert result[5].flags == ["operator_attention"]


def test_changed_retry_preserves_both_sources_and_blocks_routing(drill):
    exercise, playbook = drill
    first = exercise.reports[0]
    changed = first.model_copy(update={"text": "The shelter is full.", "channel": "voice", "status": Status.SOS})
    result, = draft_exercise(exercise.model_copy(update={"reports": [first, changed]}), playbook)
    assert result.category == "review"
    assert result.suggested_category is None
    assert result.source_reports == [first, changed]
    assert result.flags == ["conflicting_report_id", "operator_attention"]


def test_future_timestamp_requires_review(drill):
    exercise, playbook = drill
    report = exercise.reports[2]
    earlier_exercise = exercise.model_copy(update={"reports": [report], "as_of": exercise.reports[0].observed_at})
    result, = draft_exercise(earlier_exercise, playbook)
    assert result.category == "review"
    assert result.flags == ["observation_in_future"]


def test_rejects_nonexercise_mode_and_naive_timestamps(drill):
    exercise, _ = drill
    with pytest.raises(ValidationError):
        Exercise.model_validate(exercise.model_dump() | {"mode": "live"})
    report = exercise.reports[0].model_dump() | {"observed_at": "2026-09-17T10:05:00"}
    with pytest.raises(ValidationError):
        SiteReport.model_validate(report)
