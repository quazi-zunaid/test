import asyncio
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config import settings
from app.integrations import holidays, llm
from app.schemas import ClientContext

ctx = ClientContext(
    id="demo-commerce",
    name="Demo",
    adapter_type="synthetic",
    region="US-NY",
    timezone="UTC",
    currency="USD",
)
today = date(2026, 12, 1)
run = asyncio.run


@pytest.fixture
def online(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "live")
    monkeypatch.setattr(settings, "openai_model", "mock")
    monkeypatch.setattr(settings, "openai_search_model", "mock-search")
    from pydantic import SecretStr

    monkeypatch.setattr(settings, "openai_api_key", SecretStr(""))


def test_fixture_offline(monkeypatch):
    monkeypatch.setattr(settings, "app_mode", "fixture")
    assert run(holidays.discover_holidays(ctx, today, 90)) == []
    with pytest.raises(llm.ProviderError):
        run(llm.get_llm_client(ctx))


def test_years_and_counties(online, monkeypatch):
    async def get(self, url):
        year = url.split("/")[-2]
        rows = [
            {
                "name": "New Year",
                "countryCode": "US",
                "date": year + "-01-01",
                "global": False,
                "counties": [county],
                "types": ["Public"],
            }
            for county in ["US-NY", "US-TX"]
        ]
        return httpx.Response(200, json=rows, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    (event,) = run(holidays.discover_holidays(ctx, today, 90))
    assert event.verified and event.start_date == date(2027, 1, 1)
    assert [x.start_date.year for x in event.historical_occurrences] == [
        2024,
        2025,
        2026,
    ]


@pytest.mark.parametrize("status", [204, 404, 429, 500])
def test_calendar_failure(online, monkeypatch, status):
    async def get(self, url):
        return httpx.Response(status, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    with pytest.raises(holidays.CalendarPartial):
        run(holidays.discover_holidays(ctx, today, 90))


def test_agent(online, monkeypatch):
    call = NS(type="function_call", name="lookup", arguments="{}", call_id="abc")
    provider = AsyncMock(return_value=NS(output=[call]))
    monkeypatch.setattr(llm, "request", provider)
    agent = llm.Agent(ctx, "read", "question")
    tools = {"lookup": (llm.Empty, "list")}
    for i in range(8):
        assert run(agent.choose(tools))[0] == "lookup"
        agent.respond({"result": 1})
    assert provider.call_args.kwargs["input"][-1]["call_id"] == "abc"
    with pytest.raises(llm.ProviderError):
        run(agent.choose(tools))
    assert provider.await_count == 8
    call.arguments = '{"clientId":"another"}'
    with pytest.raises(llm.ProviderError):
        run(llm.Agent(ctx, "", "").choose(tools))


@pytest.mark.parametrize(
    "status,parts", [("incomplete", []), ("completed", [NS(type="refusal")])]
)
def test_refusal(online, monkeypatch, status, parts):
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.responses.create.return_value = NS(
        status=status, output=[NS(type="message", content=parts)]
    )
    monkeypatch.setattr(llm, "get_llm_client", AsyncMock(return_value=client))
    with pytest.raises(llm.ProviderError):
        run(llm.request(ctx, input="test"))
