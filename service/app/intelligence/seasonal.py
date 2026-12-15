from app.schemas import ClientContext, Coverage, DatedOrderLine, Event, SeasonalEvidence


def analyze_history(
    context: ClientContext,
    order_lines: list[DatedOrderLine],
    event: Event,
    coverage: Coverage,
) -> SeasonalEvidence:
    raise NotImplementedError("analyze_history is outside Stage 0")
