from datetime import date

from app.schemas import (
    ClientContext,
    Event,
    Forecast,
    SeasonalEvidence,
)


def forecast_demand(
    context: ClientContext, evidence: SeasonalEvidence, as_of: date, event: Event
) -> Forecast:
    raise NotImplementedError("forecast_demand is outside Stage 0")
