"""Comprehensive tests for Trial limits, Anti-abuse, Complete Admin Portal + RBAC,
AI cost optimization (model routing + research cache), Progress tracking, and WhatsApp Cloud API.
"""
import json
from datetime import date, timedelta

import pytest
from conftest import owner_engine
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_phase3 import ai, doctor, make_post  # noqa: F401
from test_phase4 import reviser  # noqa: F401

from app import whatsapp
from app.config import settings
from app.db import session_scope
from app.main import app
from app.models import ResearchCache, User


@pytest.fixture(autouse=True)
def restore_plans():
    """Put shared subscription_plans rows back after each test."""
    with owner_engine.begin() as connection:
        saved = connection.exec_driver_sql("SELECT code, name, limits, prices, trial_days, active FROM subscription_plans").all()
    yield
    with owner_engine.begin() as connection:
        connection.exec_driver_sql("DELETE FROM subscription_plans WHERE code <> ALL(%s)", ([row[0] for row in saved],))
        for code, name, limits, prices, trial_days, active in saved:
            connection.exec_driver_sql(
                "UPDATE subscription_plans SET name = %s, limits = %s::jsonb, prices = %s::jsonb, trial_days = %s, active = %s "
                "WHERE code = %s",
                (name, json.dumps(limits), json.dumps(prices), trial_days, active, code),
            )

PRO = {
    "name": "Professional",
    "active": True,
    "trial_days": 0,
    "prices": {"currency": "PKR", "monthly": 5000, "annual": 50000},
    "limits": {"posts_per_month": 30, "revisions_per_post": 5, "social_accounts": 4, "formats": ["single_image"]},
}


@pytest.fixture
def admin(login):
    return login("admin@platform-ops.com")


# --- 1. Trial limits, failed-post credit protection, upgrade, anti-abuse -----------


def test_trial_allows_exactly_5_posts_and_blocks_6th_until_upgrade(doctor, admin, ai):  # noqa: F811
    client = doctor("dr.trial5@clinic.com")
    me = client.get("/api/v1/auth/me").json()
    assert me["subscription"]["is_trial"] is True
    assert me["subscription"]["posts_limit"] == 5
    assert me["subscription"]["posts_remaining"] == 5
    assert me["subscription"]["revisions_per_post"] == 2

    # Generate 5 unique posts on trial
    titles = [
        "Childhood fever home care",
        "Vitamin D deficiency in kids",
        "Managing seasonal allergies",
        "Safe newborn sleep practices",
        "Dental hygiene for toddlers",
    ]
    for title in titles:
        p = make_post(client, title=title)
        assert p["status"] == "awaiting_approval"

    sub = client.get("/api/v1/subscription").json()
    assert (sub["posts_used"], sub["posts_limit"], sub["posts_remaining"], sub["limit_reached"]) == (5, 5, 0, True)

    # 6th post is strictly blocked on the backend with 402
    sixth_topic = client.post("/api/v1/topics", json={"title": "Hydration during summer heat"}).json()
    blocked = client.post("/api/v1/posts", json={"topic_id": sixth_topic["id"]})
    assert blocked.status_code == 402 and "Trial post limit" in blocked.json()["detail"]

    # Trial limit does NOT reset across calendar months (backdate created_at by 45 days)
    with owner_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE content_posts SET created_at = created_at - interval '45 days'")
    still_blocked = client.post("/api/v1/posts", json={"topic_id": sixth_topic["id"]})
    assert still_blocked.status_code == 402

    # Admin upgrades doctor to paid plan -> 6th post immediately succeeds
    admin.put("/api/v1/admin/plans/professional", json=PRO)
    tenant_id = me["tenant_id"]
    up = admin.post(
        f"/api/v1/admin/subscriptions/{tenant_id}/manage",
        json={"action": "change_plan", "plan_code": "professional", "cycle": "monthly"},
    )
    assert up.status_code == 200 and up.json()["status"] == "active"

    now_ok = client.post("/api/v1/posts", json={"topic_id": sixth_topic["id"]})
    assert now_ok.status_code == 202


