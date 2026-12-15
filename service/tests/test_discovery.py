import asyncio
from datetime import date, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from app.config import settings
from app.integrations import holidays, llm
from app.integrations import web_search as web
from app.intelligence import discovery
from app.schemas import ClientContext

ctx = ClientContext(
    id="demo-commerce",
    name="Demo",
    adapter_type="synthetic",
    region="IN",
    timezone="UTC",
    currency="INR",
)
today = date(2027, 1, 1)


@pytest.fixture(autouse=True)
def live(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "live")
    monkeypatch.setattr(discovery, "_cache", {})


def result(rows, kind="festival"):
    text = ""
    annotations = []
    for region, name, day, hosts in rows:
        text += f"{region}|{name}|{kind}|{day}|{day}|"
        for host in hosts:
            annotations.append(
                NS(
                    type="url_citation",
                    start_index=len(text),
                    end_index=len(text) + 1,
                    title=host,
                    url="https://" + host + "/news",
                )
            )
            text += "*"
        text += "\n"
    return NS(
        output=[
            NS(type="web_search_call", status="completed"),
            NS(
                type="message",
                content=[NS(type="output_text", text=text, annotations=annotations)],
            ),
        ]
    )


up = result(
    [
        ("IN", "Lights 2027", "2027-02-01", ["a.org"]),
        ("IN", "Lights", "2027-02-01", ["b.org"]),
        ("US", "Other", "2027-02-01", ["a.org"]),
        ("IN", "Uncited", "2027-01-03", []),
        ("IN", "Bad", "2027-01-40", ["a.org"]),
        ("IN", "Later", "2027-05-10", ["a.org"]),
        ("IN", "Winter Games", "2027-01-15", ["a.org", "www.a.org"]),
    ]
)
past = result(
    [
        ("IN", "Lights", "2026-02-03", ["source.org", "independent.org"]),
        ("IN", "Lights", "2025-01-20", []),
    ]
)


def test_grounding(monkeypatch):
    monkeypatch.setattr(llm, "request", AsyncMock(side_effect=[up, up, past]))
    one, two = asyncio.run(web.discover_events(ctx, today, 90, []))
    assert one.verified and len(one.sources) == 2
    assert one.historical_occurrences[0].start_date == date(2026, 2, 3)
    assert (
        len(one.historical_occurrences) == 1
        and not two.verified
        and not two.historical_occurrences
    )


def test_category_is_not_an_event_name():
    response = result(
        [("IN", "Commercial 2027", "2027-03-15", ["a.org", "b.org"])], kind="commercial"
    )
    assert not web.extract(response, "IN", today, today + timedelta(days=90))


def test_reverse_tour_is_not_a_prior_home_event():
    away = NS(title="Fixtures", url="https://board.org/india-to-tour-zimbabwe-in-july")
    home = NS(title="Zimbabwe tour of India", url="https://sports.org/fixtures")
    assert web.historical_sources("Zimbabwe Tour of India", [away, home]) == [home]


def test_uncorroborated_history_cannot_influence_demand(monkeypatch):
    history = result(
        [
            ("IN", "Lights", "2026-02-03", ["source.org", "www.source.org"]),
            ("US", "Lights", "2025-01-20", ["city.org", "tourism.org"]),
        ]
    )
    monkeypatch.setattr(llm, "request", AsyncMock(side_effect=[up, up, history]))
    event, _ = asyncio.run(web.discover_events(ctx, today, 90, []))
    assert event.verified and not event.historical_occurrences


def test_empty_annotations(monkeypatch):
    monkeypatch.setattr(llm, "request", AsyncMock(return_value=result([])))
    with pytest.raises(llm.ProviderError):
        asyncio.run(web.discover_events(ctx, today, 90, []))


def test_stale(monkeypatch):
    monkeypatch.setattr(holidays, "discover_holidays", AsyncMock(return_value=[]))
    provider = AsyncMock(side_effect=[up, up, past, llm.ProviderError()])
    monkeypatch.setattr(llm, "request", provider)

    def get():
        return asyncio.run(discovery.discover(ctx, today, 90, []))

    assert get().events[0].verified
    assert get().events[0].source_mode == "cached"
    key = next(k for k in discovery._cache if k[0] == "web_search")
    ts, events = discovery._cache[key]
    discovery._cache[key] = (ts - timedelta(hours=25), events)
    stale = get()
    assert (
        len(stale.events) == 1
        and stale.warnings
        and stale.events[0].source_mode == "cached"
    )


def test_partial_history(monkeypatch):
    monkeypatch.setattr(
        holidays, "discover_holidays", AsyncMock(side_effect=llm.ProviderError())
    )
    monkeypatch.setattr(
        llm, "request", AsyncMock(side_effect=[up, up, llm.ProviderError()])
    )
    result = asyncio.run(discovery.discover(ctx, today, 90, []))
    assert (
        len(result.warnings) == 2
        and result.events
        and not result.events[0].historical_occurrences
    )


def test_offline(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "fixture")
    assert asyncio.run(web.discover_events(ctx, today, 30, [])) == []
    assert (
        asyncio.run(web.discover_events(ctx, today, 90, []))[0].source_mode == "fixture"
    )


def test_date_disagreement(monkeypatch):
    changed = result([("IN", "Lights", "2027-02-02", ["a.org", "b.org"])])
    monkeypatch.setattr(llm, "request", AsyncMock(side_effect=[up, changed, past]))
    assert not any(
        e.verified for e in asyncio.run(web.discover_events(ctx, today, 90, []))
    )


def test_independent_provider_cache(monkeypatch):
    monkeypatch.setattr(
        holidays, "discover_holidays", AsyncMock(side_effect=llm.ProviderError())
    )
    provider = AsyncMock(side_effect=[up, up, past])
    monkeypatch.setattr(llm, "request", provider)
    for _ in range(2):
        found = asyncio.run(discovery.discover(ctx, today, 90, []))
        assert found.warnings and found.events[0].verified
    assert provider.await_count == 3 and found.events[0].source_mode == "cached"
