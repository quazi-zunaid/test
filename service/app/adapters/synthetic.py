from collections.abc import AsyncIterator
from datetime import datetime

from app.config import settings
from app.fixtures import fixture
from app.schemas import ClientContext, Inventory, Order, Page, Product

from .base import NotConfigured


class SyntheticAdapter:
    def __init__(self, context: ClientContext):
        if (
            context.id != "demo-commerce"
            or context.adapter_type != "synthetic"
            or settings.app_mode != "fixture"
        ):
            raise NotConfigured("Replay unavailable")
        self.context = context

    def _read(self, name, model):
        page = Page[model].model_validate(fixture(name))
        if page.offset or page.total != len(page.items):
            raise ValueError("Incomplete fixture")
        for item in page.items:
            if item.client_id != self.context.id:
                raise ValueError("Fixture scope mismatch")
            yield item

    async def check_connection(self) -> dict:
        for name, model in [
            ("products", Product),
            ("orders", Order),
            ("inventory", Inventory),
        ]:
            list(self._read(name, model))
        return {"status": "ready", "sourceMode": "fixture"}

    async def get_products(self) -> AsyncIterator[Product]:
        for item in self._read("products", Product):
            yield item

    async def get_orders(self, start: datetime, end: datetime) -> AsyncIterator[Order]:
        for item in self._read("orders", Order):
            if start <= item.ordered_at < end:
                yield item

    async def get_inventory(self) -> AsyncIterator[Inventory]:
        for item in self._read("inventory", Inventory):
            yield item