def test_failed_post_and_failed_revision_do_not_consume_quota(doctor, ai, reviser):  # noqa: F811
    client = doctor("dr.failcredit@clinic.com")

    # Failed post does not reduce trial post quota
    ai.fail = True
    failed = make_post(client, title="Post that fails mid-pipeline")
    assert failed["status"] == "failed"
    sub = client.get("/api/v1/subscription").json()
    assert (sub["posts_used"], sub["posts_remaining"]) == (0, 5)

    # Retrying succeeds and consumes 1 slot
    ai.fail = False
    retried = client.post(f"/api/v1/posts/{failed['id']}/retry")
    assert retried.status_code == 202
    sub2 = client.get("/api/v1/subscription").json()
    assert (sub2["posts_used"], sub2["posts_remaining"]) == (1, 4)

    # Failed revision does NOT consume one of the 2 trial revisions
    reviser.fail = True
    client.post(f"/api/v1/posts/{failed['id']}/feedback", json={"text": "Make it shorter"})
    detail_after_fail = client.get(f"/api/v1/posts/{failed['id']}").json()
    assert detail_after_fail["revisions_used"] == 0 and detail_after_fail["revisions_remaining"] == 2

    # Two successful revisions consume both credits, 3rd is blocked (429)
    reviser.fail = False
    assert client.post(f"/api/v1/posts/{failed['id']}/feedback", json={"text": "Use simpler words"}).status_code == 202
    assert client.post(f"/api/v1/posts/{failed['id']}/feedback", json={"text": "Add a parent tip"}).status_code == 202
    detail_after_two = client.get(f"/api/v1/posts/{failed['id']}").json()
    assert detail_after_two["revisions_used"] == 2 and detail_after_two["revisions_remaining"] == 0
    assert client.post(f"/api/v1/posts/{failed['id']}/feedback", json={"text": "One more tweak"}).status_code == 429


def test_anti_abuse_blocks_disposable_and_duplicate_gmail_alias_trials(codes):
    c1 = TestClient(app)
    # Disposable email blocked on code request
    bad = c1.post("/api/v1/auth/request-code", json={"email": "doc@mailinator.com"})
    assert bad.status_code == 422

    # First Gmail signup succeeds
    assert c1.post("/api/v1/auth/request-code", json={"email": "dr.sara@gmail.com"}).status_code == 204
    assert c1.post("/api/v1/auth/verify", json={"email": "dr.sara@gmail.com", "code": codes["dr.sara@gmail.com"]}).status_code == 200

    # Second signup using Gmail +alias or dot variation maps to same canonical_email -> 409
    c2 = TestClient(app)
    alias = "drsara+trial2@gmail.com"
    assert c2.post("/api/v1/auth/request-code", json={"email": alias}).status_code == 204
    dup = c2.post("/api/v1/auth/verify", json={"email": alias, "code": codes[alias]})
    assert dup.status_code == 409 and "already exists" in dup.json()["detail"]


# --- 2. AI Cost Optimization (Model Routing + Research Cache + Progress) -----------


def test_model_routing_and_research_cache_and_progress(doctor, ai, reviser):  # noqa: F811
    a = doctor("dr.route.a@clinic.com", languages=["en", "ur"])
    b = doctor("dr.route.b@clinic.com", languages=["en"])

    post_a = make_post(a, title="Childhood asthma triggers")
    detail_a = a.get(f"/api/v1/posts/{post_a['id']}").json()
    assert detail_a["progress_stage"] == "ready"
    assert detail_a["generation_ms"] is not None

    # Verify cost-optimized model routing: content uses flagship; research, translate & safety use fast model
    called = dict(ai.models)
    assert called["research"] == settings.openai_fast_model
    assert called["content"] == settings.openai_model
    assert called["translate"] == settings.openai_fast_model
    assert called["safety"] == settings.openai_fast_model

    # Revision also uses fast model
    assert a.post(f"/api/v1/posts/{post_a['id']}/feedback", json={"text": "Make it warmer"}).status_code == 202
    assert reviser.last_model == settings.openai_fast_model

    # Second doctor researching the exact same public health topic hits verified research_cache (no research LLM call!)
    ai.models.clear()
    post_b = make_post(b, title="Childhood asthma triggers")
    assert post_b["status"] == "awaiting_approval"
    assert "research" not in {step for step, _ in ai.models}
    assert "content" in {step for step, _ in ai.models}
    with session_scope(bypass=True) as s:
        cache = s.scalar(select(ResearchCache))
        assert cache is not None and cache.hit_count == 1


