"""One APScheduler process. Durable ownership is the queued run plus its sync."""

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta
from threading import Event

from app import models as m
from app import schemas as s
from app import sync
from app.api.runs import build_run, queue_run
from app.config import settings
from app.db import Session, engine
from app.intelligence.orchestrator import run_analysis
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import HTTPException
from sqlalchemy import select, text, update

from .timing import reschedule

log = logging.getLogger(__name__)
active = ("queued", "running")
interruption = "Scheduled work interrupted. Review the last sync and retry."


def failure(message):
    return {"code": "SCHEDULE_FAILED", "message": message, "retryable": True}


def recover(db):
    # The dedicated process owns only scheduled records. An API restart
    # independently recovers manual work without interrupting these rows.
    for model, scope in [
        (m.Run, m.Run.trigger == "scheduled"),
        (m.SyncJob, m.SyncJob.metrics["trigger"].astext == "scheduled"),
    ]:
        db.execute(
            update(model)
            .where(scope, model.status.in_(active))
            .values(
                status="failed", ended_at=datetime.now(UTC), error=failure(interruption)
            )
        )
    db.commit()


def claim(db, tenant, now):
    client = db.get(m.Client, tenant, with_for_update=True, populate_existing=True)
    if not client or client.status != "active":
        return None
    cfg = client.settings
    due = cfg.get("schedule_next")
    if (
        cfg.get("analysis_frequency") != "daily"
        or not due
        or datetime.fromisoformat(due) > now
    ):
        return None
    row = db.get(m.Integration, tenant)
    if (
        not row
        or row.status != "active"
        or row.config.get("_replay")
        or row.config_revision != row.validated_revision
    ):
        return None
    ctx = s.ClientContext.model_validate(client)
    body = job_id = None
    try:
        if cfg.get("sync_before_analysis", True):
            body = s.SyncRequest(
                start=now - timedelta(days=1096), end=now, incremental=True
            )
            job_id = sync.queue(db, ctx, body, scheduled=True).job_id
        # Both rows and the next due time become visible in one transaction.
        # This protects the sync-to-analysis handoff from manual submissions.
        rid = queue_run(ctx, db, s.RunRequest(), scheduled=True, sync_id=job_id)
    except HTTPException as exc:
        if exc.detail["code"] == "ACTIVE_JOB":
            return None
        # No work has started. Keep a failed attempt and consume this occurrence.
        run = build_run(ctx, db, s.RunRequest(), scheduled=True)
        run.status = "failed"
        run.ended_at = now
        run.started_at = now
        run.error = failure(
            "Cannot start scheduled work. Check provider settings and synchronize an active catalog."
        )
        db.add(run)
        reschedule(client, now)
        db.commit()
        return None
    reschedule(client, now)
    db.commit()
    return ctx, rid, job_id, body


def abort(db, ctx, rid, job_id, message):
    for model, key in [(m.Run, rid), (m.SyncJob, job_id)]:
        if key:
            db.execute(
                update(model)
                .where(
                    model.client_id == ctx.id, model.id == key, model.status.in_(active)
                )
                .values(
                    status="failed", ended_at=datetime.now(UTC), error=failure(message)
                )
            )
    db.commit()


async def trigger_due_runs(context: s.ClientContext) -> list[str]:
    if not settings.scheduler_enabled:
        return []
    with Session() as db:
        args = claim(db, context.id, datetime.now(UTC))
    if not args:
        return []
    ctx, rid, job_id, body = args
    try:
        if job_id:
            await sync.execute(ctx, job_id, body)
            with Session() as db:
                job = db.get(m.SyncJob, (ctx.id, job_id))
                if not job or job.status != "completed":
                    abort(
                        db,
                        ctx,
                        rid,
                        job_id,
                        "Synchronization failed. Check integration credentials and retry. No analysis published.",
                    )
                    return [rid]
        await run_analysis(ctx, rid)
    except (Exception, asyncio.CancelledError) as exc:
        with Session() as db:
            abort(db, ctx, rid, job_id, interruption)
        if isinstance(exc, asyncio.CancelledError):
            raise
    return [rid]


def tick():
    if not settings.scheduler_enabled:
        return
    with Session() as db:
        clients = [
            s.ClientContext.model_validate(c)
            for c in db.scalars(
                select(m.Client)
                .where(
                    m.Client.status == "active",
                    m.Client.settings["analysis_frequency"].astext == "daily",
                    m.Client.settings["schedule_next"].astext
                    <= datetime.now(UTC).isoformat(),
                )
                .order_by(m.Client.settings["schedule_next"].astext)
            )
        ]
    for ctx in clients:
        try:
            asyncio.run(trigger_due_runs(ctx))
        except Exception as exc:  # noqa: BLE001 - isolate tenant failures
            log.warning("Schedule skipped (%s)", type(exc).__name__)


def main():
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    with engine.connect() as owner:
        if not owner.scalar(text("SELECT pg_try_advisory_lock(704301)")):
            raise RuntimeError("Scheduler already active")
        owner.commit()
        with Session() as db:
            recover(db)
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(
            tick,
            "interval",
            seconds=5,
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(UTC),
        )
        scheduler.start()
        try:
            while not stop.wait(15):
                owner.execute(text("SELECT 1"))
                owner.commit()
        finally:
            scheduler.shutdown(wait=True)
            owner.invalidate()


if __name__ == "__main__":
    main()
