from datetime import UTC, datetime, timedelta

from pydantic import SecretStr
from sqlalchemy import select

from app import models as m
from app.api.auth import bootstrap
from app.config import settings


def csrf(c):
    c.headers.update(
        {
            "Origin": settings.app_origin,
            "X-CSRF-Token": c.get("/auth/csrf").json()["csrfToken"],
        }
    )


def admin(c, db, monkeypatch):
    monkeypatch.setattr(settings, "admin_email", "Admin@example.test")
    monkeypatch.setattr(settings, "admin_password", SecretStr("bootstrap-123"))
    bootstrap(db)
    monkeypatch.setattr(settings, "admin_password", SecretStr("different-password"))
    bootstrap(db)
    db.commit()
    csrf(c)
    assert (
        c.post(
            "/auth/login",
            json={"email": "admin@example.test", "password": "bootstrap-123"},
        ).json()["platformRole"]
        == "platform_admin"
    )
    csrf(c)


def test_session(browser, db, monkeypatch):
    c = browser
    assert c.get("/auth/me").status_code == 401
    assert (
        c.post(
            "/auth/login", json={"email": "admin@example.test", "password": "x"}
        ).status_code
        == 403
    )
    admin(c, db, monkeypatch)
    assert db.scalar(select(m.User)).password_hash.startswith("$argon2id$")
    assert c.get("/auth/me").status_code == 200
    assert (
        c.post("/auth/logout", headers={"Origin": "https://outside.test"}).status_code
        == 403
    )
    assert c.post("/auth/logout").status_code == 200
    assert c.get("/auth/me").status_code == 401
    admin(c, db, monkeypatch)
    session = db.scalar(select(m.LoginSession).filter_by(revoked_at=None))
    session.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert c.get("/auth/me").status_code == 401


def tenant(c, db, monkeypatch):
    admin(c, db, monkeypatch)
    info = {
        "clientId": "second-store",
        "name": "Second",
        "adapterType": "synthetic",
        "region": "IN",
        "timezone": "Asia/Kolkata",
        "currency": "INR",
    }
    assert c.post("/admin/clients", json=info).status_code == 201
    assert c.post("/admin/clients", json=info).status_code == 409
    users = "/admin/clients/second-store/users"
    email = "owner@example.test"
    account = {"email": email, "temporaryPassword": "temporary-123"}
    assert c.post(users, json=account).status_code == 201
    assert c.post(users, json=account).status_code == 409
    assert len(c.get(users).json()["items"]) == 1
    assert c.get("/admin/dashboard").json()["totalClients"] == 3
    assert c.get("/clients/demo-commerce/dashboard").status_code == 403
    assert c.post("/auth/logout").status_code == 200
    csrf(c)
    assert c.post(
        "/auth/login", json={"email": email, "password": "temporary-123"}
    ).json()["mustChangePassword"]
    assert c.get("/clients").status_code == 403
    csrf(c)
    old = c.cookies.get("ss_session")
    assert (
        c.post(
            "/auth/change-password",
            json={"currentPassword": "temporary-123", "newPassword": "changed-123"},
        ).status_code
        == 200
    )
    assert old != c.cookies.get("ss_session")
    csrf(c)
    assert c.get("/admin/clients").status_code == 403
    assert [x["id"] for x in c.get("/clients").json()["items"]] == ["second-store"]
    return "/clients/second-store"


def test_every_client_route(browser, db, monkeypatch):
    from app.main import app

    paths = [
        (
            method,
            path.format(
                id="demo-commerce", runId="run-1", jobId="sync-1", sku="LED-001"
            ),
        )
        for path, methods in app.openapi()["paths"].items()
        if path.startswith("/clients/")
        for method in methods
    ]
    for method, path in paths:
        assert browser.request(method, path).status_code == 401, path
    tenant(browser, db, monkeypatch)
    for method, path in paths:
        assert browser.request(method, path).status_code == 403, path
    user = db.scalar(select(m.User).filter_by(email="owner@example.test"))
    user.is_active = False
    db.commit()
    assert browser.get("/clients").status_code == 401


def config(rev=0):
    return {
        "expectedRevision": rev,
        "adapterType": "synthetic",
        "config": {"historyYears": 2, "productCount": 10},
        "secrets": {},
    }


