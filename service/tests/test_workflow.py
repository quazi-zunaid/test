"""Exercise both local and provider-driven workflows with a real SDK on mock transports."""

import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import httpx2
from app import models as m
from app.config import settings
from app.integrations import llm
from app.intelligence import discovery, mapping, orchestrator
from app.intelligence.pipeline import Pipeline
from openai import AsyncOpenAI

base = "/clients/demo-commerce/"


def start(client, body=None):
    queued = client.post(base + "runs", json=body or {})
    assert queued.status_code == 202, queued.text
    path = base + "runs/" + queued.json()["runId"]
    return client.get(path).json(), client.get(path + "/report").json()


def test_workflow(client, db, monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("fixture called a provider")

    monkeypatch.setattr(llm, "request", forbidden)
    monkeypatch.setattr(httpx.AsyncClient, "get", forbidden)
    run, report = start(client)
    assert run["status"] == "completed" and run["progress"] == 100
    assert [x["tool"] for x in run["trace"]] == [x[0] for x in orchestrator.STAGES]
    assert [step["progress"] for step in report["steps"]] == [
        10,
        25,
        40,
        50,
        65,
        80,
        90,
        98,
    ]
    assert all(x["driver"] == "server" for x in report["steps"])
    assert report["mockAnalytics"] and report["events"][0]["sourceMode"] == "fixture"
    assert len(report["events"][0]["historicalOccurrences"]) == 2
    (match,) = report["mappings"]
    assert (
        db.get(
            m.EventProduct, ("demo-commerce", match["eventId"], match["sku"])
        ).evidence_status
        == "hypothesis"
    )
    (row,) = client.get(base + "recommendations").json()["items"]
    assert (
        run["runId"] == row["runId"] == client.get(base + "dashboard").json()["runId"]
    )
    (action,) = report["summary"]["actions"]
    assert action["recommendationId"] == row["id"]
    assert (
        str(row["restockQty"]) in action["reason"]
        and row["revenueAtRisk"] in action["reason"]
    )
    reply = client.post(base + "chat", json={"question": "why LED-001?"}).json()
    assert (
        reply["evidence"][0]["recommendationId"] == row["id"]
        and "1800" in reply["answer"]
    )
    assert (
        client.get("/clients/kibo-demo/runs/" + run["runId"] + "/report").status_code
        == 404
    )
    assert (
        client.post(
            "/clients/kibo-demo/chat",
            json={"question": "summary", "runId": run["runId"]},
        ).status_code
        == 404
    )
    other, empty = start(client, {"horizonDays": 7})
    assert (
        other["runId"] != run["runId"]
        and not empty["events"]
        and not empty["summary"]["actions"]
    )
    assert client.get(base + "recommendations").json()["items"] == []
    assert (
        client.get(base + "recommendations?runId=" + run["runId"]).json()["total"] == 1
    )


def test_failure(client, monkeypatch):
    async def fail(self, args):
        raise RuntimeError("sensitive diagnostic")

    monkeypatch.setattr(Pipeline, "forecast_demand", fail)
    run, report = start(client)
    assert run["status"] == "failed" and report["steps"][-1]["status"] == "failed"
    assert "sensitive" not in str((run, report))
    assert client.get(base + "dashboard").json()["runId"] == "run-1"


def enable(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "live")
    monkeypatch.setattr(settings, "synthetic_intelligence_enabled", True)
    monkeypatch.setattr(settings, "openai_model", "mock")
    monkeypatch.setattr(settings, "openai_search_model", "mock-search")
    monkeypatch.setattr(discovery, "_cache", {})
    monkeypatch.setattr(mapping, "_cache", {})


def test_degraded(client, monkeypatch):
    enable(monkeypatch)

    async def unavailable(*args, **kwargs):
        raise llm.ProviderError("sensitive diagnostic")

    monkeypatch.setattr(llm, "request", unavailable)
    monkeypatch.setattr(discovery.holidays, "discover_holidays", unavailable)
    run, report = start(client)
    assert run["status"] == "partial" and report["warnings"]
    assert report["events"] == [] and not report["summary"]["actions"]
    assert "sensitive" not in str((run, report))
    assert client.get(base + "runs/run-1").status_code == 404


def sdk_transport(monkeypatch, today):
    enable(monkeypatch)
    day = today + timedelta(days=7)
    prior = date(day.year - 1, 1, 2)
    seen = []

    async def calendar(self, url):
        year = url.split("/")[-2]
        row = {
            "name": "Holiday",
            "date": year + "-01-01",
            "global": True,
            "countryCode": "IN",
            "types": ["Public"],
        }
        return httpx.Response(200, json=[row], request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", calendar)

    def message(text, annotations=None):
        return {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [
                {"type": "output_text", "text": text, "annotations": annotations or []}
            ],
        }

    def transport(req):
        payload = json.loads(req.content)
        assert "clientId" not in req.content.decode() and payload["store"] is False
        tools = payload.get("tools", [])
        output = []
        if payload["model"] == "mock-search":
            assert tools == [{"type": "web_search"}]
            when = prior if "previous" in payload["input"] else day
            text = f"IN|Lantern Night|festival|{when}|{when}| AB"
            citations = [
                {
                    "type": "url_citation",
                    "url": "https://" + site + "/events",
                    "title": "Source",
                    "start_index": len(text) - i,
                    "end_index": len(text) - i + 1,
                }
                for i, site in enumerate(["city.org", "calendar.org"], 1)
            ]
            output = [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                    "action": {"type": "search", "query": "Lantern"},
                },
                message(text, citations),
            ]
        elif "text" in payload:
            source = json.loads(payload["input"])
            if isinstance(source, dict):
                parsed = {
                    "eventId": source["eventId"],
                    "matches": [
                        {
                            "sku": source["products"][0]["sku"],
                            "relevance": "high",
                            "reason": "Decorative lighting",
                        }
                    ],
                }
            else:
                parsed = {
                    "summary": "Inventory watchlist",
                    "actions": [
                        {"recommendationId": r["id"], "reason": "Review replenishment"}
                        for r in source
                    ],
                }
            output = [message(json.dumps(parsed))]
        elif tools:
            name = tools[0]["name"]
            if seen:
                assert payload["input"][-1]["call_id"] == seen[-1]
            seen.append("call_" + name)
            output = [
                {
                    "type": "function_call",
                    "name": name,
                    "call_id": seen[-1],
                    "arguments": '{"eventId":null}'
                    if name == "map_event_products"
                    else "{}",
                }
            ]
        else:
            output = [message("Invalid free text: order 999999 units")]
        return httpx2.Response(
            200,
            json={
                "id": "resp_1",
                "object": "response",
                "status": "completed",
                "model": "mock",
                "created_at": 123,
                "output": output,
            },
        )

    async def sdk(ctx):
        return AsyncOpenAI(
            api_key="test",
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(transport)),
            max_retries=0,
        )

    monkeypatch.setattr(llm, "get_llm_client", sdk)
    return seen


