"""Tests for the 3-layer trial anti-abuse protections:
1. Verified unique mobile OTP required before trial post #1 (1 lifetime trial per hashed phone).
2. Subtle trial poster watermark on trial plans (removed automatically on paid plans).
3. Max 2 free trials per IP / 30 days + duplicate-signal flags in /admin/users.
"""
import uuid
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import auth, design, pipeline, posts
from app.config import settings
from app.db import session_scope
from app.main import app
from app.models import Subscription, SubscriptionPlan


def _onboard_doctor(login, email: str):
    c = login(email)
    assert (
        c.put(
            "/api/v1/profile",
            json={
                "display_name": "Dr Test",
                "specialty_code": "pediatrics",
                "clinic_name": "Test Clinic",
                "languages": ["en"],
            },
        ).status_code
        == 200
    )
    return c


def test_phone_otp_required_for_trial_and_one_trial_per_phone(login, monkeypatch):
    monkeypatch.setattr(settings, "require_phone_for_trial", True)
    monkeypatch.setattr(posts, "enqueue", lambda *a, **kw: None)

    sent_sms: list[tuple[str, str]] = []
    monkeypatch.setattr(auth, "send_sms_code", lambda phone, code: sent_sms.append((phone, code)))

    c1 = _onboard_doctor(login, "dr.phonegate1@clinic.com")
    me_before = c1.get("/api/v1/auth/me").json()
    assert me_before["phone_verified"] is False and me_before["trial_phone_required"] is True

    # Creating a post before verifying phone is blocked with 403.
    topic = c1.post("/api/v1/topics", json={"title": "Childhood asthma triggers"}).json()
    blocked = c1.post("/api/v1/posts", json={"topic_id": topic["id"], "format": "single_image"})
    assert blocked.status_code == 403 and "mobile number" in blocked.json()["detail"].lower()

    # Link & verify mobile number via SMS OTP.
    req = c1.post("/api/v1/auth/phone/link/request", json={"phone": "03005551122"})
    assert req.status_code == 200 and req.json()["phone"] == "+923005551122"
    code = sent_sms[-1][1]
    ver = c1.post("/api/v1/auth/phone/link/verify", json={"phone": "03005551122", "code": code})
    assert ver.status_code == 200 and ver.json()["phone_verified"] is True and ver.json()["trial_phone_required"] is False

    # Now creating a trial post succeeds!
    created = c1.post("/api/v1/posts", json={"topic_id": topic["id"], "format": "single_image"})
    assert created.status_code == 202

    # A second email account trying to reuse the SAME phone number is rejected (409).
    c2 = _onboard_doctor(login, "dr.phonegate2@clinic.com")
    dup = c2.post("/api/v1/auth/phone/link/request", json={"phone": "+923005551122"})
    assert dup.status_code == 409


def test_ip_trial_cap_and_admin_abuse_flags(login, monkeypatch):
    monkeypatch.setattr(settings, "max_trials_per_ip_30d", 2)
    admin = login("admin@platform-ops.com")
    codes: dict[str, str] = {}
    monkeypatch.setattr(auth, "send_code", lambda email, code: codes.__setitem__(email, code))

    def signup_from_ip(email: str, ip: str):
        c = TestClient(app)
        hdrs = {"X-Forwarded-For": ip}
        assert c.post("/api/v1/auth/request-code", json={"email": email}, headers=hdrs).status_code == 204
        return c.post("/api/v1/auth/verify", json={"email": email, "code": codes[email]}, headers=hdrs)

    # First 2 free trials from the same IP succeed.
    assert signup_from_ip("doc.ip1@gmail.com", "203.0.113.77").status_code == 200
    assert signup_from_ip("doc.ip2@gmail.com", "203.0.113.77").status_code == 200

    # 3rd free trial from the same IP within 30 days is blocked with 429.
    third = signup_from_ip("doc.ip3@gmail.com", "203.0.113.77")
    assert third.status_code == 429 and "limit reached" in third.json()["detail"].lower()

    # Admin portal /users?tier=flagged surfaces Shared IP + Phone unverified flags.
    flagged = admin.get("/api/v1/admin/users?tier=flagged").json()["items"]
    by_email = {u["email"]: u for u in flagged}
    assert "doc.ip1@gmail.com" in by_email and "doc.ip2@gmail.com" in by_email
    assert any("Shared IP (2 accounts)" in f for f in by_email["doc.ip1@gmail.com"]["abuse_flags"])
    assert "Phone unverified" in by_email["doc.ip1@gmail.com"]["abuse_flags"]


def test_trial_watermark_applied_only_on_trial_plans(login, monkeypatch):
    monkeypatch.setattr(settings, "watermark_trial_posters", True)
    monkeypatch.setattr(posts, "enqueue", lambda *a, **kw: None)
    c = _onboard_doctor(login, "dr.watermark@clinic.com")
    t1 = c.post("/api/v1/topics", json={"title": "Hydration for kids"}).json()
    p1 = c.post("/api/v1/posts", json={"topic_id": t1["id"], "format": "single_image"}).json()

    me = c.get("/api/v1/auth/me").json()
    tenant_id = uuid.UUID(me["tenant_id"])

    # Trial plan -> _claim sets trial_watermark=True
    job_trial = pipeline._claim(uuid.UUID(p1["id"]), tenant_id, ("topic_submitted",))
    assert job_trial is not None and job_trial.brand.trial_watermark is True

    # Template renders watermark only when trial_watermark=True
    tpl = design._templates.get_template("slide.html.j2")
    common = dict(
        title="Test", intro="Intro", points=["P1"], guidance=["G1"], warnings=["W1"], cta="Remember",
        labels=design.HEADINGS["en"], lang="en", rtl=False, width=1080, height=1080,
        brand=job_trial.brand, heading_font="Plus Jakarta Sans", body_font="Plus Jakarta Sans",
        fonts_url="", urdu_font_url="", illustration=None, logo=None, photo=None,
        doctor_name="Dr Test", credentials="MBBS", clinic="Clinic", disclaimer="Disclaimer",
    )
    html_trial = tpl.render(**common, trial_watermark=True)
    html_paid = tpl.render(**common, trial_watermark=False)
    assert "PROLUME TRIAL PREVIEW" in html_trial
    assert "PROLUME TRIAL PREVIEW" not in html_paid

    # Upgrade to paid plan -> _claim sets trial_watermark=False
    with session_scope(bypass=True) as s:
        pro = s.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == "professional"))
        sub = s.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
        sub.plan_id, sub.status = pro.id, "active"

    job_paid = pipeline._claim(uuid.UUID(p1["id"]), tenant_id, ("topic_submitted",))
    assert job_paid is not None and job_paid.brand.trial_watermark is False
