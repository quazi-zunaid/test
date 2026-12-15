from app.schemas import ClientContext, RecommendationDetail


async def get_sku_forecast(
    context: ClientContext, run_id: str, sku: str
) -> RecommendationDetail:
    raise NotImplementedError("get_sku_forecast is outside Stage 0")
