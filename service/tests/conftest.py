from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.db import Session, engine, get_db
from app.fixtures.seed import seed
from app.main import app
from app.models import Base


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
    monkeypatch.setattr(settings, "synthetic_intelligence_enabled", False)
    savepoint = connection.begin_nested()
    with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
        from contextlib import nullcontext

        from app.intelligence import orchestrator

        monkeypatch.setattr(orchestrator, "Session", lambda: nullcontext(db))
        yield db
    savepoint.rollback()


@pytest.fixture
def client(db):
    seed(db)
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
