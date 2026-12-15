from datetime import UTC, datetime

from app import models as m
from app.fixtures import fixture
from sqlalchemy import update
from test_saas import tenant


def test_calculated_runs(browser, db, monkeypatch):
    base = tenant(browser, db, monkeypatch)
    path = base + "/integration"
    config = {
        "historyYears": 3,
        "productCount": 10,
        "referenceDate": "2027-01-01",
        "seed": 42,
    }
    assert browser.put(
        path, json={"adapterType": "synthetic", "expectedRevision": 0, "config": config}
    ).is_success
    for action in ("validate", "activate"):
        assert browser.post(path + "/" + action, json={"configRevision": 1}).is_success
    browser.post(base + "/sync", json=fixture("sync-request"))
    assert browser.post(base + "/chat", json={"question": "stock?"}).status_code == 400

    def run():
        rid = browser.post(base + "/runs", json={"horizonDays": 90}).json()["runId"]
        report = browser.get(base + "/runs/" + rid + "/report").json()
        assert not report["mockAnalytics"] and len(report["steps"]) == 8, report[
            "steps"
        ][-1]
        return rid

    def detail(rid, sku="LED-001"):
        return browser.get(
            base + "/recommendations/" + sku, params={"runId": rid}
        ).json()

    first = run()
    original = detail(first)
    assert len(original["forecast"]) == 90 and len(original["history"]) == 1096
    assert all(d["factor"] == 1 for d in detail(first, "BAS-009")["forecast"])
    assert original["recommendation"]["restockQty"] > 0

    def ask(question):
        return browser.post(
            base + "/chat", json={"question": question, "runId": first}
        ).json()["answer"]

    assert first in ask("Why HOL-010 for Holi?") and "observed" in ask(
        "Why HOL-010 for Holi?"
    )
    assert "Hypothetical" in ask("What if incoming stock is late for TEC-002?")
    assert "WAPE" in ask("How accurate?")
    kpis = browser.get(base + "/dashboard").json()["kpis"]
    assert f"{kpis['recommendedUnits']} units" in ask(
        "How many additional units should we procure?"
    )
    assert f"INR {kpis['revenueAtRisk']}" in ask(
        "What is our estimated gross sales exposure?"
    )
    report = browser.get(base + "/runs/" + first + "/report").json()
    mapped = report["mappings"]
    supported = sum(m["evidenceStatus"] == "supported" for m in mapped)
    assert f"supported {supported} of {len(mapped)}" in ask(
        "Which upcoming events are affecting demand?"
    )
    assert "historical evidence:" in ask("Why HOL-010 for Holi?")
    assert "No matching SKU" in ask("Why ZZZ-999?")
    key = {"client_id": "second-store", "external_order_id": "future"}
    db.add(
        m.Order(
            **key,
            status="completed",
            is_test=False,
            ordered_at=datetime(2027, 1, 1, tzinfo=UTC),
            currency="INR",
        )
    )
    db.flush()
    db.add(
        m.OrderLine(
            **key,
            sku="LED-001",
            external_line_id="one",
            net_qty=99999,
            ordered_qty=99999,
        )
    )
    db.execute(
        update(m.Inventory)
        .filter_by(client_id="second-store", sku="LED-001")
        .values(available_qty=5000)
    )
    db.execute(
        update(m.Inventory)
        .filter_by(client_id="second-store", sku="BAT-006")
        .values(
            lead_time_source="unknown",
            lead_days=None,
            available_qty=0,
            inbound_known=False,
        )
    )
    db.execute(
        update(m.OrderLine)
        .filter_by(client_id="second-store", sku="TEC-002")
        .values(net_qty=None)
    )
    db.commit()
    second = run()
    changed = detail(second)
    assert changed["forecast"] == original["forecast"]
    assert changed["recommendation"]["restockQty"] == 0
    unknown = detail(second, "BAT-006")
    assert (
        unknown["projection"]["leadSource"] == "unknown"
        and unknown["recommendation"]["orderBy"] is None
    )
    assert (
        unknown["recommendation"]["shortageQty"] > 0
        and unknown["recommendation"]["eligibleIncoming"] is None
    )
    insufficient = detail(second, "TEC-002")
    assert (
        insufficient["recommendation"]["forecastQty"] is None
        and not insufficient["forecast"]
    )
    assert (
        insufficient["recommendation"]["risk"] == "unknown"
        and insufficient["method"]["days"] == 0
    )
    print("Unknown lead", unknown["recommendation"])
    db.execute(
        update(m.OrderLine)
        .filter_by(client_id="second-store", sku="LED-001")
        .values(ordered_qty=50, cancelled_qty=0, returned_qty=0, net_qty=50)
    )
    db.commit()
    assert (
        detail(run())["recommendation"]["forecastQty"]
        > original["recommendation"]["forecastQty"]
    )
    assert detail(first) == original
    assert (
        browser.get(
            "/clients/demo-commerce/recommendations/LED-001", params={"runId": first}
        ).status_code
        == 403
    )
