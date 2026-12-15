"""Constructed examples from the official Kibo schemas. No live requests."""

import asyncio
import base64
import json
import os
from collections import Counter

import httpx
import pytest
from app import models as m
from app.adapters import kibo_http as wire
from app.config import settings
from app.fixtures import fixture
from pydantic import SecretStr
from sqlalchemy import select

CONFIG = {
    "tenantId": 123,
    "siteId": 4,
    "clientId": "application.1.0",
    "readReturns": True,
}
SECRET = "private-test-value"
HOST = "t123.sb.usc1.gcp.kibocommerce.com"
BASE = "/clients/kibo-demo"


@pytest.fixture
def provider(monkeypatch):
    state = {"calls": Counter(), "price": 50, "errors": []}

    def handle(request):
        path = request.url.path
        state["calls"][path] += 1
        if state["errors"]:
            code = state["errors"].pop(0)
            if code == "timeout":
                raise httpx.ReadTimeout("private detail")
            return httpx.Response(
                code, json={"error": SECRET}, headers={"location": "http://localhost"}
            )
        if path == wire.AUTH:
            assert request.headers["Host"] == wire.HOME
            assert json.loads(request.content) == {
                "client_id": CONFIG["clientId"],
                "client_secret": SECRET,
                "grant_type": "client_credentials",
            }
            return httpx.Response(
                200, json={"access_token": "private-token", "expires_in": 3600}
            )
        assert request.headers["Authorization"] == "Bearer private-token"
        if path == "/api/platform/tenants/123":
            return httpx.Response(
                200,
                json={"domain": state.get("domain", HOST), "sites": [{"siteId": 4}]},
            )
        assert request.headers["Host"] == HOST and request.headers["x-vol-site"] == "4"
        if path.endswith("/inventory"):
            if state.get("fail"):
                return httpx.Response(403, json={"message": SECRET})
            assert json.loads(request.content)["items"][0]["partNumber"] == "SKU-0"
            return httpx.Response(
                200,
                json=[
                    {
                        "success": True,
                        "tenantID": 123,
                        "partNumber": "SKU-0",
                        "locationCode": "A",
                        "available": 10,
                        "allocated": 2,
                        "onHand": 12,
                        "futureInventory": [
                            {
                                "futureInventoryID": 3,
                                "onhand": 4,
                                "deliveryDate": "2027-03-11T00:00:00Z",
                            }
                        ],
                    }
                ],
            )
        i = int(request.url.params["startIndex"])
        if path.endswith("/products"):
            data = [
                {
                    "productCode": f"SKU-{i}",
                    "isActive": True,
                    "content": {"productName": "Lamp"},
                    "categories": [{"content": {"name": "Lighting"}}],
                    "price": {"price": state["price"]},
                }
            ]
            total = 2
        elif path.endswith("/orders"):
            data = [
                {
                    "id": "A1",
                    "submittedDate": "2026-01-04T01:00:00Z",
                    "currencyCode": "USD",
                    "status": state.get("status", "Completed"),
                    "canceledItems": [],
                    "items": [
                        {
                            "id": "L1",
                            "product": {"productCode": "SKU-0"},
                            "quantity": 3,
                            "unitPrice": {"listAmount": 50},
                        }
                    ],
                }
            ]
            total = 1
        else:
            assert path.endswith("/returns")
            data = [
                {
                    "id": "R1",
                    "originalOrderId": "A1",
                    "items": [
                        {"id": "R1-L", "orderItemId": "L1", "quantityReceived": 1}
                    ],
                }
            ]
            total = 1
        return httpx.Response(
            200, json={"items": data, "startIndex": i, "totalCount": total}
        )

    async def pin(host):
        return "93.184.216.34"

    monkeypatch.setattr(wire, "address", pin)
    cls = httpx.AsyncClient
    monkeypatch.setattr(
        wire.httpx,
        "AsyncClient",
        lambda **kw: cls(transport=httpx.MockTransport(handle), **kw),
    )
    monkeypatch.setattr(
        settings,
        "config_encryption_key",
        SecretStr(base64.urlsafe_b64encode(os.urandom(32)).decode()),
    )
    return state


def body(rev):
    return {
        "adapterType": "kibo",
        "config": CONFIG,
        "secrets": {"sharedSecret": SECRET} if not rev else {},
        "expectedRevision": rev,
    }


