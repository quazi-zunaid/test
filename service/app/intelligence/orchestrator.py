import asyncio
import logging
from datetime import UTC, datetime
from time import perf_counter

from app import models as m
from app import schemas as s
from app.config import settings
from app.db import Session
from app.integrations import llm
from sqlalchemy import select

from .computed import ComputedPipeline
from .pipeline import Focus, Pipeline, Step

# The catalog snapshot is always taken first. Seven bounded agent turns remain,
# with an eighth for the final tool output acknowledgement.
STAGES = [
    ("get_catalog_summary", "sync", 10, "Read active SKUs"),
    ("discover_events", "discovery", 25, "Discover sourced regional events"),
    (
        "map_event_products",
        "mapping",
        40,
        "Map eligible events. Prioritize one verified eventId or use null for all.",
    ),
    (
        "get_sales_evidence",
        "forecast",
        50,
        "Measure historical sales and event associations",
    ),
    (
        "forecast_demand",
        "forecast",
        65,
        "Request demand scenarios from the forecast tool",
    ),
    (
        "analyze_inventory",
        "inventory",
        80,
        "Run stock analysis and persist recommendations",
    ),
    ("get_run_recommendations", "inventory", 90, "Read consolidated SKU results"),
    ("generate_summary", "summary", 98, "Generate an evidence-grounded summary"),
]


def status(row):
    return s.Run(
        run_id=row.id,
        **{key: getattr(row, key) for key in s.Run.model_fields if key != "run_id"},
    )


def save(work):
    # Disable takes the same lock before marking jobs failed. Neither a pending
    # stage nor finalization may overwrite cancellation or publish its writes.
    with work.db.no_autoflush:
        state = work.db.scalar(
            select(m.Run.status)
            .filter_by(client_id=work.ctx.id, id=work.run.id)
            .with_for_update()
        )
    if state == "failed":
        work.db.rollback()
        return False
    work.run.analysis = work.report.model_dump(mode="json")
    work.run.trace = [
        step.model_dump(mode="json", include=set(s.Trace.model_fields))
        for step in work.report.steps
    ]
    work.db.commit()
    return True


async def execute(work):
    agent = None
    for name, stage, progress, description in STAGES:
        work.run.stage = stage
        if not save(work):
            raise RuntimeError("Stopped")
        started = perf_counter()
        warnings = len(work.report.warnings)
        args = Focus(eventId=None) if name == "map_event_products" else llm.Empty()
        driver = "server"
        if agent:
            try:
                _, args = await agent.choose({name: (type(args), description)})
                driver = "openai"
            except llm.ProviderError:
                work.report.warnings.append(
                    "Agent selection unavailable. Continuing required stages locally."
                )
                driver = "fallback"
                agent = None
        try:
            count, result = await getattr(work, name)(args)
        except (Exception, asyncio.CancelledError):
            work.report.steps.append(
                Step(
                    tool=name,
                    stage=stage,
                    progress=work.run.progress,
                    status="failed",
                    duration_ms=int((perf_counter() - started) * 1000),
                    driver=driver,
                    result_count=0,
                    result={},
                )
            )
            raise
        work.run.progress = progress
        work.report.steps.append(
            Step(
                tool=name,
                stage=stage,
                progress=progress,
                status="partial"
                if len(work.report.warnings) > warnings
                else "completed",
                duration_ms=int((perf_counter() - started) * 1000),
                driver=driver,
                result_count=count,
                result=result,
            )
        )
        if not save(work):
            raise RuntimeError("Stopped")
        if agent:
            agent.respond(result)
        elif name == "get_catalog_summary" and settings.app_mode == "live":
            agent = llm.Agent(
                work.ctx,
                "Coordinate an inventory simulation. Use each required tool once. Prioritize only verified events. Never supply a client or run identifier.",
                "Analyze the active catalog for "
                + work.ctx.region
                + " with categories "
                + str(result["categories"]),
            )
    if agent:
        try:
            await agent.choose({}, required=False)
        except llm.ProviderError:
            work.report.warnings.append("Final agent acknowledgement unavailable")


def worker(context: s.ClientContext, run_id: str):
    # FastAPI schedules synchronous background tasks in its worker pool.
    # Keep the session and blocking PostgreSQL operations off the HTTP loop.
    asyncio.run(run_analysis(context, run_id))


async def run_analysis(context: s.ClientContext, run_id: str) -> s.Run:
    with Session() as db:
        run = db.scalar(
            select(m.Run).filter_by(client_id=context.id, id=run_id).with_for_update()
        )
        if run and run.status == "failed":
            return status(run)
        if not run or not run.analysis or run.status != "queued":
            raise ValueError("No eligible queued run")
        pipeline = (
            Pipeline
            if run.analysis.get("mockAnalytics", True)
            and context.id == "demo-commerce"
            and db.get(m.Integration, context.id).config.get("_replay")
            else ComputedPipeline
        )
        work = pipeline(context, run, db)
        run.status = "running"
        run.started_at = datetime.now(UTC)
        save(work)
        try:
            async with asyncio.timeout(180):
                await execute(work)
            run.stage = "done"
            run.progress = 100
            run.status = "partial" if work.report.warnings else "completed"
            if work.report.warnings:
                run.error = s.Error(
                    code="DEGRADED",
                    message="Some stages were incomplete. See the run report.",
                    retryable=True,
                ).model_dump()
        except (Exception, asyncio.CancelledError) as exc:
            db.rollback()
            logging.getLogger(__name__).warning(
                "Analysis failed at %s (%s)", run.stage, type(exc).__name__
            )
            run.status = "failed"
            run.error = s.Error(
                code="ANALYSIS_FAILED",
                message="Analysis could not finish.",
                retryable=True,
            ).model_dump()
            if isinstance(exc, asyncio.CancelledError):
                raise
        finally:
            run.ended_at = datetime.now(UTC)
            save(work)
        return status(run)
