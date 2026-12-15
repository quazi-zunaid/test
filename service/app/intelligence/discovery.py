"""Cache successful provider results independently so unsupported calendars don't disable web caching."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.config import settings
from app.integrations import holidays, web_search
from app.integrations.events import merge
from app.integrations.llm import ProviderError
from app.schemas import Event


@dataclass
class Discovery:
    events: list[Event]
    warnings: list[str]
    providers: dict[str, int]


_cache = {}


async def collect(name, key, loader):
    cached = _cache.get(key) if settings.app_mode == "live" else None
    now = datetime.now(UTC)
    if cached and now - cached[0] < timedelta(hours=24):
        rows = [e.model_copy(update={"source_mode": "cached"}) for e in cached[1]]
        return Discovery(rows, [], {name + "_cache": len(rows)})
    try:
        events = await loader()
    except ProviderError as exc:
        events = list(getattr(exc, "events", []))
        warnings = [name + " incomplete"]
        counts = {name: len(events)}
        if cached:
            stale = [
                e.model_copy(update={"source_mode": "cached"})
                for e in cached[1]
                if e.verified
            ]
            if stale:
                events.extend(stale)
                counts[name + "_stale_cache"] = len(stale)
                warnings.append("Stale cached events")
        return Discovery(events, warnings, counts)
    if settings.app_mode == "live":
        if len(_cache) >= 256:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (now, events)
    return Discovery(events, [], {name: len(events)})


async def discover(ctx, as_of, horizon, categories):
    key = (ctx.id, ctx.region, as_of, horizon)
    calendar, web = await asyncio.gather(
        collect(
            "calendar",
            ("calendar", *key),
            lambda: holidays.discover_holidays(ctx, as_of, horizon),
        ),
        collect(
            "web_search",
            ("web_search", *key, tuple(categories)),
            lambda: web_search.discover_events(ctx, as_of, horizon, categories),
        ),
    )
    events = merge(ctx, calendar.events + web.events, as_of, horizon)
    return Discovery(
        events, calendar.warnings + web.warnings, calendar.providers | web.providers
    )
