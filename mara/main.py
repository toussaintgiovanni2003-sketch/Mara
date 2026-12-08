import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .models import Report, ReportInput
from .storage import SQLiteReports

STATIC = Path(__file__).parent / "static"


def create_app(database_path: Path | None = None) -> FastAPI:
    store = SQLiteReports(database_path or Path(os.environ.get("MARA_DB_PATH", "data/mara.sqlite3")))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize()
        yield

    app = FastAPI(title="MaRa", version="0.1.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    @app.post("/api/reports", response_model=Report, status_code=201)
    def create_report(report: ReportInput):
        return store.add(report)

    @app.get("/api/reports", response_model=list[Report])
    def list_reports(
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None,
    ):
        return store.list_recent(limit, before_id)

    return app


app = create_app()
