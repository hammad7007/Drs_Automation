"""Tests for Mobile Number OTP authentication, Google OAuth 2.0, SMS production guard, and doctor portrait upload."""
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import auth, notify
from app.config import settings
from app.db import session_scope
from app.main import app

TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture
def sms_codes(monkeypatch):
    """Captures SMS verification codes instead of sending real SMS."""
    sent: dict[str, str] = {}
    monkeypatch.setattr("app.auth.send_sms_code", lambda phone, code: sent.__setitem__(phone, code))
    return sent


def test_phone_normalization():
    assert auth.normalize_phone("0300 1234567") == "+923001234567"
    assert auth.normalize_phone("+92 300-123-4567") == "+923001234567"
    assert auth.normalize_phone("923001234567") == "+923001234567"
    assert auth.normalize_phone("0044 7700 900123") == "+447700900123"
    assert auth.normalize_phone("+1 (415) 555-0199") == "+14155550199"
    with pytest.raises(ValueError):
        auth.normalize_phone("123")
    with pytest.raises(ValueError):
        auth.normalize_phone("not-a-phone")


def test_mobile_otp_full_flow_creates_trial_account_and_reuses_it(sms_codes):
    client = TestClient(app)
    res = client.post("/api/v1/auth/request-phone-code", json={"phone": "0300 1234567"})
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["phone"] == "+923001234567"
    assert payload["cooldown_seconds"] == auth.SMS_COOLDOWN_SECONDS
    code = sms_codes["+923001234567"]
    assert len(code) == 6 and code.isdigit()

    # Immediate resend is blocked by cooldown
    again = client.post("/api/v1/auth/request-phone-code", json={"phone": "+923001234567"})
    assert again.status_code == 429

    # Wrong code fails
    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/api/v1/auth/verify-phone", json={"phone": "03001234567", "code": wrong}).status_code == 401

    # Correct code authenticates and creates tenant + 30-day trial
    ok = client.post("/api/v1/auth/verify-phone", json={"phone": "03001234567", "code": code})
    assert ok.status_code == 200, ok.text
    me = client.get("/api/v1/auth/me").json()
    assert me["email"] is None
    assert me["phone"] == "+923001234567"
    assert me["role"] == "owner"
    assert me["subscription"]["plan"] == "trial"
    assert me["subscription"]["status"] == "trialing"

    # Code cannot be reused
    assert client.post("/api/v1/auth/verify-phone", json={"phone": "+923001234567", "code": code}).status_code == 401

    # Phone-only user can complete profile and trigger notification delivery safely without email
    assert client.put("/api/v1/profile", json={"display_name": "Dr SMS", "specialty_code": "pediatrics"}).status_code == 200
    with session_scope(me["tenant_id"]) as s:
        notify.notify(s, me["tenant_id"], me["id"], "draft_ready", "Your poster is ready.")
    notify.deliver(me["tenant_id"])  # must not crash when user.email is None

    # Logout ends session
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_mobile_otp_locks_after_five_wrong_attempts(sms_codes):
    client = TestClient(app)
    assert client.post("/api/v1/auth/request-phone-code", json={"phone": "+923111112222"}).status_code == 200
    code = sms_codes["+923111112222"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert client.post("/api/v1/auth/verify-phone", json={"phone": "+923111112222", "code": wrong}).status_code == 401
    # Even the real code is rejected once locked
    assert client.post("/api/v1/auth/verify-phone", json={"phone": "+923111112222", "code": code}).status_code == 401


def test_mobile_otp_refuses_simulation_in_production_without_twilio(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    monkeypatch.setattr(settings, "twilio_from_number", "")
    client = TestClient(app)
    res = client.post("/api/v1/auth/request-phone-code", json={"phone": "+923009998877"})
    assert res.status_code == 503


def test_google_oauth_flow_creates_links_and_validates_state(monkeypatch, login):
    monkeypatch.setattr(settings, "google_client_id", "google-test-id")
    monkeypatch.setattr(settings, "google_client_secret", "google-test-secret")

    client = TestClient(app)
    providers = client.get("/api/v1/auth/providers").json()
    assert providers["google"] is True
    assert providers["email"] is True
    assert providers["phone"] is True

    # Start OAuth sets state cookie and redirects to Google
    start = client.get("/api/v1/auth/google/start", follow_redirects=False)
    assert start.status_code == 302
    location = urlparse(start.headers["location"])
    assert location.netloc == "accounts.google.com"
    state = parse_qs(location.query)["state"][0]

    # Forged state is rejected (tested on a separate client so it does not clear the valid client's cookie)
    bad = TestClient(app).get("/api/v1/auth/google/callback?code=abc&state=forged", follow_redirects=False)
    assert bad.status_code == 303
    assert "error=google_expired" in bad.headers["location"]

    # Valid Google exchange creates new doctor account & sets session cookie
    monkeypatch.setattr(
        auth,
        "_google_exchange",
        lambda code: {
            "sub": "google-sub-1001",
            "email": "dr.google@clinic.pk",
            "email_verified": True,
            "name": "Dr Google",
        },
    )
    cb = client.get(f"/api/v1/auth/google/callback?code=valid-code&state={state}", follow_redirects=False)
    assert cb.status_code == 303
    assert cb.headers["location"].endswith("/dashboard")
    me = client.get("/api/v1/auth/me").json()
    assert me["email"] == "dr.google@clinic.pk"
    assert me["role"] == "owner"
    assert me["subscription"]["status"] == "trialing"

    # Existing email account gets linked seamlessly to Google sub
    existing_email = "dr.existing@clinic.pk"
    existing_client = login(existing_email)
    existing_tenant = existing_client.get("/api/v1/auth/me").json()["tenant_id"]

    fresh = TestClient(app)
    start2 = fresh.get("/api/v1/auth/google/start", follow_redirects=False)
    state2 = parse_qs(urlparse(start2.headers["location"]).query)["state"][0]
    monkeypatch.setattr(
        auth,
        "_google_exchange",
        lambda code: {
            "sub": "google-sub-existing",
            "email": existing_email,
            "email_verified": True,
            "name": "Dr Existing",
        },
    )
    cb2 = fresh.get(f"/api/v1/auth/google/callback?code=ok2&state={state2}", follow_redirects=False)
    assert cb2.status_code == 303
    assert fresh.get("/api/v1/auth/me").json()["tenant_id"] == existing_tenant


def test_doctor_portrait_photo_upload(login):
    doctor = login("dr.portrait@clinic.pk")
    assert doctor.put("/api/v1/profile", json={"display_name": "Dr Portrait"}).status_code == 200
    res = doctor.post("/api/v1/branding/photo", files={"file": ("portrait.png", TINY_PNG, "image/png")})
    assert res.status_code == 200, res.text
    assert res.json()["photo_url"] is not None
