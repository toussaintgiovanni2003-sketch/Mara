"""Convert signed WhatsApp Cloud API events into coarse community reports."""

import json
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated

from pydantic import Field, model_validator

from .chia_flows import (HAZARD_PILOT_QUESTIONNAIRE, HAZARD_QUESTIONNAIRE, HEALTH_QUESTIONNAIRES,
                         HazardAnswers, SymptomAnswers)
from .models import Community, DISASTER_TOPIC_HAZARDS, Key, StrictShape
from .privacy import observation_topic
from .whatsapp_handoff import HandoffConfig, reply_content

MAX_EVENT_BYTES = 256 * 1024
REPORT_HAZARDS = {"road_blockage": "other", "drainage": "flood", "flooding": "flood", **DISASTER_TOPIC_HAZARDS}


class WhatsAppConfig(StrictShape):
    source: Key
    phone_number_id: Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]
    app_secret_env: Key
    verify_token_env: Key
    flows_pilot_enabled: bool = False
    hazard_flows_enabled: bool = False
    media_token_env: Key | None = None
    photo_location_enabled: bool = False
    health_flows_enabled: bool = False
    health_flow_areas: list[Key] = Field(default_factory=list, max_length=100)
    handoff: HandoffConfig | None = None

    @model_validator(mode="after")
    def require_approved_health_areas(self):
        if self.health_flows_enabled and not self.health_flow_areas:
            raise ValueError("Health intake requires approved reporting areas")
        if self.handoff:
            flows = self.handoff.flow_ids.keys()
            if "hazard" in flows and not self.hazard_flows_enabled:
                raise ValueError("Enable hazard Flow intake before publishing a hazard launch")
            if flows - {"hazard"} and not self.health_flows_enabled:
                raise ValueError("Enable health Flow intake before publishing symptom check-in launches")
        return self


def objects(container, key):
    value = container.get(key)
    return (item for item in value if isinstance(item, dict)) if isinstance(value, list) else ()


def incoming_messages(body, phone_number_id, stamp):
    event = json.loads(body)
    if not isinstance(event, dict) or event.get("object") != "whatsapp_business_account":
        return
    for entry in objects(event, "entry"):
        for change in objects(entry, "changes"):
            payload = change.get("value")
            if (change.get("field") != "messages" or not isinstance(payload, dict)
                    or not isinstance(payload.get("metadata"), dict)
                    or payload["metadata"].get("phone_number_id") != phone_number_id):
                continue
            for message in objects(payload, "messages"):
                identity = message.get("id")
                timestamp = message.get("timestamp")
                if (not isinstance(identity, str) or not 1 <= len(identity) <= 512
                        or not isinstance(timestamp, str) or not re.fullmatch(r"[0-9]{1,11}", timestamp)):
                    continue
                observed = datetime.fromtimestamp(int(timestamp), UTC)
                if observed + timedelta(hours=24) <= stamp or observed > stamp + timedelta(minutes=5):
                    continue
                yield message, identity, observed


def message_text(message):
    text = message.get("text")
    if message.get("type") == "text" and isinstance(text, dict):
        body = text.get("body")
        if isinstance(body, str) and 1 <= len(body) <= 1000:
            return body
    return ""


def handoff_replies(body, phone_number_id, stamp, config):
    for message, identity, observed in incoming_messages(body, phone_number_id, stamp):
        if observed > stamp:
            continue
        content = reply_content(message_text(message).strip().upper(), config)
        if not content:
            continue
        number, user_id = message.get("from"), message.get("from_user_id")
        if isinstance(number, str) and re.fullmatch(r"[1-9][0-9]{7,14}", number):
            address = {"to": number}
        elif isinstance(user_id, str) and re.fullmatch(r"[A-Z]{2}\.[A-Za-z0-9]{1,128}", user_id):
            address = {"recipient": user_id}
        else:
            continue
        yield identity, address, content, observed + timedelta(hours=24)


