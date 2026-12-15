from app.schemas import ClientContext, Recommendation, Summary


async def summarize(
    context: ClientContext, recommendations: list[Recommendation]
) -> Summary:
    raise NotImplementedError("summarize is outside Stage 0")
