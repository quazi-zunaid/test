import asyncio

import pytest
from pydantic import ValidationError

from app import models as m
from app import schemas as s
from app.adapters.base import NotConfigured
from app.adapters.factory import get_adapter
from app.fixtures import fixture
from app.fixtures.seed import seed

base = "/clients/demo-commerce/"


@pytest.mark.parametrize(
    "path,name",
    [
        (x, x)
        for x in [
            "integration",
            "dashboard",
            "products",
            "inventory",
            "orders",
            "recommendations",
            "runs",
            "events",
            "scheduler",
        ]
    ]
    + [("runs/run-1", "run"), ("recommendations/LED-001", "detail")],
)
def test_get(client, path, name):
    assert client.get("/clients").json() == fixture("clients")
    result = client.get(base + path)
    assert result.status_code == 200
    assert result.json() == fixture(name)


@pytest.mark.parametrize("name", ["sync", "run", "chat"])
def test_post(client, name):
    path = base + ("runs" if name == "run" else name)
    result = client.post(path, json=fixture(name + "-request"))
    if name == "chat":
        assert result.status_code == 200
        payload = s.ChatResponse.model_validate(result.json())
        assert (
            payload.evidence[0].sku == "LED-001"
            and payload.tool_calls
            and "1800" in payload.answer
        )
    elif name == "run":
        assert result.status_code == 202
        queued = s.RunQueued.model_validate(result.json())
        assert queued.status == "queued" and queued.run_id != "run-1"
        assert client.get(path + "/" + queued.run_id).json()["status"] == "completed"
    else:
        assert result.status_code == 202
        assert result.json() == fixture(name + "-queued")
        result = client.get(path + "/" + name + "-1").json()
        assert result.pop("metrics")["progress"] == 100
        assert result == fixture(name)


def test_duplicate_seed(db, client):
    seed(db)
    for name in [
        "orders",
        "products",
        "inventory",
        "runs",
        "events",
        "recommendations",
    ]:
        assert client.get(base + name).json() == fixture(name)


def test_filters(client):
    for path in [
        "events?verified=true",
        "events?type=sports",
        "recommendations?risk=low",
        "recommendations?eventId=missing",
        "recommendations?sku=led-001",
        "products?sku=X",
        "inventory?sku=X",
        "orders?end=2026-10-20T10:00:00Z",
    ]:
        assert client.get(base + path).json()["total"] == 0
    for path in [
        "events?verified=false&type=festival&runId=run-1",
        "recommendations?eventId=evt-demo-1&risk=critical",
        "orders?start=2026-10-20T10:00:00Z",
    ]:
        assert client.get(base + path).json()["total"] == 1
    assert client.get("/clients?limit=1&offset=1").json() == {
        "items": fixture("clients")["items"][1:],
        "limit": 1,
        "offset": 1,
        "total": 2,
    }


@pytest.mark.parametrize(
    "path,body,status",
    [
        ("runs", {"horizonDays": 0}, 422),
        ("runs", {"horizonDays": 181}, 422),
        ("runs", {"clientId": "kibo-demo"}, 422),
        ("chat", {"question": ""}, 422),
        ("chat", {"question": "a" * 2001}, 422),
        ("sync", {"start": "2026-10-01T00:00:00Z", "end": "2026-09-01T00:00:00Z"}, 400),
        ("orders?start=2026-01-01", None, 422),
        ("products?limit=201", None, 422),
        ("events?offset=-1", None, 422),
    ],
)
def test_errors(client, path, body, status):
    result = (
        client.get(base + path) if body is None else client.post(base + path, json=body)
    )
    assert result.status_code == status
    s.Error.model_validate(result.json())


def test_conflict(client, db):
    db.get(m.Run, ("demo-commerce", "run-1")).status = "running"
    for path, body in [("runs", {}), ("sync", fixture("sync-request"))]:
        assert client.post(base + path, json=body).status_code == 409


def test_normalized():
    product = fixture("products")["items"][0]
    assert s.Product.model_validate(product).model_dump(mode="json") == product
    with pytest.raises(ValidationError):
        s.Product.model_validate(dict(product, secret=True))
    item = fixture("inventory")["items"][0]
    assert (
        s.Inventory.model_validate(dict(item, availableQty=None)).available_qty is None
    )
    for qty in [-1, 1.5, True]:
        with pytest.raises(ValidationError):
            s.Inventory.model_validate(dict(item, availableQty=qty))
    line = fixture("orders")["items"][0]["lines"][0]
    with pytest.raises(ValidationError):
        s.OrderLine.model_validate(dict(line, returnedQty=5))


def test_adapters(client, db):
    async def exercise():
        demo, kibo = [
            get_adapter(s.ClientContext.model_validate(db.get(m.Client, id)))
            for id in ["demo-commerce", "kibo-demo"]
        ]
        assert (await demo.check_connection())["sourceMode"] == "fixture"
        period = s.SyncRequest.model_validate(fixture("sync-request"))
        for stream, name in [
            (demo.get_products(), "products"),
            (demo.get_inventory(), "inventory"),
            (demo.get_orders(period.start, period.end), "orders"),
        ]:
            assert [x.model_dump(mode="json") async for x in stream] == fixture(name)[
                "items"
            ]
        with pytest.raises(NotConfigured):
            await kibo.check_connection()
        with pytest.raises(NotConfigured):
            await anext(kibo.get_products())

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "changes",
    [
        {"unitPrice": 500},
        {"unitPrice": "1.234"},
        {"updatedAt": 1234567890},
        {"updatedAt": "2027-01-01T00:00:00"},
        {"sku": " "},
    ],
)
def test_wire_formats(changes):
    with pytest.raises(ValidationError):
        s.Product.model_validate(fixture("products")["items"][0] | changes)


def test_dates():
    with pytest.raises(ValidationError):
        s.Event.model_validate(
            dict(fixture("events")["items"][0], endDate="2026-01-01")
        )
    with pytest.raises(ValidationError):
        s.RunRequest.model_validate({"asOf": 0})
    assert s.RunRequest().horizon_days == 90


def test_contract_arithmetic():
    row = s.Recommendation.model_validate(fixture("recommendations")["items"][0])
    assert row.shortage_qty == row.forecast_qty - row.available_qty
    assert row.restock_qty == row.shortage_qty + row.safety_stock_qty


def test_missing_inventory(client, db):
    db.delete(db.get(m.Inventory, ("demo-commerce", "LED-001", "WH-01")))
    assert client.get(base + "inventory").json()["items"] == []
    assert client.get(base + "integration").json()["counts"]["inventory"] == 0
