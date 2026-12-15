"""One durable job per sync. Data and checkpoint commit together."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert

from app import models as m
from app import schemas as s
from app.adapters.factory import get_adapter
from app.db import Session
from app.dependencies import check_idle, check_range

BATCH = 400


def queue(db, ctx, body, *, scheduled=False):
    check_range(body.start, body.end)
    check_idle(ctx, db, sync=True)
    row = db.get(m.Integration, ctx.id)
    job_id = (
        "sync-1" if not db.get(m.SyncJob, (ctx.id, "sync-1")) else "sync-" + uuid4().hex
    )
    db.add(
        m.SyncJob(
            client_id=ctx.id,
            id=job_id,
            started_at=datetime.now(UTC),
            status="queued",
            source_mode="fixture" if ctx.adapter_type == "synthetic" else "live",
            counts={"products": 0, "orders": 0, "inventory": 0},
            warnings=[],
            metrics=s.SyncMetrics(
                config_revision=row.config_revision,
                trigger="scheduled" if scheduled else "manual",
            ).model_dump(),
        )
    )
    if not scheduled:
        db.commit()
    return s.SyncQueued(client_id=ctx.id, job_id=job_id, status="queued")


def upsert(db, model, rows, stats, parents=None):
    table = model.__table__
    keys = [c.name for c in table.primary_key]

    def identity(row):
        return tuple(row[k] for k in keys)

    data = {identity(row): row for row in rows}
    stats.fetched += len(rows)
    if not data and not parents:
        return
    pk = tuple_(*table.primary_key)
    lookup = (
        pk.in_(list(data))
        if parents is None
        else tuple_(*(table.c[k] for k in keys[:-1])).in_(parents)
    )
    old = {
        identity(row): row for row in db.execute(select(table).where(lookup)).mappings()
    }
    if parents is not None and (removed := old.keys() - data.keys()):
        # A complete replacement order or snapshot supersedes its old children.
        db.execute(delete(table).where(pk.in_(list(removed))))
    changed = []
    for key, row in data.items():
        if key not in old:
            stats.inserted += 1
        elif all(old[key][k] == v for k, v in row.items()):
            continue
        else:
            stats.updated += 1
        changed.append(row)
    stats.skipped += len(rows) - len(changed)
    for offset in range(0, len(changed), BATCH):
        stmt = insert(table).values(changed[offset : offset + BATCH])
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=keys,
                set_={k: stmt.excluded[k] for k in rows[0] if k not in keys},
            )
        )


def write(db, ctx, items, stats):
    if any(x.client_id != ctx.id for x in items):
        raise ValueError("Scope mismatch")

    def dump(item, *exclude):
        return item.model_dump(by_alias=False, exclude=set(exclude))

    if isinstance(items[0], s.Product):
        upsert(db, m.Product, [dump(i) for i in items], stats)
    elif isinstance(items[0], s.Order):
        upsert(db, m.Order, [dump(i, "lines") for i in items], stats)
        upsert(
            db,
            m.OrderLine,
            [
                dict(
                    client_id=ctx.id,
                    external_order_id=o.external_order_id,
                    **dump(line),
                )
                for o in items
                for line in o.lines
            ],
            stats,
            [(ctx.id, o.external_order_id) for o in items],
        )
    else:
        upsert(
            db,
            m.Inventory,
            [
                dict(
                    **dump(i, "inbound_shipments"),
                    inbound_known=i.inbound_shipments is not None,
                )
                for i in items
            ],
            stats,
        )
        upsert(
            db,
            m.InboundShipment,
            [
                dict(
                    client_id=ctx.id,
                    sku=i.sku,
                    location_id=i.location_id,
                    **dump(shipment),
                )
                for i in items
                for shipment in i.inbound_shipments or []
            ],
            stats,
            [(ctx.id, i.sku, i.location_id) for i in items],
        )


def publish(key, stats, counts):
    # Independent short transactions make progress visible before data is published.
    with Session() as db:
        changed = db.execute(
            update(m.SyncJob)
            .where(
                m.SyncJob.client_id == key[0],
                m.SyncJob.id == key[1],
                m.SyncJob.status == "running",
            )
            .values(metrics=stats.model_dump(), counts=counts)
        )
        db.commit()
        if not changed.rowcount:
            raise RuntimeError("Job stopped")


async def ingest(db, ctx, job, body, stats):
    row = db.get(m.Integration, ctx.id)
    adapter = get_adapter(ctx, row)
    start, end = adapter.window(body.start, body.end)
    previous = row.checkpoint or {}
    # A new synthetic scenario replaces just the simulator's prior order IDs.
    # This transaction also owns the replacement rows and rolls back on any failure.
    if (
        ctx.adapter_type == "synthetic"
        and not previous
        and row.config_revision > 1
        and not row.config.get("_replay")
    ):
        for table in (m.OrderLine, m.Order):
            db.execute(
                delete(table).where(
                    table.client_id == ctx.id,
                    table.external_order_id.startswith("sim-"),
                )
            )
        db.execute(
            update(m.Product)
            .where(
                m.Product.client_id == ctx.id,
                m.Product.external_product_id.op("~")("^p-[0-9]+$"),
            )
            .values(active=False)
            .execution_options(synchronize_session=False)
        )
        for table in (m.InboundShipment, m.Inventory):
            db.execute(
                delete(table).where(
                    table.client_id == ctx.id,
                    table.location_id.in_(("central", "east")),
                )
            )

    since = start
    if (
        body.incremental
        and adapter.incremental
        and previous
        and datetime.fromisoformat(previous["start"]) <= start
    ):
        since = max(
            start, min(end, datetime.fromisoformat(previous["end"]) - timedelta(days=1))
        )
        stats.incremental = True
    counts = dict(job.counts)
    for name, stream, progress in (
        ("products", adapter.get_products(), 5),
        ("orders", adapter.get_orders(since, end), 25),
        ("inventory", adapter.get_inventory(), 85),
    ):
        stats.stage = name
        stats.progress = progress
        batch = []
        async for item in stream:
            batch.append(item)
            if len(batch) == BATCH:
                write(db, ctx, batch, stats)
                counts[name] += len(batch)
                batch.clear()
                if counts[name] % (BATCH * 5) == 0:
                    publish((ctx.id, job.id), stats, counts)
        if batch:
            write(db, ctx, batch, stats)
            counts[name] += len(batch)
        publish((ctx.id, job.id), stats, counts)
    client = db.get(m.Client, ctx.id, with_for_update=True, populate_existing=True)
    db.refresh(job, with_for_update=True)
    db.refresh(row)
    if (
        client.status != "active"
        or job.status != "running"
        or row.status != "active"
        or row.config_revision != stats.config_revision
    ):
        raise RuntimeError("Configuration changed")
    row.checkpoint = {"start": start.isoformat(), "end": end.isoformat()}
    row.synced_revision = row.config_revision
    row.last_sync_at = job.ended_at = datetime.now(UTC)
    stats.progress = 100
    stats.stage = job.status = "completed"
    job.metrics = stats.model_dump()
    job.counts = counts
    job.coverage_start = start.date()
    job.coverage_end = (end - timedelta(microseconds=1)).date()
    job.warnings = adapter.warnings
    db.commit()


async def execute(ctx, job_id, body):
    key = (ctx.id, job_id)
    with Session() as db:
        job = db.get(m.SyncJob, key, with_for_update=True)
        if not job or job.status != "queued":
            return
        stats = s.SyncMetrics.model_validate(job.metrics)
        job.status = "running"
        db.commit()
        try:
            async with asyncio.timeout(1800):
                await ingest(db, ctx, job, body, stats)
        except (Exception, asyncio.CancelledError) as exc:
            db.rollback()
            job = db.get(m.SyncJob, key, with_for_update=True, populate_existing=True)
            if job.status == "running":
                stats.inserted = stats.updated = 0
                job.status = "failed"
                job.ended_at = datetime.now(UTC)
                job.metrics = stats.model_dump()
                job.error = s.Error(
                    code="SYNC_FAILED",
                    message="Synchronization failed during "
                    + stats.stage
                    + ". Check access and retry.",
                    retryable=True,
                ).model_dump()
                db.commit()
            if isinstance(exc, asyncio.CancelledError):
                raise


def worker(ctx, job_id, body):
    asyncio.run(execute(ctx, job_id, body))


def result(row):
    return s.SyncJob(
        job_id=row.id,
        **{k: getattr(row, k) for k in s.SyncJob.model_fields if k != "job_id"},
    )


async def sync_client(
    context: s.ClientContext, start: datetime, end: datetime
) -> s.SyncJob:
    body = s.SyncRequest(start=start, end=end, incremental=True)
    with Session() as db:
        ctx = s.ClientContext.model_validate(db.get(m.Client, context.id))
        queued = queue(db, ctx, body)
    await execute(ctx, queued.job_id, body)
    with Session() as db:
        return result(db.get(m.SyncJob, (ctx.id, queued.job_id)))
