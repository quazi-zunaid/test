"""Read-only Kibo normalization. See docs/data-adapters.md for field provenance."""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from app import schemas as s

from .kibo_http import KiboHTTP, ProviderError

PRODUCTS = "catalog/storefront/products"
ORDERS = "orders"
INVENTORY = "inventory/v5/inventory"


def money(value):
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal("0.01"))


def stamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ProviderError
    return dt.astimezone(UTC)


def public_description(content, properties):
    description = (
        content.get("productShortDescription")
        or content.get("productFullDescription")
        or ""
    )
    attributes = []
    for prop in properties or []:
        if prop.get("isHidden"):
            continue
        values = [
            str(v["stringValue"])[:80]
            for v in prop.get("values") or []
            if v.get("stringValue")
        ]
        if values and prop.get("attributeFQN"):
            attributes.append(str(prop["attributeFQN"]) + ": " + ", ".join(values[:4]))
    return " · ".join(filter(None, [description, *attributes[:8]]))[:2000] or None


def products(ctx, row):
    content = row["content"]
    categories = [
        (x.get("content") or {}).get("name") or x.get("categoryCode")
        for x in row.get("categories") or []
    ]
    categories = [x for x in categories if x]
    price = row.get("price") or {}
    code = row["productCode"]
    for sku in dict.fromkeys(
        [
            row.get("variationProductCode") or code,
            *[v["productCode"] for v in row.get("variations") or []],
        ]
    ):
        yield s.Product(
            client_id=ctx.id,
            sku=sku,
            external_product_id=code,
            name=content["productName"],
            description=public_description(content, row.get("properties")),
            category=categories[0] if categories else "Uncategorized",
            category_path=categories[:1],
            active=row["isActive"],
            unit_price=money(price.get("price")) if sku == code else None,
            currency=ctx.currency,
            unit_of_measure="EA",
            updated_at=row.get("updateDate"),
        )


def order(ctx, row, returned):
    status = {
        "completed": "completed",
        "confirmed": "confirmed",
        "pending": "pending",
        "cancelled": "cancelled",
        "canceled": "cancelled",
    }.get(str(row.get("status")).lower(), "unknown")
    lines = []
    for item in row["items"]:
        product = item["product"]
        price = item.get("unitPrice") or {}
        amount = next(
            (
                price.get(k)
                for k in ("overrideAmount", "saleAmount", "listAmount")
                if price.get(k) is not None
            ),
            None,
        )
        qty = item["quantity"]
        line = item["id"]
        cancelled = (
            qty
            if status == "cancelled"
            else 0
            if row.get("canceledItems") == []
            else None
        )
        ret = returned.get((row["id"], line), 0) if returned is not None else None
        if status == "cancelled":
            ret = None
        net = (
            qty - cancelled - ret if cancelled is not None and ret is not None else None
        )
        lines.append(
            s.OrderLine(
                external_line_id=line,
                sku=product.get("variationProductCode") or product["productCode"],
                ordered_qty=qty,
                cancelled_qty=cancelled,
                returned_qty=ret,
                net_qty=net,
                unit_price=money(amount),
            )
        )
    return s.Order(
        client_id=ctx.id,
        external_order_id=row["id"],
        ordered_at=row["submittedDate"],
        updated_at=(row.get("auditInfo") or {}).get("updateDate"),
        status=status,
        region=None,
        currency=row["currencyCode"],
        is_test=None,
        lines=lines,
    )


