"""Connecting a doctor's Facebook Page and Instagram account through Meta's own login.

The doctor signs in on facebook.com and chooses which Pages to share; we never see
their password. What we store is a Page access token, encrypted at rest.
"""
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from urllib.parse import urlencode

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select, update

from app import publishers
from app.auth import Principal, tenant_user
from app.config import settings
from app.db import audit, session_scope
from app.models import PublishingJob, SocialAccount
from app.onboarding import get_doctor

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/social", tags=["social"])

# Publishing to Pages and to the Instagram account linked to a Page. Each needs Meta App Review
# before doctors who are not testers of the app can grant it.
SCOPES = "pages_show_list,pages_read_engagement,pages_manage_posts,instagram_basic,instagram_content_publish"
STATE_TTL = 600


def encrypt(token: str) -> bytes:
    # ponytail: one key from the environment. Move it to a KMS/secret manager for production (Phase 6).
    if not settings.token_encryption_key:
        raise HTTPException(503, "TOKEN_ENCRYPTION_KEY is not configured")
    return Fernet(settings.token_encryption_key).encrypt(token.encode())


def decrypt(ciphertext: bytes) -> str:
    return Fernet(settings.token_encryption_key).decrypt(bytes(ciphertext)).decode()


def _sign(payload: str) -> str:
    return hmac.new(settings.secret_key.encode(), payload.encode(), "sha256").hexdigest()


def _state(user_id: uuid.UUID) -> str:
    """Ties the login round-trip to this user, so a callback cannot be replayed into another account."""
    payload = f"{user_id}.{int(time.time()) + STATE_TTL}"
    return f"{payload}.{_sign(payload)}"


def _state_ok(state: str, user_id: uuid.UUID) -> bool:
    try:
        owner, expires, signature = state.split(".")
    except ValueError:
        return False
    return (
        hmac.compare_digest(signature, _sign(f"{owner}.{expires}"))
        and owner == str(user_id)
        and expires.isdigit()
        and int(expires) >= time.time()
    )


def _redirect_uri() -> str:
    return f"{settings.app_url}/api/v1/social/facebook/callback"


def _out(account: SocialAccount) -> dict:
    return {"id": account.id, "platform": account.platform, "name": account.name, "status": account.status,
            "connected_at": account.created_at}  # fmt: skip


@router.get("")
def list_accounts(principal: Principal = Depends(tenant_user)) -> list[dict]:
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        accounts = s.scalars(
            select(SocialAccount).where(SocialAccount.doctor_id == doctor.id).order_by(SocialAccount.platform, SocialAccount.name)
        )
        return [_out(a) for a in accounts]


@router.get("/facebook/connect")
def connect(principal: Principal = Depends(tenant_user)) -> dict:
    """Where to send the doctor to sign in with Facebook."""
    if not (settings.meta_app_id and settings.meta_app_secret):
        raise HTTPException(503, "Facebook connection is not configured (META_APP_ID / META_APP_SECRET)")
    encrypt("check")  # fail now, not after the doctor has gone through Facebook
    with session_scope(principal.tenant_id) as s:
        get_doctor(s, principal)
    query = urlencode({"client_id": settings.meta_app_id, "redirect_uri": _redirect_uri(),
                       "state": _state(principal.user_id), "scope": SCOPES, "response_type": "code"})  # fmt: skip
    return {"url": f"https://www.facebook.com/{settings.meta_graph_version}/dialog/oauth?{query}"}


