import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, TypeAdapter

from .database import Conflict, HubStore, now
from .models import BriefRequest, DraftReview, Evidence, Key, Kind, Procedure, Review, StrictShape
from .planner import assess_options, plan, retrieve

STATIC = Path(__file__).parent / "static"


class Source(StrictShape):
    kind: Kind
    token_env: Key


class Config(StrictShape):
    jurisdiction: Key
    reviewer: Key
    reviewer_token_env: Key
    sources: dict[Key, Source]
    procedure_file: Path
    model: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:/-]{1,96}$")] | None = None


def create_app(config: Config | None = None, database: Path | None = None) -> FastAPI:
    store = HubStore(database or Path(os.environ.get("MARA_HUB_DB", "data/coordination.sqlite3")))
    runtime = {}

    @asynccontextmanager
    async def lifespan(app):
        selected = config or Config.model_validate_json(Path(os.environ["MARA_HUB_CONFIG"]).read_bytes())
        reviewer_secret = os.environ[selected.reviewer_token_env]
        sources = {name: (entry.kind, os.environ[entry.token_env]) for name, entry in selected.sources.items()}
        secrets = [reviewer_secret, *(secret for _, secret in sources.values())]
        if any(len(value) < 32 or not value.isascii() for value in secrets) or len(set(secrets)) != len(secrets):
            raise ValueError("Use distinct ASCII tokens of at least 32 characters for each reviewer and source")
        procedures = TypeAdapter(list[Procedure]).validate_json(selected.procedure_file.read_bytes())
        ids = [item.id for item in procedures]
        if len(set(ids)) != len(ids):
            raise ValueError("Procedure IDs must be unique within a loaded policy pack")
        runtime.update(config=selected, reviewer_secret=reviewer_secret, sources=sources, procedures=procedures)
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
        kind, token = entry
        authorized(authorization, token)
        if kind != evidence.kind:
            raise HTTPException(403, "Source cannot submit this evidence type")
        try:
            row, created = store.ingest(source, evidence)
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

    @app.post("/api/evidence/{identity}/review", dependencies=[Depends(reviewer)])
    def verify(identity: Key, payload: Review):
        return record_review("evidence", identity, payload)

    @app.post("/api/briefs", status_code=201, dependencies=[Depends(reviewer)])
    def draft(payload: BriefRequest):
        config = runtime["config"]
        stamp = now()
        evidence = store.verified(payload.area, payload.hazard, stamp)
        procedures = retrieve(runtime["procedures"], config.jurisdiction, payload.hazard, evidence, stamp)
        try:
            options = assess_options(payload.options, evidence)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        suggestions, method, references = plan(config.model, evidence, procedures, options)
        return store.add_brief({
            "area": payload.area, "hazard": payload.hazard, "created_from": stamp.isoformat(),
            "method": method, "evidence": evidence, "procedures": references, "suggestions": suggestions, "options": options,
        })

    @app.post("/api/briefs/{identity}/review", dependencies=[Depends(reviewer)])
    def disposition(identity: Key, payload: DraftReview):
        return record_review("brief", identity, payload)

    return app


app = create_app()
