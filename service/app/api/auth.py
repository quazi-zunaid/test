import hmac
import re
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import APIKeyCookie
from pydantic import AfterValidator, Field, SecretStr
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import models as m
from app.config import settings
from app.db import get_db
from app.schemas import Model

router = APIRouter(prefix="/auth")
DB = Annotated[Session, Depends(get_db)]
hasher = PasswordHasher(type=Type.ID)
dummy = hasher.hash(token_urlsafe())
cookie = APIKeyCookie(name="ss_session", auto_error=False)
attempts = OrderedDict()
lock = Lock()


def fail(status, code, message="Access denied"):
    raise HTTPException(
        status, detail={"code": code, "message": message, "retryable": False}
    )


def limit(key, maximum=10):
    now = monotonic()
    with lock:
        recent = [t for t in attempts.pop(key, []) if now - t < 60]
        attempts[key] = recent
        if len(attempts) > 10000:
            attempts.popitem(last=False)
        if len(recent) >= maximum:
            fail(429, "RATE_LIMIT", "Try again later")
        recent.append(now)


def normalize(value):
    value = value.strip().lower()
    if (
        len(value) > 254
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value)
        or "\x00" in value
    ):
        raise ValueError("Email")
    return value


Email = Annotated[str, AfterValidator(normalize)]
Password = Annotated[SecretStr, Field(min_length=10, max_length=256)]


class Login(Model):
    email: Email
    password: SecretStr = Field(max_length=256)


class Change(Model):
    current_password: SecretStr = Field(max_length=256)
    new_password: Password


class Access(Model):
    client_id: str
    role: Literal["client_admin"]


class Identity(Model):
    user_id: UUID
    email: str
    platform_role: Literal["platform_admin"] | None
    must_change_password: bool
    memberships: list[Access]


class Success(Model):
    success: bool = True


class CSRF(Model):
    csrf_token: str


def secure():
    url = urlsplit(settings.app_origin)
    if (
        url.hostname
        and url.netloc
        and not (url.username or url.password or url.path or url.query or url.fragment)
    ):
        if url.scheme == "https":
            return True
        if url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1"):
            return False
    raise RuntimeError("APP_ORIGIN requires HTTPS outside localhost")


def signing_key():
    key = settings.session_secret.get_secret_value().encode()
    if len(key) < 32:
        fail(503, "AUTH_UNAVAILABLE", "Session configuration unavailable")
    return key


def bootstrap(db):
    secure()
    password = settings.admin_password.get_secret_value()
    if not settings.admin_email and not password:
        return
    signing_key()
    email = normalize(settings.admin_email)
    existing = db.scalar(select(m.User).filter_by(email=email))
    if existing:
        if existing.platform_role != "platform_admin":
            raise RuntimeError("Bootstrap account conflict")
        return
    if not 10 <= len(password) <= 256:
        raise RuntimeError("Invalid bootstrap configuration")
    db.add(
        m.User(
            email=email,
            password_hash=hasher.hash(password),
            platform_role="platform_admin",
        )
    )
    db.flush()


def sign(session, nonce):
    return hmac.digest(signing_key(), (session + "." + nonce).encode(), "sha256").hex()


def set_cookie(res, name, value):
    res.set_cookie(
        name,
        value,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=secure(),
        samesite="lax",
    )


@router.get("/csrf")
def token(request: Request, response: Response) -> CSRF:
    nonce = request.cookies.get("ss_nonce") or token_urlsafe(32)
    set_cookie(response, "ss_nonce", nonce)
    return CSRF(csrf_token=sign(request.cookies.get("ss_session", ""), nonce))


def csrf(request: Request):
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    nonce = request.cookies.get("ss_nonce")
    supplied = request.headers.get("x-csrf-token", "")
    if (
        request.headers.get("origin") != settings.app_origin
        or not nonce
        or not supplied.isascii()
        or not hmac.compare_digest(
            sign(request.cookies.get("ss_session", ""), nonce), supplied
        )
    ):
        fail(403, "CSRF")


