from app.schemas import ClientContext, Forecast, Inventory, Policy, Recommendation


def calculate_restock(
    context: ClientContext,
    forecast: Forecast,
    inventory: list[Inventory],
    policy: Policy,
) -> Recommendation:
    raise NotImplementedError("calculate_restock is outside Stage 0")
