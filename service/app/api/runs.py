from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from app import models as m
from app import schemas as s
from app.config import settings
from app.dependencies import (
    DB,
    Context,
    Paging,
    check_idle,
    fail,
    replay,
    require,
    resolve_run,
    scoped,
)
from app.intelligence import orchestrator
from app.intelligence.pipeline import Analysis
from fastapi import APIRouter, BackgroundTasks

router = APIRouter(prefix="/clients/{id}")


@router.post("/runs", status_code=202)
def start_run(
    ctx: Context, db: DB, body: s.RunRequest, tasks: BackgroundTasks
) -> s.RunQueued:
    offline = settings.app_mode == "fixture"
    if body.as_of and not (offline and replay(ctx)):
        fail(400, "INVALID_AS_OF", "Only fixture replay accepts asOf")
    check_idle(ctx, db)
    run_id = ("simulation-" if offline else "providers-") + uuid4().hex
    integration = db.get(m.Integration, ctx.id)
    legacy = ctx.id == "demo-commerce" and bool(integration.config.get("_replay"))
    as_of = (
        (
            body.as_of
            or date.fromisoformat(
                db.get(m.Integration, ctx.id).config.get(
                    "referenceDate", settings.demo_as_of.isoformat()
                )
            )
        )
        if replay(ctx) and (offline or not legacy)
        else datetime.now(ZoneInfo(ctx.timezone)).date()
    )
    report = Analysis(
        mock_analytics=legacy,
        commerce_mode=ctx.adapter_type,
        mapping_mode=settings.app_mode,
        calculation_mode="fixture" if legacy else "computed",
        run_id=run_id,
        horizon_days=body.horizon_days
        if "horizon_days" in body.model_fields_set
        else db.get(m.Client, ctx.id).settings.get(
            "forecast_horizon_days", settings.forecast_horizon_days
        ),
        discovery_mode=settings.app_mode,
    )
    db.add(
        m.Run(
            client_id=ctx.id,
            id=run_id,
            status="queued",
            stage="queued",
            progress=0,
            trigger="manual",
            source_mode="fixture" if ctx.adapter_type == "synthetic" else "live",
            as_of=as_of,
            trace=[],
            analysis=report.model_dump(mode="json"),
        )
    )
    db.commit()
    tasks.add_task(orchestrator.worker, ctx, run_id)
    return s.RunQueued(run_id=run_id, client_id=ctx.id, status="queued")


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
        db,
        scoped(ctx, m.Run).order_by(
            (m.Run.id == "run-1").asc(), m.Run.started_at.desc(), m.Run.id
        ),
        summary,
    )


@router.get("/runs/{runId}")
def run(ctx: Context, db: DB, runId: s.Id) -> s.Run:
    return orchestrator.status(resolve_run(ctx, db, runId))


@router.get("/runs/{runId}/report")
def report(ctx: Context, db: DB, runId: s.Id) -> Analysis:
    return Analysis.model_validate(require(resolve_run(ctx, db, runId).analysis))


@router.get("/scheduler")
def scheduler(ctx: Context) -> s.Scheduler:
    return s.Scheduler(
        enabled=False, last_run_at=None, next_run_at=None, timezone=ctx.timezone
    )
