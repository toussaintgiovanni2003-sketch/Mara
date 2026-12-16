"""Normalize modeled air quality and dated CHIRPS rainfall samples."""

import math
import re
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from .models import Weather


def utc_feed_hour(timestamp):
    hour = datetime.fromisoformat(timestamp)
    if hour.tzinfo is not None or hour.minute or hour.second or hour.microsecond:
        raise ValueError("Expected timezone-free whole hours in the UTC feed")
    return hour.replace(tzinfo=UTC)


def air_quality_records(payload, area, issue):
    """Produce rolling 24-hour means of complete CAMS hourly PM2.5 samples."""
    if payload.get("utc_offset_seconds") != 0 or payload["hourly_units"]["pm2_5"] != "μg/m³":
        raise ValueError("Expected UTC timestamps and PM2.5 in μg/m³")
    fields = payload["hourly"]
    values = {}
    for timestamp, value in zip(fields["time"], fields["pm2_5"], strict=True):
        hour = utc_feed_hour(timestamp)
        if hour in values:
            raise ValueError("Duplicate PM2.5 timestamp")
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value < 0):
            raise ValueError("Invalid PM2.5 concentration")
        values[hour] = None if value is None else Decimal(str(value))

    hour = issue.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    for step in range(3):
        valid_at = hour + timedelta(hours=step)
        window = [values.get(valid_at - timedelta(hours=offset)) for offset in range(24)]
        if None in window:
            continue
        value = float(sum(window) / 24)
        key = sha256(f"cams-global:{area}:{hour}:{valid_at}:{value}:1440".encode()).hexdigest()
        yield Weather(
            kind="weather", external_id=key, area=area, hazard="other",
            observed_at=hour, valid_at=valid_at, expires_at=valid_at + timedelta(hours=2),
            metric="pm25_ug_m3", value=value, report_type="forecast", accumulation_minutes=1440, dataset="open-meteo-cams-global",
        )


def chirps_daily_record(path, area, latitude, longitude, stamp):
    """Sample one CHIRPS v2.0 daily GeoTIFF with GDAL and preserve its archive date."""
    raster = Path(path).resolve(strict=True)
    match = re.fullmatch(r"chirps-v2\.0\.(\d{4}\.\d{2}\.\d{2})\.tif", raster.name)
    if not match:
        raise ValueError("Use a decompressed CHIRPS v2.0 daily GeoTIFF with its original filename")
    day = datetime.strptime(match[1], "%Y.%m.%d").replace(tzinfo=UTC)
    end = day + timedelta(days=1)
    if end > stamp:
        raise ValueError("Use only completed historical CHIRPS days")
    try:
        sample = subprocess.run(
            ["gdallocationinfo", "-valonly", "-b", "1", "-wgs84", str(raster), str(longitude), str(latitude)],
            check=True, capture_output=True, text=True, timeout=15,
        )
    except FileNotFoundError as error:
        raise ValueError("Install the GDAL command-line tools to sample CHIRPS") from error
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise ValueError("Could not sample the CHIRPS raster at the requested location") from error
    if not sample.stdout.strip():
        raise ValueError("The point is outside the raster")
    value = float(sample.stdout.strip())
    if not 0 <= value < 2000:
        raise ValueError("Point has no valid CHIRPS daily rainfall value")
    key = sha256(f"chirps-v2:{area}:{day}:{latitude}:{longitude}:{value}".encode()).hexdigest()
    return Weather(
        kind="weather", external_id=key, area=area, hazard="flood",
        observed_at=day, valid_at=day, expires_at=end,
        metric="rainfall_mm", value=value, report_type="historical_estimate", accumulation_minutes=1440, dataset="chirps-v2-daily",
    )
