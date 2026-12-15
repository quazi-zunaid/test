import asyncio
from datetime import UTC, datetime, timedelta
from typing import Literal

from app import models as m
from app import schemas as s
from app.adapters.base import NotConfigured
from app.adapters.factory import get_adapter
from app.adapters.registry import Descriptor, Registry, catalog, configure, descriptor
from app.config import settings
from app.dependencies import DB, MemberContext, require
from app.jobs.timing import reschedule
from fastapi import APIRouter
from pydantic import Field, SecretStr
from sqlalchemy import select

from .admin import Region, Timezone, commit
from .auth import Actor, fail, limit
from .clients import counts

router = APIRouter()


class Save(s.Model):
    adapter_type: s.AdapterType
    config: dict[str, int | bool | str]
    secrets: dict[str, SecretStr | None] = Field(default_factory=dict)
    expected_revision: s.Qty


class Integration(s.Integration):
    status: str
    adapter_type: str
    config: dict[str, int | bool | str]
    secret_configured: dict[str, bool]
    config_revision: int
    validated_revision: int | None
    validated_at: datetime | None
    synced_revision: int | None


@router.get("/adapters")
def adapters(user: Actor) -> Registry:
    return Registry(items=[descriptor(k) for k in catalog])


@router.get("/adapters/{type}/schema")
def schema(type: str, user: Actor) -> Descriptor:
    require(catalog.get(type))
    return descriptor(type)


def locked(db, id):
    c = require(db.get(m.Client, id, with_for_update=True, populate_existing=True))
    if c.status == "disabled":
        fail(403, "FORBIDDEN")
    for table in (m.Run, m.SyncJob):
        if db.scalar(
            select(table.id).where(
                table.client_id == id, table.status.in_(["queued", "running"])
            )
        ):
            fail(409, "ACTIVE_JOB")
    return c, require(
        db.get(m.Integration, id, with_for_update=True, populate_existing=True)
    )


@router.get("/clients/{id}/integration")
def integration(ctx: MemberContext, db: DB) -> Integration:
    row = require(db.get(m.Integration, ctx.id))
    spec = descriptor(row.adapter_type)
    public = {f.key for f in spec.fields if not f.secret}
    return Integration(
        client_id=ctx.id,
        status=row.status,
        source_mode="fixture" if row.adapter_type == "synthetic" else "live",
        counts=counts(ctx, db),
        last_sync_at=row.last_sync_at,
        coverage_start=None,
        coverage_end=None,
        warnings=[] if spec.available else [spec.reason or "Adapter unavailable"],
        adapter_type=row.adapter_type,
        config={k: v for k, v in row.config.items() if k in public},
        secret_configured={
            f.key: f.key in row.encrypted_secrets for f in spec.fields if f.secret
        },
        config_revision=row.config_revision,
        validated_revision=row.validated_revision,
        validated_at=row.validated_at,
        synced_revision=row.synced_revision,
    )


@router.put("/clients/{id}/integration")
def save(ctx: MemberContext, db: DB, user: Actor, body: Save) -> Integration:
    c, row = locked(db, ctx.id)
    if body.expected_revision != row.config_revision:
        fail(409, "STALE")
    switching = row.adapter_type != body.adapter_type
    if (
        not switching
        and row.adapter_type == "kibo"
        and db.scalar(
            select(m.SyncJob.id)
            .filter_by(client_id=ctx.id, status="completed")
            .limit(1)
        )
    ) and any(
        body.config.get(k) != row.config.get(k)
        for k in ("tenantId", "siteId", "catalogId", "masterCatalogId")
    ):
        fail(409, "POPULATED", "Use a new workspace for a different commerce source")
    if switching and any(
        db.scalar(select(table.client_id).filter_by(client_id=ctx.id).limit(1))
        for table in (m.Product, m.Order, m.Inventory, m.Run, m.SyncJob)
    ):
        fail(409, "POPULATED")
    spec = descriptor(body.adapter_type)
    if not spec.available:
        fail(422, "UNAVAILABLE")
    try:
        encrypted = configure(
            ctx.id,
            spec,
            body.config,
            body.secrets,
            {} if switching else row.encrypted_secrets,
        )
    except ValueError:
        fail(422, "INPUT", "Invalid configuration")
    except NotConfigured:
        fail(503, "ENCRYPTION", "Credential storage unavailable")
    if row.config_revision == 0 and any(
        f.required and f.secret and f.key not in encrypted for f in spec.fields
    ):
        fail(422, "INPUT", "Missing required credential")
    row.encrypted_secrets = encrypted
    row.checkpoint = None
    row.config = body.config
    c.adapter_type = row.adapter_type = body.adapter_type
    c.status = "draft"
    if c.settings.get("analysis_frequency") == "daily":
        c.settings = {
            **c.settings,
            "analysis_frequency": "manual",
            "schedule_next": None,
        }
    row.status = "configured"
    row.config_revision += 1
    row.last_sync_at = row.synced_revision = None
    row.validated_at = row.validated_revision = None
    commit(db, user, ctx.id, "configure")
    return integration(ctx, db)


