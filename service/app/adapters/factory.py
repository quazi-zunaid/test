from app.schemas import ClientContext

from .base import CommerceAdapter, NotConfigured
from .kibo import KiboAdapter
from .registry import descriptor, unpack
from .synthetic import SyntheticAdapter


def synthetic(client, config, credentials):
    if credentials:
        raise NotConfigured("Unexpected synthetic credentials")
    return SyntheticAdapter(client, config)


# Only reviewed adapters may receive tenant credentials.
builders = {"synthetic": synthetic, "kibo": KiboAdapter}


def get_adapter(client: ClientContext, integration=None) -> CommerceAdapter:
    if integration is None:
        # Existing in-process fixture readers and unconfigured stub only.
        if client.adapter_type == "kibo":
            return KiboAdapter(client)
        return SyntheticAdapter(client)
    if (
        integration.client_id != client.id
        or integration.adapter_type != client.adapter_type
    ):
        raise NotConfigured("Adapter scope mismatch")
    spec = descriptor(integration.adapter_type)
    build = builders.get(client.adapter_type)
    if not build or not spec.available or not integration.config_revision:
        raise NotConfigured("Adapter unavailable")
    if any(
        f.required and f.secret and f.key not in integration.encrypted_secrets
        for f in spec.fields
    ):
        raise NotConfigured("Missing credentials")
    return build(
        client,
        integration.config,
        unpack(integration) if integration.encrypted_secrets else {},
    )
