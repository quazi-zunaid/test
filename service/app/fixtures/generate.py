"""Reproducible inputs only. Curated India fixture dates, no forecast outputs."""

from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from random import Random
from zoneinfo import ZoneInfo

from app import schemas as s
from app.config import settings

# Group, SKU prefix, products, typical price in INR.
GROUPS = (
    (
        "Decorative lighting",
        "LED",
        (
            "LED Decorative Lights",
            "Brass lantern",
            "Solar fairy lights",
            "Window stars",
        ),
        500,
    ),
    (
        "Electronics",
        "TEC",
        ("Wireless earbuds", "USB hub", "Bluetooth speaker", "Power bank"),
        1800,
    ),
    (
        "Home appliances",
        "AIR",
        ("Desk fan", "Tower cooler", "Air circulator", "Ceiling fan"),
        3200,
    ),
    (
        "Clothing",
        "TEE",
        ("Cotton kurta", "Festival scarf", "Printed shirt", "Linen tunic"),
        850,
    ),
    (
        "Winter products",
        "WIN",
        ("Thermal jacket", "Wool blanket", "Knitted cap", "Fleece pullover"),
        1400,
    ),
    (
        "Sports accessories",
        "BAT",
        ("Cricket bat", "Batting gloves", "Team jersey", "Practice ball"),
        970,
    ),
    (
        "Gifts",
        "GFT",
        ("Gift hamper", "Chocolate box", "Scented candles", "Greeting cards"),
        650,
    ),
    (
        "Home and kitchen",
        "KIT",
        ("Serving tray", "Ceramic bowls", "Storage jars", "Tea set"),
        480,
    ),
    (
        "Everyday essentials",
        "BAS",
        ("Dish soap", "Cotton pads", "Toothbrush", "Paper towels"),
        120,
    ),
    (
        "Festival colours",
        "HOL",
        ("Herbal gulal", "Colour sachets", "Water sprayer", "Colour cones"),
        220,
    ),
)

# Start dates in the test calendar. Deliberately omit unknown movable dates.
FESTIVALS = {
    "Diwali": "2022-10-24 2023-11-12 2024-10-31 2025-10-20 2026-11-08 2027-10-29",
    "Holi": "2022-03-18 2023-03-08 2024-03-25 2025-03-14 2026-03-04 2027-03-22",
    "IPL": "2022-03-26 2023-03-31 2024-03-22 2025-03-22 2026-03-28",
}
TARGETS = {
    "Diwali": (0, 1, 3, 6, 7),
    "Christmas": (0, 6),
    "New Year": (1, 6),
    "Holi": (9,),
    "IPL": (5,),
    "Winter": (4,),
    "Summer": (2,),
}


def calendar(start, end, india):
    events = []
    for year in range(start.year - 1, end.year + 2):
        for name, month, day, span in (
            ("New Year", 1, 1, 1),
            ("Christmas", 12, 25, 1),
            ("Winter", 11, 15, 90),
            ("Summer", 4, 1, 90),
        ):
            events.append((name, date(year, month, day), span))
    if india:
        for name, dates in FESTIVALS.items():
            events.extend(
                (name, date.fromisoformat(d), 50 if name == "IPL" else 1)
                for d in dates.split()
            )
    factors = {}
    for name, day, span in events:
        for offset in range(-14, span + 6):
            weight = (
                2 if offset < -5 else 5 if offset < 0 else 3 if offset < span else 1.4
            )
            for group in TARGETS[name]:
                key = (day + timedelta(days=offset), group)
                factors[key] = max(factors.get(key, 1), weight)
    return factors


