from collections import Counter
from datetime import date

from sqlalchemy import func, select
from test_saas import tenant

from app import models as m
from app import schemas as s
from app.fixtures import fixture
from app.fixtures.generate import Dataset


def test_seasonality():
    ctx = s.ClientContext(
        id="example",
        name="Example",
        region="IN",
        timezone="Asia/Kolkata",
        currency="INR",
        adapter_type="synthetic",
    )
    a = Dataset(ctx, {"referenceDate": "2027-01-01"})
    b = Dataset(ctx, {"referenceDate": "2027-01-01"})
    assert len(a.products) == 100 and len(list(a.inventory())) == 200
    assert list(a.inventory()) == list(b.inventory())
    assert next(a.orders(a.start, a.end)) == next(b.orders(b.start, b.end))
    totals = Counter()
    for order in a.orders(a.start, a.end):
        day = order.ordered_at.astimezone(a.zone).date()
        for line in order.lines:
            if date(2026, 10, 25) <= day <= date(2026, 11, 8):
                totals["peak", line.sku[:3]] += line.net_qty
            if date(2026, 9, 1) <= day <= date(2026, 9, 15):
                totals["baseline", line.sku[:3]] += line.net_qty
    print(totals)
    assert totals["peak", "LED"] > 3 * totals["baseline", "LED"]
    assert totals["peak", "BAS"] < 2 * totals["baseline", "BAS"]


def test_generated_sync(browser, db, monkeypatch):
    base = tenant(browser, db, monkeypatch)
    path = base + "/integration"
    body = {
        "adapterType": "synthetic",
        "config": {
            "historyYears": 3,
            "productCount": 100,
            "referenceDate": "2027-01-01",
            "seed": 42,
        },
        "expectedRevision": 0,
    }
    assert browser.put(path, json=body).status_code == 200
    for operation in ("validate", "activate"):
        assert (
            browser.post(path + "/" + operation, json={"configRevision": 1}).status_code
            == 200
        )

    def sync(incremental=False):
        result = browser.post(
            base + "/sync", json=fixture("sync-request") | {"incremental": incremental}
        )
        r = browser.get(base + "/sync/" + result.json()["jobId"]).json()
        print(r)
        assert r["status"] == "completed"
        return r

    first = sync()
    assert first["counts"]["orders"] > 10000
    assert first["counts"]["inventory"] == 200
    assert first["coverageStart"] == "2024-01-01"
    for model, expected in [
        (m.Product, 100),
        (m.Order, 14134),
        (m.OrderLine, 22959),
        (m.Inventory, 200),
        (m.InboundShipment, 50),
    ]:
        assert (
            db.scalar(
                select(func.count())
                .select_from(model)
                .where(model.client_id == "second-store")
            )
            == expected
        )
    second = sync()
    assert second["metrics"]["skipped"] == first["metrics"]["inserted"]
    delta = sync(True)
    assert (
        delta["metrics"]["incremental"]
        and delta["counts"]["orders"] < first["counts"]["orders"]
    )
    assert browser.get(base + "/integration").json()["counts"] == first["counts"]
    assert (
        db.scalar(
            select(func.count())
            .select_from(m.Product)
            .where(m.Product.client_id == "demo-commerce")
        )
        == 1
    )


def test_resize_is_scoped(browser, db, monkeypatch):
    base = tenant(browser, db, monkeypatch)
    path = base + "/integration"
    for rev, size in enumerate((6, 2)):
        data = {
            "adapterType": "synthetic",
            "expectedRevision": rev,
            "config": {"productCount": size, "historyYears": 1},
        }
        assert browser.put(path, json=data).status_code == 200
        for action in ["validate", "activate"]:
            assert (
                browser.post(
                    path + "/" + action, json={"configRevision": rev + 1}
                ).status_code
                == 200
            )
        job = browser.post(base + "/sync", json=fixture("sync-request")).json()
        assert (
            browser.get(base + "/sync/" + job["jobId"]).json()["status"] == "completed"
        )
        counts = browser.get(path).json()["counts"]
        assert counts["products"] == size and counts["inventory"] == 2 * size
    assert db.get(m.Product, ("demo-commerce", "LED-001")).active
