"""WhatsApp distribution supporting self-hosted WAHA (WhatsApp HTTP API),
Official Meta WhatsApp Business Cloud API, and the safe manual Share Hub.

- WAHA (self-hosted): sends 1080x1080 JPEG posters + captions directly to 1:1 contacts,
  WhatsApp Groups, and WhatsApp Status via a linked WhatsApp session (`http://waha:3000`),
  with in-app QR pairing, group listing, and built-in per-hour rate limiting.
- Meta WhatsApp Business Cloud API: official 1:1 messaging for opted-in recipients.
- Manual Share Hub: native mobile share sheet / WhatsApp Web fallback with share logging.
"""
import base64
import time
import uuid
from dataclasses import dataclass
from typing import Literal

import httpx
import redis
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app import auth, social, storage
from app.auth import Principal, tenant_user
from app.config import settings
from app.db import audit, session_scope
from app.models import ContentPost, ContentVersion, GeneratedAsset, ShareLog, WhatsAppConfig
from app.onboarding import get_doctor

router = APIRouter(prefix="/api/v1", tags=["whatsapp"])

SHAREABLE_STATUSES = ("approved", "scheduled", "published")


class WhatsAppConfigIn(BaseModel):
    provider: Literal["waha", "cloud_api"] = "cloud_api"
    # Meta Cloud API fields
    phone_number_id: str | None = Field(default=None, max_length=80)
    business_account_id: str | None = Field(default=None, max_length=80)
    access_token: str | None = Field(default=None, max_length=1000)
    display_phone: str | None = Field(default=None, max_length=40)
    verified_name: str | None = Field(default=None, max_length=160)
    # WAHA (self-hosted) fields
    waha_base_url: str | None = Field(default=None, max_length=300)
    waha_session: str | None = Field(default="default", max_length=80)
    waha_api_key: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _check_provider_fields(self) -> "WhatsAppConfigIn":
        if self.provider == "cloud_api":
            if not (self.phone_number_id and len(self.phone_number_id.strip()) >= 4):
                raise ValueError("phone_number_id is required for Meta Cloud API")
        else:
            url = (self.waha_base_url or "").strip()
            if not url or not (url.startswith("http://") or url.startswith("https://")):
                raise ValueError("Enter a valid WAHA gateway URL starting with http:// or https://")
        return self


class WhatsAppSendIn(BaseModel):
    target_type: Literal["contact", "group", "community", "status"] = "contact"
    recipient: str | None = Field(default=None, max_length=120)
    group_id: str | None = Field(default=None, max_length=120)
    group_name: str | None = Field(default=None, max_length=160)
    language: str = Field(default="en", max_length=10)
    caption_override: str | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def _validate_target(self) -> "WhatsAppSendIn":
        if self.target_type == "contact":
            if not self.recipient or not self.recipient.strip():
                raise ValueError("Enter a recipient mobile number")
            self.recipient = auth.normalize_phone(self.recipient)
        elif self.target_type in ("group", "community"):
            gid = (self.group_id or "").strip()
            if not gid or ("@g.us" not in gid and "@newsletter" not in gid):
                raise ValueError("Select a valid WhatsApp Group, Community, or Channel (ending in @g.us or @newsletter)")
            self.group_id = gid
        return self


class WahaStartIn(BaseModel):
    reset: bool = False


class ShareLogIn(BaseModel):
    channel: Literal[
        "whatsapp_share_kit",
        "whatsapp_web",
        "manual_download",
        "linkedin_share",
        "x_share",
        "telegram_share",
        "facebook_share",
        "instagram_share",
        "native_share",
    ]
    language: str = Field(default="en", max_length=10)
    recipient: str | None = Field(default=None, max_length=120)


@dataclass
class ResolvedWhatsApp:
    provider: Literal["waha", "cloud_api"]
    source: Literal["clinic", "platform"]
    # WAHA
    waha_base_url: str | None = None
    waha_session: str = "default"
    waha_api_key: str | None = None
    # Cloud API
    phone_number_id: str | None = None
    business_account_id: str | None = None
    access_token: str | None = None
    display_phone: str | None = None
    verified_name: str | None = None


