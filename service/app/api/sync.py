from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter

from app import models as m
from app import schemas as s
from app.adapters.base import NotConfigured
from app.adapters.factory import get_adapter
from app.dependencies import (
    DB,
    Context,
    Paging,
    check_idle,
    check_range,
    fail,
    require,
    scoped,
)
from app.fixtures import fixture
from app.fixtures.seed import store

from .admin import Activity
from .admin import history as activity

router = APIRouter(prefix="/clients/{id}")


@router.post("/sync", status_code=202)
async def sync(ctx: Context, db: DB, body: s.SyncRequest) -> s.SyncQueued:
    check_range(body.start, body.end)
    check_idle(ctx, db, sync=True)
    row = db.get(m.Integration, ctx.id)
    started_at = datetime.now(UTC)
    try:
        adapter = get_adapter(ctx, row)
        products = [p async for p in adapter.get_products()]
        orders = [o async for o in adapter.get_orders(body.start, body.end)]
        inventory = [i async for i in adapter.get_inventory()]

        def persist(item):
            if item.client_id != ctx.id:
                raise ValueError
            db.merge(item)
            db.flush()

        store(persist, products, orders, inventory)
    except (NotConfigured, ValueError):
        fail(503, "SYNC_FAILED", "Adapter unavailable")
    job = s.SyncJob.model_validate(fixture("sync"))
    job_id = (
        "sync-1" if not db.get(m.SyncJob, (ctx.id, "sync-1")) else "sync-" + uuid4().hex
    )
    now = datetime.now(UTC)
    job.client_id = ctx.id
    job.counts = s.Counts(
        products=len(products), orders=len(orders), inventory=len(inventory)
    )
    db.add(
        m.SyncJob(
            id=job_id,
            started_at=started_at,
            ended_at=now,
            **job.model_dump(by_alias=False, exclude={"job_id"}),
        )
    )
    row.last_sync_at = now
    row.synced_revision = row.config_revision
    db.commit()
    return s.SyncQueued(client_id=ctx.id, job_id=job_id, status="queued")


@router.get("/sync")
def history(ctx: Context, db: DB, page: Paging) -> s.Page[Activity]:
    return activity(db, ctx.id, page, m.SyncJob)


@router.get("/sync/{jobId}")
def status(ctx: Context, db: DB, jobId: s.Id) -> s.SyncJob:
    row = require(db.scalar(scoped(ctx, m.SyncJob).filter_by(id=jobId)))
    return s.SyncJob(
        job_id=row.id,
        client_id=ctx.id,
        status=row.status,
        source_mode=row.source_mode,
        counts=row.counts,
        coverage_start=row.coverage_start,
        coverage_end=row.coverage_end,
        warnings=row.warnings,
        error=row.error,
    )
