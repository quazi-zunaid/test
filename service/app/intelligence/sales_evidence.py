"""Batched normalized sales. None/NaN is an unobserved day, never a zero."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from app import models as m
from sqlalchemy import Date, and_, func, or_, select, text


def midnight(day, zone):
    return datetime.combine(day, time.min, ZoneInfo(zone))


def load_sales(db, ctx, cutoff, products):
    integration = db.get(m.Integration, ctx.id)
    checkpoint = integration.checkpoint or {}
    job = db.scalar(
        select(m.SyncJob)
        .filter_by(client_id=ctx.id, status="completed")
        .order_by(m.SyncJob.ended_at.desc())
        .limit(1)
    )
    start = end = cutoff
    zone = ZoneInfo(ctx.timezone)
    if checkpoint and integration.synced_revision == integration.config_revision:
        first, last = [
            datetime.fromisoformat(checkpoint[key]).astimezone(zone)
            for key in ("start", "end")
        ]
        end = min(cutoff, last.date())
        start = min(
            end,
            max(
                cutoff - timedelta(days=1096),
                first.date() + timedelta(days=int(first.time() != time.min)),
            ),
        )
    o, line = m.Order, m.OrderLine
    valid = and_(o.status.in_(["completed", "confirmed"]), o.is_test.is_(False))
    net = and_(
        line.net_qty.between(0, line.ordered_qty),
        or_(
            line.cancelled_qty.is_(None),
            line.returned_qty.is_(None),
            line.net_qty == line.ordered_qty - line.cancelled_qty - line.returned_qty,
        ),
    )
    ok = and_(valid, net)
    scope = [
        o.client_id == ctx.id,
        o.ordered_at >= midnight(start, ctx.timezone),
        o.ordered_at < midnight(end, ctx.timezone),
    ]
    join = and_(
        line.client_id == o.client_id, line.external_order_id == o.external_order_id
    )
    # Fresh tenants may have no planner statistics yet. Both sides have
    # thousands of rows, so avoid quadratic nested loops for this stage.
    db.execute(text("SET LOCAL enable_nestloop = off"))
    orders = func.count(func.distinct(o.external_order_id))
    total, eligible, flags, unknown = db.execute(
        select(
            orders,
            orders.filter(ok),
            orders.filter(o.is_test.is_(None)),
            func.count().filter(line.net_qty.is_(None)),
        )
        .select_from(o)
        .outerjoin(line, join)
        .where(*scope)
    ).one()
    day = func.timezone(ctx.timezone, o.ordered_at).cast(Date)
    stmt = (
        select(
            line.sku,
            day,
            func.sum(line.net_qty).filter(ok),
            func.count().filter(ok),
            func.bool_or(
                or_(o.is_test.is_(None), and_(valid, or_(line.net_qty.is_(None), ~net)))
            ),
        )
        .select_from(o)
        .join(line, join)
        .where(*scope, line.sku.in_(products))
        .group_by(line.sku, day)
    )
    dates = pd.date_range(start, periods=(end - start).days)
    series = {sku: np.full(len(dates), np.nan) for sku in products}
    ambiguous = {sku: [] for sku in products}
    observations = 0
    for sku, d, qty, n, bad in db.execute(stmt):
        i = (d - start).days
        if bad:
            ambiguous[sku].append(i)
        elif qty is not None and products[sku].unit_of_measure == "EA":
            series[sku][i] = int(qty)
            observations += n
    for sku, x in series.items():
        known = np.flatnonzero(np.isfinite(x))
        if known.size:
            tail = x[known[0] :]
            tail[np.isnan(tail)] = 0
            x[ambiguous[sku]] = np.nan
    return series, {
        "start": str(start),
        "endExclusive": str(end),
        "coverageDays": len(dates),
        "gapDays": (cutoff - end).days,
        "totalOrders": total,
        "eligibleOrders": eligible,
        "excludedOrders": total - eligible,
        "unknownTestFlags": flags,
        "unknownNetQuantities": unknown,
        "observations": observations,
        "uncertainSkuDays": sum(map(len, ambiguous.values())),
        "syncId": job.id if job else None,
        "lastSyncAt": integration.last_sync_at.isoformat()
        if integration.last_sync_at
        else None,
        "revision": integration.synced_revision,
        "availability": "First eligible sale through coverage end assumed listed. Earlier availability and historical stockouts unknown.",
    }