def test_pipeline(client, db, provider, caplog):
    path = BASE + "/integration"
    out = client.put(path, json=body(0))
    assert out.status_code == 200 and SECRET not in out.text
    rev = {"configRevision": 1}
    assert client.post(path + "/validate", json=rev).json()["canActivate"]
    assert provider["calls"][wire.AUTH] == 1
    assert client.post(path + "/activate", json=rev).status_code == 200

    def sync():
        queued = client.post(BASE + "/sync", json=fixture("sync-request")).json()
        return client.get(BASE + "/sync/" + queued["jobId"]).json()

    job = sync()
    assert job["status"] == "completed", job
    assert job["counts"] == {"products": 2, "orders": 1, "inventory": 1}
    assert client.get(BASE + "/products").json()["items"][0]["category"] == "Lighting"
    stock = client.get(BASE + "/inventory").json()["items"][0]
    assert (
        stock["incomingQty"] == 4
        and stock["leadDays"] is None
        and stock["reservedQty"] == 2
    )
    line = client.get(BASE + "/orders").json()["items"][0]["lines"][0]
    assert line["netQty"] == 2 and line["returnedQty"] == 1
    before = client.get(path).json()["lastSyncAt"]
    provider.update(price=80, fail=True)
    failed = sync()
    assert failed["status"] == "failed" and failed["metrics"]["inserted"] == 0
    assert client.get(path).json()["lastSyncAt"] == before
    assert client.get(BASE + "/products").json()["items"][0]["unitPrice"] == "50.00"
    assert (
        SECRET not in str(failed) + caplog.text and "private-token" not in caplog.text
    )
    provider.update(fail=False, status="Cancelled")
    assert sync()["status"] == "completed"
    assert client.get(BASE + "/orders").json()["items"][0]["status"] == "cancelled"
    assert client.get(BASE + "/orders").json()["total"] == 1
    queued = client.post(BASE + "/runs", json={}).json()
    report = client.get(BASE + "/runs/" + queued["runId"] + "/report").json()
    assert (
        len(report["steps"]) == 8
        and not report["mockAnalytics"]
        and report["quality"]["unknownTestFlags"] >= 1
        and report["quality"]["insufficientSkus"] >= 1
        and not report["summary"]["actions"]
        and "test-order flags" in report["summary"]["summary"]
    )
    prior = provider["calls"][wire.AUTH]
    assert client.put(path, json=body(1)).json()["secretConfigured"]["sharedSecret"]
    provider["domain"] = "t123.evil.test"
    assert not client.post(path + "/validate", json={"configRevision": 2}).json()[
        "canActivate"
    ]
    assert provider["calls"][wire.AUTH] == prior + 1
    assert (
        db.scalar(
            select(m.Integration).filter_by(client_id="kibo-demo")
        ).validated_revision
        is None
    )


def test_renew_and_retry(provider):
    async def exercise():
        http = wire.KiboHTTP(CONFIG, {"sharedSecret": SECRET})
        await http.connect()
        await http.authenticate()
        assert provider["calls"][wire.AUTH] == 1
        http.expires = 0
        await http.authenticate()
        provider["errors"] = [401]
        await http.read("orders", params={"startIndex": 0})
        assert provider["calls"][wire.AUTH] == 3
        provider["errors"] = [429, "timeout"]
        await http.read("orders", params={"startIndex": 0})
        for errors in ([302], [503, 503, 503], ["timeout"] * 3):
            provider["errors"] = errors
            with pytest.raises(wire.ProviderError):
                await http.read("orders", params={"startIndex": 0})

    asyncio.run(exercise())


def test_private_dns(monkeypatch):
    async def exercise():
        async def lookup(*args, **kwargs):
            return [
                (None, None, None, None, (ip, 443))
                for ip in ("93.184.216.34", "169.254.169.254")
            ]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
        with pytest.raises(wire.ProviderError):
            await wire.address(HOST)

    asyncio.run(exercise())
    for host in (
        "127.0.0.1",
        "t123.sandbox.mozu.com.attacker.test",
        "t999.sandbox.mozu.com",
        "t123.sandbox.mozu.com@localhost",
    ):
        with pytest.raises(wire.ProviderError):
            wire.validate_host(host, 123, 4)
