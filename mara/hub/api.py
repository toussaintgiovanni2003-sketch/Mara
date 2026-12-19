import hmac
import logging
import os
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import monotonic
from typing import Annotated, Literal
from urllib.error import URLError

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, SecretStr, TypeAdapter
from starlette.concurrency import run_in_threadpool

from .chia_flows import HAZARD_QUESTIONNAIRE, ActivationRule, SymptomAnswers
from .database import Conflict, HubStore, now, packed
from .facility_intake import FacilityUpload, FacilityUploadProfile, normalize_facility_upload
from .models import BriefRequest, Community, DraftReview, Evidence, FollowUp, Key, Kind, Procedure, Review, StrictShape
from .photo_location import MapPin, locate_photo
from .planner import assess_options, ollama_status, openai_status, plan, retrieve
from .privacy import VERSION, aliases, local_privacy_flags, minimize
from .public_climate import PublicClimateMap
from .surveillance import SyndromeRule, calibration_pairs, quality_report, screen
from .terrain_context import TerrainContext
from .vision import suggest as suggest_photo

from .vulnerability import MET_SERVICE, TOPICS, ResidentConfig, ResidentReport, resident_topics
from .whatsapp import MAX_EVENT_BYTES, WhatsAppConfig, fetch_photo, handoff_replies, reports
from .whatsapp_handoff import send_reply

STATIC = Path(__file__).parent / "static"
LOGGER = logging.getLogger(__name__)
REVIEWER_SESSION_SECONDS = 8 * 60 * 60


class Source(StrictShape):
    kind: Kind
    token_env: Key
    allowed_areas: list[Key] = Field(default_factory=list)
    watch_age_minutes: Annotated[int, Field(ge=5, le=43200)] = 180


class ReviewerAccount(StrictShape):
    stream: Kind
    token_env: Key


class ReviewerLogin(StrictShape):
    username: Key
    password: Annotated[SecretStr, Field(min_length=1, max_length=1024)]


class MapArea(StrictShape):
    label: Key
    latitude: Annotated[float, Field(ge=9.99, le=11.45)]
    longitude: Annotated[float, Field(ge=-62.05, le=-60.28)]


class Config(StrictShape):
    jurisdiction: Key
    reviewer: Key
    reviewer_token_env: Key
    reviewers: dict[Key, ReviewerAccount] = Field(default_factory=dict)
    sources: dict[Key, Source]
    procedure_file: Path
    privacy_key_env: Key = "MARA_DEIDENT_KEY"
    privacy_model_enabled: bool = False
    map_areas: dict[Key, MapArea] = Field(default_factory=dict)
    public_climate: PublicClimateMap = Field(default_factory=PublicClimateMap)
    terrain_context: TerrainContext = Field(default_factory=TerrainContext)
    syndrome_rules: list[SyndromeRule] = Field(default_factory=list)
    whatsapp: WhatsAppConfig | None = None
    resident: ResidentConfig = Field(default_factory=ResidentConfig)
    facility_upload_profiles: dict[Key, FacilityUploadProfile] = Field(default_factory=dict, max_length=100)
    chia_activation_rules: list[ActivationRule] = Field(default_factory=list, max_length=100)
    model: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:/-]{1,96}$")] | None = None
    model_provider: Literal["ollama", "openai"] = "ollama"


