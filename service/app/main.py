import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from app.api import (
    admin,
    auth,
    chat,
    clients,
    dashboard,
    events,
    health,
    onboarding,
    recommendations,
    runs,
    sync,
)
from app.config import ROOT, settings
from app.db import Session
from app.models import Run, SyncJob
from app.schemas import Error, Model


class ErrorEnvelope(Model):
    error: Error


@asynccontextmanager
async def lifespan(app):
    # Only the single-process demo owns these in-process analysis jobs.
    if not app.dependency_overrides:
        with Session.begin() as db:
            auth.bootstrap(db)
            db.execute(
                update(SyncJob)
                .where(
                    SyncJob.status.in_(["queued", "running"]),
                    SyncJob.metrics["trigger"].astext.is_distinct_from("scheduled"),
                )
                .values(
                    status="failed",
                    ended_at=datetime.now(UTC),
                    error={
                        "code": "INTERRUPTED",
                        "message": "Sync interrupted by restart",
                        "retryable": True,
                    },
                )
            )
            db.execute(
                update(Run)
                .where(
                    Run.trigger == "manual",
                    Run.analysis.is_not(None),
                    Run.status.in_(["queued", "running"]),
                )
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
    version="0.2.0",
    responses={status: {"model": Error} for status in [400, 404, 409, 422, 501, 503]},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


def error(request, data, status, headers=None):
    path = request.url.path
    if (
        path.startswith(("/auth/", "/admin/", "/adapters"))
        or "/integration" in path
        or path.endswith("/settings")
    ):
        data = {"error": data}
    return JSONResponse(data, status, headers=headers)


@app.middleware("http")
async def private(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    return error(
        request,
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
    return error(request, detail, exc.status_code, headers=exc.headers)


@app.exception_handler(OperationalError)
async def unavailable(request, exc):
    return error(
        request,
        {
            "code": "DATABASE_UNAVAILABLE",
            "message": "Database unavailable",
            "retryable": True,
        },
        503,
    )


for module in (
    auth,
    admin,
    onboarding,
    health,
    clients,
    sync,
    runs,
    events,
    recommendations,
    dashboard,
    chat,
):
    envelope = ErrorEnvelope if module in (auth, admin, onboarding) else Error
    app.include_router(
        module.router,
        tags=[module.__name__.split(".")[-1]],
        responses={
            status: {"model": envelope}
            for status in (400, 401, 403, 404, 409, 422, 429, 503)
        },
    )


def openapi():
    if app.openapi_schema is None:
        schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
        for methods in schema["paths"].values():
            for method, operation in methods.items():
                if method in ("post", "patch", "put"):
                    operation.setdefault("parameters", []).extend(
                        [
                            {
                                "in": "header",
                                "name": name,
                                "required": True,
                                "schema": {"type": "string"},
                            }
                            for name in ("Origin", "X-CSRF-Token")
                        ]
                    )
        app.openapi_schema = schema
    return app.openapi_schema


app.openapi = openapi

if __name__ == "__main__":
    (ROOT / "contracts/openapi.json").write_text(
        json.dumps(app.openapi(), indent=2) + "\n", encoding="utf8"
    )
