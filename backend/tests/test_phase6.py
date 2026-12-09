import json
from datetime import date, timedelta

import pytest
import redis
from conftest import owner_engine
from fastapi.testclient import TestClient
from test_phase3 import ai, doctor, make_post  # noqa: F401  (fixtures and helpers)

from app import worker
from app.config import settings
from app.main import app

A, B, ADMIN = "dr.a@clinic-a.com", "dr.b@clinic-b.com", "admin@platform-ops.com"
PRO = {"name": "Professional", "limits": {"posts_per_month": 30, "social_accounts": 3},
       "prices": {"currency": "PKR", "monthly": 5000, "annual": 50000}, "active": True}  # fmt: skip


@pytest.fixture(autouse=True)
def restore_plans():
    """Plans are shared configuration, not tenant data: put them back after each test."""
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


@pytest.fixture
def admin(login):
    return login(ADMIN)


def set_period_end(days_from_today: int):
    with owner_engine.begin() as connection:
        connection.exec_driver_sql("UPDATE subscriptions SET period_end = current_date + %s::int", (days_from_today,))


# --- plans and bank-transfer billing ----------------------------------------------


def test_plans_are_configured_by_the_admin_not_code(doctor, admin):  # noqa: F811
    client = doctor()
    initial = client.get("/api/v1/subscription").json()["plans"]
    assert [p["code"] for p in initial] == ["starter", "professional", "premium", "clinic"]

    # A plan cannot be switched on without a price.
    unpriced = {**PRO, "prices": {}}
    assert admin.put("/api/v1/admin/plans/professional", json=unpriced).status_code == 422
    assert admin.put("/api/v1/admin/plans/professional", json={**PRO, "prices": {"monthly": -1}}).status_code == 422
    assert admin.put("/api/v1/admin/plans/professional", json=PRO).status_code == 200

    offered = {p["code"]: (float(p["monthly"]), float(p["annual"]), p["currency"]) for p in client.get("/api/v1/subscription").json()["plans"]}
    assert offered["professional"] == (5000.0, 50000.0, "PKR")
    assert client.put("/api/v1/admin/plans/professional", json=PRO).status_code == 403  # doctors cannot


def test_bank_transfer_flow_activates_the_plan(doctor, admin):  # noqa: F811
    client = doctor()
    admin.put("/api/v1/admin/plans/professional", json=PRO)
    before = client.get("/api/v1/subscription").json()
    assert (before["plan"]["code"], before["status"], before["posts_limit"]) == ("trial", "trialing", 5)

    invoice = client.post("/api/v1/subscription/request", json={"plan_code": "professional", "cycle": "monthly"})
    assert invoice.status_code == 201
    invoice = invoice.json()
    assert float(invoice["amount"]) == 5000 and invoice["currency"] == "PKR" and invoice["status"] == "issued"
    assert invoice["bank_details"] == "Test Bank, Account 0001" and invoice["payment_reference"] == invoice["number"]
    # Nothing changes until the money is recorded.
    assert client.get("/api/v1/subscription").json()["plan"]["code"] == "trial"

    waiting = admin.get("/api/v1/admin/invoices?status=issued").json()
    assert [(i["number"], i["tenant"]) for i in waiting] == [(invoice["number"], A)]
    pay = f"/api/v1/admin/invoices/{invoice['id']}/pay"
    today = str(date.today())
    assert admin.post(pay, json={"amount": 4000, "received_on": today}).status_code == 422  # short payment
    assert client.post(pay, json={"amount": 5000, "received_on": today}).status_code == 403  # doctors cannot
    paid = admin.post(pay, json={"amount": 5000, "reference": "TXN-778", "received_on": today})
    assert paid.status_code == 200 and paid.json()["plan_active_until"] == str(date.today() + timedelta(days=30))
    assert admin.post(pay, json={"amount": 5000, "received_on": today}).status_code == 409  # cannot pay twice

    after = client.get("/api/v1/subscription").json()
    assert (after["plan"]["code"], after["status"], after["cycle"], after["posts_limit"]) == ("professional", "active", "monthly", 30)
    assert after["invoices"][0]["status"] == "paid"
    assert "payment_received" in {n["kind"] for n in client.get("/api/v1/notifications").json()["items"]}
    assert admin.get("/api/v1/admin/metrics").json()["monthly_recurring_revenue"] == {"PKR": 5000.0}