def _resolve_provider(s, tenant_id: uuid.UUID) -> ResolvedWhatsApp | None:
    cfg = s.scalar(select(WhatsAppConfig).where(WhatsAppConfig.tenant_id == tenant_id))
    if cfg and cfg.status == "connected":
        if cfg.provider == "waha" and cfg.waha_base_url:
            return ResolvedWhatsApp(
                provider="waha",
                source="clinic",
                waha_base_url=cfg.waha_base_url.rstrip("/"),
                waha_session=(cfg.waha_session or "default").strip(),
                waha_api_key=social.decrypt(cfg.token_ciphertext) if cfg.token_ciphertext else None,
                display_phone=cfg.display_phone,
                verified_name=cfg.verified_name,
            )
        if cfg.provider == "cloud_api" and cfg.phone_number_id and cfg.token_ciphertext:
            return ResolvedWhatsApp(
                provider="cloud_api",
                source="clinic",
                phone_number_id=cfg.phone_number_id,
                business_account_id=cfg.business_account_id,
                access_token=social.decrypt(cfg.token_ciphertext),
                display_phone=cfg.display_phone,
                verified_name=cfg.verified_name,
            )

    pref = settings.whatsapp_provider.strip().lower()
    if pref in ("waha", "auto") and settings.waha_configured:
        return ResolvedWhatsApp(
            provider="waha",
            source="platform",
            waha_base_url=settings.waha_base_url.rstrip("/"),
            waha_session=(settings.waha_session or "default").strip(),
            waha_api_key=settings.waha_api_key.strip() or None,
            verified_name="WAHA (self-hosted)",
        )
    if pref in ("cloud_api", "auto") and settings.whatsapp_configured:
        return ResolvedWhatsApp(
            provider="cloud_api",
            source="platform",
            phone_number_id=settings.whatsapp_phone_number_id,
            access_token=settings.whatsapp_access_token,
            verified_name="Platform WhatsApp Business",
        )
    return None


def _format_caption(version_content: dict, language: str, override: str | None = None) -> str:
    if override and override.strip():
        return override.strip()[:1024]
    block = version_content.get(language) or version_content.get("en") or {}
    parts = [
        (block.get("caption") or "").strip(),
        " ".join(block.get("hashtags") or []).strip(),
        (block.get("disclaimer") or "").strip(),
    ]
    text = "\n\n".join(p for p in parts if p)
    return text[:1024]


def _waha_headers(api_key: str | None) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["X-Api-Key"] = api_key
    return headers


def _check_waha_rate_limit(tenant_id: uuid.UUID) -> None:
    """Protect linked WhatsApp numbers against accidental rapid bursts."""
    if settings.waha_max_sends_per_hour <= 0:
        return
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_timeout=1)
        key = f"waha-send-rate:{tenant_id}"
        count = client.incr(key)
        if count == 1:
            client.expire(key, 3600)
        if count > settings.waha_max_sends_per_hour:
            raise HTTPException(
                429,
                f"WhatsApp hourly safety limit reached ({settings.waha_max_sends_per_hour} sends/hour) to protect your linked number.",
            )
    except redis.RedisError:
        return


# --- Provider HTTP helpers ---------------------------------------------------------

WAHA_SESSION_CONFIG = {
    "noweb": {
        "markOnline": True,
        "store": {
            "enabled": True,
            "fullSync": True,
        },
    }
}


def _extract_noweb_store_enabled(data: dict) -> bool:
    cfg = data.get("config") or {}
    noweb = cfg.get("noweb") or {}
    store = noweb.get("store") or {}
    return bool(store.get("enabled") and store.get("fullSync"))


def _waha_get_status(base_url: str, session_name: str, api_key: str | None) -> dict:
    try:
        with httpx.Client(timeout=8) as client:
            res = client.get(f"{base_url}/api/sessions/{session_name}", headers=_waha_headers(api_key))
            if res.status_code == 404:
                return {
                    "reachable": True,
                    "status": "STOPPED",
                    "session": session_name,
                    "me": None,
                    "noweb_store_enabled": False,
                }
            res.raise_for_status()
            data = res.json()
            return {
                "reachable": True,
                "status": data.get("status", "UNKNOWN"),
                "session": data.get("name", session_name),
                "me": data.get("me"),
                "noweb_store_enabled": _extract_noweb_store_enabled(data),
            }
    except Exception as exc:
        return {
            "reachable": False,
            "status": "OFFLINE",
            "session": session_name,
            "me": None,
            "noweb_store_enabled": False,
            "error": str(exc)[:200],
        }


