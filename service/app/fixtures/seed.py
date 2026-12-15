"""Insert missing fixture records without replacing existing business data."""

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app import models as m
from app import schemas as s
from app.config import settings
from app.db import Session as SessionFactory

from . import fixture


def seed(db: Session):
    for client in s.Page[s.Client].model_validate(fixture("clients")).items:
        values = client.model_dump(
            by_alias=False, include=set(s.ClientContext.model_fields)
        )
        if client.adapter_type == "kibo":
            values.update(region=settings.kibo_region)
        else:
            values.update(
                region=settings.demo_region, timezone=settings.analysis_timezone
            )
        if not db.get(m.Client, client.id):
            db.add(m.Client(**values, settings={}))
        db.flush()
        if not db.get(m.Integration, client.id):
            demo = client.adapter_type == "synthetic" and (
                settings.app_mode == "fixture"
                or settings.synthetic_intelligence_enabled
            )
            db.add(
                m.Integration(
                    client_id=client.id,
                    adapter_type=client.adapter_type,
                    status="active" if demo else "unconfigured",
                    config_revision=int(demo),
                    validated_revision=1 if demo else None,
                    synced_revision=1 if demo else None,
                    config={"historyYears": 3, "productCount": 1, "_replay": True}
                    if demo
                    else {},
                )
            )
    db.flush()
    if settings.app_mode != "fixture" and not settings.synthetic_intelligence_enabled:
        return

    def save(row):
        if row.client_id != "demo-commerce":
            raise ValueError("Unexpected replay tenant")

        if not db.get(
            type(row),
            tuple(getattr(row, col.name) for col in inspect(type(row)).primary_key),
        ):
            db.add(row)
        db.flush()

    store(
        save,
        s.Page[s.Product].model_validate(fixture("products")).items,
        s.Page[s.Order].model_validate(fixture("orders")).items,
        s.Page[s.Inventory].model_validate(fixture("inventory")).items,
    )
    if settings.app_mode != "fixture":
        return
    run = s.Run.model_validate(fixture("run"))
    save(m.Run(id=run.run_id, **run.model_dump(by_alias=False, exclude={"run_id"})))
    for event in s.Page[s.Event].model_validate(fixture("events")).items:
        data = event.model_dump(
            by_alias=False, exclude={"sources", "historical_occurrences"}
        )
        save(
            m.Event(
                **data,
                sources=[x.model_dump(mode="json") for x in event.sources],
                historical_occurrences=[
                    x.model_dump(mode="json") for x in event.historical_occurrences
                ],
            )
        )
        save(
            m.RunEvent(client_id=event.client_id, run_id=run.run_id, event_id=event.id)
        )
    for rec in (
        s.Page[s.Recommendation].model_validate(fixture("recommendations")).items
    ):
        save(m.Recommendation(**rec.model_dump(by_alias=False)))


def store(save, products, orders, inventory):
    for product in products:
        save(m.Product(**product.model_dump(by_alias=False)))
    for order in orders:
        save(m.Order(**order.model_dump(by_alias=False, exclude={"lines"})))
        for line in order.lines:
            save(
                m.OrderLine(
                    client_id=order.client_id,
                    external_order_id=order.external_order_id,
                    **line.model_dump(by_alias=False),
                )
            )
    for item in inventory:
        save(
            m.Inventory(
                **item.model_dump(by_alias=False, exclude={"inbound_shipments"}),
                inbound_known=item.inbound_shipments is not None,
            )
        )
        for shipment in item.inbound_shipments or []:
            save(
                m.InboundShipment(
                    client_id=item.client_id,
                    sku=item.sku,
                    location_id=item.location_id,
                    **shipment.model_dump(by_alias=False),
                )
            )


if __name__ == "__main__":
    with SessionFactory.begin() as db:
        seed(db)
