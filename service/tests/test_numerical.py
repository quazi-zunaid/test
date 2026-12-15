from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace as NS

import numpy as np
from app import models as m
from app.intelligence.sales_evidence import load_sales
from app.intelligence.seasonal import analyze_history, event_mask

start = date(2024, 1, 1)
cut = date(2027, 1, 1)
festival = NS(
    id="spring",
    name="Spring",
    verified=True,
    start_date=date(2027, 3, 22),
    end_date=date(2027, 3, 22),
    historical_occurrences=[
        NS(start_date=d, end_date=d, source_url="calendar")
        for d in [date(2024, 3, 25), date(2025, 3, 14), date(2026, 3, 4)]
    ],
)


def test_daily(client, db):
    ctx = NS(id="demo-commerce", timezone="Asia/Kolkata")
    cfg = db.get(m.Integration, ctx.id)
    products = {"LED-001": NS(unit_of_measure="EA")}
    cfg.checkpoint = None
    assert not len(load_sales(db, ctx, cut, products)[0]["LED-001"])
    cfg.synced_revision = cfg.config_revision
    cfg.checkpoint = {
        "start": "2026-12-23T00:00:00+05:30",
        "end": "2027-01-02T00:00:00+05:30",
    }
    for i, (status, flag, qty) in enumerate(
        [
            ("completed", False, 2),
            ("confirmed", False, 1),
            ("cancelled", False, 4),
            ("completed", True, 4),
            ("completed", None, 3),
            ("completed", False, None),
            ("completed", False, 7),
            ("completed", False, 99),
        ]
    ):
        key = {"client_id": ctx.id, "external_order_id": str(i)}
        db.add(
            m.Order(
                **key,
                status=status,
                is_test=flag,
                currency="INR",
                ordered_at=datetime(2026, 12, 24, 18, 30, tzinfo=UTC)
                + timedelta(days=i),
            )
        )
        db.flush()
        db.add(
            m.OrderLine(
                **key,
                external_line_id="a",
                sku="LED-001",
                ordered_qty=qty or 5,
                net_qty=qty,
            )
        )
    x, q = load_sales(db, ctx, cut, products)
    np.testing.assert_equal(
        x["LED-001"], [np.nan, np.nan, 2, 1, 0, 0, np.nan, np.nan, 7]
    )
    assert q["totalOrders"] == 7 and q["eligibleOrders"] == 3
    assert q["unknownTestFlags"] == q["unknownNetQuantities"] == 1


def test_occurrences():
    mask = event_mask(start, (cut - start).days, [festival])
    for base, extra, status in [
        (2, 3, "supported"),
        (1, 0, "unsupported"),
        (0, 4, "insufficient"),
    ]:
        x = base + extra * mask
        result = analyze_history(x, start, festival, mask)
        assert result["status"] == status
        assert len(result["samples"]) == 3
        if extra == 3:
            assert result["median"] == 2.5 and result["samples"][0]["increment"] == 63
        assert (
            analyze_history(x[:365], start, festival, mask)["status"] == "insufficient"
        )


def test_forecasting():
    from app.intelligence.backtesting import metrics
    from app.intelligence.forecast import backtest, forecast_demand

    assert metrics([0, 0], [1, 1])["wape"] is None
    mask = event_mask(start, (cut - start).days, [festival])
    x = 2.0 + 3.0 * mask
    evidence = analyze_history(x, start, festival, mask)
    meta, daily = forecast_demand(x, start, cut, 90, [festival] * 2, [evidence] * 2)
    assert max(d["factor"] for d in daily) == evidence["factor"]
    assert meta["baselineTotal"] == 180 and meta["adjustedTotal"] > 180
    assert np.isclose(sum(d["quantity"] for d in daily), meta["adjustedTotal"])
    assert all(0 <= d["lower"] <= d["quantity"] <= d["upper"] for d in daily)
    assert meta["evaluation"]["adjusted"]["mae"] < meta["evaluation"]["baseline"]["mae"]
    model, _, errors = backtest(x, start, [festival], mask)
    x[-1] += 100
    new, _, changed = backtest(x, start, [festival], mask)
    assert model == new and np.array_equal(errors[:-1], changed[:-1])
    assert np.isclose(changed[-1] - errors[-1], 100)
    for x in [
        np.arange(400.0),
        np.arange(400.0)[::-1],
        np.ones(400),
        np.arange(400) % 60 == 1,
    ]:
        model, daily = forecast_demand(x, start, cut, 10, [], [])
        assert len(daily) == 10 and all(d["quantity"] >= 0 for d in daily)
    for x in [np.zeros(180), np.ones(5)]:
        assert not forecast_demand(x, start, cut, 10, [], [])[1]
    fallback, daily = forecast_demand(np.ones(30), start, cut, 10, [], [])
    assert fallback["reason"] and daily[0]["lower"] is None


def test_stock():
    from decimal import Decimal

    from app.intelligence.inventory import calculate_restock
    from app.schemas import InboundShipment, Inventory

    now = datetime(2027, 1, 1, tzinfo=UTC)

    def receipt(i, status="confirmed"):
        return InboundShipment(
            shipment_id=str(i) + status,
            status=status,
            quantity=10,
            eta=cut + timedelta(days=i) if i is not None else None,
        )

    a = Inventory(
        client_id="x",
        sku="p",
        location_id="a",
        available_qty=3,
        reserved_qty=2,
        on_hand_qty=5,
        incoming_qty=10,
        incoming_eta=cut + timedelta(days=2),
        lead_days=2,
        lead_time_source="confirmed",
        observed_at=now,
        inbound_shipments=[
            receipt(2),
            receipt(2),
            receipt(-1),
            receipt(None),
            receipt(5),
            receipt(0, "tentative"),
        ],
    )
    b = a.model_copy(
        update={"location_id": "b", "inbound_shipments": [], "lead_days": 1}
    )
    daily = [
        {
            "date": str(cut + timedelta(days=i)),
            "quantity": 5.0,
            "baseline": 5.0,
            "eventIds": [],
        }
        for i in range(3)
    ]

    def project(stock, price=Decimal("10.12")):
        return calculate_restock(
            daily,
            stock,
            now,
            price,
            {"freshnessDays": 2, "safetyPct": 10, "buffer": 0, "multiple": 3},
        )

    r, e, t = project([a, b])
    assert r["available_qty"] == 6 and r["eligible_incoming"] == 10
    assert [d["projectedAvailableQty"] for d in t] == [1, 0, 5]
    assert (
        r["order_by"] == date(2026, 12, 30) and e["urgent"] and r["risk"] == "critical"
    )
    assert (
        e["unavoidable"] == 4
        and r["shortage_qty"] == 4
        and r["safety_stock_qty"] == 2
        and r["restock_qty"] == 6
    )
    assert len(e["warnings"]) == 4 and r["revenue_at_risk"] == Decimal("40.48")
    assert (
        project([a, b.model_copy(update={"available_qty": 100})])[0]["restock_qty"] == 0
    )
    for update in [
        {"available_qty": None},
        {"observed_at": now - timedelta(days=3)},
        {"observed_at": now + timedelta(seconds=1)},
    ]:
        r = project([a.model_copy(update=update)])[0]
        assert r["risk"] == "unknown" and r["restock_qty"] is None
    r = project([a.model_copy(update={"lead_time_source": "unknown"})], None)[0]
    assert (
        r["order_by"] is None and r["revenue_at_risk"] is None and r["shortage_qty"] > 0
    )