def _waha_logout_session(base_url: str, session_name: str, api_key: str | None) -> dict:
    """Log out of WhatsApp Multi-Device, clear stale auth, and ensure NOWEB store is enabled."""
    headers = {**_waha_headers(api_key), "Content-Type": "application/json"}
    with httpx.Client(timeout=15) as client:
        # Unlink/clear stored auth credentials on WAHA.
        client.post(f"{base_url}/api/sessions/{session_name}/logout", headers=headers, json={})
        # Stop the session so it stays cleanly idle until the user clicks Start & Show QR.
        client.post(f"{base_url}/api/sessions/{session_name}/stop", headers=headers, json={})
        # Persist NOWEB store config so the next QR scan syncs contacts, groups, communities, and status.
        client.put(
            f"{base_url}/api/sessions/{session_name}",
            headers=headers,
            json={"config": WAHA_SESSION_CONFIG},
        )
    return _waha_get_status(base_url, session_name, api_key)


def _waha_start_session(base_url: str, session_name: str, api_key: str | None, *, reset: bool = False) -> dict:
    headers = {**_waha_headers(api_key), "Content-Type": "application/json"}
    with httpx.Client(timeout=15) as client:
        probe = client.get(f"{base_url}/api/sessions/{session_name}", headers=_waha_headers(api_key))
        if probe.status_code == 404:
            res = client.post(
                f"{base_url}/api/sessions",
                headers=headers,
                json={"name": session_name, "start": True, "config": WAHA_SESSION_CONFIG},
            )
            if res.status_code >= 400 and res.status_code != 422:
                raise RuntimeError(f"WAHA session creation failed ({res.status_code}): {res.text[:200]}")
        else:
            current = probe.json() if probe.status_code < 400 else {}
            cur_status = str(current.get("status") or "")
            store_ready = _extract_noweb_store_enabled(current)

            # Recover automatically from FAILED state (or explicit reset) by clearing broken auth first.
            if reset or cur_status == "FAILED":
                client.post(f"{base_url}/api/sessions/{session_name}/logout", headers=headers, json={})
                client.post(f"{base_url}/api/sessions/{session_name}/stop", headers=headers, json={})
                cur_status = "STOPPED"

            # Always ensure NOWEB store + fullSync are enabled so Groups, Communities, and Status work.
            if not store_ready or cur_status != "WORKING":
                client.put(
                    f"{base_url}/api/sessions/{session_name}",
                    headers=headers,
                    json={"config": WAHA_SESSION_CONFIG},
                )

            if cur_status != "WORKING":
                res = client.post(f"{base_url}/api/sessions/{session_name}/start", headers=headers, json={})
                if res.status_code == 404:
                    res = client.post(
                        f"{base_url}/api/sessions/start",
                        headers=headers,
                        json={"name": session_name, "config": WAHA_SESSION_CONFIG},
                    )
                if res.status_code >= 400 and res.status_code != 422:
                    raise RuntimeError(f"WAHA start failed ({res.status_code}): {res.text[:200]}")

        # Wait briefly while WAHA transitions from STARTING -> SCAN_QR_CODE / WORKING.
        status = _waha_get_status(base_url, session_name, api_key)
        for _ in range(6):
            if status.get("status") != "STARTING":
                break
            time.sleep(0.8)
            status = _waha_get_status(base_url, session_name, api_key)
        return status


def _waha_fetch_qr(base_url: str, session_name: str, api_key: str | None) -> bytes:
    headers = {"Accept": "image/png"}
    if api_key:
        headers["X-Api-Key"] = api_key
    with httpx.Client(timeout=12) as client:
        res = client.get(f"{base_url}/api/{session_name}/auth/qr", params={"format": "image"}, headers=headers)
        if res.status_code >= 400:
            raise RuntimeError(
                f"QR code unavailable right now (HTTP {res.status_code}). Click 'Start session & show QR' or 'Log out WhatsApp' first."
            )
        return res.content


