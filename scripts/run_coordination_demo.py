#!/usr/bin/env python3
"""Run the MaRa coordination hub on localhost with a fresh synthetic database."""

import argparse
import os
import signal
import sys
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "coordination"
# Support direct use as python scripts/run_coordination_demo.py.
sys.path.insert(0, str(ROOT))

import uvicorn
from pydantic import TypeAdapter

from mara.hub.api import Config, MapArea, Source, create_app
from mara.hub.chia_flows import HEALTH_QUESTIONNAIRES, SymptomAnswers
from mara.hub.database import HubStore
from mara.hub.models import Health, Procedure, Weather
from mara.hub.planner import plan, retrieve
from mara.hub.privacy import VERSION, aliases, minimize
from mara.hub.vulnerability import ResidentConfig, ResidentReport

DEMO_AREA = "example-district"
RESIDENT_SOURCE = "resident-demo"


def demo_configuration():
    config = Config.model_validate_json((EXAMPLES / "config.json").read_bytes())
    config.procedure_file = EXAMPLES / "procedures.json"
    config.model = None
    config.whatsapp = None
    config.privacy_model_enabled = False

    areas = {identity: area.label for identity, area in config.public_climate.areas.items()}
    config.sources[RESIDENT_SOURCE] = Source(
        kind="community", token_env="MARA_DEMO_RESIDENT_TOKEN", allowed_areas=list(areas),
    )
    config.resident = ResidentConfig(
        areas=areas, report_source=RESIDENT_SOURCE, photo_location_enabled=find_spec("PIL") is not None,
    )
    for identity, area in config.public_climate.areas.items():
        if area.vulnerability:
            area.vulnerability.as_of = datetime.now(UTC).date()
        if identity not in config.map_areas:
            config.map_areas[identity] = MapArea(
                label=identity, latitude=area.latitude, longitude=area.longitude,
            )
    return config


def make_credentials(config):
    names = [config.privacy_key_env, config.reviewer_token_env]
    names.extend(account.token_env for account in config.reviewers.values())
    names.extend(source.token_env for source in config.sources.values())
    return {name: token_urlsafe(36) for name in names}


def seed_weather(store, stamp, reviewer):
    validity = stamp - timedelta(minutes=20)
    items = [
        ("rain-archive", "rainfall_mm", 24.5, "flood", 1440, "historical_estimate",
         validity - timedelta(days=7), validity - timedelta(days=7), validity - timedelta(days=6)),
        ("rain-forecast", "rainfall_mm", 32.0, "flood", 60, "forecast",
         validity - timedelta(hours=2), validity, stamp + timedelta(hours=1)),
        ("rain-gauge", "rainfall_mm", 27.0, "flood", 60, "observation",
         validity, validity, stamp + timedelta(hours=1)),
        ("heat-forecast", "air_temperature_c", 33.5, "heat", None, "forecast",
         stamp - timedelta(minutes=20), stamp + timedelta(hours=1), stamp + timedelta(hours=3)),
        ("air-forecast", "pm25_ug_m3", 16.0, "other", 1440, "forecast",
         stamp - timedelta(minutes=20), stamp + timedelta(hours=1), stamp + timedelta(hours=3)),
    ]
    for identity, metric, value, hazard, interval, report, issue, valid, expiry in items:
        row, _ = store.ingest("weather-example", Weather(
            external_id=identity, area=DEMO_AREA, hazard=hazard, observed_at=issue, expires_at=expiry,
            kind="weather", metric=metric, value=value, valid_at=valid, report_type=report,
            accumulation_minutes=interval,
        ))
        store.review("evidence", row["id"], "verified", "Fictional source reviewed in the exercise.", reviewer, "weather")


