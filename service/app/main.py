import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.api import (
    chat,
    clients,
    dashboard,
    events,
    health,
    recommendations,
    runs,
    sync,
)
from app.config import ROOT, settings
from app.db import Session
from app.models import Run
from app.schemas import Error


@asynccontextmanager
async def lifespan(app):
    # Only the single-process demo owns these in-process analysis jobs.
    if not app.dependency_overrides:
        with Session.begin() as db:
            db.execute(
                update(Run)
                .where(Run.analysis.is_not(None), Run.status.in_(["queued", "running"]))
                .values(
                    status="failed",
                    ended_at=datetime.now(UTC),
                    error={
                        "code": "INTERRUPTED",
                        "message": "Analysis interrupted by restart",
                        "retryable": True,
                    },
                )
            )
    yield


app = FastAPI(
    lifespan=lifespan,
    title="StockSense AI",
    version="0.1.0",
    responses={status: {"model": Error} for status in [400, 404, 409, 422, 501, 503]},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    return JSONResponse(
        {
            "code": "VALIDATION_ERROR",
            "message": "Invalid request parameters or body",
            "retryable": False,
        },
        422,
    )


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    detail = (
        exc.detail
        if isinstance(exc.detail, dict)
        else {
            "code": "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR",
            "message": str(exc.detail),
            "retryable": False,
        }
    )
    return JSONResponse(detail, exc.status_code, headers=exc.headers)


@app.exception_handler(OperationalError)
async def unavailable(request, exc):
    return JSONResponse(
        {
            "code": "DATABASE_UNAVAILABLE",
            "message": "Database unavailable",
            "retryable": True,
        },
        503,
    )


for module in (health, clients, sync, runs, events, recommendations, dashboard, chat):
    app.include_router(module.router, tags=[module.__name__.split(".")[-1]])

if __name__ == "__main__":
    (ROOT / "contracts/openapi.json").write_text(
        json.dumps(app.openapi(), indent=2) + "\n", encoding="utf8"
    )
