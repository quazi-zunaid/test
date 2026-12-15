"""Only registered, reviewed configuration fields may be persisted."""

import base64
import os
from typing import Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings
from app.schemas import Model

from .base import NotConfigured


class FieldSpec(Model):
    key: str
    label: str
    type: Literal["integer", "password", "url"] = "integer"
    secret: bool = False
    required: bool = True
    min: int | None = None
    max: int | None = None
    default: int | None = None


class Descriptor(Model):
    adapter_type: str
    display_name: str
    description: str
    available: bool
    reason: str | None = None
    schema_version: int = 1
    capabilities: list[str]
    fields: list[FieldSpec]


class Registry(Model):
    items: list[Descriptor]


catalog = {
    "synthetic": Descriptor(
        adapter_type="synthetic",
        display_name="Synthetic Demo Commerce",
        available=True,
        description="One fixed fixture scenario. Generation preferences are stored for a future dataset generator.",
        capabilities=["products", "orders", "inventory"],
        fields=[
            FieldSpec(
                key="historyYears", label="History in years", min=1, max=3, default=2
            ),
            FieldSpec(
                key="productCount", label="Product count", min=1, max=1000, default=1
            ),
            FieldSpec(
                key="seed",
                label="Random seed",
                required=False,
                min=-2147483648,
                max=2147483647,
            ),
        ],
    ),
    "kibo": Descriptor(
        adapter_type="kibo",
        display_name="Kibo Commerce",
        available=False,
        description="Commerce integration pending verification.",
        reason="Verified adapter unavailable",
        capabilities=[],
        fields=[],
    ),
}


def descriptor(kind):
    item = catalog[kind]
    if (
        kind == "synthetic"
        and settings.app_mode != "fixture"
        and not settings.synthetic_intelligence_enabled
    ):
        return item.model_copy(
            update={"available": False, "reason": "Synthetic intelligence disabled"}
        )
    return item


def cipher():
    try:
        key = base64.b64decode(
            settings.config_encryption_key.get_secret_value(),
            altchars=b"-_",
            validate=True,
        )
        if len(key) == 32:
            return AESGCM(key)
    except ValueError:
        pass
    raise NotConfigured("Encryption unavailable")


def binding(tenant, kind, key):
    return f"v1:{tenant}:{kind}:{key}".encode()


def unpack(row):
    if row.key_version != 1:
        raise NotConfigured("Key version unavailable")
    try:
        result = {}
        for key, value in row.encrypted_secrets.items():
            data = base64.b64decode(value, validate=True)
            result[key] = (
                cipher()
                .decrypt(
                    data[:12], data[12:], binding(row.client_id, row.adapter_type, key)
                )
                .decode()
            )
        return result
    except (ValueError, InvalidTag):
        raise NotConfigured("Encrypted configuration unavailable") from None


def configure(tenant, spec, public, changes, previous):
    if not spec.available:
        raise NotConfigured("Adapter unavailable")
    allowed = {f.key for f in spec.fields if not f.secret}
    private = {f.key for f in spec.fields if f.secret and f.type == "password"}
    if public.keys() - allowed or changes.keys() - private:
        raise ValueError
    encrypted = {k: v for k, v in previous.items() if k in private}
    for f in spec.fields:
        if f.secret:
            if f.key in changes:
                change = changes[f.key]
                if change is None:
                    encrypted.pop(f.key, None)
                else:
                    raw = change.get_secret_value()
                    if (
                        not raw.strip()
                        or len(raw) > 4096
                        or "*" * 4 in raw
                        or "••" in raw
                    ):
                        raise ValueError
                    nonce = os.urandom(12)
                    data = cipher().encrypt(
                        nonce, raw.encode(), binding(tenant, spec.adapter_type, f.key)
                    )
                    encrypted[f.key] = base64.b64encode(nonce + data).decode()
            continue
        if f.key not in public and not f.required:
            continue
        value = public.get(f.key)
        # No external endpoint has an approved host or transport. Deny every URL,
        # including redirects and DNS names, before any resolution or network I/O.
        if (
            f.type != "integer"
            or type(value) is not int
            or f.min is not None
            and value < f.min
            or f.max is not None
            and value > f.max
        ):
            raise ValueError
    if encrypted:
        cipher()
    return encrypted
