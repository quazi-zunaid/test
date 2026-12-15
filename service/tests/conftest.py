from uuid import uuid4

import pytest
from app.config import settings
from app.db import Session, engine, get_db
from app.fixtures.seed import seed
from app.main import app
from app.models import Base
from fastapi.testclient import TestClient
from sqlalchemy import text


@pytest.fixture(scope="session")
def connection():
    # Roll back the private schema and all test writes at session exit.
    with engine.connect() as conn:
        schema = "test_" + uuid4().hex
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        conn.execute(text(f"SET LOCAL search_path TO {schema}"))
        Base.metadata.create_all(conn)
        yield conn


@pytest.fixture
def db(connection, monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "fixture")
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    monkeypatch.setattr(settings, "scheduler_demo_enabled", False)
    monkeypatch.setattr(settings, "synthetic_intelligence_enabled", False)
    from app.api.auth import attempts

    attempts.clear()
    monkeypatch.setattr(
        settings, "session_secret", settings.session_secret.__class__("s" * 40)
    )
    monkeypatch.setattr(settings, "app_origin", "http://localhost:3000")
    savepoint = connection.begin_nested()
    with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
        from contextlib import nullcontext

        from app import sync
        from app.intelligence import orchestrator

        monkeypatch.setattr(sync, "Session", lambda: nullcontext(db))
        monkeypatch.setattr(sync, "publish", lambda *_: None)

        monkeypatch.setattr(orchestrator, "Session", lambda: nullcontext(db))
        yield db
    savepoint.rollback()


@pytest.fixture
def browser(db):
    seed(db)
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def client(browser, db):
    from app import models as m
    from app.api.auth import dummy, rotate
    from fastapi import Response

    user = m.User(email="tests@example.test", password_hash=dummy)
    db.add(user)
    db.flush()
    for tenant in ("demo-commerce", "kibo-demo"):
        db.add(m.Membership(user_id=user.id, client_id=tenant))
    response = Response()
    rotate(db, user, response)
    from http.cookies import SimpleCookie

    cookie = SimpleCookie(response.headers["set-cookie"])
    browser.cookies.set("ss_session", cookie["ss_session"].value)
    browser.headers.update(
        {
            "Origin": settings.app_origin,
            "X-CSRF-Token": browser.get("/auth/csrf").json()["csrfToken"],
        }
    )
    return browser