def create_app(config: Config | None = None, database: Path | None = None) -> FastAPI:
    store = HubStore(database or Path(os.environ.get("MARA_HUB_DB", "data/coordination.sqlite3")))
    runtime = {}
    resident_submissions = deque()
    location_submissions = deque()

    @asynccontextmanager
    async def lifespan(app):
        selected = config or Config.model_validate_json(Path(os.environ["MARA_HUB_CONFIG"]).read_bytes())
        reviewer_secret = os.environ[selected.reviewer_token_env]
        sources = {name: (entry, os.environ[entry.token_env]) for name, entry in selected.sources.items()}
        privacy_key = os.environ[selected.privacy_key_env]
        accounts = [(selected.reviewer, None, reviewer_secret)]
        if selected.reviewer in selected.reviewers:
            raise ValueError("Reviewer account names must be distinct")
        accounts.extend((name, item.stream, os.environ[item.token_env]) for name, item in selected.reviewers.items())
        secrets = [privacy_key, *(secret for _, _, secret in accounts), *(secret for _, secret in sources.values())]
        if any(entry.kind == "community" and not entry.allowed_areas for entry, _ in sources.values()):
            raise ValueError("Community sources need an approved coarse area allowlist")
        if selected.resident.report_source:
            linked = selected.sources.get(selected.resident.report_source)
            if (linked is None or linked.kind != "community" or not selected.resident.areas
                    or not selected.resident.areas.keys() <= set(linked.allowed_areas)):
                raise ValueError("Resident intake requires a community source approved for all listed areas")
            if selected.whatsapp and selected.whatsapp.source == selected.resident.report_source:
                raise ValueError("Resident web and WhatsApp intake require separate provenance sources")
        if mesh_source := selected.resident.meshtastic_source:
            linked = selected.sources.get(mesh_source)
            if (linked is None or linked.kind != "community" or mesh_source == selected.resident.report_source
                    or (selected.whatsapp and mesh_source == selected.whatsapp.source)):
                raise ValueError("Meshtastic requires a dedicated community source")
        for upload in selected.facility_upload_profiles.values():
            linked = selected.sources.get(upload.source)
            if linked is None or linked.kind != "health" or upload.profile.area not in linked.allowed_areas:
                raise ValueError("Facility upload requires a registered health source and approved area")
        if selected.privacy_model_enabled and (not selected.model or selected.model_provider != "ollama"):
            raise ValueError("Privacy model opt-in requires a local model")
        if selected.whatsapp:
            whatsapp = selected.whatsapp
            linked = selected.sources.get(whatsapp.source)
            if linked is None or linked.kind != "community":
                raise ValueError("WhatsApp must name a registered community source")
            webhook_secret = os.environ[whatsapp.app_secret_env]
            verify_token = os.environ[whatsapp.verify_token_env]
            runtime.update(webhook_secret=webhook_secret, verify_token=verify_token)
            secrets.extend((webhook_secret, verify_token))
            if whatsapp.media_token_env:
                media_token = os.environ[whatsapp.media_token_env]
                runtime["media_token"] = media_token
                secrets.append(media_token)
            if whatsapp.handoff:
                token_env = whatsapp.handoff.access_token_env
                runtime["handoff_token"] = os.environ[token_env]
                if token_env != whatsapp.media_token_env:
                    secrets.append(runtime["handoff_token"])
        if any(len(value) < 32 or not value.isascii() for value in secrets) or len(set(secrets)) != len(secrets):
            raise ValueError("Use distinct ASCII tokens of at least 32 characters for each reviewer and source")
        procedures = TypeAdapter(list[Procedure]).validate_json(selected.procedure_file.read_bytes())
        ids = [item.id for item in procedures]
        if len(set(ids)) != len(ids):
            raise ValueError("Procedure IDs must be unique within a loaded policy pack")
        runtime.update(config=selected, accounts=accounts, sources=sources, procedures=procedures,
                       privacy_key=privacy_key)
        for rule in selected.syndrome_rules:
            entry = selected.sources.get(rule.source)
            if entry is None or entry.kind != "health":
                raise ValueError("A syndrome rule must name a registered aggregate health source")
        for rule in selected.chia_activation_rules:
            source = selected.sources.get(rule.source)
            if source is None or source.kind != "weather" or (source.allowed_areas and rule.area not in source.allowed_areas):
                raise ValueError("CHIA activation rules require a registered weather source approved for the area")
        store.initialize()
        yield

    app = FastAPI(title="Disaster Coordination Hub", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return JSONResponse(
            {"detail": [{"loc": item["loc"], "type": item["type"]} for item in error.errors()]},
            status_code=422,
        )

    @app.middleware("http")
    async def prevent_caching(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob: https://tile.openstreetmap.org; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    def authorized(auth, expected):
        if (not auth or not auth.startswith("Bearer ") or
                not hmac.compare_digest(auth[7:].encode(), expected.encode())):
            raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})

    def session_signature(payload, password):
        return hmac.digest(password.encode(), ("mara-reviewer-session-v1~" + payload).encode(), "sha256").hex()

    def session_account(token):
        fields = token.split("~", 4)
        if len(fields) != 5 or fields[0] != "mara-session":
            return None
        _, username, expiry, nonce, signature = fields
        if (not expiry.isascii() or not expiry.isdecimal() or len(expiry) > 12
                or int(expiry) <= int(now().timestamp()) or len(nonce) != 24 or len(signature) != 64):
            return None
        signed = "~".join(fields[1:4])
        for name, stream, password in runtime["accounts"]:
            if name == username and hmac.compare_digest(
                signature.encode(), session_signature(signed, password).encode(),
            ):
                return name, stream
        return None

    def reviewer(authorization: Annotated[str | None, Header()] = None):
        token = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
        received = token.encode()
        matches = [(name, stream) for name, stream, secret in runtime["accounts"]
                   if hmac.compare_digest(received, secret.encode())]
        if matches:
            return matches[0]
        if account := session_account(token):
            return account
        raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})

    Account = Annotated[tuple[str, str | None], Depends(reviewer)]

    @app.post("/api/auth/login")
    async def reviewer_login(request: Request):
        body = await bounded_body(request, 4096)
        try:
            login = ReviewerLogin.model_validate_json(body)
        except ValueError as error:
            raise HTTPException(422, "Enter a username and password") from error
        password = login.password.get_secret_value()
        received = password.encode() if password.isascii() else b""
        for name, _, secret in runtime["accounts"]:
            if hmac.compare_digest(received, secret.encode()) and name == login.username:
                expiry = int(now().timestamp()) + REVIEWER_SESSION_SECONDS
                payload = f"{name}~{expiry}~{token_urlsafe(18)}"
                token = f"mara-session~{payload}~{session_signature(payload, secret)}"
                return {"token": token, "expires_in": REVIEWER_SESSION_SECONDS}
        raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/resident", include_in_schema=False)
    def resident_page():
        return FileResponse(STATIC / "resident.html")

    @app.get("/api/public/climate-vulnerability")
    def public_climate_vulnerability():
        return runtime["config"].public_climate.payload()

    @app.get("/api/resident/config")
    def resident_config():
        selected = runtime["config"]
        config = selected.resident
        whatsapp = selected.whatsapp
        whatsapp_areas = selected.sources[whatsapp.source].allowed_areas if whatsapp else ()
        chat_flows = whatsapp.handoff.flow_ids.keys() if whatsapp and whatsapp.handoff else set()
        mesh_source = selected.sources.get(config.meshtastic_source)
        return {
            "whatsapp_number": config.whatsapp_number if whatsapp else None,
            "whatsapp_areas": [area for area in config.areas if area in whatsapp_areas],
            "whatsapp_health_enabled": bool(whatsapp and whatsapp.health_flows_enabled),
            "whatsapp_health_menu": bool(chat_flows & {"heat", "rainfall", "air_quality"}),
            "official_weather_url": MET_SERVICE,
            "areas": [{"id": key, "label": value} for key, value in config.areas.items()],
            "topics": resident_topics(),
            "local_agencies": config.local_agencies,
            "meshtastic_areas": [area for area in config.areas if mesh_source and area in mesh_source.allowed_areas],
            "web_reporting": bool(config.report_source),
            "photo_location_enabled": bool(config.photo_location_enabled and photo_centers()),
        }

    def photo_centers():
        config = runtime["config"]
        return {area_id: MapPin(latitude=round(area.latitude, 2), longitude=round(area.longitude, 2))
                for area_id, area in config.public_climate.areas.items() if area_id in config.resident.areas}

    def inspect_resident_photo(body, centers, model):
        candidate = locate_photo(body, centers).model_dump()
        if model:
            try:
                candidate["suggested_issue"] = suggest_photo(body, model).topic
            except (OSError, ValueError, TypeError, KeyError, RuntimeError):
                candidate["suggested_issue"] = "uncertain"
        return candidate

    @app.post("/api/resident/location")
    async def resident_location(request: Request):
        centers = photo_centers()
        settings = runtime["config"].resident
        if not settings.photo_location_enabled or not centers:
            raise HTTPException(404, "Location suggestions are disabled")
        stamp = monotonic()
        while location_submissions and stamp - location_submissions[0] >= 60:
            location_submissions.popleft()
        if len(location_submissions) >= 30:
            raise HTTPException(429, "Location suggestions are busy. Try again shortly", headers={"Retry-After": "60"})
        location_submissions.append(stamp)
        try:
            if request.headers.get("content-type", "").split(";", 1)[0] == "application/json":
                pin = MapPin.model_validate_json(await bounded_body(request, 1024))
                return locate_photo(None, centers, pin=pin)
            body = await bounded_body(request, 8 * 1024 * 1024)
            return await run_in_threadpool(inspect_resident_photo, bytes(body), centers, settings.photo_model)
        except ImportError as error:
            raise HTTPException(503, "Photo location support is unavailable") from error
        except ValueError as error:
            raise HTTPException(422, "Choose a valid map point or still image") from error

    async def bounded_body(request, maximum):
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > maximum:
                raise HTTPException(413, "Submission is too large")
            body.extend(chunk)
        return body

    @app.post("/api/resident/report", status_code=201)
    async def resident_report(request: Request, response: Response):
        config = runtime["config"].resident
        if not config.report_source:
            raise HTTPException(404, "Web reporting is disabled")
        stamp = monotonic()
        while resident_submissions and stamp - resident_submissions[0] >= 60:
            resident_submissions.popleft()
        if len(resident_submissions) >= 120:
            raise HTTPException(429, "Web reporting is busy. Try again shortly.", headers={"Retry-After": "60"})
        resident_submissions.append(stamp)
        body = await bounded_body(request, 2048)
        try:
            submission = ResidentReport.model_validate_json(body)
        except ValueError as error:
            raise HTTPException(422, "Use the reporting area and topic choices") from error
        if submission.area not in config.areas or submission.topic not in TOPICS:
            raise HTTPException(422, "Use an approved area and reporting topic")
        evidence = submission.evidence(now())
        row, created = await run_in_threadpool(
            save_evidence, config.report_source, evidence, inspect_text=False,
            stable_input=submission.model_dump_json(), channel="web",
        )
        response.status_code = 201 if created else 200
        return {"id": row["id"], "decision": row["decision"], "replay": not created}

    @app.get("/api/health/facility-profiles")
    def facility_profiles(account: Account):
        if account[1] not in (None, "health"):
            raise HTTPException(403, "Health review role required")
        return [{"id": key, "source": configured.source, "area": configured.profile.area,
                 "indicator": configured.profile.indicator, "measure": configured.profile.fhir_measure}
                for key, configured in runtime["config"].facility_upload_profiles.items()]

    @app.post("/api/health/facility-upload", status_code=201)
    async def facility_upload(request: Request, response: Response, account: Account):
        if account[1] not in (None, "health"):
            raise HTTPException(403, "Health review role required")
        body = await bounded_body(request, 65_536)
        try:
            upload = FacilityUpload.model_validate_json(body)
            configured = runtime["config"].facility_upload_profiles.get(upload.profile)
            if configured is None:
                raise HTTPException(404, "Reporting profile not found")
            evidence = normalize_facility_upload(upload, configured, now=now())
        except ValueError as error:
            raise HTTPException(422, "Use the approved aggregate MeasureReport, closed week and site coverage") from error
        row, created = await run_in_threadpool(
            save_evidence, configured.source, evidence, uploaded_by=account[0],
        )
        response.status_code = 201 if created else 200
        return {"id": row["id"], "decision": row["decision"], "replay": not created, "state": evidence.state}

    app.mount("/static", StaticFiles(directory=STATIC), name="hub-static")

    @app.post("/api/ingest/{source}", status_code=201)
    def ingest(
        source: Key, evidence: Evidence, response: Response,
        authorization: Annotated[str | None, Header()] = None,
    ):
        entry = runtime["sources"].get(source)
        if entry is None:
            raise HTTPException(401, "Invalid credentials")
        settings, token = entry
        authorized(authorization, token)
        if (getattr(evidence, "report_type", None) == "historical_estimate"
                and evidence.expires_at > now()):
            raise HTTPException(422, "Historical rainfall must be a completed day")
        if settings.kind != evidence.kind:
            raise HTTPException(403, "Source cannot submit this evidence type")
        if settings.allowed_areas and evidence.area not in settings.allowed_areas:
            raise HTTPException(403, "Area is not approved for this source")
        row, created = save_evidence(source, evidence)
        response.status_code = 201 if created else 200
        return {"id": row["id"], "decision": row["decision"], "replay": not created}

    def save_evidence(source, evidence, *, inspect_text=True, flow_metadata=None,
                      stable_input=None, uploaded_by=None, channel=None):
        privacy = {"uploaded_by": uploaded_by} if uploaded_by else None
        digest = None
        if isinstance(evidence, Community):
            config = runtime["config"]
            identity, digest = aliases(runtime["privacy_key"], source, evidence)
            if stable_input is not None:
                fingerprint = packed([source, stable_input])
                digest = hmac.digest(runtime["privacy_key"].encode(), fingerprint.encode(), "sha256").hex()
            original = evidence.text
            evidence, flags = minimize(evidence, identity)
            privacy = {"version": VERSION, "flags": flags, "mode": "rules"}
            if flow_metadata:
                privacy["flow"] = flow_metadata
                # Bind the controlled Flow metadata to the signed message replay fingerprint.
                digest = hmac.digest(runtime["privacy_key"].encode(),
                                     (digest + packed(flow_metadata)).encode(), "sha256").hex()
            if config.privacy_model_enabled and inspect_text:
                try:
                    model_flags = local_privacy_flags(config.model, original)
                    privacy = {"version": VERSION, "flags": sorted(set(flags + model_flags)), "mode": "local-model"}
                except (URLError, OSError, ValueError, TypeError, KeyError, AttributeError):
                    privacy["mode"] = "rules:model_unavailable_or_invalid"
            if channel:
                privacy["channel"] = channel
        try:
            return store.ingest(source, evidence, privacy=privacy, input_digest=digest)
        except Conflict as error:
            raise HTTPException(409, str(error)) from error

    def webhook_config():
        config = runtime["config"].whatsapp
        if config is None:
            raise HTTPException(404, "WhatsApp intake is disabled")
        return config

    @app.get("/api/webhooks/whatsapp", include_in_schema=False)
    def whatsapp_challenge(request: Request):
        webhook_config()
        params = request.query_params
        challenge = params.get("hub.challenge", "")
        if (params.get("hub.mode") != "subscribe" or not challenge or len(challenge) > 256
                or not hmac.compare_digest(params.get("hub.verify_token", "").encode(), runtime["verify_token"].encode())):
            raise HTTPException(403, "Invalid webhook verification")
        return PlainTextResponse(challenge)

    @app.post("/api/webhooks/whatsapp", include_in_schema=False)
    async def whatsapp_message(request: Request, background_tasks: BackgroundTasks):
        config = webhook_config()
        body = await bounded_body(request, MAX_EVENT_BYTES)
        received = request.headers.get("X-Hub-Signature-256", "").encode()
        expected = b"sha256=" + hmac.digest(runtime["webhook_secret"].encode(), body, "sha256").hex().encode()
        if not hmac.compare_digest(received, expected):
            raise HTTPException(403, "Invalid webhook signature")
        areas = runtime["config"].sources[config.source].allowed_areas
        stamp = now()
        try:
            records = list(reports(
                body, config.phone_number_id, areas, stamp, config.flows_pilot_enabled,
                config.health_flow_areas if config.health_flows_enabled else (),
                hazard_flows_enabled=config.hazard_flows_enabled,
            ))
            replies = list(handoff_replies(body, config.phone_number_id, stamp, config.handoff)) if config.handoff else []
        except (ValueError, RecursionError) as error:
            raise HTTPException(400, "Invalid webhook event") from error
        stored = 0
        for record, metadata, observed in records:
            if isinstance(record, SymptomAnswers):
                reference = hmac.digest(runtime["privacy_key"].encode(),
                                        f"chia:{config.source}:{metadata}".encode(), "sha256").hex()
                created = await run_in_threadpool(store.add_chia_checkin, reference, observed, record)
            else:
                _, created = await run_in_threadpool(save_evidence, config.source, record,
                                                     inspect_text=False, flow_metadata=metadata, channel="whatsapp")
            stored += created
        for identity, address, content, deadline in replies:
            reference = hmac.digest(runtime["privacy_key"].encode(),
                                    packed(["whatsapp-reply", config.phone_number_id, identity]).encode(), "sha256").hex()
            background_tasks.add_task(deliver_reply, config.phone_number_id, reference, address, content, deadline)
        return {"accepted": stored}

    def deliver_reply(phone_number_id, reference, address, content, deadline):
        stamp = now()
        if deadline <= stamp or not store.claim_whatsapp_reply(reference, deadline, stamp):
            return
        try:
            send_reply(phone_number_id, runtime["handoff_token"], address, content)
        except (OSError, ValueError):
            LOGGER.warning("WhatsApp reply could not be submitted. The resident can send a new keyword.")

    def record_review(kind, identity, payload, account):
        try:
            return store.review(kind, identity, payload.decision, payload.note, *account)
        except KeyError as error:
            raise HTTPException(404, "Item not found") from error
        except Conflict as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/dashboard")
    def dashboard(account: Account):
        return {
            **store.dashboard(account[1]),
            "account": {"name": account[0], "stream": account[1]},
            "vulnerability_topics": resident_topics() if account[1] in (None, "community") else [],
            "local_agencies": runtime["config"].resident.local_agencies if account[1] in (None, "community") else {},
            "meshtastic_source": runtime["config"].resident.meshtastic_source if account[1] in (None, "community") else None,
            "whatsapp_configured": account[1] in (None, "community") and runtime["config"].whatsapp is not None,
        }

    @app.get("/api/evidence/{identity}/whatsapp-photo")
    def whatsapp_photo(identity: Key, account: Account):
        if account[1] not in (None, "community"):
            raise HTTPException(403, "Community review role required")
        config = runtime["config"].whatsapp
        token = runtime.get("media_token")
        if not config or not token or not (config.flows_pilot_enabled or config.hazard_flows_enabled):
            raise HTTPException(404, "Photo retrieval is disabled")
        row = store.get_evidence(identity)
        if row is None or row["kind"] != "community" or row["source"] != config.source:
            raise HTTPException(404, "Report not found")
        flow = (row["privacy"] or {}).get("flow", {})
        media_id = flow.get("media_id")
        if not media_id:
            raise HTTPException(404, "Report has no WhatsApp photo")
        flow_enabled = (config.hazard_flows_enabled if flow.get("questionnaire") == HAZARD_QUESTIONNAIRE
                        else config.flows_pilot_enabled)
        if not flow_enabled:
            raise HTTPException(404, "Photo retrieval is disabled for this questionnaire")
        try:
            body, mime = fetch_photo(media_id, config.phone_number_id, token)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise HTTPException(502, "WhatsApp photo unavailable") from None
        headers = {}
        if config.photo_location_enabled:
            centers = photo_centers()
            try:
                suggestion = locate_photo(body, centers) if centers else None
            except (ValueError, ImportError):
                suggestion = None
            if suggestion and suggestion.area:
                headers["X-MaRa-Photo-Area"] = suggestion.area
        return Response(body, media_type=mime, headers=headers)

    @app.get("/api/chia/symptom-summary")
    def chia_symptom_summary(account: Account):
        if account[1] not in (None, "health"):
            raise HTTPException(403, "Health review role required")
        return {"exercise_only": True, "days": store.chia_summary(now())}

    @app.get("/api/health/context")
    def health_context(account: Account):
        if account[1] not in (None, "health"):
            raise HTTPException(403, "Health review role required")
        whatsapp = runtime["config"].whatsapp
        return {"intake_enabled": bool(whatsapp and whatsapp.health_flows_enabled), "weeks": store.health_context(now())}

    @app.get("/api/chia/activations")
    def chia_activations(account: Account):
        if account[1] not in (None, "weather"):
            raise HTTPException(403, "Climate review role required")
        config = runtime["config"]
        whatsapp = config.whatsapp
        if not whatsapp:
            return {"exercise_only": True, "ready": []}
        stamp = now()
        results = []
        for rule in config.chia_activation_rules:
            if rule.mode == "exercise" and not whatsapp.flows_pilot_enabled:
                continue
            if rule.mode == "health" and (not whatsapp.health_flows_enabled or rule.area not in whatsapp.health_flow_areas):
                continue
            rows = store.activation_rows(rule, stamp, 151)
            if len(rows) <= 150:
                matched = rule.match(rows, stamp)
                if matched:
                    results.append(matched)
        return {"exercise_only": not whatsapp.health_flows_enabled, "ready": results}

    @app.get("/api/coordination")
    def coordination(account: Account):
        if account[1] is not None:
            raise HTTPException(403, "The combined dashboard requires an admin account")
        for brief in store.pending_coordination_briefs():
            for suggestion in brief["payload"]["suggestions"]:
                return {"suggestion": suggestion, "area": brief["payload"]["area"]}
        return {"suggestion": None}

    @app.post("/api/evidence/{identity}/follow-up")
    def assign_followup(identity: Key, payload: FollowUp, account: Account):
        if account[1] not in (None, "community"):
            raise HTTPException(403, "Follow-up assignment requires a community or admin account")
        try:
            return store.assign_followup(identity, payload.owner, account[0])
        except KeyError as error:
            raise HTTPException(404, "Community report not found") from error
        except Conflict as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/map")
    def map_data(account: Account):
        return store.map_coverage(runtime["config"].map_areas, account[1])

    @app.get("/api/evidence/{identity}")
    def read_evidence(identity: Key, account: Account):
        row = store.get_evidence(identity)
        if row is None or (account[1] and row["kind"] != account[1]):
            raise HTTPException(404, "Evidence not found")
        return row

    @app.get("/api/surveillance/{area}")
    def surveillance(area: Key, account: Account):
        stream = account[1]
        if stream == "community":
            raise HTTPException(403, "Climate and health data quality requires the corresponding account")
        rules = [rule for rule in runtime["config"].syndrome_rules if rule.area == area and stream != "weather"]
        stamp = now()
        weather = store.surveillance_rows(area, "weather", 151, active_at=stamp) if stream != "health" else []
        health = store.surveillance_rows(area, "health", 501) if stream != "weather" else []
        limited = len(health) > 500
        issues = quality_report(weather[:150] + health[:500], stamp)
        return {
            "area": area, "as_of": stamp.isoformat(), "exercise_only": True,
            "limited_history": limited, "weather_window_limited": len(weather) > 150,
            "issues": issues,
            "calibration": calibration_pairs(weather, issues) if len(weather) <= 150 else [],
            "signals": (
                [{"source": rule.source, "indicator": rule.indicator, "rule_version": rule.version,
                  "state": "insufficient_data", "reason": "history_limit_reached"} for rule in rules]
                if limited else [screen(rule, health, stamp) for rule in rules]
            ),
        }

    @app.get("/api/model")
    def model_status(account: Account):
        config = runtime["config"]
        if config.model_provider == "openai":
            return openai_status(config.model, os.environ.get("MARA_OPENAI_API_KEY"))
        return ollama_status(config.model)

    @app.get("/api/terrain/{area}")
    def terrain_snapshot(area: Key, account: Account):
        if account[1] not in (None, "weather", "community"):
            raise HTTPException(403, "Climate or vulnerability reviewer role required")
        return runtime["config"].terrain_context.area_payload(area)

    @app.get("/api/watch")
    def watch(account: Account):
        max_ages = {name: entry.watch_age_minutes for name, (entry, _) in runtime["sources"].items()
                    if account[1] in (None, entry.kind)}
        return [{**row, "kind": runtime["config"].sources[row["source"]].kind} for row in store.watch(max_ages)]

    @app.post("/api/evidence/{identity}/review")
    def verify(identity: Key, payload: Review, account: Account):
        return record_review("evidence", identity, payload, account)

    @app.post("/api/briefs", status_code=201)
    def draft(payload: BriefRequest, account: Account):
        config = runtime["config"]
        stamp = now()
        evidence = store.verified(payload.area, payload.hazard, stamp, account[1])
        quality = quality_report([row for row in evidence if row["kind"] == "weather"], stamp)
        blockers = {"future_source_timestamp", "outside_exercise_plausibility_band",
                    "rainfall_interval_unknown", "conflicting_weather_revisions"}
        withheld = {identity for issue in quality if blockers.intersection(issue["issues"])
                    for identity in issue["evidence_ids"]}
        evidence = [row for row in evidence if row["id"] not in withheld]
        procedures = retrieve(runtime["procedures"], config.jurisdiction, payload.hazard, evidence, stamp)
        try:
            options = assess_options(payload.options, evidence)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        suggestions, method, references = plan(
            config.model, evidence, procedures, options, provider=config.model_provider,
            api_key=os.environ.get("MARA_OPENAI_API_KEY") if config.model_provider == "openai" else None,
        )
        return store.add_brief({
            "area": payload.area, "hazard": payload.hazard, "created_from": stamp.isoformat(),
            "method": method, "evidence": evidence, "procedures": references, "suggestions": suggestions,
            "options": options, "weather_quality": quality,
            **({"terrain_context": config.terrain_context.area_payload(payload.area)}
               if account[1] in (None, "weather", "community") else {}),
        }, account[1])

    @app.get("/api/briefs/{identity}/warning-draft")
    def warning_draft(identity: Key, account: Account):
        if account[1] not in (None, "weather"):
            raise HTTPException(403, "Warning preparation requires a climate or admin account")
        try:
            brief = store.warning_context(identity, now(), account[1])
        except KeyError as error:
            raise HTTPException(404, "Brief not found") from error
        except Conflict as error:
            raise HTTPException(409, str(error)) from error
        hazard = brief["hazard"]
        if hazard not in {"flood", "heat"} or not any(
            row["kind"] == "weather" and row["hazard"] == hazard for row in brief["evidence"]
        ):
            raise HTTPException(409, "A climate message draft requires verified weather evidence for this hazard")
        if any("comparable_weather_feeds_disagree" in issue["issues"] for issue in brief["weather_quality"]):
            raise HTTPException(409, "Resolve the conflicting weather evidence before drafting a warning")
        message = (f"DRAFT / {hazard.upper()} / {brief['area']}. "
                   "Local conditions are being reviewed. Follow updates from the responsible agency.")
        return {"message": message, "utf8_bytes": len(message.encode()), "status": "requires_authorization",
                "evidence_ids": [row["id"] for row in brief["evidence"] if row["kind"] == "weather"]}

    @app.post("/api/briefs/{identity}/review")
    def disposition(identity: Key, payload: DraftReview, account: Account):
        return record_review("brief", identity, payload, account)

    return app


app = create_app()
