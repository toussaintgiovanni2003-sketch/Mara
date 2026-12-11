"""Convert signed WhatsApp Cloud API events into coarse community reports."""

import json
import re
from hashlib import sha256
from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import Field

from .models import Community, Key, StrictShape
from .privacy import observation_topic

MAX_EVENT_BYTES = 256 * 1024

class WhatsAppConfig(StrictShape):
    source: Key
    phone_number_id: Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]
    app_secret_env: Key
    verify_token_env: Key


def objects(container, key):
    value = container.get(key)
    return (item for item in value if isinstance(item, dict)) if isinstance(value, list) else ()


def reports(body, phone_number_id, areas, stamp):
    event = json.loads(body)
    if not isinstance(event, dict) or event.get("object") != "whatsapp_business_account":
        return
    area_codes = {area.casefold(): area for area in areas}
    for entry in objects(event, "entry"):
        for change in objects(entry, "changes"):
            payload = change.get("value")
            if (change.get("field") != "messages" or not isinstance(payload, dict)
                    or not isinstance(payload.get("metadata"), dict)
                    or payload["metadata"].get("phone_number_id") != phone_number_id):
                continue
            for message in objects(payload, "messages"):
                if message.get("type") != "text" or not isinstance(message.get("text"), dict):
                    continue
                text = message["text"].get("body")
                identity = message.get("id")
                timestamp = message.get("timestamp")
                if (not isinstance(text, str) or not 1 <= len(text) <= 1000
                        or not isinstance(identity, str) or not 1 <= len(identity) <= 512
                        or not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{1,11}", timestamp)):
                    continue
                area, separator, description = text.partition("|")
                area = area_codes.get(area.strip().casefold())
                topic = observation_topic(description)
                if not separator or area is None or topic is None:
                    continue
                observed = datetime.fromtimestamp(int(timestamp), UTC)
                rounded = observed.replace(minute=0, second=0)
                if rounded + timedelta(hours=24) <= stamp or observed > stamp + timedelta(minutes=5):
                    continue
                # Only structured, non-identifying fields cross the adapter boundary.

                yield Community(
                    kind="community", external_id=sha256(identity.encode()).hexdigest(), area=area,
                    hazard="other" if topic == "road_blockage" else "flood", observed_at=rounded, expires_at=rounded + timedelta(hours=24),
                    topic=topic, text="Community observation submitted through WhatsApp.",
                )
