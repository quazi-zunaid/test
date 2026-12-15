from datetime import date

from app.schemas import (
    ClientContext,
    Event,
)


async def discover_holidays(
    context: ClientContext, as_of: date, horizon: int
) -> list[Event]:
    raise NotImplementedError("discover_holidays is outside Stage 0")
