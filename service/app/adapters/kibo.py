from collections.abc import AsyncIterator
from datetime import datetime

from app.schemas import ClientContext, Inventory, Order, Product

from .base import NotConfigured


class KiboAdapter:
    def __init__(self, context: ClientContext):
        self.context = context

    async def check_connection(self) -> dict:
        raise NotConfigured("Kibo credentials or verified API paths missing")

    async def get_products(self) -> AsyncIterator[Product]:
        await self.check_connection()
        yield  # async generator, unreachable until implementation

    async def get_orders(self, start: datetime, end: datetime) -> AsyncIterator[Order]:
        await self.check_connection()
        yield

    async def get_inventory(self) -> AsyncIterator[Inventory]:
        await self.check_connection()
        yield
