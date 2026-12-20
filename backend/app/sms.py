"""Outgoing SMS for mobile-number OTP verification.

Uses Twilio REST API when credentials are configured. In development without Twilio,
codes are logged and mirrored to the local SMTP inbox (Mailpit) if SMTP_HOST is set.
"""
import logging

import httpx
from fastapi import HTTPException

from app import mail
from app.config import settings

log = logging.getLogger(__name__)


def _send_whatsapp(phone: str, body: str) -> None:
    """Sends through the platform's own WhatsApp session in the WAHA gateway."""
    base = settings.waha_base_url.rstrip("/")
    session = settings.otp_whatsapp_session.strip()
    headers = {"X-Api-Key": settings.waha_api_key} if settings.waha_api_key else {}
    number = "".join(ch for ch in phone if ch.isdigit())
    try:
        with httpx.Client(timeout=20, headers=headers) as client:
            # Say so plainly when the number has no WhatsApp, instead of sending into the void.
            check = client.get(f"{base}/api/contacts/check-exists", params={"phone": number, "session": session})
            if check.status_code == 200 and check.json().get("numberExists") is False:
                raise HTTPException(422, "This number is not on WhatsApp. Use a number that has WhatsApp, or sign in by email.")
            sent = client.post(f"{base}/api/sendText", json={"session": session, "chatId": f"{number}@c.us", "text": body})
            sent.raise_for_status()
    except httpx.HTTPError as error:
        log.exception("WhatsApp verification code delivery failed for %s", phone)
        raise HTTPException(502, "Could not send the verification code on WhatsApp. Please try again shortly.") from error


def send(phone: str, body: str) -> None:
    if not settings.twilio_configured and settings.whatsapp_otp_configured:
        _send_whatsapp(phone, body)
        return
    if settings.twilio_configured:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json"
        try:
            response = httpx.post(
                url,
                data={"To": phone, "From": settings.twilio_from_number, "Body": body},
                auth=(settings.twilio_account_sid, settings.twilio_auth_token),
                timeout=15,
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            log.exception("Twilio SMS delivery failed for %s", phone)
            raise HTTPException(502, "Could not deliver SMS verification code. Please try again.") from error
        return

    if settings.env == "development":
        log.warning("DEVELOPMENT ONLY - SMS to %s: %s", phone, body)
        if settings.smtp_host:
            try:
                mail.send(
                    "sms-preview@doccontent-local.com",
                    f"SMS to {phone} (Local Preview)",
                    f"Recipient: {phone}\n\n{body}",
                )
            except Exception:
                log.debug("Could not mirror dev SMS preview to local SMTP", exc_info=True)
        return

    raise HTTPException(503, "SMS sign-in is not configured on this server yet.")