class Revision(s.Model):
    config_revision: s.Qty


class Check(s.Model):
    name: str
    status: Literal["passed", "failed", "not_applicable"]
    message: str | None = None
    sample_count: int | None = None


class Validation(Revision):
    client_id: str
    status: Literal["validated", "failed"]
    checks: list[Check]
    can_activate: bool


class Activation(Revision):
    client_id: str
    status: Literal["active"]


def revision(db, ctx, body):
    c, row = locked(db, ctx.id)
    if not row.config_revision or body.config_revision != row.config_revision:
        fail(409, "STALE", "Review the current configuration revision")
    if not descriptor(row.adapter_type).available:
        fail(409, "UNAVAILABLE")
    return c, row


async def probe(ctx, row):
    adapter = get_adapter(ctx, row)
    adapter.probing = True
    if "authentication" in descriptor(row.adapter_type).capabilities:
        try:
            async with asyncio.timeout(12):
                await adapter.check_connection()
        except (
            NotConfigured,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
        ):
            return [
                Check(
                    name=name,
                    status="failed",
                    message="Authentication or site verification failed"
                    if name == "authentication"
                    else "Blocked by authentication",
                )
                for name in descriptor(row.adapter_type).capabilities
            ]
    checks = [
        Check(
            name="authentication",
            status="passed"
            if "authentication" in descriptor(row.adapter_type).capabilities
            else "not_applicable",
        )
    ]
    end = datetime.now(UTC)
    start, end = adapter.window(end - timedelta(days=1096), end)
    for name, stream in (
        ("products", adapter.get_products()),
        ("orders", adapter.get_orders(start, end)),
        ("inventory", adapter.get_inventory()),
    ):
        try:
            async with asyncio.timeout(10):
                item = await anext(stream, None)
                if item and item.client_id != ctx.id:
                    raise ValueError
            checks.append(
                Check(
                    name=name,
                    status="passed",
                    sample_count=int(item is not None),
                    message=None
                    if item
                    else "Accessible but empty. Check data coverage.",
                )
            )
        except (
            NotConfigured,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OSError,
            TimeoutError,
        ):
            checks.append(
                Check(name=name, status="failed", message="Read probe failed")
            )
        finally:
            await stream.aclose()
    return checks


@router.post("/clients/{id}/integration/validate")
def validate(ctx: MemberContext, db: DB, user: Actor, body: Revision) -> Validation:
    limit(("validation", ctx.id))
    c, row = revision(db, ctx, body)
    try:
        checks = asyncio.run(probe(ctx, row))
    except (
        NotConfigured,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        TimeoutError,
    ):
        checks = [
            Check(
                name="connection",
                status="failed",
                message="Check adapter configuration",
            )
        ]
    passed = {x.name for x in checks if x.status == "passed"}
    ok = (
        bool(checks)
        and all(x.status != "failed" for x in checks)
        and set(descriptor(row.adapter_type).capabilities) <= passed
    )
    status = "validated" if ok else "failed"
    if not ok or row.status != "active":
        c.status = "draft"
        if c.settings.get("analysis_frequency") == "daily":
            c.settings = {
                **c.settings,
                "analysis_frequency": "manual",
                "schedule_next": None,
            }
        row.status = "validated" if ok else "configured"
    row.validated_revision = row.config_revision if ok else None
    row.validated_at = datetime.now(UTC)
    db.add(
        m.ValidationRun(
            client_id=c.id,
            config_revision=row.config_revision,
            status=status,
            checks=[x.model_dump() for x in checks],
        )
    )
    commit(db, user, c.id, "validate_" + status)
    return Validation(
        client_id=c.id,
        status=status,
        checks=checks,
        can_activate=ok,
        config_revision=row.config_revision,
    )


