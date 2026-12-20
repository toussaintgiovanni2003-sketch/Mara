"""Structured answers and exercise threshold selection for CHIA Flows."""

from datetime import timedelta
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .models import HazardReportTopic, Key, StrictShape, Weather
from .surveillance import weather_value_plausible

Context = Literal["heat", "rainfall", "air_quality"]
Symptom = Literal["headache", "dizziness", "nausea", "muscle_cramps", "unusual_tiredness",
                  "diarrhea", "vomiting", "fever", "skin_irritation", "cough", "sore_throat",
                  "eye_irritation", "wheezing", "other", "none", "skip"]
QUESTIONNAIRES = {context: f"chia_{context}_test_v3" for context in ("heat", "rainfall", "air_quality")}
HEALTH_QUESTIONNAIRES = {context: f"chia_{context}_v1" for context in QUESTIONNAIRES}
HAZARD_QUESTIONNAIRE = "chia_hazard_v1"
HAZARD_PILOT_QUESTIONNAIRE = "chia_hazard_test_v2"
QUESTIONNAIRE_CONTEXTS = {identifier: context for forms in (QUESTIONNAIRES, HEALTH_QUESTIONNAIRES)
                          for context, identifier in forms.items()}
SYMPTOMS = {
    "heat": {"headache", "dizziness", "nausea", "muscle_cramps", "unusual_tiredness"},
    "rainfall": {"diarrhea", "vomiting", "fever", "skin_irritation"},
    "air_quality": {"cough", "sore_throat", "eye_irritation", "wheezing"},
}
EXPOSURES = {
    "heat": {"under_one_hour", "one_to_three_hours", "three_hours_or_more"},
    "rainfall": {"direct_contact", "nearby"},
    "air_quality": {"outdoors", "indoors"},
}
METRIC_CONTEXT = {"air_temperature_c": "heat", "rainfall_mm": "rainfall", "pm25_ug_m3": "air_quality"}


class SymptomAnswers(StrictShape):
    questionnaire: Literal["chia_heat_test_v3", "chia_rainfall_test_v3", "chia_air_quality_test_v3",
                           "chia_heat_v1", "chia_rainfall_v1", "chia_air_quality_v1"]
    area: Key
    consent: Annotated[bool, Field(strict=True)] | None = None
    alert_seen: Literal["yes", "no", "unsure"]
    exposure: Literal["none", "under_one_hour", "one_to_three_hours", "three_hours_or_more",
                      "outdoors", "indoors", "direct_contact", "nearby", "unsure"]
    symptoms: Annotated[list[Symptom], Field(min_length=1, max_length=8)]
    symptom_onset: Literal["last_24_hours", "earlier", "unsure", "not_applicable", "skip"]
    activity_impact: Literal["no_impact", "slowed", "stopped", "not_applicable", "skip"]

    @property
    def context(self):
        return QUESTIONNAIRE_CONTEXTS[self.questionnaire]

    @model_validator(mode="after")
    def check_answers(self):
        if self.questionnaire in HEALTH_QUESTIONNAIRES.values() and self.consent is not True:
            raise ValueError("The health check-in requires consent")
        if self.exposure not in EXPOSURES[self.context] | {"none", "unsure"}:
            raise ValueError("Unexpected exposure selection for this questionnaire")
        selected = set(self.symptoms)
        if len(selected) != len(self.symptoms) or not selected <= SYMPTOMS[self.context] | {"other", "none", "skip"}:
            raise ValueError("Unexpected symptom selection for this questionnaire")
        if selected & {"none", "skip"} and (len(selected) != 1 or
                self.symptom_onset not in {"not_applicable", "skip"} or
                self.activity_impact not in {"not_applicable", "skip"}):
            raise ValueError("No symptoms and prefer not to answer are exclusive")
        return self


class HazardAnswers(StrictShape):
    questionnaire: Literal["chia_hazard_v1", "chia_hazard_test_v2"]
    area: Key
    site_type: Literal["road", "drain", "school", "clinic", "other"]
    issue: HazardReportTopic
    observed_when: Literal["just_now", "earlier_today", "yesterday", "unsure"]
    photos: Annotated[list[dict], Field(max_length=1)] = Field(default_factory=list)


class ActivationRule(StrictShape):
    mode: Literal["exercise", "health"] = "exercise"
    source: Key
    area: Key
    metric: Literal["air_temperature_c", "rainfall_mm", "pm25_ug_m3"]
    report_type: Literal["forecast", "observation"]
    threshold: Annotated[float, Field(allow_inf_nan=False)]
    window_minutes: Annotated[int, Field(ge=1, le=1440)] | None = None
    max_age_minutes: Annotated[int, Field(ge=5, le=1440)] = 180

    @model_validator(mode="after")
    def check_window(self):
        if (self.metric == "air_temperature_c") != (self.window_minutes is None):
            raise ValueError("Rainfall and PM2.5 require an exact reporting window")
        return self

    def match(self, rows, stamp):
        deadline = stamp + timedelta(minutes=self.max_age_minutes)
        oldest = stamp - timedelta(minutes=self.max_age_minutes)
        candidates = []
        for row in rows:
            if row["source"] != self.source or row["area"] != self.area:
                continue
            record = Weather.model_validate(row["payload"])
            if (record.metric, record.report_type, record.accumulation_minutes) != (
                self.metric, self.report_type, self.window_minutes,
            ):
                continue
            if (oldest <= record.valid_at <= deadline and oldest <= record.observed_at <= stamp
                    and stamp < record.expires_at):
                candidates.append((record, row))
        if not candidates:
            return None
        latest = max(record.observed_at for record, _ in candidates)
        current = sorted(((record, row) for record, row in candidates if record.observed_at == latest),
                         key=lambda pair: pair[0].valid_at)
        # A later unverified revision or conflicting duplicate must not activate a survey.
        if any(row["decision"] != "verified" or not weather_value_plausible(
            record.metric, record.value, record.accumulation_minutes
        ) for record, row in current):
            return None
        values = {}
        for record, _ in current:
            if record.valid_at in values and values[record.valid_at] != record.value:
                return None
            values[record.valid_at] = record.value
        for record, row in current:
            if record.value >= self.threshold:
                context = METRIC_CONTEXT[self.metric]
                forms = HEALTH_QUESTIONNAIRES if self.mode == "health" else QUESTIONNAIRES
                return {"state": "ready_for_review", "questionnaire": forms[context], "mode": self.mode,
                        "area": self.area, "metric": self.metric, "window_minutes": self.window_minutes,
                        "value": record.value, "threshold": self.threshold, "evidence_id": row["id"]}
        return None
