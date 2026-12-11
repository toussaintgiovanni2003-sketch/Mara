import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.error import URLError

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, TypeAdapter

from .database import Conflict, HubStore, now
from .models import BriefRequest, Community, DraftReview, Evidence, Key, Kind, Procedure, Review, StrictShape
from .planner import assess_options, ollama_status, plan, retrieve
from .privacy import VERSION, aliases, local_privacy_flags, minimize
from .surveillance import SyndromeRule, calibration_pairs, quality_report, screen

STATIC = Path(__file__).parent / "static"


class Source(StrictShape):
    kind: Kind
    token_env: Key
    allowed_areas: list[Key] = Field(default_factory=list)
    watch_age_minutes: Annotated[int, Field(ge=5, le=43200)] = 180


class MapArea(StrictShape):
    label: Key
    latitude: Annotated[float, Field(ge=10.12, le=11.45)]
    longitude: Annotated[float, Field(ge=-62.05, le=-60.28)]


class Config(StrictShape):
    jurisdiction: Key
    reviewer: Key
    reviewer_token_env: Key
    sources: dict[Key, Source]
    procedure_file: Path
    privacy_key_env: Key = "MARA_DEIDENT_KEY"
    privacy_model_enabled: bool = False
    map_areas: dict[Key, MapArea] = Field(default_factory=dict)
    syndrome_rules: list[SyndromeRule] = Field(default_factory=list)
    model: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:/-]{1,96}$")] | None = None


def create_app(config: Config | None = None, database: Path | None = None) -> FastAPI:
    store = HubStore(database or Path(os.environ.get("MARA_HUB_DB", "data/coordination.sqlite3")))
    runtime = {}

    @asynccontextmanager
    async def lifespan(app):
        selected = config or Config.model_validate_json(Path(os.environ["MARA_HUB_CONFIG"]).read_bytes())
        reviewer_secret = os.environ[selected.reviewer_token_env]
        sources = {name: (entry, os.environ[entry.token_env]) for name, entry in selected.sources.items()}
        privacy_key = os.environ[selected.privacy_key_env]
        secrets = [reviewer_secret, privacy_key, *(secret for _, secret in sources.values())]
        if any(entry.kind == "community" and not entry.allowed_areas for entry, _ in sources.values()):
            raise ValueError("Community sources need an approved coarse area allowlist")
        if selected.privacy_model_enabled and not selected.model:
            raise ValueError("Privacy model opt-in requires a local model")
        if any(len(value) < 32 or not value.isascii() for value in secrets) or len(set(secrets)) != len(secrets):
            raise ValueError("Use distinct ASCII tokens of at least 32 characters for each reviewer and source")
        procedures = TypeAdapter(list[Procedure]).validate_json(selected.procedure_file.read_bytes())
        ids = [item.id for item in procedures]
        if len(set(ids)) != len(ids):
            raise ValueError("Procedure IDs must be unique within a loaded policy pack")
        runtime.update(config=selected, reviewer_secret=reviewer_secret, sources=sources, procedures=procedures,
                       privacy_key=privacy_key)
        for rule in selected.syndrome_rules:
            entry = selected.sources.get(rule.source)
            if entry is None or entry.kind != "health":
                raise ValueError("A syndrome rule must name a registered aggregate health source")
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
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    def authorized(auth, expected):
        if (not auth or not auth.startswith("Bearer ") or
                not hmac.compare_digest(auth[7:].encode(), expected.encode())):
            raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})

    def reviewer(authorization: Annotated[str | None, Header()] = None):
        authorized(authorization, runtime["reviewer_secret"])

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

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
        if settings.kind != evidence.kind:
            raise HTTPException(403, "Source cannot submit this evidence type")
        if settings.allowed_areas and evidence.area not in settings.allowed_areas:
            raise HTTPException(403, "Area is not approved for this source")
        privacy = None
        digest = None
        if isinstance(evidence, Community):
            config = runtime["config"]
            identity, digest = aliases(runtime["privacy_key"], source, evidence)
            original = evidence.text
            evidence, flags = minimize(evidence, identity)
            privacy = {"version": VERSION, "flags": flags, "mode": "rules"}
            if config.privacy_model_enabled:
                try:
                    model_flags = local_privacy_flags(config.model, original)
                    privacy = {"version": VERSION, "flags": sorted(set(flags + model_flags)), "mode": "local-model"}
                except (URLError, OSError, ValueError, TypeError, KeyError, AttributeError):
                    privacy["mode"] = "rules:model_unavailable_or_invalid"
        try:
            row, created = store.ingest(source, evidence, privacy=privacy, input_digest=digest)
        except Conflict as error:
            raise HTTPException(409, str(error)) from error
        response.status_code = 201 if created else 200
        return {"id": row["id"], "decision": row["decision"], "replay": not created}

    def record_review(kind, identity, payload):
        try:
            return store.review(kind, identity, payload.decision, payload.note, runtime["config"].reviewer)
        except KeyError as error:
            raise HTTPException(404, "Item not found") from error
        except Conflict as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/api/dashboard", dependencies=[Depends(reviewer)])
    def dashboard():
        return store.dashboard()

    @app.get("/api/map", dependencies=[Depends(reviewer)])
    def map_data():
        return store.map_coverage(runtime["config"].map_areas)

    @app.get("/api/evidence/{identity}", dependencies=[Depends(reviewer)])
    def read_evidence(identity: Key):
        row = store.get_evidence(identity)
        if row is None:
            raise HTTPException(404, "Evidence not found")
        return row

    @app.get("/api/surveillance/{area}", dependencies=[Depends(reviewer)])
    def surveillance(area: Key):
        rules = [rule for rule in runtime["config"].syndrome_rules if rule.area == area]
        weather = store.surveillance_rows(area, "weather", 151)
        health = store.surveillance_rows(area, "health", 501)
        stamp = now()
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

    @app.get("/api/model", dependencies=[Depends(reviewer)])
    def model_status():
        return ollama_status(runtime["config"].model)

    @app.get("/api/watch", dependencies=[Depends(reviewer)])
    def watch():
        max_ages = {name: entry.watch_age_minutes for name, (entry, _) in runtime["sources"].items()}
        return [{**row, "kind": runtime["config"].sources[row["source"]].kind} for row in store.watch(max_ages)]

    @app.post("/api/evidence/{identity}/review", dependencies=[Depends(reviewer)])
    def verify(identity: Key, payload: Review):
        return record_review("evidence", identity, payload)

    @app.post("/api/briefs", status_code=201, dependencies=[Depends(reviewer)])
    def draft(payload: BriefRequest):
        config = runtime["config"]
        stamp = now()
        evidence = store.verified(payload.area, payload.hazard, stamp)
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
        suggestions, method, references = plan(config.model, evidence, procedures, options)
        return store.add_brief({
            "area": payload.area, "hazard": payload.hazard, "created_from": stamp.isoformat(),
            "method": method, "evidence": evidence, "procedures": references, "suggestions": suggestions,
            "options": options, "weather_quality": quality,
        })

    @app.get("/api/briefs/{identity}/warning-draft", dependencies=[Depends(reviewer)])
    def warning_draft(identity: Key):
        try:
            brief = store.warning_context(identity, now())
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

    @app.post("/api/briefs/{identity}/review", dependencies=[Depends(reviewer)])
    def disposition(identity: Key, payload: DraftReview):
        return record_review("brief", identity, payload)

    return app


app = create_app()
