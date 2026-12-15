from app.schemas import ClientContext, Event, EventProduct, Product


async def map_products(
    context: ClientContext, event: Event, products: list[Product]
) -> list[EventProduct]:
    raise NotImplementedError("map_products is outside Stage 0")