def _classify_waha_target(gid: str, obj: dict) -> Literal["group", "community", "channel"]:
    if "@newsletter" in gid:
        return "channel"
    meta = obj.get("groupMetadata") if isinstance(obj.get("groupMetadata"), dict) else {}
    if (
        obj.get("isCommunity")
        or obj.get("isCommunityAnnounce")
        or obj.get("linkedParent")
        or meta.get("isCommunity")
        or meta.get("isCommunityAnnounce")
        or meta.get("linkedParent")
        or obj.get("isParentGroup")
    ):
        return "community"
    return "group"


def _waha_list_groups(base_url: str, session_name: str, api_key: str | None) -> list[dict]:
    """List WhatsApp Groups, Communities (including announcement groups), and Channels."""
    headers = _waha_headers(api_key)
    by_id: dict[str, dict] = {}
    groups_error: str | None = None

    with httpx.Client(timeout=20) as client:
        # 1. Primary Groups endpoint (includes groups and community sub-groups/announcements).
        res = client.get(f"{base_url}/api/{session_name}/groups", headers=headers)
        if res.status_code >= 400:
            groups_error = res.text[:240]
            try:
                groups_error = res.json().get("message") or res.json().get("error") or groups_error
            except Exception:
                pass
        else:
            raw = res.json()
            items = raw.values() if isinstance(raw, dict) else raw
            for g in items:
                if not isinstance(g, dict):
                    continue
                gid = g.get("id") or g.get("JID") or ""
                if isinstance(gid, dict):
                    gid = gid.get("_serialized") or ""
                gid = str(gid).strip()
                if not gid:
                    continue
                name = g.get("subject") or g.get("Name") or g.get("name") or gid
                participants = g.get("participants") or g.get("Participants") or []
                by_id[gid] = {
                    "id": gid,
                    "name": str(name),
                    "kind": _classify_waha_target(gid, g),
                    "participants_count": len(participants) if isinstance(participants, list) else None,
                }

        # 2. Merge any @g.us groups/communities present in synced chats (NOWEB store).
        try:
            chats_res = client.get(f"{base_url}/api/{session_name}/chats", headers=headers)
            if chats_res.status_code < 400:
                chats_raw = chats_res.json()
                chat_items = chats_raw.values() if isinstance(chats_raw, dict) else chats_raw
                for c in chat_items:
                    if not isinstance(c, dict):
                        continue
                    cid = c.get("id") or ""
                    if isinstance(cid, dict):
                        cid = cid.get("_serialized") or ""
                    cid = str(cid).strip()
                    if "@g.us" not in cid:
                        continue
                    kind = _classify_waha_target(cid, c)
                    cname = c.get("name") or c.get("subject") or cid
                    if cid not in by_id:
                        by_id[cid] = {
                            "id": cid,
                            "name": str(cname),
                            "kind": kind,
                            "participants_count": None,
                        }
                    elif kind == "community":
                        by_id[cid]["kind"] = "community"
        except Exception:
            pass

        # 3. Also list owned/available WhatsApp Channels (@newsletter) if supported.
        try:
            ch_res = client.get(f"{base_url}/api/{session_name}/channels", headers=headers)
            if ch_res.status_code < 400:
                ch_raw = ch_res.json()
                ch_items = ch_raw.values() if isinstance(ch_raw, dict) else ch_raw
                for ch in ch_items:
                    if not isinstance(ch, dict):
                        continue
                    chid = str(ch.get("id") or "").strip()
                    if not chid:
                        continue
                    role = str(ch.get("role") or "").upper()
                    if role and role not in ("OWNER", "ADMIN"):
                        continue
                    ch_name = ch.get("name") or ch.get("subject") or chid
                    by_id[chid] = {
                        "id": chid,
                        "name": str(ch_name),
                        "kind": "channel",
                        "participants_count": ch.get("subscribersCount"),
                    }
        except Exception:
            pass

    if not by_id and groups_error:
        if "noweb.store" in groups_error.lower():
            raise RuntimeError(
                "WhatsApp Groups & Communities require NOWEB sync. Go to Social channels, click 'Log out WhatsApp', then scan a fresh QR code once."
            )
        raise RuntimeError(f"Could not fetch WhatsApp groups/communities: {groups_error}")

    kind_order = {"community": 0, "group": 1, "channel": 2}
    return sorted(by_id.values(), key=lambda x: (kind_order.get(x["kind"], 3), x["name"].lower()))


