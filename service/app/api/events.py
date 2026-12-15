from fastapi import APIRouter
from sqlalchemy import select

from app import models as m
from app import schemas as s
from app.dependencies import DB, Context, Paging, RunId, resolve_run, scoped

router = APIRouter(prefix="/clients/{id}")


@router.get("/events")
def events(
    ctx: Context,
    db: DB,
    page: Paging,
    run_id: RunId = None,
    type: s.EventType | None = None,
    verified: bool | None = None,
) -> s.Page[s.Event]:
    run = resolve_run(ctx, db, run_id)
    ids = select(m.RunEvent.event_id).filter_by(
        client_id=ctx.id, run_id=run.id if run else None
    )
    stmt = (
        scoped(ctx, m.Event)
        .where(m.Event.id.in_(ids))
        .order_by(m.Event.start_date, m.Event.id)
    )
    if type:
        stmt = stmt.where(m.Event.type == type)
    if verified is not None:
        stmt = stmt.where(m.Event.verified == verified)
    return page.read(db, stmt)
