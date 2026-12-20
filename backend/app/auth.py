"""Authentication: doctor OTP/Google OAuth 2.0 + dedicated Super Admin Argon2id password login."""
import base64
import hmac
import logging
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated
from urllib.parse import urlencode, urlparse

import httpx
import redis
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app import mail, sms
from app.config import settings
from app.db import audit, session_scope
from app.models import (
    LoginCode, SessionRow, Subscription, SubscriptionEvent, SubscriptionPlan, Tenant, TrialClaim, User,
)  # fmt: skip

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

COOKIE = "session"
GOOGLE_STATE_COOKIE = "google_oauth_state"
CODE_TTL = timedelta(minutes=10)
OAUTH_STATE_TTL = 600
MAX_ATTEMPTS = 5  # wrong guesses per code
MAX_CODES_PER_HOUR = 5  # per email or phone number
SMS_COOLDOWN_SECONDS = 45  # minimum wait between SMS requests for the same phone
ADMIN_LOCKOUT_SECONDS = 900  # 15-minute brute-force lockout for repeated failed admin logins

_ARGON2_MEMORY = 65536  # 64 MiB (OWASP Argon2id baseline)
_ARGON2_ITERATIONS = 3
_ARGON2_LANES = 4
_ARGON2_LENGTH = 32
_ADMIN_FAIL_FALLBACK: dict[str, tuple[int, float]] = {}

_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")

ADMIN_ROLE_RANK = {"support_ops": 1, "admin": 2, "super_admin": 3}

DISPOSABLE_EMAIL_DOMAINS = frozenset(
    {
        "mailinator.com",
        "guerrillamail.com",
        "guerrillamailblock.com",
        "10minutemail.com",
        "10minutemail.net",
        "tempmail.com",
        "temp-mail.org",
        "yopmail.com",
        "trashmail.com",
        "sharklasers.com",
        "getnada.com",
        "dispostable.com",
        "fakeinbox.com",
        "throwawaymail.com",
        "maildrop.cc",
        "mintemail.com",
    }
)


def canonicalize_email(email: str) -> str:
    """Canonical identity used to prevent duplicate free-trial signups via +tags or Gmail dots."""
    normalized = email.strip().lower()
    if "@" not in normalized:
        return normalized
    local, domain = normalized.split("@", 1)
    if "+" in local:
        local = local.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        domain = "gmail.com"
        local = local.replace(".", "")
    return f"{local}@{domain}"


def _reject_disposable_email(email: str) -> None:
    domain = email.strip().lower().rsplit("@", 1)[-1]
    if domain in DISPOSABLE_EMAIL_DOMAINS:
        raise HTTPException(
            422,
            "Disposable email addresses are not permitted. Please sign in with your clinic or personal email.",
        )


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID | None  # None only for platform admins
    role: str
    admin_role: str | None = None