def _waha_send_image(
    *,
    base_url: str,
    session_name: str,
    api_key: str | None,
    chat_id: str,
    image_bytes: bytes,
    caption: str,
    is_status: bool = False,
) -> str:
    headers = {**_waha_headers(api_key), "Content-Type": "application/json"}
    encoded = base64.b64encode(image_bytes).decode("ascii")
    file_obj = {"mimetype": "image/jpeg", "filename": "poster.jpg", "data": encoded}
    with httpx.Client(timeout=35) as client:
        if is_status:
            url = f"{base_url}/api/{session_name}/status/image"
            payload = {"caption": caption, "file": file_obj}
        else:
            url = f"{base_url}/api/sendImage"
            payload = {"session": session_name, "chatId": chat_id, "caption": caption, "file": file_obj}
        res = client.post(url, headers=headers, json=payload)
        if res.status_code >= 400:
            detail = res.text[:260]
            try:
                detail = res.json().get("message") or res.json().get("error") or detail
            except Exception:
                pass
            if "noweb.store" in str(detail).lower():
                raise RuntimeError(
                    "WhatsApp Status requires NOWEB sync enabled at QR pairing. Open Social channels → click 'Log out WhatsApp' → 'Start session & show QR' and scan once."
                )
            raise RuntimeError(f"WAHA send failed: {detail}")
        try:
            body = res.json()
            msg_id = body.get("id") or body.get("key", {}).get("id") or ""
            if isinstance(msg_id, dict):
                msg_id = msg_id.get("_serialized") or msg_id.get("id") or ""
            return str(msg_id)
        except Exception:
            return ""


def _send_cloud_image_message(
    *,
    phone_number_id: str,
    access_token: str,
    recipient_e164: str,
    image_bytes: bytes,
    caption: str,
) -> str:
    """Upload the 1080x1080 JPEG to Meta Media API and send an official WhatsApp image message."""
    base = f"https://graph.facebook.com/{settings.whatsapp_api_version}/{phone_number_id}"
    headers = {"Authorization": f"Bearer {access_token}"}
    with httpx.Client(timeout=30) as client:
        upload = client.post(
            f"{base}/media",
            headers=headers,
            data={"messaging_product": "whatsapp", "type": "image/jpeg"},
            files={"file": ("poster.jpg", image_bytes, "image/jpeg")},
        )
        if upload.status_code >= 400:
            detail = (
                upload.json().get("error", {}).get("message", upload.text[:200])
                if upload.headers.get("content-type", "").startswith("application/json")
                else upload.text[:200]
            )
            raise RuntimeError(f"WhatsApp media upload failed: {detail}")
        media_id = upload.json().get("id")
        if not media_id:
            raise RuntimeError("WhatsApp media upload returned no media id")

        to_digits = recipient_e164.lstrip("+")
        send = client.post(
            f"{base}/messages",
            headers={**headers, "Content-Type": "application/json"},
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to_digits,
                "type": "image",
                "image": {"id": media_id, "caption": caption},
            },
        )
        if send.status_code >= 400:
            detail = (
                send.json().get("error", {}).get("message", send.text[:200])
                if send.headers.get("content-type", "").startswith("application/json")
                else send.text[:200]
            )
            raise RuntimeError(f"WhatsApp send failed: {detail}")
        messages = send.json().get("messages") or []
        return str(messages[0].get("id")) if messages else ""


# --- Configuration & WAHA Session Endpoints ----------------------------------------


