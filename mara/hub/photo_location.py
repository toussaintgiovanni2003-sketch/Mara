"""Return an advisory reporting-area match without retaining raw photo coordinates."""

import math
from collections.abc import Mapping
from io import BytesIO
from typing import Annotated, Literal

from pydantic import Field

from .models import Key, StrictShape
from .vision import MAX_BYTES, MAX_PIXELS

GPS_IFD = 34853
MEAN_EARTH_RADIUS_KM = 6371.0088
AMBIGUITY_MARGIN_KM = 1.0


class MapPin(StrictShape):
    latitude: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False, strict=True)]
    longitude: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False, strict=True)]


class LocationCandidate(StrictShape):
    area: Key | None
    source: Literal["map_pin", "photo_exif", "unlocated"]


def _coordinate(parts, direction, positive, negative, limit):
    if isinstance(direction, bytes):
        direction = direction.decode("ascii")
    if not isinstance(direction, str) or direction.rstrip("\x00") not in {positive, negative}:
        raise ValueError("Unknown GPS direction")
    if not isinstance(parts, (list, tuple)) or len(parts) != 3:
        raise ValueError("Expected degrees, minutes and seconds")
    degrees, minutes, seconds = map(float, parts)
    if not (0 <= degrees <= limit and 0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError("Invalid GPS components")
    value = degrees + minutes / 60 + seconds / 3600
    if value > limit:
        raise ValueError("GPS coordinate is out of bounds")
    return -value if direction.rstrip("\x00") == negative else value


def _photo_pin(raw: bytes) -> MapPin | None:
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Use a JPEG, PNG or WebP image of at most 8 MiB")
    from PIL import Image

    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Use one still image of at most 12 megapixels")
            image.load()
            try:
                gps = image.getexif().get_ifd(GPS_IFD)
                return MapPin(
                    latitude=_coordinate(gps[2], gps[1], "N", "S", 90),
                    longitude=_coordinate(gps[4], gps[3], "E", "W", 180),
                )
            except (KeyError, OSError, OverflowError, TypeError, ValueError, ZeroDivisionError):
                return None
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("Could not decode the photo") from error


def _distance_km(first: MapPin, second: MapPin) -> float:
    lat1, lat2 = math.radians(first.latitude), math.radians(second.latitude)
    latitude_delta = lat2 - lat1
    longitude_delta = math.radians(second.longitude - first.longitude)
    haversine = (math.sin(latitude_delta / 2) ** 2
                 + math.cos(lat1) * math.cos(lat2) * math.sin(longitude_delta / 2) ** 2)
    return 2 * MEAN_EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, haversine)))


def locate_photo(
    raw: bytes | None,
    centers: Mapping[str, MapPin],
    *,
    pin: MapPin | None = None,
    max_distance_km: float = 12.0,
) -> LocationCandidate:
    """Suggest one nearby configured area. A map pin takes precedence over EXIF.

    Configured centers are proximity hints. The result requires resident confirmation
    before a report is submitted. Exact coordinates stay in the current call.
    """
    if not math.isfinite(max_distance_km) or max_distance_km <= 0:
        raise ValueError("The area search radius must be positive")
    if pin is not None:
        point, source = pin, "map_pin"
    elif raw is not None:
        point, source = _photo_pin(raw), "photo_exif"
    else:
        point, source = None, "unlocated"

    if point is None:
        return LocationCandidate(area=None, source="unlocated")

    ranked = sorted((_distance_km(point, center), area) for area, center in centers.items())
    if not ranked or ranked[0][0] > max_distance_km:
        return LocationCandidate(area=None, source=source)
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] <= AMBIGUITY_MARGIN_KM:
        return LocationCandidate(area=None, source=source)
    return LocationCandidate(area=ranked[0][1], source=source)
