from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app import models as m
from app import schemas as s
from app.adapters.registry import descriptor
from app.config import settings
from app.dependencies import Paging, require
from fastapi import APIRouter, Depends
from pydantic import AfterValidator, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .auth import DB, Actor, Email, Identity, Password, fail, hasher, revoke

router = APIRouter(prefix="/admin")


def platform(user: Actor):
    if user.platform_role != "platform_admin":
        fail(403, "FORBIDDEN")
    return user


Admin = Annotated[Identity, Depends(platform)]


def zone(value):
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Timezone") from None
    return value


Name = Annotated[str, Field(min_length=1, max_length=150, pattern=r"\S")]
Region = Annotated[str, Field(pattern="^[A-Z]{2}(-[A-Z0-9]{1,8})?$")]
Timezone = Annotated[str, AfterValidator(zone)]


class Profile(s.Model):
    name: Name
    region: Region
    timezone: Timezone
    currency: s.Currency
    industry: Name | None = None


class CreateClient(Profile):
    client_id: str = Field(pattern="^[a-z0-9][a-z0-9-]{1,62}$")
    adapter_type: s.AdapterType


class EditClient(s.Model):
    name: Name | None = None
    industry: Name | None = None
    region: Region | None = None
    timezone: Timezone | None = None
    currency: s.Currency | None = None
    status: Literal["disabled", "active"] | None = None


class Tenant(Profile):
    client_id: str
    adapter_type: s.AdapterType
    status: str
    integration_status: str
    created_at: datetime | None
    last_analysis_at: datetime | None
    last_sync_at: datetime | None


class Tenants(s.Model):
    items: list[Tenant]
    next_cursor: None = None


class Provision(s.Model):
    email: Email
    temporary_password: Password


class Provisioned(s.Model):
    user_id: UUID
    client_id: str
    role: Literal["client_admin"] = "client_admin"
    must_change_password: bool


class Member(Provisioned):
    email: str
    is_active: bool


class Members(s.Model):
    items: list[Member]


class Metrics(s.Model):
    total_clients: int
    active_clients: int
    connected_integrations: int
    unconfigured_integrations: int
    failed_integrations: int
    analysis_runs: int
    successful_runs: int
    failed_runs: int


class PlatformSettings(s.Model):
    mode: str
    session_ttl_seconds: int
    scheduler_enabled: bool


def operational(db, id=None):
    latest = (
        select(func.max(m.Run.started_at))
        .where(m.Run.client_id == m.Client.id)
        .scalar_subquery()
    )
    stmt = (
        select(m.Client, m.Integration, latest)
        .outerjoin(m.Integration)
        .order_by(m.Client.created_at.desc().nulls_last(), m.Client.id)
    )
    if id is not None:
        stmt = stmt.where(m.Client.id == id)
    return [
        Tenant(
            **Profile.model_validate(c).model_dump(),
            client_id=c.id,
            adapter_type=c.adapter_type,
            status=c.status,
            integration_status=i.status if i else "unconfigured",
            created_at=c.created_at,
            last_analysis_at=last,
            last_sync_at=i.last_sync_at if i else None,
        )
        for c, i, last in db.execute(stmt)
    ]


def commit(db, user, id, action):
    db.add(m.AuditEvent(actor_user_id=user.user_id, client_id=id, action=action))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        fail(409, "DUPLICATE", "Client or email already exists")


@router.get("/settings")
def platform_settings(user: Admin) -> PlatformSettings:
    return PlatformSettings(
        mode=settings.app_mode,
        session_ttl_seconds=settings.session_ttl_seconds,
        scheduler_enabled=settings.scheduler_enabled,
    )


@router.get("/dashboard")
def dashboard(user: Admin, db: DB) -> Metrics:
    def count(table, *where):
        return db.scalar(select(func.count()).select_from(table).where(*where))

    return Metrics(
        total_clients=count(m.Client),
        active_clients=count(m.Client, m.Client.status == "active"),
        connected_integrations=count(m.Integration, m.Integration.status == "active"),
        unconfigured_integrations=count(m.Client)
        - count(m.Integration, m.Integration.status != "unconfigured"),
        failed_integrations=count(
            m.Integration,
            m.Integration.status == "configured",
            m.Integration.validated_at.is_not(None),
        ),
        analysis_runs=count(m.Run),
        successful_runs=count(m.Run, m.Run.status == "completed"),
        failed_runs=count(m.Run, m.Run.status == "failed"),
    )


