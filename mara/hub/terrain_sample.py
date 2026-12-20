"""Write a sampled terrain record from a local WGS84 DEM GeoTIFF."""

import argparse
import json
import math
import subprocess
from datetime import date
from pathlib import Path

from .terrain_context import TerrainMeasurements

WGS84_RADIUS_M = 6_378_137
WGS84_FLATTENING = 1 / 298.257223563
WGS84_ECCENTRICITY_SQUARED = WGS84_FLATTENING * (2 - WGS84_FLATTENING)


def run_gdal(*command, input_text=None):
    try:
        result = subprocess.run(command, input=input_text, capture_output=True, check=True, text=True, timeout=30)
    except FileNotFoundError as error:
        raise ValueError("Install the GDAL command-line tools to sample terrain") from error
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise ValueError(f"{command[0]} could not read the local DEM") from error
    return result.stdout


def cell_spacing(latitude, x_degrees, y_degrees):
    """Approximate horizontal cell spacing on the WGS84 ellipsoid in metres."""
    angle = math.radians(latitude)
    curvature = 1 - WGS84_ECCENTRICITY_SQUARED * math.sin(angle) ** 2
    east = WGS84_RADIUS_M * math.cos(angle) / math.sqrt(curvature)
    north = WGS84_RADIUS_M * (1 - WGS84_ECCENTRICITY_SQUARED) / curvature ** 1.5
    return east * math.radians(x_degrees), north * math.radians(y_degrees)


def sample_dem(path, latitude, longitude, source, as_of, source_url=None):
    raster = Path(path).resolve(strict=True)
    if not raster.is_file() or raster.suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("Supply a local DEM GeoTIFF")
    if not (-90 < latitude < 90 and -180 <= longitude <= 180):
        raise ValueError("Use a valid WGS84 latitude and longitude away from the poles")

    info = json.loads(run_gdal("gdalinfo", "-json", "-nomd", "-norat", "-noct", str(raster)))
    if info["driverShortName"] != "GTiff" or run_gdal("gdalsrsinfo", "-o", "epsg", str(raster)).strip() != "EPSG:4326":
        raise ValueError("Use a GeoTIFF with the WGS84 geographic CRS (EPSG:4326)")
    x_origin, x_step, x_rotation, y_origin, y_rotation, y_step = info.get("geoTransform", [0] * 6)
    if x_rotation or y_rotation or x_step <= 0 or y_step >= 0:
        raise ValueError("Use a north-up DEM without rotation")

    column = math.floor((longitude - x_origin) / x_step)
    row = math.floor((latitude - y_origin) / y_step)
    width, height = info["size"]
    if not (0 < column < width - 1 and 0 < row < height - 1):
        raise ValueError("The point must have valid neighboring cells inside the raster")
    center_latitude = y_origin + (row + 0.5) * y_step
    if not -90 < center_latitude < 90:
        raise ValueError("The sampled cell center must be away from the poles")

    band = info["bands"][0]
    unit = band.get("unit", "").strip().lower()
    if unit and unit not in {"m", "meter", "meters", "metre", "metres"}:
        raise ValueError("Elevation values must be measured in metres")
    if set(band.get("mask", {}).get("flags", [])) - {"ALL_VALID", "NODATA"}:
        raise ValueError("Use DEM samples with a band no-data value instead of an independent mask")
    samples = [(column, row), (column - 1, row), (column + 1, row), (column, row - 1), (column, row + 1)]
    raw = run_gdal("gdallocationinfo", "-valonly", "-b", "1", str(raster),
                   input_text="".join(f"{x} {y}\n" for x, y in samples)).splitlines()
    if len(raw) != len(samples) or any(not line.strip() for line in raw):
        raise ValueError("One or more DEM sample values are missing or marked no-data")
    nodata = float(band["noDataValue"]) if "noDataValue" in band else None
    values = [float(line) for line in raw]
    if any(not math.isfinite(value) or value == nodata for value in values):
        raise ValueError("The DEM point or its neighbors contain no-data values")
    scale = band.get("scale", 1)
    offset = band.get("offset", 0)
    center, west, east, north, south = (value * scale + offset for value in values)

    width_m, height_m = cell_spacing(center_latitude, x_step, -y_step)
    east_grade = (east - west) / (2 * width_m)
    north_grade = (north - south) / (2 * height_m)
    slope = math.degrees(math.atan(math.hypot(east_grade, north_grade)))
    return TerrainMeasurements(
        elevation_m=center, slope_degrees=slope, resolution_m=max(width_m, height_m),
        basis="sample_point", source=source, source_url=source_url, as_of=as_of,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raster", type=Path)
    parser.add_argument("--latitude", type=float, required=True)
    parser.add_argument("--longitude", type=float, required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--source-url")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    try:
        result = sample_dem(args.raster, args.latitude, args.longitude, args.source, args.as_of, args.source_url)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