def normalize_phone(raw: str) -> str:
    """Normalize a mobile number to E.164 (supports local Pakistani 03xx numbers as well)."""
    cleaned = re.sub(r"[\s().-]+", "", raw.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    elif re.fullmatch(r"03\d{9}", cleaned):
        cleaned = "+92" + cleaned[1:]
    elif re.fullmatch(r"923\d{9}", cleaned):
        cleaned = "+" + cleaned
    if not _E164_RE.fullmatch(cleaned):
        raise ValueError("Enter a valid mobile number with country code (e.g. +923001234567 or 03001234567)")
    return cleaned


class EmailIn(BaseModel):
    email: EmailStr


class VerifyIn(EmailIn):
    code: str = Field(pattern=r"^\d{6}$")


class PhoneIn(BaseModel):
    phone: str = Field(min_length=7, max_length=24)

    @field_validator("phone")
    @classmethod
    def _normalize(cls, value: str) -> str:
        return normalize_phone(value)


class PhoneVerifyIn(PhoneIn):
    code: str = Field(pattern=r"^\d{6}$")


class AdminLoginIn(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=1, max_length=200)


def hash_password(password: str) -> str:
    """Hash a password using Argon2id with a 128-bit cryptographic random salt."""
    salt = secrets.token_bytes(16)
    kdf = Argon2id(
        salt=salt,
        length=_ARGON2_LENGTH,
        iterations=_ARGON2_ITERATIONS,
        lanes=_ARGON2_LANES,
        memory_cost=_ARGON2_MEMORY,
    )
    digest = kdf.derive(password.encode("utf-8"))
    salt_b64 = base64.b64encode(salt).decode("ascii")
    digest_b64 = base64.b64encode(digest).decode("ascii")
    return f"argon2id$m={_ARGON2_MEMORY},t={_ARGON2_ITERATIONS},p={_ARGON2_LANES}${salt_b64}${digest_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-time verification of an Argon2id password hash."""
    if not stored_hash or not stored_hash.startswith("argon2id$"):
        return False
    try:
        _, params_str, salt_b64, digest_b64 = stored_hash.split("$", 3)
        params = dict(part.split("=", 1) for part in params_str.split(","))
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        kdf = Argon2id(
            salt=salt,
            length=len(expected),
            iterations=int(params["t"]),
            lanes=int(params["p"]),
            memory_cost=int(params["m"]),
        )
        derived = kdf.derive(password.encode("utf-8"))
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


_DUMMY_PASSWORD_HASH = hash_password("dummy-timing-equalizer-never-matches")


def ensure_superadmin() -> None:
    """Idempotently initialize the Super Admin account from SUPERADMIN_USERNAME / SUPERADMIN_PASSWORD."""
    username = settings.superadmin_username.strip()
    password = settings.superadmin_password
    if not username or not password:
        return
    with session_scope(bypass=True) as s:
        existing = s.scalar(select(User).where(func.lower(User.username) == username.lower()))
        if existing is None:
            user = User(
                tenant_id=None,
                username=username,
                password_hash=hash_password(password),
                role="platform_admin",
                admin_role="super_admin",
                is_active=True,
            )
            s.add(user)
            s.flush()
            audit(s, "superadmin.initialized", user_id=user.id, detail={"username": username})
            log.info("Initialized Super Admin account '%s'", username)
            return

        changed = False
        if existing.role != "platform_admin":
            existing.role = "platform_admin"
            changed = True
        if existing.admin_role != "super_admin":
            existing.admin_role = "super_admin"
            changed = True
        if not existing.is_active:
            existing.is_active = True
            changed = True
        if not verify_password(password, existing.password_hash):
            existing.password_hash = hash_password(password)
            changed = True
        if changed:
            audit(s, "superadmin.synced", user_id=existing.id, detail={"username": existing.username})


def _admin_fail_key(ip: str, username: str) -> str:
    return f"admin-login-fail:{ip}:{username.lower()}"


def _check_admin_lockout(ip: str, username: str) -> None:
    key = _admin_fail_key(ip, username)
    limit = settings.admin_login_max_attempts
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_timeout=1)
        val = client.get(key)
        if val is not None and int(val) >= limit:
            raise HTTPException(429, "Too many failed admin login attempts. Please wait 15 minutes and try again.")
        return
    except redis.RedisError:
        pass
    now = time.time()
    count, expires = _ADMIN_FAIL_FALLBACK.get(key, (0, 0.0))
    if expires > now and count >= limit:
        raise HTTPException(429, "Too many failed admin login attempts. Please wait 15 minutes and try again.")


def _record_admin_failure(ip: str, username: str) -> None:
    key = _admin_fail_key(ip, username)
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_timeout=1)
        count = client.incr(key)
        if count == 1:
            client.expire(key, ADMIN_LOCKOUT_SECONDS)
        return
    except redis.RedisError:
        pass
    now = time.time()
    count, expires = _ADMIN_FAIL_FALLBACK.get(key, (0, 0.0))
    if expires <= now:
        _ADMIN_FAIL_FALLBACK[key] = (1, now + ADMIN_LOCKOUT_SECONDS)
    else:
        _ADMIN_FAIL_FALLBACK[key] = (count + 1, expires)


