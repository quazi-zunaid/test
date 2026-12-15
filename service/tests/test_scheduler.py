import asyncio
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from app import models as m
from app import schemas as s
from app.config import settings
from app.fixtures import fixture
from app.jobs import scheduler as jobs
from app.jobs.timing import next_daily
from test_saas import activate, tenant


def test_timezone():
    d = datetime(2026, 12, 15, 4, tzinfo=UTC)
    assert next_daily(d, "Asia/Kolkata", "09:31") == d + timedelta(minutes=1)
    assert next_daily(d, "Asia/Kolkata", "09:30") == d + timedelta(days=1)
    spring = datetime(2026, 3, 8, tzinfo=UTC)
    assert next_daily(spring, "America/New_York", "02:30") == datetime(
        2026, 3, 9, 6, 30, tzinfo=UTC
    )


@pytest.fixture
def store(browser, db, monkeypatch):
    base = tenant(browser, db, monkeypatch)
    activate(browser, base)
    monkeypatch.setattr(jobs, "Session", lambda: nullcontext(db))
    monkeypatch.setattr(settings, "scheduler_enabled", True)
    monkeypatch.setattr(settings, "scheduler_demo_enabled", True)
    assert (
        browser.patch(
            base + "/settings",
            json={"analysisFrequency": "daily", "executionTime": "25:30"},
        ).status_code
        == 422
    )
    assert browser.patch(
        base + "/settings",
        json={
            "analysisFrequency": "daily",
            "executionTime": "07:30",
            "requestScheduledRun": True,
        },
    ).is_success
    ctx = s.ClientContext.model_validate(db.get(m.Client, "second-store"))
    return base, ctx


def test_schedule(store, browser, db, monkeypatch):
    base, ctx = store
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    assert not asyncio.run(jobs.trigger_due_runs(ctx))
    monkeypatch.setattr(settings, "scheduler_enabled", True)
    jobs.tick()
    info = browser.get(base + "/scheduler").json()
    assert (
        info["enabled"]
        and info["status"] == "completed"
        and info["lastSuccessAt"]
        and info["nextRunAt"]
    )
    run = browser.get(base + "/runs/" + info["runId"]).json()
    assert run["asOf"] == "2027-01-01" and run["trigger"] == "scheduled"
    report = browser.get(base + "/runs/" + info["runId"] + "/report").json()
    assert (
        report["syncId"] == report["quality"]["syncId"]
        and len(report["steps"]) == 8
        and report["horizonDays"] == 75
    )
    assert db.get(m.Run, ("demo-commerce", run["runId"])) is None
    assert (
        browser.patch(
            base + "/settings", json={"requestScheduledRun": True}
        ).status_code
        == 429
    )
    assert browser.patch(
        base + "/settings", json={"analysisFrequency": "manual"}
    ).is_success
    assert browser.get(base + "/scheduler").json()["nextRunAt"] is None
    assert not asyncio.run(jobs.trigger_due_runs(ctx))


def test_claim_and_restart(store, browser, db):
    base, ctx = store
    _, rid, jid, _body = jobs.claim(db, ctx.id, datetime.now(UTC))
    assert jobs.claim(db, ctx.id, datetime.now(UTC)) is None
    assert browser.post(base + "/sync", json=fixture("sync-request")).status_code == 409
    assert browser.post(base + "/runs", json={}).status_code == 409
    jobs.recover(db)
    assert db.get(m.Run, (ctx.id, rid)).status == "failed"
    assert db.get(m.SyncJob, (ctx.id, jid)).status == "failed"
    assert "interrupted" in browser.get(base + "/scheduler").json()["lastFailure"]


def test_failed_sync(store, browser, db, monkeypatch):
    base, ctx = store

    async def fail(*args):
        raise RuntimeError("secret-token")

    monkeypatch.setattr(jobs.sync, "ingest", fail)
    (rid,) = asyncio.run(jobs.trigger_due_runs(ctx))
    result = browser.get(base + "/scheduler")
    assert result.json()["status"] == "failed" and "secret-token" not in result.text
    assert not db.get(m.Run, (ctx.id, rid)).trace
    assert browser.get(base + "/dashboard").json()["runId"] is None


def test_manual_blocks_claim(store, db):
    _, ctx = store
    queued = jobs.sync.queue(
        db, ctx, s.SyncRequest.model_validate(fixture("sync-request"))
    )
    assert not asyncio.run(jobs.trigger_due_runs(ctx))
    jobs.recover(db)
    assert db.get(m.SyncJob, (ctx.id, queued.job_id)).status == "queued"


def test_unavailable_catalog_consumes_occurrence(store, db, browser):
    base, ctx = store
    client = db.get(m.Client, ctx.id)
    client.settings = {**client.settings, "sync_before_analysis": False}
    db.commit()
    jobs.tick()
    first = browser.get(base + "/scheduler").json()
    assert first["status"] == "failed" and "catalog" in first["lastFailure"]
    assert datetime.fromisoformat(first["nextRunAt"]) > datetime.now(UTC)
    jobs.tick()
    assert browser.get(base + "/scheduler").json()["runId"] == first["runId"]


def test_other_tenant_failure(store, db, browser, monkeypatch):
    base, ctx = store
    other = db.get(m.Client, "demo-commerce")
    other.settings = {
        "analysis_frequency": "daily",
        "schedule_next": "2025-01-01T00:00:00+00:00",
    }
    db.commit()
    real = jobs.trigger_due_runs
    attempts = []

    async def dispatch(context):
        attempts.append(context.id)
        if context.id == other.id:
            raise RuntimeError("unavailable")
        return await real(context)

    monkeypatch.setattr(jobs, "trigger_due_runs", dispatch)
    jobs.tick()
    assert attempts == [other.id, ctx.id]
    assert browser.get(base + "/scheduler").json()["status"] == "completed"


def test_compare_risks_and_cutoffs():
    from decimal import Decimal
    from types import SimpleNamespace as Record

    from app.intelligence.changes import compare

    def row(sku, risk, units, deadline, value):
        return Record(
            sku=sku,
            risk=risk,
            restock_qty=units,
            order_by=deadline,
            currency="INR",
            revenue_at_risk=Decimal(value),
        )

    before = [row("A", "low", 0, None, "0"), row("B", "medium", 2, None, "10.25")]
    after = [
        row("A", "critical", 3, "2027-01-03", "43.18"),
        row("B", "low", 0, None, "0"),
    ]
    prior = Record(id="first", analysis={"horizonDays": 90}, as_of="2027-01-01")
    db = Record(scalar=lambda stmt: prior, scalars=lambda stmt: before)
    run = Record(id="second", client_id="tenant", as_of=prior.as_of)
    report = Record(model_dump=lambda **kw: {"horizonDays": 90})
    diff = compare(db, run, report, after)
    assert diff["newRisks"] == diff["newCritical"] == ["A"]
    assert diff["resolved"] == ["B"] and diff["exposureDelta"] == "32.93"
    assert diff["deadlines"][0]["to"] == "2027-01-03" and len(diff["restock"]) == 2
    run.as_of = "2027-02-01"
    assert "reason" in compare(db, run, report, after)
