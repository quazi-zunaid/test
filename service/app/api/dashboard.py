from app import models as m
from app import schemas as s
from app.dependencies import DB, Context, replay, resolve_run, scoped
from app.fixtures import fixture
from fastapi import APIRouter

from .clients import counts

router = APIRouter(prefix="/clients/{id}")


def total(rows, field):
    quantities = [getattr(r, field) for r in rows]
    return sum(quantities) if quantities and None not in quantities else None


@router.get("/dashboard", response_model_exclude_unset=True)
def dashboard(ctx: Context, db: DB) -> s.Dashboard:
    run = resolve_run(ctx, db, None)
    if run and run.id == "run-1" and ctx.id == fixture("dashboard")["clientId"]:
        if db.get(m.Integration, ctx.id).config.get("_replay"):
            return fixture("dashboard")
        run = None
    kpis = None
    summary = (
        "No completed simulation." if replay(ctx) else "Integration not configured."
    )
    if ctx.adapter_type == "kibo" and db.get(m.Integration, ctx.id).last_sync_at:
        summary = "Synchronized catalog. No completed analysis."
    if run:
        rows = list(db.scalars(scoped(ctx, m.Recommendation).filter_by(run_id=run.id)))
        computed = not run.analysis.get("mockAnalytics", True)
        measurable = [
            r
            for r in rows
            if r.currency == ctx.currency and r.revenue_at_risk is not None
        ]
        kpis = s.KPIs(
            forecasted_skus=sum(r.forecast_qty is not None for r in rows)
            if computed
            else None,
            critical_shortages=sum(r.risk == "critical" for r in rows)
            if computed
            else None,
            unknown_exposures=len(rows) - len(measurable),
            upcoming_events=sum(e["verified"] for e in run.analysis["events"])
            if computed
            else len(run.analysis["events"]),
            at_risk_skus=sum(r.risk in {"critical", "high", "medium"} for r in rows),
            recommended_units=total(rows, "restock_qty"),
            revenue_at_risk=total(measurable, "revenue_at_risk")
            if all(r.currency == ctx.currency for r in rows)
            else None,
            currency=ctx.currency,
        )
        summary = (
            f"Computed on {ctx.adapter_type} data with {run.analysis['discoveryMode']} events. "
            if computed
            else "Synthetic simulation with mock analytics. "
            if replay(ctx)
            else "Live inputs with mock analytics. "
        ) + run.analysis["summary"]["summary"]
    return s.Dashboard(
        client_id=ctx.id,
        run_id=run.id if run else None,
        source_mode="fixture" if replay(ctx) else "live",
        as_of=run.as_of if run else None,
        stale=bool(
            run
            and (
                run.status == "partial"
                or (
                    (last_sync := db.get(m.Integration, ctx.id).last_sync_at)
                    and run.ended_at
                    and last_sync > run.ended_at
                )
            )
        ),
        kpis=kpis,
        coverage=counts(ctx, db),
        summary=summary,
        next_scheduled_run_at=db.get(m.Client, ctx.id).settings.get("schedule_next"),
    )