@router.get("/whatsapp/config")
def get_config(principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        resolved = _resolve_provider(s, principal.tenant_id)
    if resolved is None:
        return {
            "configured": False,
            "provider": "none",
            "source": "none",
            "phone_number_id": None,
            "business_account_id": None,
            "display_phone": None,
            "verified_name": None,
            "waha_base_url": None,
            "waha_session": "default",
            "waha_api_key_configured": False,
            "api_version": settings.whatsapp_api_version,
            "capabilities": {
                "direct_cloud_api": False,
                "waha_contacts": False,
                "waha_groups": False,
                "waha_status": False,
                "groups_communities_status": "manual_share_hub",
            },
        }
    is_waha = resolved.provider == "waha"
    return {
        "configured": True,
        "provider": resolved.provider,
        "source": resolved.source,
        "phone_number_id": resolved.phone_number_id,
        "business_account_id": resolved.business_account_id,
        "display_phone": resolved.display_phone,
        "verified_name": resolved.verified_name,
        "waha_base_url": resolved.waha_base_url,
        "waha_session": resolved.waha_session,
        "waha_api_key_configured": bool(resolved.waha_api_key),
        "api_version": settings.whatsapp_api_version,
        "capabilities": {
            "direct_cloud_api": not is_waha,
            "waha_contacts": is_waha,
            "waha_groups": is_waha,
            "waha_status": is_waha,
            "groups_communities_status": "waha_direct" if is_waha else "manual_share_hub",
        },
    }


@router.put("/whatsapp/config")
def save_config(body: WhatsAppConfigIn, principal: Principal = Depends(tenant_user)) -> dict:
    if principal.role != "owner":
        raise HTTPException(403, "Only the practice owner can configure WhatsApp settings")
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        cfg = s.scalar(select(WhatsAppConfig).where(WhatsAppConfig.doctor_id == doctor.id))
        if body.provider == "waha":
            secret_bytes = social.encrypt(body.waha_api_key.strip()) if (body.waha_api_key and body.waha_api_key.strip()) else None
            if cfg is None:
                cfg = WhatsAppConfig(
                    tenant_id=principal.tenant_id,
                    doctor_id=doctor.id,
                    provider="waha",
                    waha_base_url=body.waha_base_url.strip().rstrip("/"),
                    waha_session=(body.waha_session or "default").strip() or "default",
                    token_ciphertext=secret_bytes,
                    display_phone=(body.display_phone or "").strip() or None,
                    verified_name=(body.verified_name or "").strip() or "WAHA (self-hosted)",
                    status="connected",
                )
                s.add(cfg)
            else:
                cfg.provider = "waha"
                cfg.waha_base_url = body.waha_base_url.strip().rstrip("/")
                cfg.waha_session = (body.waha_session or "default").strip() or "default"
                cfg.display_phone = (body.display_phone or "").strip() or None
                cfg.verified_name = (body.verified_name or "").strip() or "WAHA (self-hosted)"
                if secret_bytes is not None:
                    cfg.token_ciphertext = secret_bytes
                cfg.status = "connected"
            audit(s, "whatsapp.config.saved", tenant_id=principal.tenant_id, user_id=principal.user_id,
                  detail={"provider": "waha", "session": cfg.waha_session})  # fmt: skip
        else:
            if cfg is None:
                if not body.access_token or not body.access_token.strip():
                    raise HTTPException(422, "An access token from Meta WhatsApp Business Cloud API is required")
                cfg = WhatsAppConfig(
                    tenant_id=principal.tenant_id,
                    doctor_id=doctor.id,
                    provider="cloud_api",
                    phone_number_id=body.phone_number_id.strip(),
                    business_account_id=(body.business_account_id or "").strip() or None,
                    token_ciphertext=social.encrypt(body.access_token.strip()),
                    display_phone=(body.display_phone or "").strip() or None,
                    verified_name=(body.verified_name or "").strip() or None,
                    status="connected",
                )
                s.add(cfg)
            else:
                cfg.provider = "cloud_api"
                cfg.phone_number_id = body.phone_number_id.strip()
                cfg.business_account_id = (body.business_account_id or "").strip() or None
                cfg.display_phone = (body.display_phone or "").strip() or None
                cfg.verified_name = (body.verified_name or "").strip() or None
                if body.access_token and body.access_token.strip():
                    cfg.token_ciphertext = social.encrypt(body.access_token.strip())
                elif not cfg.token_ciphertext:
                    raise HTTPException(422, "An access token from Meta WhatsApp Business Cloud API is required")
                cfg.status = "connected"
            audit(s, "whatsapp.config.saved", tenant_id=principal.tenant_id, user_id=principal.user_id,
                  detail={"provider": "cloud_api", "phone_number_id": cfg.phone_number_id})  # fmt: skip
    return get_config(principal)


@router.delete("/whatsapp/config", status_code=204)
def delete_config(principal: Principal = Depends(tenant_user)) -> None:
    if principal.role != "owner":
        raise HTTPException(403, "Only the practice owner can disconnect WhatsApp settings")
    with session_scope(principal.tenant_id) as s:
        cfg = s.scalar(select(WhatsAppConfig).where(WhatsAppConfig.tenant_id == principal.tenant_id))
        if cfg:
            s.delete(cfg)
            audit(s, "whatsapp.config.deleted", tenant_id=principal.tenant_id, user_id=principal.user_id)


def _require_waha(principal: Principal) -> ResolvedWhatsApp:
    with session_scope(principal.tenant_id) as s:
        resolved = _resolve_provider(s, principal.tenant_id)
    if resolved is None or resolved.provider != "waha" or not resolved.waha_base_url:
        raise HTTPException(409, "WAHA gateway is not configured for this workspace")
    return resolved


@router.get("/whatsapp/waha/status")
def waha_status(principal: Principal = Depends(tenant_user)) -> dict:
    w = _require_waha(principal)
    return _waha_get_status(w.waha_base_url, w.waha_session, w.waha_api_key)


@router.post("/whatsapp/waha/start")
def waha_start(
    body: WahaStartIn | None = Body(default=None),
    principal: Principal = Depends(tenant_user),
) -> dict:
    w = _require_waha(principal)
    try:
        return _waha_start_session(
            w.waha_base_url,
            w.waha_session,
            w.waha_api_key,
            reset=bool(body.reset if body else False),
        )
    except Exception as exc:
        raise HTTPException(502, str(exc)[:300]) from exc


@router.post("/whatsapp/waha/logout")
def waha_logout(principal: Principal = Depends(tenant_user)) -> dict:
    """Log out and unlink the active WhatsApp session on WAHA so another number can be paired."""
    w = _require_waha(principal)
    try:
        result = _waha_logout_session(w.waha_base_url, w.waha_session, w.waha_api_key)
    except Exception as exc:
        raise HTTPException(502, str(exc)[:300]) from exc
    with session_scope(principal.tenant_id) as s:
        audit(
            s,
            "whatsapp.waha.logout",
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            detail={"session": w.waha_session},
        )
    return result


@router.get("/whatsapp/waha/qr")
def waha_qr(principal: Principal = Depends(tenant_user)) -> Response:
    w = _require_waha(principal)
    try:
        png = _waha_fetch_qr(w.waha_base_url, w.waha_session, w.waha_api_key)
    except Exception as exc:
        raise HTTPException(502, str(exc)[:300]) from exc
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/whatsapp/waha/groups")
def waha_groups(principal: Principal = Depends(tenant_user)) -> list[dict]:
    w = _require_waha(principal)
    try:
        return _waha_list_groups(w.waha_base_url, w.waha_session, w.waha_api_key)
    except Exception as exc:
        raise HTTPException(502, str(exc)[:300]) from exc


# --- Send Post via Active WhatsApp Provider (WAHA or Meta Cloud API) ---------------


@router.post("/posts/{post_id}/whatsapp/send")
def send_post_via_whatsapp(
    post_id: uuid.UUID,
    body: WhatsAppSendIn,
    principal: Principal = Depends(tenant_user),
) -> dict:
    """Send an approved 1080x1080 poster + caption via WAHA (contact/group/status) or Meta Cloud API (1:1)."""
    with session_scope(principal.tenant_id) as s:
        post = s.get(ContentPost, post_id)
        if post is None:
            raise HTTPException(404, "Post not found")
        if post.status not in SHAREABLE_STATUSES:
            raise HTTPException(409, "Approve this post before sending it over WhatsApp")
        if body.language not in post.languages:
            raise HTTPException(422, "This post has no version in that language")

        resolved = _resolve_provider(s, principal.tenant_id)
        if resolved is None:
            raise HTTPException(
                503,
                "WhatsApp is not configured yet. Connect WAHA or Meta Cloud API in Social channels, or use the Share Hub.",
            )
        if resolved.provider == "cloud_api" and body.target_type != "contact":
            raise HTTPException(
                422,
                "Meta Cloud API only supports 1:1 contacts. Switch to WAHA or use the Share Hub for Groups and Status.",
            )

        version = s.get(ContentVersion, post.current_version_id)
        asset = s.scalar(
            select(GeneratedAsset)
            .where(
                GeneratedAsset.version_id == post.current_version_id,
                GeneratedAsset.kind == "slide",
                GeneratedAsset.language == body.language,
            )
            .order_by(GeneratedAsset.position)
            .limit(1)
        )
        if version is None or asset is None:
            raise HTTPException(409, "No rendered poster image found for that language")
        caption = _format_caption(version.content, body.language, body.caption_override)
        image_key = asset.storage_key
        version_id = post.current_version_id

    if resolved.provider == "waha":
        _check_waha_rate_limit(principal.tenant_id)

    image_bytes = storage.get(image_key)
    try:
        if resolved.provider == "waha":
            if body.target_type == "contact":
                chat_id = f"{body.recipient.lstrip('+')}@c.us"
                channel = "whatsapp_waha"
                target_label = body.recipient
                is_status = False
            elif body.target_type in ("group", "community"):
                chat_id = body.group_id
                channel = "whatsapp_waha_community" if body.target_type == "community" else "whatsapp_waha_group"
                target_label = body.group_name or body.group_id
                is_status = False
            else:
                chat_id = "status@broadcast"
                channel = "whatsapp_waha_status"
                target_label = "WhatsApp Status"
                is_status = True

            message_id = _waha_send_image(
                base_url=resolved.waha_base_url,
                session_name=resolved.waha_session,
                api_key=resolved.waha_api_key,
                chat_id=chat_id,
                image_bytes=image_bytes,
                caption=caption,
                is_status=is_status,
            )
        else:
            channel = "whatsapp_cloud_api"
            target_label = body.recipient
            message_id = _send_cloud_image_message(
                phone_number_id=resolved.phone_number_id,
                access_token=resolved.access_token,
                recipient_e164=body.recipient,
                image_bytes=image_bytes,
                caption=caption,
            )
        status, error = "sent", None
    except Exception as exc:
        if resolved.provider == "waha":
            channel = {
                "contact": "whatsapp_waha",
                "group": "whatsapp_waha_group",
                "community": "whatsapp_waha_community",
                "status": "whatsapp_waha_status",
            }[body.target_type]
            target_label = body.recipient or body.group_name or body.group_id or "WhatsApp Status"
        else:
            channel = "whatsapp_cloud_api"
            target_label = body.recipient
        message_id = None
        status, error = "failed", str(exc)[:400]

    with session_scope(principal.tenant_id) as s:
        entry = ShareLog(
            tenant_id=principal.tenant_id,
            post_id=post_id,
            version_id=version_id,
            user_id=principal.user_id,
            channel=channel,
            language=body.language,
            recipient=target_label,
            status=status,
            external_id=message_id,
            error=error,
        )
        s.add(entry)
        s.flush()
        audit(s, f"whatsapp.send.{status}", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"post_id": str(post_id), "channel": channel, "recipient": target_label, "message_id": message_id})  # fmt: skip
        result = {
            "id": entry.id,
            "channel": entry.channel,
            "language": entry.language,
            "recipient": entry.recipient,
            "status": entry.status,
            "external_id": entry.external_id,
            "error": entry.error,
            "created_at": entry.created_at,
        }
    if status == "failed":
        raise HTTPException(502, error or "WhatsApp delivery failed")
    return result


@router.post("/posts/{post_id}/share-log", status_code=201)
def record_share(post_id: uuid.UUID, body: ShareLogIn, principal: Principal = Depends(tenant_user)) -> dict:
    """Log a manual share (WhatsApp Web, mobile share sheet, or poster download)."""
    with session_scope(principal.tenant_id) as s:
        post = s.get(ContentPost, post_id)
        if post is None:
            raise HTTPException(404, "Post not found")
        entry = ShareLog(
            tenant_id=principal.tenant_id,
            post_id=post.id,
            version_id=post.current_version_id,
            user_id=principal.user_id,
            channel=body.channel,
            language=body.language,
            recipient=(body.recipient or "").strip() or None,
            status="shared_manually",
        )
        s.add(entry)
        s.flush()
        audit(s, "post.shared", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"post_id": str(post.id), "channel": body.channel, "language": body.language})  # fmt: skip
        return {
            "id": entry.id,
            "channel": entry.channel,
            "language": entry.language,
            "recipient": entry.recipient,
            "status": entry.status,
            "external_id": entry.external_id,
            "error": entry.error,
            "created_at": entry.created_at,
        }