def _clear_admin_failures(ip: str, username: str) -> None:
    key = _admin_fail_key(ip, username)
    try:
        redis.Redis.from_url(settings.redis_url, socket_timeout=1).delete(key)
    except redis.RedisError:
        pass
    _ADMIN_FAIL_FALLBACK.pop(key, None)


def _check_csrf_origin(request: Request) -> None:
    """Reject cross-origin credentialed POSTs to the admin login endpoint."""
    origin = request.headers.get("origin")
    if not origin:
        return
    parsed_origin = urlparse(origin)
    allowed_origins = {
        (urlparse(settings.app_url).scheme, urlparse(settings.app_url).netloc),
        (request.url.scheme, request.url.netloc),
    }
    fwd_host = request.headers.get("x-forwarded-host")
    if fwd_host:
        fwd_proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
        allowed_origins.add((fwd_proto, fwd_host.split(",")[0].strip()))
    if (parsed_origin.scheme, parsed_origin.netloc) not in allowed_origins:
        raise HTTPException(403, "Cross-origin admin login request blocked")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(value: str) -> str:
    return hmac.new(settings.secret_key.encode(), value.encode(), "sha256").hexdigest()


def phone_hash(phone: str) -> str:
    """Privacy-preserving salted hash for 1-lifetime-trial-per-phone enforcement."""
    return _hash(f"trial-phone:{phone}")


def ip_hash(ip: str) -> str:
    """Privacy-preserving salted hash for per-IP trial abuse detection."""
    return _hash(f"trial-ip:{ip}")


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


def _set_session_cookie(response: Response, token: str, *, max_age: int | None = None) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=max_age if max_age is not None else settings.session_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def send_code(email: str, code: str) -> None:
    mail.send(email, "Your Prolume login code", f"It expires in 10 minutes. Your login code is {code}")


def send_sms_code(phone: str, code: str) -> None:
    sms.send(phone, f"Your Prolume verification code is {code}. It expires in 10 minutes.")


