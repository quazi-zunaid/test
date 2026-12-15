from fastapi import APIRouter

from app import models as m
from app import schemas as s
from app.dependencies import DB, Context, replay, resolve_run, scoped
from app.fixtures import fixture

from .clients import counts

router = APIRouter(prefix="/clients/{id}")


def total(rows, field):
    quantities = [getattr(r, field) for r in rows]
    return sum(quantities) if quantities and None not in quantities else None


@router.get("/dashboard")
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
        kpis = s.KPIs(
            upcoming_events=len(run.analysis["events"]),
            at_risk_skus=sum(r.risk in {"critical", "high", "medium"} for r in rows),
            recommended_units=total(rows, "restock_qty"),
            revenue_at_risk=total(rows, "revenue_at_risk")
            if all(r.currency == ctx.currency for r in rows)
            else None,
            currency=ctx.currency,
        )
        summary = (
            "Synthetic simulation with mock analytics. "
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
        next_scheduled_run_at=None,
    )