# --- 3. Complete Admin Portal, RBAC & CSV Exports ----------------------------------


def test_admin_portal_rbac_users_usage_subscriptions_and_csv(doctor, admin, login, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "platform_admin_emails", "admin@platform-ops.com,ops@platform-ops.com,mgr@platform-ops.com")
    monkeypatch.setattr(settings, "platform_admin_roles", "ops@platform-ops.com:support_ops,mgr@platform-ops.com:admin")
    monkeypatch.setattr(settings, "ai_prices", '{"fake-model": [2, 10], "fake-image": [8, 30], "web_search": 0.01}')

    doc = doctor("dr.analytics@clinic.com", display_name="Dr. Ayesha Khan")
    make_post(doc, title="Preventing dengue fever")
    doc_me = doc.get("/api/v1/auth/me").json()

    ops = login("ops@platform-ops.com")
    mgr = login("mgr@platform-ops.com")
    assert ops.get("/api/v1/auth/me").json()["admin_role"] == "support_ops"
    assert mgr.get("/api/v1/auth/me").json()["admin_role"] == "admin"

    # RBAC: support_ops can read everything, cannot mutate
    assert ops.get("/api/v1/admin/metrics").status_code == 200
    assert ops.get("/api/v1/admin/users").status_code == 200
    assert ops.get("/api/v1/admin/subscriptions").status_code == 200
    assert ops.get("/api/v1/admin/usage?period=weekly&days=30").status_code == 200
    assert ops.post(f"/api/v1/admin/users/{doc_me['id']}/status", json={"action": "suspend"}).status_code == 403
    assert ops.put("/api/v1/admin/plans/professional", json=PRO).status_code == 403

    # RBAC: admin can manage users & subscriptions, but cannot edit plans or change admin roles
    assert mgr.put("/api/v1/admin/plans/professional", json=PRO).status_code == 403
    assert admin.put("/api/v1/admin/plans/professional", json=PRO).status_code == 200

    # User list & detail show exact tokens, cost, and post history
    users = admin.get("/api/v1/admin/users?tier=trial").json()
    assert users["total"] == 1
    u = users["items"][0]
    assert u["display_name"] == "Dr. Ayesha Khan"
    assert u["posts_generated"] == 1 and u["total_tokens"] == 460 and u["estimated_cost_usd"] > 0

    detail = admin.get(f"/api/v1/admin/users/{doc_me['id']}").json()
    assert len(detail["posts"]) == 1 and detail["posts"][0]["total_tokens"] == 460

    # Subscription management: admin upgrades & extends, history is recorded
    ext = mgr.post(
        f"/api/v1/admin/subscriptions/{doc_me['tenant_id']}/manage",
        json={"action": "change_plan", "plan_code": "professional", "cycle": "monthly", "note": "VIP clinic"},
    )
    assert ext.status_code == 200
    hist = ops.get(f"/api/v1/admin/subscriptions/{doc_me['tenant_id']}/history").json()
    assert any(e["event"] == "admin_plan_changed" for e in hist["events"])

    # Suspend & reactivate user
    assert mgr.post(f"/api/v1/admin/users/{doc_me['id']}/status", json={"action": "suspend"}).status_code == 200
    assert doc.get("/api/v1/auth/me").status_code == 401
    assert mgr.post(f"/api/v1/admin/users/{doc_me['id']}/status", json={"action": "activate"}).status_code == 200

    # CSV exports work for all 4 report types
    for kind in ("users", "usage", "subscriptions", "invoices"):
        csv_res = ops.get(f"/api/v1/admin/export/{kind}")
        assert csv_res.status_code == 200 and "text/csv" in csv_res.headers["content-type"]