def _signup(
    s: Session,
    email: str | None = None,
    phone: str | None = None,
    google_sub: str | None = None,
    name: str | None = None,
    signup_ip: str | None = None,
) -> User:
    """First login creates the account: a tenant on the free trial, or a platform admin."""
    canon = canonicalize_email(email) if email else None
    if email and email in settings.admin_emails:
        admin_role = settings.admin_role_map.get(email, "super_admin")
        if admin_role not in ADMIN_ROLE_RANK:
            admin_role = "super_admin"
        user = User(
            email=email,
            canonical_email=canon,
            phone=phone,
            phone_verified_at=_now() if phone else None,
            google_sub=google_sub,
            role="platform_admin",
            admin_role=admin_role,
        )
        s.add(user)
        s.flush()
        audit(s, "admin.created", user_id=user.id, detail={"admin_role": admin_role})
        return user

    if email:
        _reject_disposable_email(email)
        existing_alias = s.scalar(select(User.id).where(User.canonical_email == canon))
        if existing_alias is not None:
            raise HTTPException(
                409,
                "An account already exists for this email address. Please sign in with your original email instead of creating another trial.",
            )

    hashed_ip = ip_hash(signup_ip) if signup_ip and signup_ip != "unknown" else None
    if hashed_ip and settings.max_trials_per_ip_30d > 0:
        recent_trials = int(
            s.scalar(
                select(func.count())
                .select_from(User)
                .where(
                    User.signup_ip_hash == hashed_ip,
                    User.role == "owner",
                    User.created_at >= _now() - timedelta(days=30),
                )
            )
            or 0
        )
        if recent_trials >= settings.max_trials_per_ip_30d:
            raise HTTPException(
                429,
                f"Free trial signup limit reached for this network (max {settings.max_trials_per_ip_30d} free trials per 30 days). Sign in to your existing account or contact support.",
            )

    hashed_phone = phone_hash(phone) if phone else None
    if hashed_phone:
        existing_claim = s.scalar(select(TrialClaim.id).where(TrialClaim.phone_hash == hashed_phone))
        if existing_claim is not None:
            raise HTTPException(
                409,
                "This mobile number has already been used for a free trial. Please sign in with your original account or upgrade to a paid plan.",
            )

    plan = s.scalars(
        select(SubscriptionPlan).where(SubscriptionPlan.code == "trial", SubscriptionPlan.active)
    ).one()
    tenant = Tenant(name=name or email or phone or "New Practice")
    s.add(tenant)
    s.flush()
    user = User(
        tenant_id=tenant.id,
        email=email,
        canonical_email=canon,
        phone=phone,
        phone_verified_at=_now() if phone else None,
        signup_ip_hash=hashed_ip,
        google_sub=google_sub,
        role="owner",
    )
    s.add(user)
    s.flush()
    if hashed_phone:
        s.add(TrialClaim(phone_hash=hashed_phone, tenant_id=tenant.id, user_id=user.id, ip_hash=hashed_ip))
    today = _now().date()
    sub = Subscription(
        tenant_id=tenant.id,
        plan_id=plan.id,
        status="trialing",
        period_start=today,
        period_end=today + timedelta(days=plan.trial_days),
    )
    s.add(sub)
    s.flush()
    s.add(
        SubscriptionEvent(
            tenant_id=tenant.id,
            subscription_id=sub.id,
            actor_user_id=user.id,
            event="trial_started",
            to_plan=plan.code,
            to_period_end=sub.period_end,
            note=f"Free trial ({plan.limits.get('posts_per_month', 5)} lifetime posts)",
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
        return  # Redis down: the per-account limits below still apply
    if count > settings.auth_requests_per_ip_per_hour:
        raise HTTPException(429, "Too many sign-in attempts from this network. Try again later.")


@router.get("/providers")
def auth_providers() -> dict:
    """Which sign-in methods are enabled on this deployment."""
    return {
        "email": True,
        "phone": settings.sms_configured or settings.env == "development",
        "google": settings.google_configured,
        "sms_preview": settings.env == "development" and not settings.sms_configured,
    }


@router.post("/request-code", status_code=204, dependencies=[Depends(throttle)])
def request_code(body: EmailIn) -> None:
    email = body.email.lower()
    if email not in settings.admin_emails:
        _reject_disposable_email(email)
    code = f"{secrets.randbelow(10**6):06d}"
    with session_scope(bypass=True) as s:
        recent = s.scalar(
            select(func.count())
            .select_from(LoginCode)
            .where(LoginCode.email == email, LoginCode.channel == "email", LoginCode.created_at > _now() - timedelta(hours=1))
        )
        if recent >= MAX_CODES_PER_HOUR:
            raise HTTPException(429, "Too many codes requested. Try again later.")
        s.add(LoginCode(email=email, channel="email", code_hash=_hash(email + code), expires_at=_now() + CODE_TTL))
    send_code(email, code)


@router.post("/verify", dependencies=[Depends(throttle)])
def verify(body: VerifyIn, request: Request, response: Response) -> dict:
    email = body.email.lower()
    req_ip = client_ip(request)
    token = secrets.token_urlsafe(32)
    ok = False
    with session_scope(bypass=True) as s:
        login_code = s.scalar(
            select(LoginCode)
            .where(
                LoginCode.email == email,
                LoginCode.channel == "email",
                LoginCode.used_at.is_(None),
                LoginCode.expires_at > _now(),
            )
            .order_by(LoginCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if login_code and login_code.attempts < MAX_ATTEMPTS:
            if hmac.compare_digest(login_code.code_hash, _hash(email + body.code)):
                user = s.scalar(select(User).where(User.email == email)) or _signup(s, email=email, signup_ip=req_ip)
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

    _set_session_cookie(response, token)
    return {"status": "ok"}


@router.post("/request-phone-code", dependencies=[Depends(throttle)])
def request_phone_code(body: PhoneIn) -> dict:
    """Send a 6-digit verification code to a mobile number via SMS."""
    if not settings.sms_configured and settings.env != "development":
        raise HTTPException(503, "Mobile number sign-in is not configured on this server yet.")
    phone = body.phone
    code = f"{secrets.randbelow(10**6):06d}"
    with session_scope(bypass=True) as s:
        latest = s.scalar(
            select(LoginCode.created_at)
            .where(LoginCode.phone == phone, LoginCode.channel == "sms")
            .order_by(LoginCode.created_at.desc())
            .limit(1)
        )
        if latest and (_now() - latest).total_seconds() < SMS_COOLDOWN_SECONDS:
            wait = max(1, int(SMS_COOLDOWN_SECONDS - (_now() - latest).total_seconds()))
            raise HTTPException(429, f"Please wait {wait} seconds before requesting another SMS code.")
        recent = s.scalar(
            select(func.count())
            .select_from(LoginCode)
            .where(LoginCode.phone == phone, LoginCode.channel == "sms", LoginCode.created_at > _now() - timedelta(hours=1))
        )
        if recent >= MAX_CODES_PER_HOUR:
            raise HTTPException(429, "Too many SMS codes requested. Try again later.")
        s.add(LoginCode(phone=phone, channel="sms", code_hash=_hash(phone + code), expires_at=_now() + CODE_TTL))
    send_sms_code(phone, code)
    return {
        "status": "sent",
        "phone": phone,
        "cooldown_seconds": SMS_COOLDOWN_SECONDS,
        "sms_preview": settings.env == "development" and not settings.sms_configured,
    }


@router.post("/verify-phone", dependencies=[Depends(throttle)])
def verify_phone(body: PhoneVerifyIn, request: Request, response: Response) -> dict:
    """Verify a 6-digit SMS code and sign the user in (creating a trial account on first sign-in)."""
    phone = body.phone
    req_ip = client_ip(request)
    token = secrets.token_urlsafe(32)
    ok = False
    with session_scope(bypass=True) as s:
        login_code = s.scalar(
            select(LoginCode)
            .where(
                LoginCode.phone == phone,
                LoginCode.channel == "sms",
                LoginCode.used_at.is_(None),
                LoginCode.expires_at > _now(),
            )
            .order_by(LoginCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if login_code and login_code.attempts < MAX_ATTEMPTS:
            if hmac.compare_digest(login_code.code_hash, _hash(phone + body.code)):
                user = s.scalar(select(User).where(User.phone == phone)) or _signup(s, phone=phone, signup_ip=req_ip)
                if user.is_active:
                    ok = True
                    if user.phone_verified_at is None:
                        user.phone_verified_at = _now()
                    login_code.used_at = _now()
                    s.add(
                        SessionRow(
                            user_id=user.id,
                            token_hash=_hash(token),
                            expires_at=_now() + timedelta(days=settings.session_days),
                        )
                    )
                    audit(s, "auth.login.phone", tenant_id=user.tenant_id, user_id=user.id)
            else:
                login_code.attempts += 1
    if not ok:
        raise HTTPException(401, "Invalid or expired verification code")

    _set_session_cookie(response, token)
    return {"status": "ok"}


# --- Google OAuth 2.0 --------------------------------------------------------------


def _google_redirect_uri() -> str:
    return f"{settings.app_url}/api/v1/auth/google/callback"


def _make_oauth_state() -> str:
    payload = f"{secrets.token_urlsafe(18)}.{int(time.time()) + OAUTH_STATE_TTL}"
    return f"{payload}.{_hash(payload)}"


def _verify_oauth_state(state: str, cookie_state: str | None) -> bool:
    if not state or not cookie_state or not hmac.compare_digest(state, cookie_state):
        return False
    try:
        nonce, expires, signature = state.split(".")
    except ValueError:
        return False
    return (
        bool(nonce)
        and hmac.compare_digest(signature, _hash(f"{nonce}.{expires}"))
        and expires.isdigit()
        and int(expires) >= time.time()
    )


def _google_exchange(code: str) -> dict:
    """Exchange Google authorization code for OpenID user profile."""
    token_res = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": _google_redirect_uri(),
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    token_res.raise_for_status()
    access_token = token_res.json().get("access_token")
    if not access_token:
        raise ValueError("Missing access_token from Google")

    info_res = httpx.get(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    info_res.raise_for_status()
    return info_res.json()


@router.get("/google/start")
def google_start() -> RedirectResponse:
    """Redirect the browser to Google's OAuth 2.0 consent screen."""
    if not settings.google_configured:
        raise HTTPException(503, "Google sign-in is not configured (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)")
    state = _make_oauth_state()
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": _google_redirect_uri(),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    response = RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{query}", status_code=302)
    response.set_cookie(
        GOOGLE_STATE_COOKIE,
        state,
        max_age=OAUTH_STATE_TTL,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth/google",
    )
    return response


@router.get("/google/callback")
def google_callback(
    request: Request,
    state: str = "",
    code: str = "",
    error: str = "",
    google_oauth_state: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    """Handle Google OAuth callback, create/link the user, and set the session cookie."""

    def fail(reason: str) -> RedirectResponse:
        res = RedirectResponse(f"{settings.app_url}/login?{urlencode({'error': reason})}", status_code=303)
        res.delete_cookie(GOOGLE_STATE_COOKIE, path="/api/v1/auth/google")
        return res

    if not settings.google_configured:
        return fail("google_not_configured")
    if error or not code:
        return fail("google_cancelled")
    if not _verify_oauth_state(state, google_oauth_state):
        return fail("google_expired")

    try:
        profile = _google_exchange(code)
    except Exception:
        log.exception("Google OAuth token exchange failed")
        return fail("google_failed")

    sub = str(profile.get("sub") or "").strip()
    email = str(profile.get("email") or "").strip().lower()
    email_verified = bool(profile.get("email_verified"))
    name = str(profile.get("name") or "").strip() or None
    if not sub or not email or not email_verified:
        return fail("google_unverified")

    token = secrets.token_urlsafe(32)
    target = "/dashboard"
    with session_scope(bypass=True) as s:
        user = s.scalar(select(User).where(User.google_sub == sub))
        if user is None:
            user = s.scalar(select(User).where(User.email == email))
            if user is not None:
                user.google_sub = sub
            else:
                try:
                    user = _signup(s, email=email, google_sub=sub, name=name, signup_ip=client_ip(request))
                except HTTPException as exc:
                    return fail("duplicate_trial" if exc.status_code in (409, 429) else "google_failed")
        if not user.is_active:
            return fail("account_disabled")
        if user.tenant_id is not None:
            tenant = s.get(Tenant, user.tenant_id)
            if tenant and tenant.status != "active":
                return fail("account_disabled")
        if user.role == "platform_admin":
            target = "/admin"
        s.add(
            SessionRow(
                user_id=user.id,
                token_hash=_hash(token),
                expires_at=_now() + timedelta(days=settings.session_days),
            )
        )
        audit(s, "auth.login.google", tenant_id=user.tenant_id, user_id=user.id)

    response = RedirectResponse(f"{settings.app_url}{target}", status_code=303)
    response.delete_cookie(GOOGLE_STATE_COOKIE, path="/api/v1/auth/google")
    _set_session_cookie(response, token)
    return response


# --- Dedicated Super Admin username + password login -------------------------------


@router.post("/admin/login")
def admin_login(
    body: AdminLoginIn,
    request: Request,
    response: Response,
    _: None = Depends(throttle),
) -> dict:
    """Authenticate a Super Admin / Platform Admin via dedicated username + Argon2id password."""
    _check_csrf_origin(request)
    username = body.username.strip()
    ip = request.client.host if request.client else "unknown"
    _check_admin_lockout(ip, username)

    token = secrets.token_urlsafe(32)
    ttl = timedelta(hours=settings.admin_session_hours)

    failed = False
    with session_scope(bypass=True) as s:
        user = s.scalar(
            select(User).where(
                func.lower(User.username) == username.lower(),
                User.role == "platform_admin",
                User.password_hash.is_not(None),
            )
        )
        password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_PASSWORD_HASH)
        if not user or not password_ok or not user.is_active:
            _record_admin_failure(ip, username)
            audit(
                s,
                "admin.login.failed",
                user_id=user.id if user else None,
                detail={"username": username, "ip": ip},
            )
            failed = True
        else:
            _clear_admin_failures(ip, username)
            s.add(SessionRow(user_id=user.id, token_hash=_hash(token), expires_at=_now() + ttl))
            admin_role = user.admin_role or "super_admin"
            audit(
                s,
                "admin.login.success",
                user_id=user.id,
                detail={"username": user.username, "admin_role": admin_role, "ip": ip},
            )
            user_payload = {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "phone": user.phone,
                "role": user.role,
                "admin_role": admin_role,
                "tenant_id": None,
            }

    if failed:
        raise HTTPException(401, "Invalid username or password")

    _set_session_cookie(response, token, max_age=int(ttl.total_seconds()))
    return {"user": user_payload}


# --- Sessions & dependencies -------------------------------------------------------


def current_user(session: Annotated[str | None, Cookie()] = None) -> Principal:
    if not session:
        raise HTTPException(401, "Not authenticated")
    with session_scope(bypass=True) as s:
        row = s.execute(
            select(User.id, User.tenant_id, User.role, User.admin_role)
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
    admin_role = row.admin_role or ("super_admin" if row.role == "platform_admin" else None)
    return Principal(row.id, row.tenant_id, row.role, admin_role)


def tenant_user(principal: Principal = Depends(current_user)) -> Principal:
    """Any user that belongs to a tenant. Platform admins have no tenant data."""
    if principal.tenant_id is None:
        raise HTTPException(403, "Tenant account required")
    return principal


def require_admin(min_role: str = "support_ops"):
    """RBAC dependency for platform admins: support_ops < admin < super_admin."""
    required = ADMIN_ROLE_RANK[min_role]

    def _check(principal: Principal = Depends(current_user)) -> Principal:
        if principal.role != "platform_admin":
            raise HTTPException(403, "Platform admin required")
        actual_role = principal.admin_role or "super_admin"
        if ADMIN_ROLE_RANK.get(actual_role, 0) < required:
            raise HTTPException(403, f"Requires {min_role.replace('_', ' ')} permission or higher")
        return principal

    return _check


def platform_admin(principal: Principal = Depends(require_admin("support_ops"))) -> Principal:
    return principal


@router.post("/logout", status_code=204)
def logout(response: Response, session: Annotated[str | None, Cookie()] = None) -> None:
    if session:
        with session_scope(bypass=True) as s:
            row = s.execute(
                select(User.id, User.role, User.username)
                .join(SessionRow, SessionRow.user_id == User.id)
                .where(SessionRow.token_hash == _hash(session))
            ).first()
            if row and row.role == "platform_admin":
                audit(s, "admin.logout", user_id=row.id, detail={"username": row.username})
            s.execute(delete(SessionRow).where(SessionRow.token_hash == _hash(session)))
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(principal: Principal = Depends(current_user)) -> dict:
    from app import billing

    with session_scope(principal.tenant_id, bypass=principal.tenant_id is None) as s:
        user = s.get(User, principal.user_id)
        subscription = billing.quota_snapshot(s, principal.tenant_id) if principal.tenant_id else None
        phone_verified = user.phone_verified_at is not None
        trial_phone_required = bool(
            subscription
            and subscription.get("is_trial")
            and settings.require_phone_for_trial
            and not phone_verified
        )
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "phone": user.phone,
        "phone_verified": phone_verified,
        "trial_phone_required": trial_phone_required,
        "role": user.role,
        "admin_role": principal.admin_role,
        "tenant_id": user.tenant_id,
        "subscription": subscription,
    }


# --- Link & verify mobile number (anti-abuse gate for Email/Google free trials) ----


@router.post("/phone/link/request", dependencies=[Depends(throttle)])
def request_phone_link(body: PhoneIn, principal: Principal = Depends(tenant_user)) -> dict:
    """Send a 6-digit SMS OTP to link & verify a unique mobile number for this practice."""
    if not settings.sms_configured and settings.env != "development":
        raise HTTPException(503, "Mobile number verification is not configured on this server yet.")
    phone = body.phone
    p_hash = phone_hash(phone)
    code = f"{secrets.randbelow(10**6):06d}"

    with session_scope(bypass=True) as s:
        other_user = s.scalar(select(User.id).where(User.phone == phone, User.id != principal.user_id))
        if other_user is not None:
            raise HTTPException(
                409,
                "This mobile number is already registered to another account. Please sign in with your original account.",
            )
        existing_claim = s.scalar(
            select(TrialClaim).where(
                TrialClaim.phone_hash == p_hash,
                TrialClaim.tenant_id != principal.tenant_id,
            )
        )
        if existing_claim is not None:
            raise HTTPException(
                409,
                "This mobile number has already been used for a free trial. Sign in with your original account or upgrade to a paid plan.",
            )

        latest = s.scalar(
            select(LoginCode)
            .where(LoginCode.phone == phone, LoginCode.channel == "sms")
            .order_by(LoginCode.created_at.desc())
            .limit(1)
        )
        if latest and (_now() - latest.created_at).total_seconds() < SMS_COOLDOWN_SECONDS:
            wait = int(SMS_COOLDOWN_SECONDS - (_now() - latest.created_at).total_seconds()) + 1
            raise HTTPException(429, f"Please wait {wait} seconds before requesting another SMS code.")
        recent = s.scalar(
            select(func.count())
            .select_from(LoginCode)
            .where(LoginCode.phone == phone, LoginCode.channel == "sms", LoginCode.created_at > _now() - timedelta(hours=1))
        )
        if recent >= MAX_CODES_PER_HOUR:
            raise HTTPException(429, "Too many SMS codes requested. Try again later.")
        s.add(LoginCode(phone=phone, channel="sms", code_hash=_hash(phone + code), expires_at=_now() + CODE_TTL))

    send_sms_code(phone, code)
    return {
        "status": "sent",
        "phone": phone,
        "cooldown_seconds": SMS_COOLDOWN_SECONDS,
        "sms_preview": settings.env == "development" and not settings.sms_configured,
    }


@router.post("/phone/link/verify", dependencies=[Depends(throttle)])
def verify_phone_link(body: PhoneVerifyIn, principal: Principal = Depends(tenant_user)) -> dict:
    """Verify the 6-digit SMS code, link the mobile number, and record the lifetime trial claim."""
    phone = body.phone
    p_hash = phone_hash(phone)
    ok = False
    conflict_msg: str | None = None

    with session_scope(bypass=True) as s:
        login_code = s.scalar(
            select(LoginCode)
            .where(
                LoginCode.phone == phone,
                LoginCode.channel == "sms",
                LoginCode.used_at.is_(None),
                LoginCode.expires_at > _now(),
            )
            .order_by(LoginCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        if login_code and login_code.attempts < MAX_ATTEMPTS:
            if hmac.compare_digest(login_code.code_hash, _hash(phone + body.code)):
                other_user = s.scalar(select(User.id).where(User.phone == phone, User.id != principal.user_id))
                other_claim = s.scalar(
                    select(TrialClaim.id).where(
                        TrialClaim.phone_hash == p_hash,
                        TrialClaim.tenant_id != principal.tenant_id,
                    )
                )
                if other_user is not None or other_claim is not None:
                    conflict_msg = (
                        "This mobile number has already been used for a free trial. "
                        "Sign in with your original account or upgrade to a paid plan."
                    )
                else:
                    user = s.get(User, principal.user_id)
                    user.phone = phone
                    user.phone_verified_at = _now()
                    login_code.used_at = _now()
                    own_claim = s.scalar(select(TrialClaim.id).where(TrialClaim.phone_hash == p_hash))
                    if own_claim is None:
                        s.add(
                            TrialClaim(
                                phone_hash=p_hash,
                                tenant_id=principal.tenant_id,
                                user_id=principal.user_id,
                                ip_hash=user.signup_ip_hash,
                            )
                        )
                    audit(s, "auth.phone.verified", tenant_id=principal.tenant_id, user_id=principal.user_id, detail={"phone": phone})
                    ok = True
            else:
                login_code.attempts += 1

    if conflict_msg:
        raise HTTPException(409, conflict_msg)
    if not ok:
        raise HTTPException(401, "Invalid or expired verification code")
    return me(principal)