def test_renewal_extends_and_a_new_request_replaces_the_open_invoice(doctor, admin):  # noqa: F811
    client = doctor()
    admin.put("/api/v1/admin/plans/professional", json=PRO)
    today = str(date.today())

    def request(cycle):
        return client.post("/api/v1/subscription/request", json={"plan_code": "professional", "cycle": cycle}).json()

    first = request("monthly")
    second = request("annual")  # changed their mind before paying
    statuses = {i["number"]: i["status"] for i in client.get("/api/v1/subscription").json()["invoices"]}
    assert statuses == {first["number"]: "cancelled", second["number"]: "issued"}
    assert admin.post(f"/api/v1/admin/invoices/{first['id']}/pay", json={"amount": 5000, "received_on": today}).status_code == 409

    admin.post(f"/api/v1/admin/invoices/{second['id']}/pay", json={"amount": 50000, "received_on": today})
    renewal = request("monthly")
    paid = admin.post(f"/api/v1/admin/invoices/{renewal['id']}/pay", json={"amount": 5000, "received_on": today}).json()
    # Renewing the same active plan adds to the end of the paid period.
    assert paid["plan_active_until"] == str(date.today() + timedelta(days=365 + 30))
    assert admin.get("/api/v1/admin/metrics").json()["monthly_recurring_revenue"] == {"PKR": 5000.0}


def test_unavailable_plans_cannot_be_requested(doctor, admin):  # noqa: F811
    client = doctor()
    # Turn starter off via admin API and verify switched-off, trial, and unknown plans all return 404.
    assert admin.put("/api/v1/admin/plans/starter", json={**PRO, "name": "Starter", "active": False}).status_code == 200
    for code in ("trial", "starter", "does_not_exist"):  # trial is not for sale; starter is switched off
        response = client.post("/api/v1/subscription/request", json={"plan_code": code, "cycle": "monthly"})
        assert response.status_code == 404
    admin.put("/api/v1/admin/plans/professional", json={**PRO, "prices": {"currency": "PKR", "monthly": 5000}})
    annual = client.post("/api/v1/subscription/request", json={"plan_code": "professional", "cycle": "annual"})
    assert annual.status_code == 404  # no annual price set


def test_expiry_reminds_then_blocks_new_work(doctor, ai):  # noqa: F811
    client = doctor()
    set_period_end(5)
    assert worker.expire_subscriptions() == {"reminded": 1, "expired": 0}
    set_period_end(3)
    assert worker.expire_subscriptions() == {"reminded": 0, "expired": 0}  # reminded only on the fifth day before

    set_period_end(-1)
    assert worker.expire_subscriptions() == {"reminded": 0, "expired": 1}
    assert worker.expire_subscriptions() == {"reminded": 0, "expired": 0}  # already expired
    assert client.get("/api/v1/subscription").json()["status"] == "expired"
    kinds = [n["kind"] for n in client.get("/api/v1/notifications").json()["items"]]
    assert "subscription_expired" in kinds and "subscription_expiring" in kinds

    topic = client.post("/api/v1/topics", json={"title": "Fever in young children"}).json()
    blocked = client.post("/api/v1/posts", json={"topic_id": topic["id"]})
    assert blocked.status_code == 402 and "not active" in blocked.json()["detail"]


def test_plan_limits_on_formats_and_languages(doctor, admin, ai):  # noqa: F811
    client = doctor(languages=["en", "ur"], post_formats=["single_image"])
    trial = {"name": "Free trial", "trial_days": 30, "active": True, "prices": {},
             "limits": {"posts_per_month": 5, "revisions_per_post": 2, "social_accounts": 1, "formats": ["single_image"], "languages": ["en"]}}  # fmt: skip
    assert admin.put("/api/v1/admin/plans/trial", json=trial).status_code == 200

    post = make_post(client)  # the doctor prefers Urdu, but the plan allows only English
    assert (post["format"], post["languages"]) == ("single_image", ["en"])
    topic = client.post("/api/v1/topics", json={"title": "Healthy lunchbox ideas"}).json()
    refused = client.post("/api/v1/posts", json={"topic_id": topic["id"], "format": "carousel"})
    assert refused.status_code == 422
    assert admin.put("/api/v1/admin/plans/trial", json={**trial, "active": False}).status_code == 422  # must stay on


def test_production_config_validation_rejects_unsafe_defaults(monkeypatch):
    from app.main import validate_production_config

    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "secret_key", "replace-me")
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "smtp_host", "")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_production_config()


# --- admin dashboard --------------------------------------------------------------


