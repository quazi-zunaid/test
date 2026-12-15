from datetime import UTC, datetime

from fastapi import APIRouter

from app import models as m
from app import schemas as s
from app.dependencies import DB, Context, check_idle, check_range, require, scoped
from app.fixtures import fixture

router = APIRouter(prefix="/clients/{id}")


@router.post("/sync", status_code=202)
def sync(ctx: Context, db: DB, body: s.SyncRequest) -> s.SyncQueued:
    check_range(body.start, body.end)
    check_idle(ctx, db)
    job = s.SyncJob.model_validate(fixture("sync"))
    now = datetime.now(UTC)
    db.merge(
        m.SyncJob(
            id=job.job_id,
            started_at=now,
            ended_at=now,
            **job.model_dump(by_alias=False, exclude={"job_id"}),
        )
    )
    db.commit()
    return fixture("sync-queued")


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