class Dataset:
    def __init__(self, ctx, config):
        self.ctx = ctx
        self.seed = config.get("seed", 42)
        self.day = date.fromisoformat(
            config.get("referenceDate", settings.demo_as_of.isoformat())
        )
        self.zone = ZoneInfo(ctx.timezone)
        self.end = datetime.combine(self.day, time.min, self.zone)
        year = self.day.year - config.get("historyYears", 3)
        self.start = self.end.replace(
            year=year, day=min(self.day.day, monthrange(year, self.day.month)[1])
        )
        self.size = config.get("productCount", 100)
        self.products = list(self.catalog())

    def catalog(self):
        rng = Random(self.seed)
        scale = {"USD": 85, "EUR": 90, "GBP": 105, "CAD": 60, "AUD": 55}.get(
            self.ctx.currency, 1
        )
        for i in range(self.size):
            group, prefix, names, base = GROUPS[i % 10]
            variant = i // 10
            name = names[variant % 4] + (
                f" · Series {variant // 4 + 1}" if variant >= 4 else ""
            )
            price = Decimal(
                str((500 if not i else base * rng.uniform(0.75, 1.65)) / scale)
            ).quantize(Decimal(".01"))
            yield s.Product(
                client_id=self.ctx.id,
                sku=f"{prefix}-{i + 1:03}",
                external_product_id=f"p-{i + 1:03}",
                name=name,
                description=f"{name} · {group}",
                category=group,
                category_path=["Commerce", group],
                active=True,
                unit_price=price,
                currency=self.ctx.currency,
                unit_of_measure="EA",
                updated_at=self.end,
            )

    def orders(self, start, end):
        factors = calendar(
            self.start.date(), self.day, self.ctx.region.split("-")[0] == "IN"
        )
        for index in range((self.day - self.start.date()).days):
            stamp = self.start + timedelta(days=index)
            if stamp + timedelta(days=1) <= start or stamp >= end:
                continue
            rng = Random(f"{self.seed}:{stamp.date()}")
            age = (self.day - stamp.date()).days
            basket = []
            for i, p in enumerate(self.products):
                if i % 20 == 10 and age > 35:
                    continue
                trend = 1 + age / 900 if i % 20 == 11 else 1.0 - age / 4000
                rate = (0.016 if i % 20 == 12 else 0.14 + 0.026 * (i % 5)) * trend
                if stamp.weekday() >= 5:
                    rate *= 1.3
                factor = factors.get((stamp.date(), i % 10), 1)
                if rng.random() < min(0.98, rate * factor):
                    qty = rng.choices([1, 2, 3, 5], [60, 27, 10, 3])[0] + int(
                        factor // 2
                    )
                    basket.append((p, qty))
            rng.shuffle(basket)
            n = 0
            while basket:
                ordered = stamp + timedelta(seconds=rng.randrange(7 * 3600, 23 * 3600))
                status = rng.choices(
                    ["completed", "confirmed", "cancelled"], [92, 4, 4]
                )[0]
                lines = []
                for j in range(min(len(basket), rng.choice([1, 1, 1, 2, 2, 3]))):
                    p, qty = basket.pop()
                    cancelled = qty if status == "cancelled" else 0
                    returned = int(not cancelled and rng.random() < 0.025)
                    lines.append(
                        s.OrderLine(
                            external_line_id=str(j + 1),
                            sku=p.sku,
                            ordered_qty=qty,
                            cancelled_qty=cancelled,
                            returned_qty=returned,
                            net_qty=qty - cancelled - returned,
                            unit_price=p.unit_price,
                        )
                    )
                if start <= ordered < end:
                    yield s.Order(
                        client_id=self.ctx.id,
                        external_order_id=f"sim-{stamp.date()}-{n}",
                        ordered_at=ordered,
                        updated_at=ordered,
                        status=status,
                        region=self.ctx.region,
                        currency=self.ctx.currency,
                        is_test=False,
                        lines=lines,
                    )
                n += 1

    def inventory(self):
        rng = Random(self.seed)
        for i, p in enumerate(self.products):
            lead = rng.randint(3, 28)
            for location in ("central", "east"):
                available = (
                    rng.randint(0, 2)
                    if i % 4 == 0
                    else rng.randint(80, 420)
                    if i % 4 == 1
                    else rng.randint(5, 75)
                )
                reserved = rng.randrange(8)
                inbound = (
                    rng.randrange(8, 44)
                    if i % 4 in (1, 2) and location == "central"
                    else 0
                )
                eta = self.day + timedelta(days=lead) if inbound else None
                shipments = (
                    [
                        s.InboundShipment(
                            shipment_id=f"in-{p.sku}",
                            quantity=inbound,
                            eta=eta,
                            status="confirmed",
                        )
                    ]
                    if inbound
                    else []
                )
                yield s.Inventory(
                    client_id=self.ctx.id,
                    sku=p.sku,
                    location_id=location,
                    available_qty=available,
                    on_hand_qty=available + reserved,
                    reserved_qty=reserved,
                    incoming_qty=inbound,
                    incoming_eta=eta,
                    inbound_shipments=shipments,
                    lead_days=lead,
                    lead_time_source="confirmed",
                    observed_at=self.end,
                )
