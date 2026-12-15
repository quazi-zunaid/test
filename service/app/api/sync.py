from fastapi import APIRouter, BackgroundTasks

from app import models as m
from app import schemas as s
from app import sync
from app.dependencies import DB, Context, Paging, require, scoped

from .admin import Activity
from .admin import history as activity

router = APIRouter(prefix="/clients/{id}")


@router.post("/sync", status_code=202)
def start(
    ctx: Context, db: DB, body: s.SyncRequest, tasks: BackgroundTasks
) -> s.SyncQueued:
    queued = sync.queue(db, ctx, body)
    tasks.add_task(sync.worker, ctx, queued.job_id, body)
    return queued


@router.get("/sync")
def history(ctx: Context, db: DB, page: Paging) -> s.Page[Activity]:
    return activity(db, ctx.id, page, m.SyncJob)


@router.get("/sync/{jobId}")
def status(ctx: Context, db: DB, jobId: s.Id) -> s.SyncJob:
    return sync.result(require(db.scalar(scoped(ctx, m.SyncJob).filter_by(id=jobId))))
