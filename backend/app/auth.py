"""Passwordless login: a 6-digit code by email, then a server-side session cookie."""
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

import redis
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app import mail
from app.config import settings
from app.db import audit, session_scope
from app.models import LoginCode, SessionRow, Subscription, SubscriptionPlan, Tenant, User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

COOKIE = "session"
CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5  # wrong guesses per code
MAX_CODES_PER_HOUR = 5  # per email. ponytail: per-IP limiting belongs at the proxy (Phase 6).


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID | None  # None only for platform admins
    role: str


class EmailIn(BaseModel):
    email: EmailStr


class VerifyIn(EmailIn):
    code: str = Field(pattern=r"^\d{6}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(value: str) -> str:
    return hmac.new(settings.secret_key.encode(), value.encode(), "sha256").hexdigest()


def send_code(email: str, code: str) -> None:
    mail.send(email, "Your DocContent AI login code", f"It expires in 10 minutes. Your login code is {code}")


def _signup(s: Session, email: str) -> User:
    """First login creates the account: a tenant on the free trial, or a platform admin."""
    if email in settings.admin_emails:
        user = User(email=email, role="platform_admin")
        s.add(user)
        s.flush()
        audit(s, "admin.created", user_id=user.id)
        return user

    plan = s.scalars(
        select(SubscriptionPlan).where(SubscriptionPlan.code == "trial", SubscriptionPlan.active)
    ).one()
    tenant = Tenant(name=email)
    s.add(tenant)
    s.flush()
    user = User(tenant_id=tenant.id, email=email, role="owner")
    s.add(user)
    s.flush()
    today = _now().date()
    s.add(
        Subscription(
            tenant_id=tenant.id,
            plan_id=plan.id,
            status="trialing",
            period_start=today,
            period_end=today + timedelta(days=plan.trial_days),
        )
    )
    audit(s, "tenant.signup", tenant_id=tenant.id, user_id=user.id)
    return user


def throttle(request: Request) -> None:
    """Per-IP limit on sign-in endpoints, counted in Redis."""
    address = request.client.host if request.client else "unknown"
    try:
        counter = redis.Redis.from_url(settings.redis_url, socket_timeout=1)
        key = f"auth-rate:{address}"
        count = counter.incr(key)
        if count == 1:
            counter.expire(key, 3600)
    except redis.RedisError:
        return  # Redis down: the per-email limits below still apply
    if count > settings.auth_requests_per_ip_per_hour:
        raise HTTPException(429, "Too many sign-in attempts from this network. Try again later.")


@router.post("/request-code", status_code=204, dependencies=[Depends(throttle)])
def request_code(body: EmailIn) -> None:
    email = body.email.lower()
    code = f"{secrets.randbelow(10**6):06d}"
    with session_scope(bypass=True) as s:
        recent = s.scalar(
            select(func.count())
            .select_from(LoginCode)
            .where(LoginCode.email == email, LoginCode.created_at > _now() - timedelta(hours=1))
        )
        if recent >= MAX_CODES_PER_HOUR:
            raise HTTPException(429, "Too many codes requested. Try again later.")
        s.add(LoginCode(email=email, code_hash=_hash(email + code), expires_at=_now() + CODE_TTL))
    send_code(email, code)


@router.post("/verify", dependencies=[Depends(throttle)])
def verify(body: VerifyIn, response: Response) -> dict:
    email = body.email.lower()
    token = secrets.token_urlsafe(32)
    ok = False
    with session_scope(bypass=True) as s:
        login_code = s.scalar(
            select(LoginCode)
            .where(LoginCode.email == email, LoginCode.used_at.is_(None), LoginCode.expires_at > _now())
            .order_by(LoginCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if login_code and login_code.attempts < MAX_ATTEMPTS:
            if hmac.compare_digest(login_code.code_hash, _hash(email + body.code)):
                user = s.scalar(select(User).where(User.email == email)) or _signup(s, email)
                if user.is_active:
                    ok = True
                    login_code.used_at = _now()
                    s.add(
                        SessionRow(
                            user_id=user.id,
                            token_hash=_hash(token),
                            expires_at=_now() + timedelta(days=settings.session_days),
                        )
                    )
                    audit(s, "auth.login", tenant_id=user.tenant_id, user_id=user.id)
            else:
                login_code.attempts += 1  # committed below, then rejected
    if not ok:
        raise HTTPException(401, "Invalid or expired code")

    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"status": "ok"}


def current_user(session: Annotated[str | None, Cookie()] = None) -> Principal:
    if not session:
        raise HTTPException(401, "Not authenticated")
    with session_scope(bypass=True) as s:
        row = s.execute(
            select(User.id, User.tenant_id, User.role)
            .join(SessionRow, SessionRow.user_id == User.id)
            .outerjoin(Tenant, Tenant.id == User.tenant_id)
            .where(
                SessionRow.token_hash == _hash(session),
                SessionRow.expires_at > _now(),
                User.is_active,
                # A suspended tenant's users are locked out at once; platform admins have no tenant.
                or_(User.tenant_id.is_(None), Tenant.status == "active"),
            )
        ).first()
    if not row:
        raise HTTPException(401, "Not authenticated")
    return Principal(*row)


def tenant_user(principal: Principal = Depends(current_user)) -> Principal:
    """Any user that belongs to a tenant. Platform admins have no tenant data."""
    if principal.tenant_id is None:
        raise HTTPException(403, "Tenant account required")
    return principal


def platform_admin(principal: Principal = Depends(current_user)) -> Principal:
    if principal.role != "platform_admin":
        raise HTTPException(403, "Platform admin required")
    return principal


@router.post("/logout", status_code=204)
def logout(response: Response, session: Annotated[str | None, Cookie()] = None) -> None:
    if session:
        with session_scope(bypass=True) as s:
            s.execute(delete(SessionRow).where(SessionRow.token_hash == _hash(session)))
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(principal: Principal = Depends(current_user)) -> dict:
    with session_scope(principal.tenant_id, bypass=principal.tenant_id is None) as s:
        user = s.get(User, principal.user_id)
        subscription = None
        if principal.tenant_id:
            row = s.execute(
                select(SubscriptionPlan.code, Subscription.status, Subscription.period_end)
                .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
                .where(Subscription.tenant_id == principal.tenant_id)
            ).first()
            if row:
                subscription = {"plan": row.code, "status": row.status, "period_end": row.period_end}
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "subscription": subscription,
    }
