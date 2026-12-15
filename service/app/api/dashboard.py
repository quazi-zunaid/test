from fastapi import APIRouter

from app import schemas as s
from app.dependencies import DB, Context, replay, resolve_run
from app.fixtures import fixture

from .clients import counts

router = APIRouter(prefix="/clients/{id}")


@router.get("/dashboard")
def dashboard(ctx: Context, db: DB) -> s.Dashboard:
    run = resolve_run(ctx, db, None)
    data = fixture("dashboard")
    if run and run.id == data["runId"]:
        return data
    return s.Dashboard(
        client_id=ctx.id,
        run_id=None,
        source_mode="fixture" if replay(ctx) else "live",
        as_of=None,
        stale=False,
        kpis=None,
        coverage=counts(ctx, db),
        summary="No completed replay."
        if replay(ctx)
        else "Integration not configured.",
        next_scheduled_run_at=None,
    )