def test_credential_storage(client, db, monkeypatch, caplog):
    import base64
    import os

    import pytest

    from app.adapters.base import NotConfigured
    from app.adapters.registry import FieldSpec, catalog, unpack

    path = "/clients/demo-commerce/integration"
    spec = catalog["synthetic"]
    monkeypatch.setattr(
        spec,
        "fields",
        [
            *spec.fields,
            FieldSpec(key="key", label="Test", type="password", secret=True),
        ],
    )
    monkeypatch.setattr(settings, "config_encryption_key", SecretStr("invalid"))
    value = "private-test-credential"
    body = config(1) | {"secrets": {"key": value}}
    assert client.put(path, json=body).status_code == 503
    monkeypatch.setattr(
        settings,
        "config_encryption_key",
        SecretStr(base64.urlsafe_b64encode(os.urandom(32)).decode()),
    )
    for rev, patch, expected in [
        (1, {"key": value}, value),
        (2, {}, value),
        (3, {"key": value + "2"}, value + "2"),
        (4, {"key": None}, None),
    ]:
        res = client.put(path, json=config(rev) | {"secrets": patch})
        assert res.status_code == 200, res.text
        assert res.json()["secretConfigured"]["key"] is bool(expected)
        db.expire_all()
        row = db.get(m.Integration, "demo-commerce")
        assert (
            value
            not in str(row.encrypted_secrets)
            + str(row.config)
            + res.text
            + client.get(path).text
            + caplog.text
        )
        assert unpack(row).get("key") == expected
        if expected:
            copy = m.Integration(
                client_id="other",
                adapter_type=row.adapter_type,
                key_version=1,
                encrypted_secrets=row.encrypted_secrets,
            )
            with pytest.raises(NotConfigured):
                unpack(copy)


def test_ssrf(client, monkeypatch):
    from app.adapters.registry import FieldSpec, catalog

    spec = catalog["synthetic"]
    monkeypatch.setattr(
        spec, "fields", [*spec.fields, FieldSpec(key="url", label="Test", type="url")]
    )
    for value in (
        "http://127.0.0.1",
        "https://[::1]",
        "https://169.254.169.254",
        "https://db",
        "https://example.org/redirect",
    ):
        body = config(1)
        body["config"]["url"] = value
        r = client.put("/clients/demo-commerce/integration", json=body)
        assert r.status_code == 422 and value not in r.text
    assert not client.get("/adapters/kibo/schema").json()["available"]
    assert (
        client.put(
            "/clients/kibo-demo/integration", json=config() | {"adapterType": "kibo"}
        ).status_code
        == 422
    )


def activate(c, base):
    path = base + "/integration"
    assert c.put(path, json=config()).status_code == 200
    assert c.get(path).json()["status"] == "configured"
    rev = {"configRevision": 1}
    assert c.post(path + "/activate", json=rev).status_code == 409
    assert c.post(path + "/validate", json=rev).json()["canActivate"]
    assert c.put(path, json=config(1)).json()["validatedRevision"] is None
    assert c.put(path, json=config(1)).status_code == 409
    assert c.post(path + "/activate", json=rev).status_code == 409
    rev["configRevision"] = 2
    assert c.post(path + "/activate", json=rev).status_code == 409
    assert c.post(path + "/validate", json=rev).json()["canActivate"]
    assert (
        c.patch(base + "/settings", json={"analysisFrequency": "daily"}).status_code
        == 422
    )
    assert (
        c.patch(
            base + "/settings",
            json={"analysisFrequency": "manual", "forecastHorizonDays": 75},
        ).json()["forecastHorizonDays"]
        == 75
    )
    assert c.post(path + "/activate", json=rev).json()["status"] == "active"


def test_onboard(browser, db, monkeypatch):
    base = tenant(browser, db, monkeypatch)
    activate(browser, base)
    assert browser.get(base + "/settings").json()["forecastHorizonDays"] == 75


def test_failed_probe(client, monkeypatch):
    from app.adapters.synthetic import SyntheticAdapter

    async def broken(self):
        raise RuntimeError("private-info")
        yield

    monkeypatch.setattr(SyntheticAdapter, "get_products", broken)
    path = "/clients/demo-commerce/integration"
    rev = {"configRevision": 1}
    r = client.post(path + "/validate", json=rev)
    assert "private-info" not in r.text and not r.json()["canActivate"]
    assert client.post(path + "/activate", json=rev).status_code == 409


def test_new_tenant_pipeline(browser, db, monkeypatch):
    from app.fixtures import fixture

    c = browser
    base = tenant(c, db, monkeypatch)
    assert c.post(base + "/sync", json=fixture("sync-request")).status_code == 403
    activate(c, base)
    assert c.post(base + "/runs", json={}).status_code == 409
    sync = c.post(base + "/sync", json=fixture("sync-request")).json()
    assert sync["clientId"] == "second-store"
    assert c.get(base + "/sync").json()["total"] == 1
    assert c.get(base + "/sync/" + sync["jobId"]).json()["status"] == "completed"
    for path in ("products", "orders", "inventory"):
        assert c.get(base + "/" + path).json()["items"][0]["clientId"] == "second-store"
    run = c.post(base + "/runs", json={}).json()["runId"]
    path = base + "/runs/" + run
    result = c.get(path).json()
    assert result["status"] == "completed", result
    report = c.get(path + "/report")
    assert len(report.json()["steps"]) == 8 and "demo-commerce" not in report.text
    assert report.json()["horizonDays"] == 75
    assert (
        c.get(base + "/recommendations").json()["items"][0]["clientId"]
        == "second-store"
    )
    answer = c.post(base + "/chat", json={"question": "Why LED-001?"})
    assert answer.json()["toolCalls"] and "demo-commerce" not in answer.text
    assert c.put(base + "/integration", json=config(2)).status_code == 200
    assert c.post(base + "/runs", json={}).status_code == 403


