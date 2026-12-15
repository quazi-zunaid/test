from datetime import date

from app.schemas import (
    ClientContext,
    Event,
)


async def discover_events(
    context: ClientContext, as_of: date, horizon: int, categories: list[str]
) -> list[Event]:
    raise NotImplementedError("discover_events is outside Stage 0")