# --- 4. WhatsApp Official Cloud API + Safe Share Hub + Duplicate Post --------------


def test_whatsapp_cloud_api_share_hub_and_duplicate_post(doctor, ai, monkeypatch):  # noqa: F811
    client = doctor("dr.wa@clinic.com")
    post = make_post(client, title="Vaccination schedule for infants")

    # Unapproved post cannot be sent via WhatsApp Cloud API
    assert client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={"recipient": "03001234567", "language": "en"},
    ).status_code == 409

    # Approve post -> 503 when neither clinic nor platform Cloud API is configured
    assert client.post(f"/api/v1/posts/{post['id']}/approve").status_code == 200
    assert client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={"recipient": "03001234567", "language": "en"},
    ).status_code == 503

    # Configure encrypted clinic WhatsApp Cloud API credentials
    saved = client.put(
        "/api/v1/whatsapp/config",
        json={
            "phone_number_id": "10987654321",
            "business_account_id": "9988776655",
            "access_token": "EAAG-secret-test-token",
            "display_phone": "+92 300 9998877",
            "verified_name": "Healthy Kids Clinic",
        },
    )
    assert saved.status_code == 200 and saved.json()["configured"] is True and "EAAG-secret" not in saved.text

    # Mock Graph API delivery & verify send + share_logs tracking
    sent_calls = []
    monkeypatch.setattr(
        whatsapp,
        "_send_cloud_image_message",
        lambda **kw: (sent_calls.append(kw), "wamid.HBgM923001234567")[1],
    )
    send_res = client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={"recipient": "03001234567", "language": "en"},
    )
    assert send_res.status_code == 200 and send_res.json()["status"] == "sent"
    assert sent_calls[0]["recipient_e164"] == "+923001234567" and sent_calls[0]["phone_number_id"] == "10987654321"

    # Manual share hub log for WhatsApp Groups / Status
    log_res = client.post(
        f"/api/v1/posts/{post['id']}/share-log",
        json={"channel": "whatsapp_share_kit", "language": "en"},
    )
    assert log_res.status_code == 201

    detail = client.get(f"/api/v1/posts/{post['id']}").json()
    assert len(detail["share_logs"]) == 2

    # Post search, status filter, and duplicate-as-topic
    assert len(client.get("/api/v1/posts?q=vaccination&status=approved").json()) == 1
    assert len(client.get("/api/v1/posts?q=nonexistent").json()) == 0
    dup = client.post(f"/api/v1/posts/{post['id']}/duplicate")
    assert dup.status_code == 201 and dup.json()["status"] == "accepted"