@router.get("/facebook/callback")
def callback(
    state: str = "", code: str = "", error: str = "", principal: Principal = Depends(tenant_user)
) -> RedirectResponse:
    """Facebook sends the doctor back here. Always ends with a redirect to the Social accounts page."""

    def back(**result: str | int) -> RedirectResponse:
        return RedirectResponse(f"{settings.app_url}/social?{urlencode(result)}", status_code=303)

    if error or not code:
        return back(error="cancelled")
    if not _state_ok(state, principal.user_id):
        return back(error="expired")
    try:
        app = {"client_id": settings.meta_app_id, "client_secret": settings.meta_app_secret}
        short = publishers.graph("GET", "/oauth/access_token", params={**app, "redirect_uri": _redirect_uri(), "code": code})
        # A long-lived user token yields Page tokens that do not expire.
        long = publishers.graph("GET", "/oauth/access_token", params={
            **app, "grant_type": "fb_exchange_token", "fb_exchange_token": short["access_token"]})  # fmt: skip
        pages = publishers.graph("GET", "/me/accounts", token=long["access_token"], params={
            "fields": "id,name,access_token,instagram_business_account{id,username}", "limit": 100})  # fmt: skip
    except publishers.PublishError as failure:
        log.warning("facebook connect failed: %s", failure)
        return back(error="meta")

    found = []
    for page in pages.get("data", []):
        if not page.get("access_token"):
            continue
        found.append(("facebook", page["id"], page["name"], page["access_token"]))
        instagram = page.get("instagram_business_account")
        if instagram:
            # Instagram publishing uses the token of the Page it is linked to.
            found.append(("instagram", instagram["id"], f"@{instagram.get('username', page['name'])}", page["access_token"]))
    if not found:
        return back(error="no_pages")

    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        for platform, external_id, name, token in found:
            account = s.scalar(
                select(SocialAccount).where(
                    SocialAccount.doctor_id == doctor.id,
                    SocialAccount.platform == platform,
                    SocialAccount.external_id == external_id,
                )
            )
            if account is None:
                account = SocialAccount(tenant_id=principal.tenant_id, doctor_id=doctor.id, platform=platform,
                                        external_id=external_id)  # fmt: skip
                s.add(account)
            account.name, account.token_ciphertext, account.status = name, encrypt(token), "connected"
        audit(s, "social.connected", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"accounts": [f"{platform}:{name}" for platform, _, name, _ in found]})  # fmt: skip
    return back(connected=len(found))


@router.delete("/{account_id}", status_code=204)
def disconnect(account_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> None:
    with session_scope(principal.tenant_id) as s:
        account = s.get(SocialAccount, account_id)  # row-level security hides other tenants' rows
        if account is None:
            raise HTTPException(404, "Account not found")
        s.execute(
            update(PublishingJob)
            .where(PublishingJob.social_account_id == account.id, PublishingJob.status == "scheduled")
            .values(status="cancelled", error="The account was disconnected.")
        )
        audit(s, "social.disconnected", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"account": f"{account.platform}:{account.name}"})  # fmt: skip
        s.delete(account)


def _decode_signed_request(signed_request: str) -> dict:
    """Verifies Meta's HMAC-SHA256 signed_request payload for data-deletion callbacks."""
    if not settings.meta_app_secret:
        raise HTTPException(503, "META_APP_SECRET is not configured")
    try:
        encoded_sig, encoded_payload = signed_request.split(".", 1)
        pad = lambda s: s + "=" * (-len(s) % 4)
        sig = base64.urlsafe_b64decode(pad(encoded_sig))
        payload = json.loads(base64.urlsafe_b64decode(pad(encoded_payload)))
    except Exception as error:
        raise HTTPException(400, "Invalid signed_request") from error
    expected = hmac.new(settings.meta_app_secret.encode(), encoded_payload.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(403, "Invalid signed_request signature")
    return payload


@router.post("/facebook/data-deletion")
def facebook_data_deletion(signed_request: str = Form()) -> dict:
    """Meta Platform Data Deletion Callback required for live Facebook Login apps."""
    payload = _decode_signed_request(signed_request)
    confirmation_code = f"DEL-{secrets.token_hex(6).upper()}"
    with session_scope(bypass=True) as s:
        audit(
            s,
            "social.meta_data_deletion",
            detail={"meta_user_id": payload.get("user_id"), "confirmation_code": confirmation_code},
        )
    return {
        "url": f"{settings.app_url}/privacy?deletion_code={confirmation_code}",
        "confirmation_code": confirmation_code,
    }