def seed_health(store, stamp, reviewer):
    monday = (stamp - timedelta(days=stamp.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    for index, count in enumerate((42, 18, 21, 16, 20)):
        issue = monday - timedelta(weeks=index)
        week = (issue - timedelta(weeks=1)).strftime("%G-W%V")
        row, _ = store.ingest("health-example", Health(
            external_id=f"demo-health-{week}", area=DEMO_AREA, hazard="other", observed_at=issue,
            expires_at=issue + timedelta(days=14), kind="health", indicator="fictional-fever",
            case_definition="exercise-v1", cohort_version="clinic-cohort-v1", reporting_period=week,
            state="reported", count=count, encounters=600, reporting_sites=5, expected_sites=5,
            care_setting="health_center", measure_type="symptom_encounters", survey_context="rainfall",
        ))
        store.review("evidence", row["id"], "verified", "Fictional facility totals reviewed.", reviewer, "health")

    # A previous closed week is always available after the reporting delay.
    for index in range(24):
        has_symptom = index < 12
        answers = SymptomAnswers(
            questionnaire=HEALTH_QUESTIONNAIRES["rainfall"], area=DEMO_AREA, consent=True,
            alert_seen="yes", exposure="nearby", symptoms=["skin_irritation"] if has_symptom else ["none"],
            symptom_onset="last_24_hours" if has_symptom else "not_applicable",
            activity_impact="slowed" if has_symptom else "not_applicable",
        )
        store.add_chia_checkin(f"demo-survey-{index}", monday - timedelta(days=8), answers)


def seed_community(store, stamp, reviewer, privacy_key):
    for area, topic in (
        (DEMO_AREA, "flooding"),
        (DEMO_AREA, "drainage"),
        ("west-exercise", "wildfire"),
        ("example-tobago", "water_service_disruption"),
    ):
        report = ResidentReport(id=uuid4(), area=area, topic=topic).evidence(stamp)
        identity, digest = aliases(privacy_key, RESIDENT_SOURCE, report)
        minimized, flags = minimize(report, identity)
        row, _ = store.ingest(RESIDENT_SOURCE, minimized, privacy={
            "version": VERSION, "flags": flags, "mode": "rules", "channel": "web",
        }, input_digest=digest)
        if topic == "flooding":
            store.review("evidence", row["id"], "verified", "Fictional flood observation reviewed.", reviewer, "community")


def seed_demo(store, config, credentials):
    stamp = datetime.now(UTC)
    seed_weather(store, stamp, config.reviewer)
    seed_health(store, stamp, config.reviewer)
    seed_community(store, stamp, config.reviewer, credentials[config.privacy_key_env])
    evidence = store.verified(DEMO_AREA, "flood", stamp)
    procedures = TypeAdapter(list[Procedure]).validate_json(config.procedure_file.read_bytes())
    selected = retrieve(procedures, config.jurisdiction, "flood", evidence, stamp)
    suggestions, method, references = plan(None, evidence, selected, [])
    store.add_brief({
        "area": DEMO_AREA, "hazard": "flood", "created_from": stamp.isoformat(), "method": method,
        "evidence": evidence, "procedures": references, "suggestions": suggestions, "options": [],
        "weather_quality": [], "terrain_context": config.terrain_context.area_payload(DEMO_AREA),
    })


def show_urls_and_accounts(port, config, credentials, seed):
    origin = f"http://127.0.0.1:{port}"
    print(f"MaRa synthetic demo: {origin}", flush=True)
    print(f"Resident portal: {origin}/resident", flush=True)
    if not seed:
        print("Starting with an empty exercise database.", flush=True)
    if sys.stdout.isatty():
        print("Reviewer usernames and passwords for this run:", flush=True)
        for username, name in [(config.reviewer, config.reviewer_token_env),
                               *((username, account.token_env) for username, account in config.reviewers.items())]:
            print(f"  {username}  {credentials[name]}", flush=True)
    else:
        print("Run this command in a local terminal to see the temporary reviewer passwords.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=3000, help="localhost port (default: 3000)")
    parser.add_argument("--seed", action=argparse.BooleanOptionalAction, default=True,
                        help="include fictional exercise records (default: enabled)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    config = demo_configuration()
    credentials = make_credentials(config)
    os.environ.update(credentials)
    with TemporaryDirectory(prefix="mara-coordination-demo-") as directory:
        database = Path(directory) / "coordination.sqlite3"
        if args.seed:
            store = HubStore(database)
            store.initialize()
            seed_demo(store, config, credentials)
        show_urls_and_accounts(args.port, config, credentials, args.seed)
        # Uvicorn replays captured signals after shutting down. Let SIGTERM
        # unwind the temporary directory just as a terminal interrupt does.
        previous_handler = signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            uvicorn.run(create_app(config, database), host="127.0.0.1", port=args.port, access_log=False)
        finally:
            signal.signal(signal.SIGTERM, previous_handler)


if __name__ == "__main__":
    main()
