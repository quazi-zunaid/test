from typing import Annotated

from fastapi import Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models as m
from app import schemas as s
from app.api.auth import Actor
from app.config import settings
from app.db import get_db

DB = Annotated[Session, Depends(get_db)]
RunId = Annotated[s.Id | None, Query(alias="runId")]


def fail(status, code, message):
    raise HTTPException(
        status, detail=s.Error(code=code, message=message, retryable=False).model_dump()
    )


def require(item):
    if item is None:
        fail(404, "NOT_FOUND", "Client or resource not found")
    return item


def resolve_member(id: str, db: DB, user: Actor) -> s.ClientContext:
    if not any(access.client_id == id for access in user.memberships):
        fail(403, "FORBIDDEN", "Access denied")
    client = require(db.get(m.Client, id))
    if client.status == "disabled":
        fail(403, "FORBIDDEN", "Access denied")
    return s.ClientContext.model_validate(client)


MemberContext = Annotated[s.ClientContext, Depends(resolve_member)]


def resolve_client(ctx: MemberContext, db: DB) -> s.ClientContext:
    if db.get(m.Client, ctx.id).status != "active":
        fail(403, "FORBIDDEN", "Finish onboarding first")
    return ctx


Context = Annotated[s.ClientContext, Depends(resolve_client)]


def replay(ctx):
    return (
        settings.app_mode == "fixture" or settings.synthetic_intelligence_enabled
    ) and ctx.adapter_type == "synthetic"


def require_replay(ctx):
    if ctx.adapter_type == "kibo":
        fail(
            503, "KIBO_NOT_CONFIGURED", "Kibo credentials or verified API paths missing"
        )
    if not replay(ctx):
        fail(501, "NOT_IMPLEMENTED", "Live processing is unavailable")


def scoped(ctx, table):
    stmt = select(table).where(table.client_id == ctx.id)
    if table is m.Run:
        provider_run = table.id.startswith("providers-")
        stmt = stmt.where(
            provider_run if settings.app_mode == "live" else ~provider_run
        )
    return stmt if replay(ctx) or ctx.adapter_type == "kibo" else stmt.where(False)


def resolve_run(ctx, db, run_id):
    stmt = scoped(ctx, m.Run)
    if run_id is not None:
        return require(db.scalar(stmt.where(m.Run.id == run_id)))
    return db.scalar(
        stmt.where(m.Run.status.in_(["completed", "partial"])).order_by(
            (m.Run.id == "run-1").asc(),
            m.Run.ended_at.desc().nulls_last(),
            m.Run.id.desc(),
        )
    )


def check_idle(ctx, db, *, sync=False):
    if ctx.adapter_type != "kibo":
        require_replay(ctx)
    client = db.get(m.Client, ctx.id, with_for_update=True, populate_existing=True)
    row = db.get(m.Integration, ctx.id)
    if ctx.adapter_type == "kibo" and (not row or not row.config_revision):
        fail(503, "KIBO_NOT_CONFIGURED", "Kibo is unconfigured")
    if (
        client.status != "active"
        or not row
        or row.adapter_type != ctx.adapter_type
        or row.status != "active"
        or row.config_revision != row.validated_revision
    ):
        fail(409, "NOT_ACTIVE", "Activate this integration first")
    if not sync and (
        row.synced_revision != row.config_revision
        or not db.scalar(
            select(m.Product.sku).filter_by(client_id=ctx.id, active=True).limit(1)
        )
    ):
        fail(409, "SYNC_REQUIRED", "Synchronize an active catalog first")
    for table in (m.Run, m.SyncJob):
        if db.scalar(
            select(table)
            .filter_by(client_id=ctx.id)
            .where(table.status.in_(["queued", "running"]))
        ):
            fail(409, "ACTIVE_JOB", "A run or sync is active")


class Pagination:
    def __init__(
        self, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
    ):
        self.limit = limit
        self.offset = offset

    def read(self, db, stmt, transform=lambda x: x):
        total = db.scalar(
            select(func.count()).select_from(stmt.order_by(None).subquery())
        )
        rows = db.scalars(stmt.limit(self.limit).offset(self.offset))
        return {
            "items": [transform(row) for row in rows],
            "total": total,
            "limit": self.limit,
            "offset": self.offset,
        }


Paging = Annotated[Pagination, Depends()]


def check_range(start, end):
    if start is not None and end is not None and start >= end:
        fail(400, "INVALID_RANGE", "Start must precede end")
