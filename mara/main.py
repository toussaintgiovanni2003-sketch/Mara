import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .classifier import classify
from .models import Report, ReportInput
from .storage import ReportConflict, SQLiteReports

STATIC = Path(__file__).parent / "static"


def create_app(database_path: Path | None = None) -> FastAPI:
    store = SQLiteReports(database_path or Path(os.environ.get("MARA_DB_PATH", "data/mara.sqlite3")))

    classification_enabled = os.environ.get("MARA_CLASSIFICATION", "1") == "1"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize()
        yield

    app = FastAPI(title="MaRa", version="0.2.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/service-worker.js", include_in_schema=False)
    def service_worker():
        return FileResponse(STATIC / "service-worker.js", headers={"Cache-Control": "no-cache"})

    def add_classification(report: Report) -> Report:
        if classification_enabled:
            report.classification = classify(report.message)
        return report

    @app.post("/api/reports", response_model=Report, status_code=201, responses={
        200: {"model": Report, "description": "Previously stored report"},
        409: {"description": "Request ID already used for a different report"},
    })
    def create_report(
        report: ReportInput,
        response: Response,
        request_id: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
    ):
        try:
            stored, created = store.add(report, request_id)
        except ReportConflict as error:
            raise HTTPException(409, "Request ID already used for a different report") from error
        if not created:
            response.status_code = 200
        return add_classification(stored)

    @app.get("/api/reports", response_model=list[Report])
    def list_reports(
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    ):
        return [add_classification(report) for report in store.list_recent(limit, before_id)]

    return app


app = create_app()
