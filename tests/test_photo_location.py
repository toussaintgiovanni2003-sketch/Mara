from io import BytesIO

import pytest
from PIL import Image, TiffImagePlugin
from pydantic import ValidationError

from mara.hub import photo_location
from mara.hub.photo_location import MapPin, locate_photo

CENTERS = {
    "example-district": MapPin(latitude=10.65, longitude=-61.5),
    "example-tobago": MapPin(latitude=11.18, longitude=-60.74),
}


def photo(gps=None):
    content = BytesIO()
    tags = Image.Exif()
    if gps is not None:
        tags[34853] = gps
    Image.new("RGB", (180, 120), "#306a5a").save(content, "JPEG", exif=tags)
    return content.getvalue()


def fictional_gps():
    degrees = lambda *values: tuple(TiffImagePlugin.IFDRational(value, 1) for value in values)
    return {1: "N", 2: degrees(10, 39, 0), 3: "W", 4: degrees(61, 30, 0)}


def test_photo_location_returns_only_a_coarse_area():
    chosen = locate_photo(photo(fictional_gps()), CENTERS)
    assert chosen.model_dump() == {"area": "example-district", "source": "photo_exif"}
    manual = locate_photo(photo(fictional_gps()), CENTERS, pin=CENTERS["example-tobago"])
    assert manual.model_dump() == {"area": "example-tobago", "source": "map_pin"}


def test_missing_malformed_far_and_ambiguous_locations():
    missing = locate_photo(photo(), CENTERS)
    assert missing.model_dump() == {"area": None, "source": "unlocated"}
    malformed = fictional_gps()
    malformed[3] = "N"
    assert locate_photo(photo(malformed), CENTERS).area is None
    far = locate_photo(None, CENTERS, pin=MapPin(latitude=0, longitude=0))
    assert far.model_dump() == {"area": None, "source": "map_pin"}
    close = CENTERS | {"other-close": MapPin(latitude=10.651, longitude=-61.5)}
    assert locate_photo(None, close, pin=CENTERS["example-district"]).area is None
    assert locate_photo(None, CENTERS).source == "unlocated"


def test_photo_location_checks_payload_and_coordinate_bounds(monkeypatch):
    with pytest.raises(ValueError, match="decode"):
        locate_photo(b"not an image", CENTERS)
    saved = photo()
    monkeypatch.setattr(photo_location, "MAX_BYTES", 4)
    with pytest.raises(ValueError, match="8 MiB"):
        locate_photo(saved, CENTERS)
    with pytest.raises(ValidationError):
        MapPin(latitude=0, longitude=float("inf"))
    with pytest.raises(ValidationError):
        MapPin(latitude=True, longitude=0)