@router.post("/clients/{id}/integration/activate")
def activate(ctx: MemberContext, db: DB, user: Actor, body: Revision) -> Activation:
    c, row = revision(db, ctx, body)
    if row.validated_revision != row.config_revision or row.status not in (
        "active",
        "validated",
    ):
        fail(409, "VALIDATION_REQUIRED")
    c.status = row.status = "active"
    commit(db, user, c.id, "activate")
    return Activation(
        client_id=c.id, status="active", config_revision=row.config_revision
    )


class Preferences(s.Model):
    region: Region | None = None
    country: str | None = Field(None, pattern="^[A-Z]{2}$")
    operating_regions: list[Region] | None = Field(None, min_length=1, max_length=25)
    timezone: Timezone | None = None
    currency: s.Currency | None = None
    history_years: s.Qty | None = Field(None, ge=1, le=3)
    forecast_horizon_days: s.Qty | None = Field(None, ge=1, le=180)
    default_supplier_lead_time_days: s.Qty | None = Field(None, le=365)
    safety_stock_pct: s.Qty | None = Field(None, le=100)
    procurement_buffer_days: s.Qty | None = Field(None, le=90)
    order_multiple: s.Qty | None = Field(None, ge=1, le=10000)
    inventory_freshness_days: s.Qty | None = Field(None, ge=1, le=365)
    safety_stock_policy: Literal["fixed", "days", "manual"] | None = None
    analysis_frequency: Literal["manual", "daily"] | None = None
    execution_time: str | None = Field(None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    sync_before_analysis: s.StrictBool | None = None
    event_categories: list[s.EventType] | None = Field(None, max_length=5)


class UpdatePreferences(Preferences):
    request_scheduled_run: s.StrictBool = False


class Business(Preferences):
    region: Region
    timezone: Timezone
    currency: s.Currency
    forecast_horizon_days: int
    analysis_frequency: Literal["manual", "daily"]
    limitations: list[str]


@router.get("/clients/{id}/settings")
def preferences(ctx: MemberContext, db: DB) -> Business:
    c = db.get(m.Client, ctx.id)
    values = {
        "country": c.region.split("-")[0],
        "operating_regions": [c.region],
        "forecast_horizon_days": settings.forecast_horizon_days,
        "analysis_frequency": "manual",
        "sync_before_analysis": True,
    }
    values.update(
        {k: v for k, v in c.settings.items() if k in Preferences.model_fields}
    )
    values.update(region=c.region, timezone=c.timezone, currency=c.currency)
    return Business(
        **values,
        limitations=[
            "Daily schedules use the tenant timezone and require the scheduler service.",
            "The percentage reserve uses safetyStockPct. Manual and days policies require review. Default lead time is an assumption. Event filters are informational.",
        ],
    )


@router.patch("/clients/{id}/settings")
def update(
    ctx: MemberContext, db: DB, user: Actor, body: UpdatePreferences
) -> Business:
    c, integration = locked(db, ctx.id)
    values = body.model_dump(
        by_alias=False, exclude_unset=True, exclude={"request_scheduled_run"}
    )
    if any(v is None for v in values.values()):
        fail(422, "INPUT")
    for key in ("timezone", "currency", "region"):
        if key in values:
            setattr(c, key, values.pop(key))
    c.settings = {**c.settings, **values}
    now = datetime.now(UTC)
    daily = c.settings.get("analysis_frequency") == "daily"
    if daily:
        if not c.settings.get("execution_time") or integration.config.get("_replay"):
            fail(
                422,
                "INPUT",
                "Daily analysis requires a local execution time and a configured client.",
            )
        if c.status != "active" or integration.status != "active":
            fail(409, "NOT_ACTIVE")
        if (
            not c.settings.get("sync_before_analysis", True)
            and integration.synced_revision != integration.config_revision
        ):
            fail(409, "SYNC_REQUIRED")
    if {"timezone", "execution_time", "analysis_frequency"} & body.model_fields_set:
        reschedule(c, now)
    if body.request_scheduled_run:
        if not (
            daily
            and settings.scheduler_enabled
            and settings.scheduler_demo_enabled
            and c.adapter_type == "synthetic"
        ):
            fail(403, "DEMO_DISABLED")
        previous = c.settings.get("last_demo")
        if previous and now - datetime.fromisoformat(previous) < timedelta(seconds=60):
            fail(429, "DEMO_LIMIT")
        c.settings = {
            **c.settings,
            "schedule_next": now.isoformat(),
            "last_demo": now.isoformat(),
        }
    commit(
        db, user, ctx.id, "schedule_demo" if body.request_scheduled_run else "settings"
    )
    return preferences(ctx, db)
