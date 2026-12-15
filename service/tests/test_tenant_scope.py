import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import models as m
from app.config import settings
from app.fixtures import fixture
from app.fixtures.seed import seed

base = "/clients/kibo-demo/"


def test_live_seed(db, monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "live")
    seed(db)
    assert len(list(db.scalars(select(m.Client)))) == 2
    for table in m.Base.metadata.sorted_tables:
        if table.name not in {"clients", "client_integrations"}:
            assert db.execute(select(table)).first() is None


def test_empty_live(client, monkeypatch):
    for name in [
        "runs",
        "products",
        "events",
        "orders",
        "inventory",
        "recommendations",
    ]:
        assert client.get(base + name).json()["items"] == []
    assert client.get(base + "integration").json()["status"] == "unconfigured"
    data = client.get(base + "dashboard").json()
    assert data["kpis"] is data["runId"] is None
    assert data["sourceMode"] == "live"
    monkeypatch.setattr(settings, "app_mode", "live")
    assert client.get("/clients/demo-commerce/dashboard").json()["kpis"] is None


def test_scope(client):
    client.post("/clients/demo-commerce/sync", json=fixture("sync-request"))
    for path in [
        "runs/run-1",
        "events?runId=run-1",
        "recommendations?runId=run-1",
        "recommendations/LED-001",
        "sync/sync-1",
    ]:
        assert client.get(base + path).status_code == 404
    assert client.get("/clients/missing/dashboard").status_code == 403
    assert client.post(base + "chat", json=fixture("chat-request")).status_code == 404
    assert client.post(base + "runs", json=fixture("run-request")).status_code == 400
    for path, body in [
        ("sync", fixture("sync-request")),
        ("chat", {"question": "why"}),
        ("runs", {}),
    ]:
        result = client.post(base + path, json=body)
        assert result.status_code == 503
        assert result.json()["code"] == "KIBO_NOT_CONFIGURED"


def test_settings_private(client, db):
    db.get(m.Client, "kibo-demo").settings = {"hidden": "sentinel"}
    assert "sentinel" not in client.get("/clients").text
    assert "settings" not in client.get(base + "integration").text


def test_composite_fk(client, db):
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(m.RunEvent(client_id="kibo-demo", run_id="run-1", event_id="evt-demo-1"))
        db.flush()
