import asyncio
import re
from datetime import UTC, date, datetime, timedelta

import httpx
from app.config import settings
from app.schemas import ClientContext, Date, Event, Occurrence, Source
from pydantic import BaseModel, Field, StrictBool

from .events import build, family, window
from .llm import ProviderError


class Holiday(BaseModel):
    date: Date
    countryCode: str
    name: str = Field(min_length=1, max_length=200)
    global_: StrictBool = Field(alias="global")
    counties: list[str] | None = None
    types: list[str]


async def discover_holidays(
    context: ClientContext, as_of: date, horizon: int
) -> list[Event]:
    until = window(as_of, horizon)
    if settings.app_mode == "fixture":
        # Curated offline calendar, independent of the commerce generator.
        day = date(2027, 3, 22)
        if context.region.split("-")[0] != "IN" or not as_of <= day < until:
            return []
        url = "https://www.timeanddate.com/holidays/india/holi"
        prior = [date(2024, 3, 25), date(2025, 3, 14), date(2026, 3, 4)]
        event = build(
            context,
            "Holi",
            "festival",
            day,
            day,
            [
                Source(
                    url=url,
                    title="Holi in India (offline calendar)",
                    retrieved_at=datetime(2026, 12, 15, tzinfo=UTC),
                )
            ],
            [
                Occurrence(start_date=d, end_date=d, source_url=url)
                for d in prior
                if d < as_of
            ],
            True,
        )
        return [event.model_copy(update={"source_mode": "fixture"})]
    region = context.region
    if not re.fullmatch("[A-Z]{2}(-[A-Z0-9]{1,4})?", region):
        raise ProviderError("Unsupported region")
    country = region[:2]
    async with httpx.AsyncClient(timeout=10) as client:

        async def year_rows(year):
            url = f"{settings.holiday_base_url.rstrip('/')}/PublicHolidays/{year}/{country}"
            try:
                response = await client.get(url)
                response.raise_for_status()
                if response.status_code == 204:
                    raise ValueError("Unsupported calendar")
                rows = response.json()
                if not isinstance(rows, list) or not rows:
                    raise ValueError("Empty or unsupported calendar")
                result = []
                for raw in rows:
                    row = Holiday.model_validate(raw)
                    if row.countryCode != country or row.date.year != year:
                        raise ValueError("Unexpected calendar")
                    if "Public" in row.types and (
                        row.global_ or region in (row.counties or [])
                    ):
                        result.append((row, url))
                return result
            except (httpx.HTTPError, ValueError) as exc:
                raise ProviderError("Calendar unavailable") from exc

        years = range(as_of.year - 2, (until - timedelta(days=1)).year + 1)
        groups = await asyncio.gather(
            *(year_rows(y) for y in years), return_exceptions=True
        )
    rows = [item for group in groups if isinstance(group, list) for item in group]
    events = []
    for row, url in rows:
        if as_of <= row.date < until:
            history = [
                Occurrence(start_date=r.date, end_date=r.date, source_url=u)
                for r, u in rows
                if r.date < as_of and family(r.name) == family(row.name)
            ]
            source = Source(
                url=url,
                title="Nager.Date · " + row.name,
                retrieved_at=datetime.now(UTC),
            )
            events.append(
                build(
                    context,
                    row.name,
                    "other",
                    row.date,
                    row.date,
                    [source],
                    history[-3:],
                    True,
                )
            )
    if any(isinstance(group, Exception) for group in groups):
        raise CalendarPartial(events)
    return events


class CalendarPartial(ProviderError):
    def __init__(self, events):
        super().__init__("Incomplete calendar coverage")
        self.events = events