def test_waha_gateway_contacts_groups_status_and_qr(doctor, admin, ai, monkeypatch):  # noqa: F811
    client = doctor("dr.waha@clinic.com")
    post = make_post(client, title="Hydration tips for summer")
    assert client.post(f"/api/v1/posts/{post['id']}/approve").status_code == 200

    # Save clinic WAHA gateway configuration
    cfg = client.put(
        "/api/v1/whatsapp/config",
        json={
            "provider": "waha",
            "waha_base_url": "http://waha:3000",
            "waha_session": "default",
            "waha_api_key": "secret-waha-key",
        },
    )
    assert cfg.status_code == 200
    body = cfg.json()
    assert body["provider"] == "waha" and body["waha_base_url"] == "http://waha:3000"
    assert body["waha_api_key_configured"] is True and "secret-waha-key" not in cfg.text

    # Mock WAHA status, QR, groups/communities, logout, and sendImage calls
    monkeypatch.setattr(
        whatsapp,
        "_waha_get_status",
        lambda base, sess, key: {
            "reachable": True,
            "status": "WORKING",
            "session": sess,
            "me": {"id": "923001112233@c.us"},
            "noweb_store_enabled": True,
        },
    )
    monkeypatch.setattr(whatsapp, "_waha_fetch_qr", lambda base, sess, key: b"\x89PNG\r\n\x1a\nfakeqr")
    monkeypatch.setattr(
        whatsapp,
        "_waha_list_groups",
        lambda base, sess, key: [
            {"id": "120363002@g.us", "name": "Clinic Parents Community", "kind": "community", "participants_count": 120},
            {"id": "120363001@g.us", "name": "Parents Health Group", "kind": "group", "participants_count": 42},
        ],
    )
    logout_calls = []
    monkeypatch.setattr(
        whatsapp,
        "_waha_logout_session",
        lambda base, sess, key: (
            logout_calls.append(sess),
            {"reachable": True, "status": "STOPPED", "session": sess, "me": None, "noweb_store_enabled": True},
        )[1],
    )
    sent = []
    monkeypatch.setattr(
        whatsapp,
        "_waha_send_image",
        lambda **kw: (sent.append(kw), f"waha-msg-{len(sent)}")[1],
    )

    assert client.get("/api/v1/whatsapp/waha/status").json()["status"] == "WORKING"
    qr = client.get("/api/v1/whatsapp/waha/qr")
    assert qr.status_code == 200 and qr.headers["content-type"] == "image/png"
    groups = client.get("/api/v1/whatsapp/waha/groups").json()
    assert groups[0]["kind"] == "community" and groups[1]["id"] == "120363001@g.us"

    # 1. Send to 1:1 contact (Pakistani 03xx normalized -> 923xx@c.us)
    r1 = client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={"target_type": "contact", "recipient": "03001234567", "language": "en"},
    )
    assert r1.status_code == 200 and r1.json()["channel"] == "whatsapp_waha"
    assert sent[0]["chat_id"] == "923001234567@c.us" and sent[0]["is_status"] is False

    # 2. Send to WhatsApp Group
    r2 = client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={"target_type": "group", "group_id": "120363001@g.us", "group_name": "Parents Health Group", "language": "en"},
    )
    assert r2.status_code == 200 and r2.json()["channel"] == "whatsapp_waha_group"
    assert sent[1]["chat_id"] == "120363001@g.us" and sent[1]["is_status"] is False

    # 3. Send to WhatsApp Community
    r2b = client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={
            "target_type": "community",
            "group_id": "120363002@g.us",
            "group_name": "Clinic Parents Community",
            "language": "en",
        },
    )
    assert r2b.status_code == 200 and r2b.json()["channel"] == "whatsapp_waha_community"
    assert sent[2]["chat_id"] == "120363002@g.us" and sent[2]["is_status"] is False

    # 4. Post to WhatsApp Status
    r3 = client.post(
        f"/api/v1/posts/{post['id']}/whatsapp/send",
        json={"target_type": "status", "language": "en"},
    )
    assert r3.status_code == 200 and r3.json()["channel"] == "whatsapp_waha_status"
    assert sent[3]["is_status"] is True

    # 5. Multi-platform social share logs (LinkedIn, X, Telegram, Facebook, Instagram, Native)
    for ch in ("linkedin_share", "x_share", "telegram_share", "facebook_share", "instagram_share", "native_share"):
        res = client.post(f"/api/v1/posts/{post['id']}/share-log", json={"channel": ch, "language": "en"})
        assert res.status_code == 201 and res.json()["channel"] == ch

    # 6. WAHA Logout cleanly unlinks session
    lo = client.post("/api/v1/whatsapp/waha/logout")
    assert lo.status_code == 200 and lo.json()["status"] == "STOPPED" and logout_calls == ["default"]

    # Share logs record all WAHA + other social platform deliveries
    detail = client.get(f"/api/v1/posts/{post['id']}").json()
    assert {
        "whatsapp_waha",
        "whatsapp_waha_group",
        "whatsapp_waha_community",
        "whatsapp_waha_status",
        "linkedin_share",
        "x_share",
        "telegram_share",
        "facebook_share",
        "instagram_share",
        "native_share",
    }.issubset({s["channel"] for s in detail["share_logs"]})

    # Admin health shows WAHA gateway status when platform WAHA is configured
    monkeypatch.setattr(settings, "waha_base_url", "http://waha:3000")
    monkeypatch.setattr(settings, "whatsapp_provider", "waha")
    health = admin.get("/api/v1/admin/health").json()
    assert "WAHA" in health["whatsapp_provider"] and "WORKING" in health["whatsapp_provider"]
