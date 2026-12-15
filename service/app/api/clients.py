from fastapi import APIRouter
from sqlalchemy import func, select

from app import models as m
from app import schemas as s
from app.api.auth import Actor
from app.dependencies import DB, Context, Paging, check_range, replay, scoped

router = APIRouter()


def describe(ctx, row):
    ready = (
        (replay(ctx) or ctx.adapter_type == "kibo") and row and row.status == "active"
    )
    return s.Client(
        **ctx.model_dump(),
        integration_status="ready" if ready else "not_configured",
        source_mode="fixture" if replay(ctx) else "live",
        last_sync_at=row.last_sync_at if row else None,
    )


def counts(ctx, db):
    def count(table):
        stmt = scoped(ctx, table)
        if table is m.Product and ctx.adapter_type == "synthetic":
            stmt = stmt.where(m.Product.active.is_(True))
        return db.scalar(select(func.count()).select_from(stmt.subquery()))

    return s.Counts(
        products=count(m.Product), orders=count(m.Order), inventory=count(m.Inventory)
    )


@router.get("/clients")
def clients(db: DB, page: Paging, user: Actor) -> s.Page[s.Client]:
    return page.read(
        db,
        select(m.Client)
        .where(m.Client.id.in_([a.client_id for a in user.memberships]))
        .order_by(m.Client.id),
        lambda row: describe(
            s.ClientContext.model_validate(row), db.get(m.Integration, row.id)
        ),
    )


@router.get("/clients/{id}/products")
def products(
    ctx: Context, db: DB, page: Paging, sku: s.Id | None = None
) -> s.Page[s.Product]:
    stmt = scoped(ctx, m.Product).order_by(m.Product.sku)
    if ctx.adapter_type == "synthetic":
        stmt = stmt.where(m.Product.active.is_(True))
    if sku:
        stmt = stmt.where(m.Product.sku == sku)
    return page.read(db, stmt)


@router.get("/clients/{id}/inventory")
def inventory(
    ctx: Context, db: DB, page: Paging, sku: s.Id | None = None
) -> s.Page[s.Inventory]:
    stmt = scoped(ctx, m.Inventory).order_by(m.Inventory.sku, m.Inventory.location_id)
    if sku:
        stmt = stmt.where(m.Inventory.sku == sku)

    def expand(row):
        shipments = (
            scoped(ctx, m.InboundShipment)
            .filter_by(sku=row.sku, location_id=row.location_id)
            .order_by(m.InboundShipment.shipment_id)
        )
        data = {
            k: getattr(row, k)
            for k in s.Inventory.model_fields
            if k != "inbound_shipments"
        }
        return s.Inventory(
            **data,
            inbound_shipments=list(db.scalars(shipments))
            if row.inbound_known
            else None,
        )

    return page.read(db, stmt, expand)


@router.get("/clients/{id}/orders")
def orders(
    ctx: Context,
    db: DB,
    page: Paging,
    start: s.Timestamp | None = None,
    end: s.Timestamp | None = None,
) -> s.Page[s.Order]:
    check_range(start, end)
    stmt = scoped(ctx, m.Order).order_by(m.Order.ordered_at, m.Order.external_order_id)
    if start:
        stmt = stmt.where(m.Order.ordered_at >= start)
    if end:
        stmt = stmt.where(m.Order.ordered_at < end)

    def expand(row):
        lines = (
            scoped(ctx, m.OrderLine)
            .filter_by(external_order_id=row.external_order_id)
            .order_by(m.OrderLine.external_line_id)
        )
        data = {k: getattr(row, k) for k in s.Order.model_fields if k != "lines"}
        return s.Order(**data, lines=list(db.scalars(lines)))

    return page.read(db, stmt, expand)
