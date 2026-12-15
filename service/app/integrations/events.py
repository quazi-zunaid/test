"""Regional identity and conservative evidence merging."""

import re
from datetime import timedelta
from hashlib import sha256

from app.schemas import Event


def family(name):
    return " ".join(
        re.findall(
            r"[^\W_]+",
            re.sub(
                r"\b20\d\d\b", "", name.casefold().replace("'", "").replace("’", "")
            ),
        )
    )


def window(as_of, horizon):
    if not 1 <= horizon <= 180:
        raise ValueError("Invalid horizon")
    return as_of + timedelta(days=horizon)


def build(ctx, name, kind, start, end, sources, history, verified):
    key = f"{ctx.region}:{family(name)}:{start}"
    return Event(
        id="evt-" + sha256(key.encode()).hexdigest()[:24],
        client_id=ctx.id,
        event_key=key,
        name=name,
        type=kind,
        region=ctx.region,
        start_date=start,
        end_date=end,
        verified=verified,
        source_mode="live",
        sources=sources,
        historical_occurrences=history,
    )


def merge(ctx, events, as_of, horizon):
    until = window(as_of, horizon)
    merged = {}
    for event in events:
        if event.client_id != ctx.id or event.region != ctx.region:
            raise ValueError("Event scope mismatch")
        if not event.start_date or not as_of <= event.start_date < until:
            continue
        key = family(event.name), event.start_date
        prev = merged.get(key)
        if prev is None:
            merged[key] = event.model_copy(deep=True)
            continue
        if event.verified and not prev.verified:
            event, prev = prev, event.model_copy(deep=True)
            merged[key] = prev
        if prev.end_date != event.end_date:
            if event.verified:
                prev.verified = False
            continue
        prev.sources = list({s.url: s for s in event.sources + prev.sources}.values())
        prior = {
            h.start_date: h
            for h in event.historical_occurrences + prev.historical_occurrences
        }
        prev.historical_occurrences = sorted(
            prior.values(), key=lambda h: h.start_date, reverse=True
        )[:3]
    return sorted(
        merged.values(), key=lambda e: (not e.verified, e.start_date, e.name)
    )[:5]
