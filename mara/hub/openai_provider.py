"""Server-side OpenAI Responses adapter for bounded planning advice."""

import json
from typing import get_args
from urllib.request import Request

from .models import ModelOutput, Suggestion
from .network import no_redirect

RESPONSES_URL = "https://api.openai.com/v1/responses"
MAX_RESPONSE_BYTES = 256_000


def openai_status(model, api_key):
    if not model:
        state = "disabled"
    else:
        state = "configured" if api_key and api_key.strip() else "missing_key"
    return {"provider": "openai", "model": model, "state": state}


def advice_schema(evidence_ids):
    # Strict Structured Outputs require every declared property to be required.
    # MaRa validates lengths and list limits separately with its domain models.
    properties = {
        "action": {"type": "string", "enum": list(get_args(Suggestion.model_fields["action"].annotation))},
        "rationale": {"type": "string"},
        "evidence_ids": {"type": "array", "items": {"type": "string", "enum": list(evidence_ids)}},
        "procedure_id": {"type": "null"},
    }
    return {
        "type": "object",
        "properties": {"suggestions": {"type": "array", "items": {
            "type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False,
        }}},
        "required": ["suggestions"],
        "additionalProperties": False,
    }


def request_advice(model, api_key, instructions, data, evidence_ids):
    if not api_key or not api_key.strip():
        raise ValueError("OpenAI planning credentials are unavailable")
    payload = {
        "model": model,
        "instructions": instructions,
        "input": json.dumps(data),
        "max_output_tokens": 1024,
        "store": False,
        "text": {"format": {
            "type": "json_schema", "name": "mara_advisory_plan", "strict": True,
            "schema": advice_schema(evidence_ids),
        }},
    }
    request = Request(RESPONSES_URL, json.dumps(payload).encode(), {
        "Authorization": "Bearer " + api_key.strip(), "Content-Type": "application/json",
    }, method="POST")
    with no_redirect.open(request, timeout=20) as response:
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("OpenAI planning response is too large")
    envelope = json.loads(body)
    if envelope["status"] != "completed" or envelope.get("error"):
        raise ValueError("OpenAI planning response did not complete")
    messages = [item for item in envelope["output"] if item["type"] != "reasoning"]
    if len(messages) != 1:
        raise ValueError("OpenAI planning response did not contain one assistant message")
    message, = messages
    if message["type"] != "message" or message["role"] != "assistant" or message["status"] != "completed":
        raise ValueError("OpenAI planning response did not contain an assistant message")
    content = message["content"]
    if len(content) != 1 or content[0]["type"] != "output_text":
        raise ValueError("OpenAI planning response did not contain structured output")
    result = json.loads(content[0]["text"])
    output = ModelOutput.model_validate(result)
    if any("procedure_id" not in raw or checked.procedure_id is not None
           for raw, checked in zip(result["suggestions"], output.suggestions)):
        raise ValueError("OpenAI planning response must use null procedure references")
    return output