def reports(body, phone_number_id, areas, stamp, flows_enabled=False, health_areas=(), *, hazard_flows_enabled=False):
    area_codes = {area.casefold(): area for area in areas}
    hazard_forms = {HAZARD_QUESTIONNAIRE: hazard_flows_enabled, HAZARD_PILOT_QUESTIONNAIRE: flows_enabled}
    for message, identity, observed in incoming_messages(body, phone_number_id, stamp):
        rounded = observed.replace(minute=0, second=0)
        expiry = rounded + timedelta(hours=24)
        if expiry <= stamp:
            continue
        reference = sha256(identity.encode()).hexdigest()
        if (flows_enabled or health_areas or hazard_flows_enabled) and message.get("type") == "interactive":
            answer = flow_response(message)
            if answer is None:
                continue
            if isinstance(answer, SymptomAnswers):
                approved = health_areas if answer.questionnaire in HEALTH_QUESTIONNAIRES.values() else (
                    areas if flows_enabled else ()
                )
                if answer.area in approved:
                    yield answer, reference, observed
                continue
            if not hazard_forms[answer.questionnaire] or answer.area not in areas:
                continue
            metadata = {"site_type": answer.site_type, "observed_when": answer.observed_when}
            if answer.questionnaire == HAZARD_QUESTIONNAIRE:
                metadata["questionnaire"] = answer.questionnaire
            if answer.photos:
                media_id = answer.photos[0].get("id")
                if isinstance(media_id, str) and re.fullmatch(r"[0-9]{1,32}", media_id):
                    metadata["media_id"] = media_id
            area, topic = answer.area, answer.issue
            event_time = None
        else:
            name, separator, description = message_text(message).partition("|")
            area = area_codes.get(name.strip().casefold())
            topic = observation_topic(description)
            if not separator or area is None or topic is None:
                continue
            metadata, event_time = None, rounded
        yield Community(
            kind="community", external_id=reference, area=area,
            hazard=REPORT_HAZARDS[topic], observed_at=event_time,
            expires_at=expiry, topic=topic, text="Community observation submitted through WhatsApp.",
        ), metadata, observed


def flow_response(message):
    interactive = message.get("interactive")
    if not isinstance(interactive, dict) or interactive.get("type") != "nfm_reply":
        return None
    reply = interactive.get("nfm_reply")
    raw = reply.get("response_json") if isinstance(reply, dict) else None
    if not isinstance(raw, str) or len(raw) > 16_384:
        return None
    try:
        answers = json.loads(raw)
        if not isinstance(answers, dict):
            return None
        answers.pop("flow_token", None)
        if answers.get("questionnaire") in (HAZARD_QUESTIONNAIRE, HAZARD_PILOT_QUESTIONNAIRE):
            if answers.get("photos") is None:
                answers.pop("photos", None)
            return HazardAnswers.model_validate(answers)
        return SymptomAnswers.model_validate(answers)
    except (ValueError, RecursionError):
        return None


def fetch_photo(media_id, phone_number_id, token):
    from urllib.parse import urlencode, urlsplit
    from urllib.request import Request

    from .network import no_redirect

    headers = {"Authorization": f"Bearer {token}"}
    query = urlencode({"phone_number_id": phone_number_id})
    metadata_url = f"https://graph.facebook.com/v25.0/{media_id}?{query}"
    with no_redirect.open(Request(metadata_url, headers=headers), timeout=10) as response:
        metadata = json.loads(response.read(16_385))
    mime = metadata.get("mime_type")
    url = urlsplit(metadata["url"])
    signatures = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n"}
    if (mime not in signatures or url.scheme != "https" or url.netloc != "lookaside.fbsbx.com"
            or not url.path.startswith("/whatsapp_business/")):
        raise ValueError("Unsupported WhatsApp image")
    limit = 2 * 1024 * 1024
    with no_redirect.open(Request(url.geturl(), headers=headers), timeout=10) as response:
        body = response.read(limit + 1)
    if len(body) > limit or not body.startswith(signatures[mime]):
        raise ValueError("Invalid WhatsApp image")
    return body, mime
