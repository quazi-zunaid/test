from fastapi import APIRouter

from app import models as m
from app import schemas as s
from app.dependencies import (
    DB,
    Context,
    Paging,
    check_idle,
    fail,
    replay,
    resolve_run,
    scoped,
)
from app.fixtures import fixture

router = APIRouter(prefix="/clients/{id}")


@router.post("/runs", status_code=202)
def start_run(ctx: Context, db: DB, body: s.RunRequest) -> s.RunQueued:
    if body.as_of and not replay(ctx):
        fail(400, "INVALID_AS_OF", "Only fixture replay accepts asOf")
    check_idle(ctx, db)
    queued = s.RunQueued.model_validate(fixture("run-queued"))
    resolve_run(ctx, db, queued.run_id)
    return queued


def summary(row):
    return s.RunSummary(
        run_id=row.id,
        status=row.status,
        trigger=row.trigger,
        source_mode=row.source_mode,
        as_of=row.as_of,
    )


@router.get("/runs")
def runs(ctx: Context, db: DB, page: Paging) -> s.Page[s.RunSummary]:
    return page.read(
        db, scoped(ctx, m.Run).order_by(m.Run.started_at.desc(), m.Run.id), summary
    )


@router.get("/runs/{runId}")
def run(ctx: Context, db: DB, runId: s.Id) -> s.Run:
    row = resolve_run(ctx, db, runId)
    return s.Run(
        **summary(row).model_dump(),
        client_id=ctx.id,
        stage=row.stage,
        progress=row.progress,
        started_at=row.started_at,
        ended_at=row.ended_at,
        trace=row.trace,
        error=row.error,
    )


@router.get("/scheduler")
def scheduler(ctx: Context) -> s.Scheduler:
    return s.Scheduler(
        enabled=False, last_run_at=None, next_run_at=None, timezone=ctx.timezone
    )