def test_disable_and_limits(browser, db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    c = browser
    tenant(c, db, monkeypatch)
    with TestClient(app) as platform:
        admin(platform, db, monkeypatch)
        for state in ("disabled", "active"):
            assert (
                platform.patch(
                    "/admin/clients/second-store", json={"status": state}
                ).status_code
                == 200
            )
            assert c.get("/clients").status_code == 401
    csrf(c)
    for _ in range(11):
        result = c.post(
            "/auth/login", json={"email": "none@example.test", "password": "bad"}
        )
    assert result.status_code == 429


def test_session_rotation(browser, db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    admin(browser, db, monkeypatch)
    with TestClient(app) as other:
        admin(other, db, monkeypatch)
        assert other.get("/auth/me").status_code == 200
        response = browser.post(
            "/auth/change-password",
            json={"currentPassword": "bootstrap-123", "newPassword": "new-strong-pass"},
        )
        assert response.status_code == 200
        assert (
            "HttpOnly" in response.headers["set-cookie"]
            and "SameSite=lax" in response.headers["set-cookie"]
        )
        assert other.get("/auth/me").status_code == 401
        assert browser.post("/auth/logout").status_code == 403
        csrf(browser)
        assert browser.post("/auth/logout").status_code == 200


def test_invalid_inputs(client):
    path = "/clients/demo-commerce/integration"
    for invalid in (False, "1", 0, 1001):
        data = config(1)
        data["config"]["productCount"] = invalid
        assert client.put(path, json=data).status_code == 422
    for key in ("secrets", "config"):
        data = config(1)
        data[key]["unknown"] = "sensitive-marker"
        response = client.put(path, json=data)
        assert response.status_code == 422 and "sensitive-marker" not in response.text
    assert client.get(path).json()["configRevision"] == 1


def test_settings_and_admin_activity(browser, db, monkeypatch):
    admin(browser, db, monkeypatch)
    base = "/admin/clients/demo-commerce"
    assert (
        browser.patch(base, json={"industry": "Retail", "name": "Renamed"}).json()[
            "name"
        ]
        == "Renamed"
    )
    assert browser.get(base + "/runs").json()["items"][0]["id"] == "run-1"
    assert browser.get(base + "/sync").json()["items"] == []
    assert browser.get("/admin/settings").json()["schedulerEnabled"] is False
    assert browser.get("/clients").json()["total"] == 0
    assert browser.get("/admin/clients/unknown").status_code == 404


def test_https_session_and_missing_key(browser, monkeypatch):
    import pytest

    from app.api.auth import secure

    monkeypatch.setattr(settings, "app_origin", "http://platform.example.test")
    with pytest.raises(RuntimeError):
        secure()
    monkeypatch.setattr(settings, "app_origin", "https://platform.example.test")
    response = browser.get("/auth/csrf")
    assert "Secure" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]
    monkeypatch.setattr(settings, "session_secret", SecretStr(""))
    assert browser.get("/auth/csrf").status_code == 503


def test_validation_throttle(client):
    path = "/clients/demo-commerce/integration/validate"
    for _ in range(10):
        assert client.post(path, json={"configRevision": 1}).status_code == 200
    assert client.post(path, json={"configRevision": 1}).status_code == 429


def test_settings_whitelist(client):
    path = "/clients/demo-commerce/settings"
    data = {
        "country": "IN",
        "operatingRegions": ["IN", "IN-KA"],
        "historyYears": 2,
        "eventCategories": ["festival"],
        "defaultSupplierLeadTimeDays": 10,
        "safetyStockPolicy": "manual",
    }
    assert client.patch(path, json=data).status_code == 200
    response = client.get(path).json()
    assert response["limitations"] and all(response[k] == v for k, v in data.items())
    for patch in (
        {"historyYears": 4},
        {"forecastHorizonDays": 181},
        {"timezone": "Unknown/Zone"},
        {"platformRole": "platform_admin"},
    ):
        assert client.patch(path, json=patch).status_code == 422
