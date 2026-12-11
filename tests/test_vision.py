import base64
from io import BytesIO

import pytest
from PIL import Image
from pydantic import ValidationError

from mara.hub import vision


def png():
    buffer = BytesIO()
    metadata = Image.Exif()
    metadata[270] = "Fictional private metadata"
    Image.new("RGB", (900, 450), "#304761").save(buffer, "PNG", exif=metadata)
    return buffer.getvalue()


def test_vision_sends_resized_pixels_without_metadata(monkeypatch):
    def model_response(payload):
        assert payload["model"] == "qwen3-vl:2b-instruct"
        pixels, = payload["messages"][-1]["images"]
        decoded = base64.b64decode(pixels)
        assert b"Fictional private metadata" not in decoded
        with Image.open(BytesIO(decoded)) as sanitized:
            assert sanitized.size == (448, 224)
            assert not sanitized.getexif()
        return '{"topic":"uncertain"}'

    monkeypatch.setattr(vision, "call_local_model", model_response)
    assert vision.suggest(png()).topic == "uncertain"


def test_vision_rejects_invalid_input_and_model_output(monkeypatch):
    with pytest.raises(ValueError, match="decode"):
        vision.suggest(b"invalid")
    monkeypatch.setattr(vision, "MAX_BYTES", 2)
    with pytest.raises(ValueError, match="8 MiB"):
        vision.suggest(png())
    monkeypatch.setattr(vision, "MAX_BYTES", 8 * 1024 * 1024)
    monkeypatch.setattr(vision, "call_local_model", lambda _: '{"topic":"flooding","location":"guessed"}')
    with pytest.raises(ValidationError):
        vision.suggest(png())
