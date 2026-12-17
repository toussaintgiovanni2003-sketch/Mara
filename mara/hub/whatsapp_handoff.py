"""Fixed WhatsApp responses and launch messages for published CHIA Flows."""

import json
from typing import Annotated, Literal
from urllib.request import Request

from pydantic import Field, HttpUrl, field_validator

from .models import Key, StrictShape
from .network import no_redirect

FlowType = Literal["hazard", "heat", "rainfall", "air_quality"]
FlowId = Annotated[str, Field(pattern=r"^[0-9]{1,32}$")]
FLOW_COMMANDS = {
    "HAZARD": ("hazard", "Report a local hazard", "Report a hazard"),
    "HEAT": ("heat", "Voluntary heat symptom check-in", "Heat check-in"),
    "RAIN": ("rainfall", "Voluntary rainfall symptom check-in", "Rainfall check-in"),
    "AIR": ("air_quality", "Voluntary air quality symptom check-in", "Air quality check-in"),
}


class HandoffConfig(StrictShape):
    public_origin: HttpUrl
    support_url: HttpUrl
    access_token_env: Key
    flow_ids: dict[FlowType, FlowId] = Field(default_factory=dict)

    @field_validator("public_origin", "support_url")
    @classmethod
    def secure_url(cls, value):
        if value.scheme != "https" or value.username or value.password:
            raise ValueError("Use an HTTPS URL without credentials")
        return value

    @field_validator("public_origin")
    @classmethod
    def origin_only(cls, value):
        if value.path not in (None, "/") or value.query is not None or value.fragment is not None:
            raise ValueError("Use the public HTTPS origin without a path, query or fragment")
        return value

    @field_validator("flow_ids")
    @classmethod
    def distinct_flows(cls, value):
        if len(set(value.values())) != len(value):
            raise ValueError("Use a distinct published Flow ID for each questionnaire")
        return value


def text_message(body):
    return {"type": "text", "text": {"body": body, "preview_url": False}}


def reply_content(command, config):
    resident = str(config.public_origin).rstrip("/") + "/resident"
    profile = f"My health profile\n{resident}#profile\nOpen in the browser where you saved your profile."
    hazard = f"Report a local hazard\n{resident}#vulnerability"
    if command == "MENU":
        options = [f"Reply {word} · {label}" for word, (kind, _, label) in FLOW_COMMANDS.items()
                   if kind in config.flow_ids]
        return text_message("\n\n".join(["MaRa Community", hazard, profile, *options, f"Support\n{config.support_url}"]))
    if command == "PROFILE":
        return text_message(profile)
    if command in FLOW_COMMANDS:
        kind, body, button = FLOW_COMMANDS[command]
        flow_id = config.flow_ids.get(kind)
        if flow_id:
            return {"type": "interactive", "interactive": {
                "type": "flow", "body": {"text": body}, "action": {"name": "flow", "parameters": {
                    "flow_message_version": "3", "flow_id": flow_id, "flow_cta": button,
                    "mode": "published", "flow_action": "navigate",
                }},
            }}
        if kind == "hazard":
            return text_message(hazard)
    return None


def send_reply(phone_number_id, token, address, content):
    request = Request(
        f"https://graph.facebook.com/v25.0/{phone_number_id}/messages",
        data=json.dumps({"messaging_product": "whatsapp", "recipient_type": "individual", **address, **content}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with no_redirect.open(request, timeout=5):
        pass
