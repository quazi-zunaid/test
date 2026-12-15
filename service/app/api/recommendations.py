from typing import Annotated

from fastapi import APIRouter, Query

from app import models as m
from app import schemas as s
from app.dependencies import DB, Context, Paging, RunId, require, resolve_run, scoped

router = APIRouter(prefix="/clients/{id}")


def for_run(ctx, db, run_id):
    run = resolve_run(ctx, db, run_id)
    return scoped(ctx, m.Recommendation).filter_by(run_id=run.id if run else None)


@router.get("/recommendations")
def recommendations(
    ctx: Context,
    db: DB,
    page: Paging,
    run_id: RunId = None,
    event_id: Annotated[s.Id | None, Query(alias="eventId")] = None,
    risk: s.Risk | None = None,
    sku: s.Id | None = None,
) -> s.Page[s.Recommendation]:
    stmt = for_run(ctx, db, run_id).order_by(m.Recommendation.sku)
    if event_id:
        stmt = stmt.where(m.Recommendation.event_ids.contains([event_id]))
    if risk:
        stmt = stmt.filter_by(risk=risk)
    if sku:
        stmt = stmt.filter_by(sku=sku)
    return page.read(db, stmt)


@router.get("/recommendations/{sku}")
def detail(
    ctx: Context, db: DB, sku: s.Id, run_id: RunId = None
) -> s.RecommendationDetail:
    row = require(db.scalar(for_run(ctx, db, run_id).filter_by(sku=sku)))
    return s.RecommendationDetail(
        recommendation=row, history=[], forecast=[], stock_timeline=[]
    )