def test_admin_metrics_issues_and_costs(doctor, admin, ai):  # noqa: F811
    a, b = doctor(A), doctor(B)
    ai.draft = ai.draft.model_copy(update={"body": "Give 5 ml of syrup."})
    make_post(a)
    ai.fail = True
    make_post(b)

    metrics = admin.get("/api/v1/admin/metrics").json()
    assert (metrics["doctors"], metrics["tenants"], metrics["subscriptions"]) == (2, 2, {"trialing": 2})
    assert (metrics["posts_total"], metrics["posts_awaiting_approval"], metrics["posts_with_problems"]) == (2, 1, 1)
    assert metrics["high_safety_flags_30_days"] == 1
    usage = metrics["ai_usage_this_month"]
    assert {row["kind"] for row in usage["rows"]} == {"research", "content", "safety", "image"}
    assert usage["models_without_a_price"] == ["fake-image", "fake-model"]  # unknown models are listed, not guessed

    problems = admin.get("/api/v1/admin/issues").json()
    assert [(p["tenant"], p["status"]) for p in problems["posts"]] == [(B, "failed")]
    assert [(f["tenant"], f["category"]) for f in problems["safety_flags"]] == [(A, "medication_dosage")]

    listing = admin.get("/api/v1/admin/tenants?q=clinic-a").json()
    assert listing["total"] == 1 and listing["items"][0]["posts_this_month"] == 1 and listing["items"][0]["plan"] == "Free trial"
    detail = admin.get(f"/api/v1/admin/tenants/{listing['items'][0]['id']}").json()
    assert detail["users"] == [{"email": A, "phone": None, "role": "owner", "active": True}] and detail["posts_by_status"] == {"awaiting_approval": 1}

    health = admin.get("/api/v1/admin/health").json()
    assert (health["database"], health["queue"], health["storage"]) == ("ok", "ok", "ok")

    for path in ("metrics", "issues", "health", "plans", "invoices", "tenants"):
        assert a.get(f"/api/v1/admin/{path}").status_code == 403


def test_admin_usage_shows_key_status_tokens_and_cost_without_leaking_the_key(doctor, admin, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "openai_api_key", "sk-test-abcdefghijklmnop-WXYZ")
    monkeypatch.setattr(settings, "ai_prices", '{"fake-model": [2, 10], "fake-image": [8, 30], "web_search": 0.01}')
    a = doctor(A)
    make_post(a)

    response = admin.get("/api/v1/admin/usage")
    usage = response.json()
    assert usage["provider"]["key_configured"] is True and usage["provider"]["key_ending"] == "WXYZ"
    assert "abcdefghijklmnop" not in response.text  # only the last four characters, never the key

    month = usage["this_month"]
    # research, content and safety calls at 100 in / 50 out each; one image at 10 in.
    assert (month["calls"], month["input_tokens"], month["output_tokens"], month["posts"]) == (4, 310, 150, 1)
    expected = (300 * 2 + 150 * 10 + 10 * 8) / 1_000_000 + 3 * 0.01  # tokens plus three web searches
    assert month["estimated_cost_per_post_usd"] == round(round(expected, 2) / 1, 3)
    assert [d["calls"] for d in usage["daily"]] == [4] and usage["daily"][0]["tokens"] == 460
    assert [(t["tenant"], t["calls"]) for t in usage["tenants"]] == [(A, 4)]
    assert abs(usage["tenants"][0]["estimated_cost_usd"] - expected) < 0.0005
    assert a.get("/api/v1/admin/usage").status_code == 403


def test_suspending_a_tenant_locks_its_users_out(doctor, admin):  # noqa: F811
    a, b = doctor(A), doctor(B)
    tenant_id = a.get("/api/v1/auth/me").json()["tenant_id"]
    assert admin.post(f"/api/v1/admin/tenants/{tenant_id}/suspend").json()["status"] == "suspended"
    assert a.get("/api/v1/auth/me").status_code == 401 and a.get("/api/v1/topics").status_code == 401
    assert b.get("/api/v1/auth/me").status_code == 200  # other tenants are unaffected

    admin.post(f"/api/v1/admin/tenants/{tenant_id}/activate")
    assert a.get("/api/v1/auth/me").status_code == 200
    assert a.post(f"/api/v1/admin/tenants/{tenant_id}/suspend").status_code == 403


# --- doctor analytics -------------------------------------------------------------


def test_doctor_analytics(doctor, ai):  # noqa: F811
    a, b = doctor(A), doctor(B)
    post = make_post(a)
    make_post(a, title="Healthy lunchbox ideas")
    a.post(f"/api/v1/posts/{post['id']}/approve")

    numbers = a.get("/api/v1/analytics").json()
    assert numbers["total_posts"] == 2 and numbers["posts_by_status"] == {"approved": 1, "awaiting_approval": 1}
    assert numbers["average_hours_to_decision"] is not None and numbers["published_by_month"] == []
    assert b.get("/api/v1/analytics").json()["total_posts"] == 0


# --- sign-in rate limit -----------------------------------------------------------


def test_sign_in_attempts_are_limited_per_ip(monkeypatch, codes):
    redis.Redis.from_url(settings.redis_url).delete("auth-rate:testclient")
    monkeypatch.setattr(settings, "auth_requests_per_ip_per_hour", 3)
    client = TestClient(app)
    statuses = [
        client.post("/api/v1/auth/request-code", json={"email": f"person{n}@clinic-a.com"}).status_code for n in range(5)
    ]
    assert statuses == [204, 204, 204, 429, 429]  # different emails, same address
    redis.Redis.from_url(settings.redis_url).delete("auth-rate:testclient")