def test_sdk_workflow(client, monkeypatch):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    prior = date((today + timedelta(days=7)).year - 1, 1, 2)
    seen = sdk_transport(monkeypatch, today)
    run, report = start(client)
    assert run["status"] == "completed", report["warnings"]
    assert len(seen) == 8 and "999999" not in str(report)
    assert run["sourceMode"] == "fixture" and report["discoveryMode"] == "live"
    event = next(e for e in report["events"] if e["name"] == "Lantern Night")
    assert event["verified"] and event["historicalOccurrences"][0]["startDate"] == str(
        prior
    )
    assert (
        len(event["sources"]) == 2
        and report["summary"]["summary"] == "Inventory watchlist"
    )
    assert (
        len(report["summary"]["actions"]) == 1
        and "1530" in report["summary"]["actions"][0]["reason"]
    )
    assert client.post(base + "runs", json={"asOf": "2027-01-01"}).status_code == 400


def test_analytics_handoff(client, monkeypatch):
    from app import schemas as s
    from app.intelligence.mock_analytics import MockAnalytics

    original = MockAnalytics.analyze_history
    seen = []

    def capture(self, context, order_lines, event, coverage):
        seen.extend(order_lines)
        assert coverage.coverage_start is None
        return original(self, context, order_lines, event, coverage)

    monkeypatch.setattr(MockAnalytics, "analyze_history", capture)
    run, report = start(client)
    assert run["status"] == "completed"
    (line,) = seen
    assert isinstance(line, s.DatedOrderLine) and line.net_qty == 3
    assert line.external_order_id not in str(report)


def test_degraded_summary_keeps_facts(client, monkeypatch):
    from app.intelligence import reporting

    async def fail(*args):
        raise llm.ProviderError("refusal")

    monkeypatch.setattr(reporting, "summarize", fail)
    run, report = start(client)
    assert run["status"] == "partial"
    (row,) = client.get(base + "recommendations?runId=" + run["runId"]).json()["items"]
    assert str(row["restockQty"]) in report["summary"]["actions"][0]["reason"]
    assert "Using deterministic summary" in report["warnings"]


def test_computed_sdk_batches(browser, db, monkeypatch):
    from app.fixtures import fixture
    from test_saas import tenant

    path = tenant(browser, db, monkeypatch)
    payload = {
        "expectedRevision": 0,
        "adapterType": "synthetic",
        "config": {
            "historyYears": 1,
            "referenceDate": "2027-01-01",
            "productCount": 100,
        },
    }
    assert browser.put(path + "/integration", json=payload).is_success
    for op in ("validate", "activate"):
        assert browser.post(
            path + "/integration/" + op, json={"configRevision": 1}
        ).is_success
    assert browser.post(path + "/sync", json=fixture("sync-request")).is_success
    calls = sdk_transport(monkeypatch, date(2027, 1, 1))
    rid = browser.post(path + "/runs", json={"horizonDays": 90}).json()["runId"]
    report = browser.get(path + "/runs/" + rid + "/report").json()
    assert calls == ["call_" + step["tool"] for step in report["steps"]]
    assert all(step["driver"] == "openai" for step in report["steps"])
    assert len(calls) == 8 and len(report["steps"]) == 8 and not report["warnings"], (
        report["warnings"]
    )
    assert (
        report["calculationMode"] == "computed"
        and report["commerceMode"] == "synthetic"
    )
    assert (
        report["summaryProvider"] == "openai_top15"
        and len(report["summary"]["actions"]) == 100
    )
    batches = report["steps"][2]["result"]["batches"]
    assert len(batches) == 4 and all(
        len(b["skus"]) == 50 and b["status"] == "completed" for b in batches
    )
    assert len(set(batches[0]["skus"] + batches[1]["skus"])) == 100
    assert (
        sum(c["operation"] == "web_search" for c in report["steps"][1]["providerCalls"])
        == 3
    )
    assert browser.get(path + "/recommendations").json()["total"] == 100
    assert "999999" not in str(report)
    dashboard = browser.get(path + "/dashboard").json()
    reply = browser.post(
        path + "/chat", json={"question": "What is my estimated gross sales exposure?"}
    ).json()
    assert dashboard["kpis"]["revenueAtRisk"] in reply["answer"]