def memberships(db, uid):
    return list(
        db.scalars(
            select(m.Membership)
            .join(m.Client)
            .where(m.Membership.user_id == uid, m.Client.status != "disabled")
            .order_by(m.Membership.client_id)
        )
    )


def identity(db, user):
    access = memberships(db, user.id)
    if not user.is_active or not (user.platform_role or access):
        fail(401, "SESSION")
    return Identity(
        user_id=user.id,
        email=user.email,
        platform_role=user.platform_role,
        must_change_password=user.must_change_password,
        memberships=access,
    )


def digest(value):
    return hmac.digest(signing_key(), b"session:" + value.encode(), "sha256").hex()


def current(db: DB, request: Request, raw: Annotated[str | None, Depends(cookie)]):
    signing_key()
    session = db.scalar(
        select(m.LoginSession).where(
            m.LoginSession.token_hash == digest(raw or ""),
            m.LoginSession.revoked_at.is_(None),
            m.LoginSession.expires_at > datetime.now(UTC),
        )
    )
    if not session:
        fail(401, "SESSION")
    request.state.session = session
    return identity(db, db.get(m.User, session.user_id))


Signed = Annotated[Identity, Depends(current)]


def ready(user: Signed, request: Request):
    if user.must_change_password:
        fail(403, "ROTATE")
    csrf(request)
    return user


Actor = Annotated[Identity, Depends(ready)]


def rotate(db, user, response):
    value = token_urlsafe(32)
    db.add(
        m.LoginSession(
            token_hash=digest(value),
            user_id=user.id,
            expires_at=datetime.now(UTC)
            + timedelta(seconds=settings.session_ttl_seconds),
        )
    )
    db.commit()
    set_cookie(response, "ss_session", value)


def matches(encoded, provided):
    try:
        return hasher.verify(encoded, provided.get_secret_value())
    except VerificationError:
        return False


@router.post("/login", dependencies=[Depends(csrf)])
def login(body: Login, db: DB, request: Request, response: Response) -> Identity:
    limit(("ip", request.client.host if request.client else "unknown"), 60)
    limit(("login", body.email))
    user = db.scalar(select(m.User).filter_by(email=body.email).with_for_update())
    verified = matches(user.password_hash if user else dummy, body.password)
    if (
        not verified
        or not user
        or not user.is_active
        or not (user.platform_role or memberships(db, user.id))
    ):
        fail(401, "LOGIN", "Invalid credentials")
    result = identity(db, user)
    db.execute(
        update(m.LoginSession)
        .where(
            m.LoginSession.token_hash == digest(request.cookies.get("ss_session", ""))
        )
        .values(revoked_at=datetime.now(UTC))
    )
    db.add(m.AuditEvent(actor_user_id=user.id, action="login"))
    rotate(db, user, response)
    return result


@router.get("/me")
def me(user: Signed) -> Identity:
    return user


@router.post("/logout", dependencies=[Depends(csrf)])
def logout(db: DB, user: Signed, request: Request, response: Response) -> Success:
    request.state.session.revoked_at = datetime.now(UTC)
    db.commit()
    for name in ("ss_session", "ss_nonce"):
        response.delete_cookie(name, secure=secure(), httponly=True)
    return Success()


def revoke(db, ids):
    db.execute(
        update(m.LoginSession)
        .where(m.LoginSession.user_id.in_(ids), m.LoginSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


@router.post("/change-password", dependencies=[Depends(csrf)])
def change(body: Change, user: Signed, db: DB, response: Response) -> Success:
    limit(("change", user.user_id))
    row = db.scalar(
        select(m.User)
        .filter_by(id=user.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if body.current_password == body.new_password or not matches(
        row.password_hash, body.current_password
    ):
        fail(422, "PASSWORD", "Check password")
    row.password_hash = hasher.hash(body.new_password.get_secret_value())
    row.must_change_password = False
    revoke(db, [row.id])
    db.add(m.AuditEvent(actor_user_id=row.id, action="change_password"))
    rotate(db, row, response)
    return Success()