def inventory(ctx, row, observed):
    if row.get("success") is False:
        raise ProviderError
    future = row.get("futureInventory")
    shipments = None
    if isinstance(future, list) and all(
        x.get("onhand") is not None
        and x["onhand"] >= 0
        and x.get("futureInventoryID") is not None
        for x in future
    ):
        shipments = [
            s.InboundShipment(
                shipment_id=str(x["futureInventoryID"]),
                quantity=x["onhand"],
                eta=datetime.fromisoformat(x["deliveryDate"]).date()
                if x.get("deliveryDate")
                else None,
                status="tentative",
            )
            for x in future
        ]
    return s.Inventory(
        client_id=ctx.id,
        sku=row.get("partNumber") or row["sku"],
        location_id=row["locationCode"],
        available_qty=row.get("available"),
        on_hand_qty=row.get("onHand"),
        reserved_qty=row.get("allocated"),
        incoming_qty=sum(x.quantity for x in shipments)
        if shipments is not None
        else None,
        incoming_eta=min((x.eta for x in shipments if x.eta), default=None)
        if shipments
        else None,
        inbound_shipments=shipments,
        lead_days=None,
        lead_time_source="unknown",
        observed_at=observed,
    )


class KiboAdapter:
    incremental = False

    def __init__(self, context, config=None, credentials=None):
        self.context = context
        self.config = config or {}
        self.http = KiboHTTP(self.config, credentials or {})
        self.codes = {}
        self.catalog_read = False
        self.warnings = [
            "Kibo test flags are unknown. Only verified net quantities and non-test orders qualify for demand."
        ]
        self.probing = False

    def window(self, start, end):
        return start, end

    async def check_connection(self):
        await self.http.connect()
        return {"status": "ready", "sourceMode": "live"}

    def scope(self, row):
        for key, setting in (
            ("tenantId", "tenantId"),
            ("tenantID", "tenantId"),
            ("siteId", "siteId"),
        ):
            if row.get(key) is not None and row[key] != self.config[setting]:
                raise ProviderError

    async def pages(self, path):
        offset = 0
        size = 1 if self.probing else 100
        for _ in range(10000):
            result = await self.http.read(
                path, params={"startIndex": offset, "pageSize": size}
            )
            if (
                not isinstance(result, dict)
                or result.get("startIndex", offset) != offset
            ):
                raise ProviderError
            items = result.get("items")
            total = result.get("totalCount")
            if (
                not isinstance(items, list)
                or type(total) is not int
                or len(items) > size
                or total < offset + len(items)
            ):
                raise ProviderError
            for item in items:
                self.scope(item)
                yield item
            offset += len(items)
            if offset == total or self.probing:
                return
            if not items:
                raise ProviderError
        raise ProviderError

    async def get_products(self):
        self.catalog_read = True
        async for row in self.pages(PRODUCTS):
            for item in products(self.context, row):
                self.codes[item.sku] = None
                yield item

    async def returns(self):
        values = defaultdict(int)
        seen = set()
        async for r in self.pages("returns"):
            for item in r["items"]:
                key = (r["id"], item["id"])
                if key not in seen:
                    values[r["originalOrderId"], item["orderItemId"]] += item[
                        "quantityReceived"
                    ]
                    seen.add(key)
        return values

    async def get_orders(self, start, end):
        returned = (
            await self.returns()
            if self.config.get("readReturns") and not self.probing
            else None
        )
        async for row in self.pages(ORDERS):
            if row.get("submittedDate") and start <= stamp(row["submittedDate"]) < end:
                yield order(self.context, row, returned)

    async def get_inventory(self):
        if not self.codes and not self.probing and not self.catalog_read:
            async for _ in self.get_products():
                pass
        codes = list(self.codes)
        observed = datetime.now(UTC)
        for offset in range(0, max(1, len(codes)), 50):
            group = codes[offset : offset + 50]
            body = {
                "type": "ALL_STORES",
                "includeFutureInventory": True,
                "items": [{"partNumber": sku, "quantity": 1} for sku in group],
            }
            if self.probing:
                body["pageSize"] = 1
            elif not group:
                return
            rows = await self.http.read(INVENTORY, body=body)
            if not isinstance(rows, list):
                raise ProviderError
            for row in rows:
                self.scope(row)
                if not self.probing and (row.get("numResults") or 0) > len(rows):
                    raise ProviderError
                item = inventory(self.context, row, observed)
                if group and item.sku not in group:
                    raise ProviderError
                yield item
