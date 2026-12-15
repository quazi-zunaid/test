from app.schemas import ClientContext

from .base import CommerceAdapter
from .kibo import KiboAdapter
from .synthetic import SyntheticAdapter


def get_adapter(client: ClientContext) -> CommerceAdapter:
    if client.adapter_type == "kibo":
        return KiboAdapter(client)
    return SyntheticAdapter(client)
