"""Operator-run input adapters for Open-Meteo and approved normalized JSON feeds."""

import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener

from pydantic import TypeAdapter

from .datasets import air_quality_records, chirps_daily_record, utc_feed_hour
from .health_exports import AggregateProfile, aql_aggregates, fhir_summary
from .models import Evidence, Weather
from .network import NoRedirect, no_redirect

BATCH = TypeAdapter(list[Evidence])
external_http = build_opener(NoRedirect())
MAX_BODY = 512_000


def load_json(request, opener=external_http):
    with opener.open(request, timeout=15) as response:
        body = response.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise ValueError("Connector response is too large")
    return json.loads(body)


def load_approved_feed(url, token_env=None):
    origin = urlsplit(url)
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.password or origin.fragment:
        raise ValueError("Use an operator-approved HTTPS feed without embedded credentials")
    headers = {"Authorization": "Bearer " + os.environ[token_env]} if token_env else {}
    return load_json(Request(url, headers=headers))


class HubConnector:
    def __init__(self, endpoint, source, token):
        url = urlsplit(endpoint)
        if url.username or url.password or url.query or url.fragment or url.path not in ("", "/"):
            raise ValueError("Supply a hub origin with no credentials or path")
        if url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
        ):
            raise ValueError("Use HTTPS except for same-host hub access")
        from .models import Key
        TypeAdapter(Key).validate_python(source)
        self.url = f"{endpoint.rstrip('/')}/api/ingest/{source}"
        self.token = token

    def submit(self, evidence):
        request = Request(
            self.url, evidence.model_dump_json().encode(),
            {"Content-Type": "application/json", "Authorization": "Bearer " + self.token}, method="POST",
        )
        return load_json(request, no_redirect)


def open_meteo_records(payload, area, issue: datetime):
    hour = issue.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    units = payload["hourly_units"]
    if units["temperature_2m"] != "°C" or units["precipitation"] != "mm" or payload.get("utc_offset_seconds") != 0:
        raise ValueError("Unexpected forecast units or time zone")
    fields = payload["hourly"]
    seen_hours = set()
    for timestamp, temperature, rainfall in zip(
        fields["time"], fields["temperature_2m"], fields["precipitation"], strict=True,
    ):
        valid = utc_feed_hour(timestamp)
        if valid in seen_hours:
            raise ValueError("Duplicate Open-Meteo forecast timestamp")
        seen_hours.add(valid)
        if not hour <= valid < hour + timedelta(hours=3):
            continue
        for metric, hazard, value in (("air_temperature_c", "heat", temperature), ("rainfall_mm", "flood", rainfall)):
            if value is None:
                continue
            key = sha256(f"{area}:{hour.isoformat()}:{valid.isoformat()}:{metric}:{value}:{60 if metric == 'rainfall_mm' else 'instant'}".encode()).hexdigest()
            yield Weather(
                kind="weather", external_id=key, area=area, hazard=hazard, observed_at=hour,
                valid_at=valid, expires_at=valid + timedelta(hours=2),
                metric=metric, value=value, report_type="forecast",
                accumulation_minutes=60 if metric == "rainfall_mm" else None,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--token-env", default="MARA_SOURCE_TOKEN")
    commands = parser.add_subparsers(dest="action", required=True)
    batch = commands.add_parser("json")
    batch.add_argument("path")
    feed = commands.add_parser("feed")
    feed.add_argument("url", help="Operator-configured HTTPS endpoint returning normalized records")
    feed.add_argument("--feed-token-env")
    clinical = commands.add_parser("health-export", help="Normalize an approved source-side aggregate export")
    clinical.add_argument("path", help="Local export or approved HTTPS aggregate endpoint")
    clinical.add_argument("--export-token-env")
    clinical.add_argument("--profile", required=True)
    clinical.add_argument("--format", choices=("fhir", "openehr"), required=True)
    clinical.add_argument("--reporting-sites", type=int)
    clinical.add_argument("--expected-sites", type=int)
    weather = commands.add_parser("weather")
    air = commands.add_parser("air-quality", help="Open-Meteo CAMS global modeled PM2.5")
    chirps = commands.add_parser("chirps-daily", help="Sample a local CHIRPS v2.0 daily GeoTIFF")
    chirps.add_argument("path")
    for command in (weather, air, chirps):
        command.add_argument("--area", required=True)
        command.add_argument("--latitude", type=float, required=True)
        command.add_argument("--longitude", type=float, required=True)
    args = parser.parse_args()
    hub = HubConnector(args.hub, args.source, os.environ[args.token_env])
    if args.action in {"weather", "air-quality", "chirps-daily"}:
        if not -90 <= args.latitude <= 90 or not -180 <= args.longitude <= 180:
            parser.error("Invalid latitude or longitude")
        issue = datetime.now(UTC)
        coordinates = {"latitude": args.latitude, "longitude": args.longitude, "timezone": "GMT"}
        if args.action == "weather":
            query = urlencode(coordinates | {"hourly": "temperature_2m,precipitation", "forecast_days": 2})
            data = load_json("https://api.open-meteo.com/v1/forecast?" + query)
            records = list(open_meteo_records(data, args.area, issue))
        elif args.action == "air-quality":
            query = urlencode(coordinates | {"hourly": "pm2_5", "domains": "cams_global",
                                             "forecast_days": 2, "past_days": 2})
            data = load_json("https://air-quality-api.open-meteo.com/v1/air-quality?" + query)
            records = list(air_quality_records(data, args.area, issue))
        else:
            records = [chirps_daily_record(args.path, args.area, args.latitude, args.longitude, issue)]
    elif args.action == "feed":
        records = BATCH.validate_python(load_approved_feed(args.url, args.feed_token_env))
    else:
        if args.action == "health-export" and urlsplit(args.path).scheme in ("http", "https"):
            body = json.dumps(load_approved_feed(args.path, args.export_token_env)).encode()
        else:
            with open(args.path, "rb") as file:
                body = file.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            parser.error("Input file is too large")
        if args.action == "health-export":
            with open(args.profile, "rb") as file:
                profile = AggregateProfile.model_validate_json(file.read(MAX_BODY + 1))
            aggregate = json.loads(body)
            if args.format == "fhir":
                if args.reporting_sites is None or args.expected_sites is None:
                    parser.error("Supply reporting and expected site counts for the FHIR summary")
                records = [fhir_summary(aggregate, profile, args.reporting_sites, args.expected_sites)]
            else:
                records = aql_aggregates(aggregate, profile)
        else:
            records = BATCH.validate_json(body)
    if args.action == "air-quality" and not records:
        parser.exit(1, "No complete records available for this area and time window.\n")
    if len(records) > 200:
        parser.error("At most 200 records per run")
    for record in records:
        result = hub.submit(record)
        print(json.dumps({"id": result["id"], "replay": result["replay"]}))


if __name__ == "__main__":
    main()
