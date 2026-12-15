from collections.abc import AsyncIterator
from datetime import datetime
from typing import Protocol

from app.schemas import Inventory, Order, Product


class NotConfigured(Exception):
    pass


class CommerceAdapter(Protocol):
    probing: bool
    incremental: bool
    warnings: list[str]

    def window(self, start: datetime, end: datetime) -> tuple[datetime, datetime]: ...
    async def check_connection(self) -> dict: ...
    def get_products(self) -> AsyncIterator[Product]: ...
    def get_orders(self, start: datetime, end: datetime) -> AsyncIterator[Order]: ...
    def get_inventory(self) -> AsyncIterator[Inventory]: ...