@router.get("/clients")
def clients(user: Admin, db: DB) -> Tenants:
    return Tenants(items=operational(db))


@router.get("/clients/{id}")
def details(id: str, user: Admin, db: DB) -> Tenant:
    return require(next(iter(operational(db, id)), None))


@router.post("/clients", status_code=201)
def create(body: CreateClient, user: Admin, db: DB) -> Tenant:
    if not descriptor(body.adapter_type).available:
        fail(422, "UNAVAILABLE", "Adapter unavailable")
    db.add(
        m.Client(
            id=body.client_id,
            settings={},
            status="draft",
            **body.model_dump(by_alias=False, exclude={"client_id"}),
        )
    )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        fail(409, "DUPLICATE", "Client ID already exists")
    db.add(m.Integration(client_id=body.client_id, adapter_type=body.adapter_type))
    commit(db, user, body.client_id, "create_client")
    return details(body.client_id, user, db)


@router.patch("/clients/{id}")
def patch(id: str, body: EditClient, user: Admin, db: DB) -> Tenant:
    row = require(db.get(m.Client, id, with_for_update=True))
    integration = db.get(m.Integration, id)
    for key, value in body.model_dump(
        by_alias=False, exclude_none=True, exclude={"status"}
    ).items():
        setattr(row, key, value)
    if body.timezone and row.settings.get("analysis_frequency") == "daily":
        from datetime import UTC

        from app.jobs.timing import reschedule

        reschedule(row, datetime.now(UTC))
    if body.status == "disabled":
        row.status = "disabled"
        revoke(db, select(m.Membership.user_id).filter_by(client_id=id))
        for table in (m.Run, m.SyncJob):
            db.execute(
                update(table)
                .where(table.client_id == id, table.status.in_(["running", "queued"]))
                .values(
                    ended_at=func.now(),
                    status="failed",
                    error={
                        "code": "DISABLED",
                        "message": "Client disabled",
                        "retryable": False,
                    },
                )
            )
    elif body.status == "active":
        if row.status != "disabled":
            fail(409, "INVALID_STATE")
        row.status = (
            "active" if integration and integration.status == "active" else "draft"
        )
    commit(db, user, id, "update_client")
    return details(id, user, db)


@router.post("/clients/{id}/users", status_code=201)
def provision(id: str, body: Provision, user: Admin, db: DB) -> Provisioned:
    if require(db.get(m.Client, id, with_for_update=True)).status == "disabled":
        fail(409, "DISABLED")
    account = m.User(
        email=body.email,
        password_hash=hasher.hash(body.temporary_password.get_secret_value()),
        must_change_password=True,
    )
    db.add(account)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        fail(409, "DUPLICATE", "Email already exists")
    db.add(m.Membership(user_id=account.id, client_id=id))
    commit(db, user, id, "provision")
    return Provisioned(user_id=account.id, client_id=id, must_change_password=True)


@router.get("/clients/{id}/users")
def users(id: str, user: Admin, db: DB) -> Members:
    require(db.get(m.Client, id))
    rows = db.scalars(
        select(m.User).join(m.Membership).where(m.Membership.client_id == id)
    )
    return Members(
        items=[
            Member(
                user_id=u.id,
                client_id=id,
                email=u.email,
                is_active=u.is_active,
                must_change_password=u.must_change_password,
            )
            for u in rows
        ]
    )


class Activity(s.Model):
    id: str
    status: str
    started_at: datetime | None
    ended_at: datetime | None
    source_mode: str


def history(db, id, page, table):
    require(db.get(m.Client, id))
    return page.read(
        db,
        select(table)
        .filter_by(client_id=id)
        .order_by(table.started_at.desc(), table.id),
    )


@router.get("/clients/{id}/sync")
def sync_history(id: str, user: Admin, db: DB, page: Paging) -> s.Page[Activity]:
    return history(db, id, page, m.SyncJob)


@router.get("/clients/{id}/runs")
def run_history(id: str, user: Admin, db: DB, page: Paging) -> s.Page[Activity]:
    return history(db, id, page, m.Run)
