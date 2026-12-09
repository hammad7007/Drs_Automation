from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from conftest import owner_engine
from sqlalchemy import select
from test_phase3 import ai, doctor, make_post  # noqa: F401  (fixtures and helpers)

from app import publishers, publishing, social, worker
from app.config import settings
from app.db import session_scope
from app.models import SocialAccount
from app.publishers import PublishError

A, B = "dr.a@clinic-a.com", "dr.b@clinic-b.com"
PAGE_TOKEN = "page-token-TOP-SECRET"


@pytest.fixture
def meta(monkeypatch):
    """Stands in for Meta's Graph API and records every call. Publishing runs in-process."""

    class Fake:
        def __init__(self):
            self.calls = []
            self.error = None  # raised by the next publishing call(s)
            self.instagram = True

        def sent(self, method, suffix):
            return [c for c in self.calls if c["method"] == method and c["path"].endswith(suffix)]

        def __call__(self, method, path, *, token=None, params=None, data=None, files=None):
            self.calls.append({"method": method, "path": path, "token": token, "data": data or {}, "files": files or {}})
            if path == "/oauth/access_token":
                return {"access_token": "user-token"}
            if path == "/me/accounts":
                page = {"id": "page1", "name": "Sunrise Clinic", "access_token": PAGE_TOKEN}
                if self.instagram:
                    page["instagram_business_account"] = {"id": "ig1", "username": "sunrise"}
                return {"data": [page]}
            if method == "POST" and self.error:
                raise self.error
            if method == "DELETE":
                return {"success": True}
            if method == "GET":
                return {"status_code": "FINISHED", "permalink_url": "https://facebook.com/p/1", "permalink": "https://instagram.com/p/1"}
            if path.endswith("/photos"):
                return {"id": f"photo{len(self.calls)}", "post_id": "page1_post1"}
            if path.endswith("/media_publish"):
                return {"id": "media1"}
            return {"id": f"obj{len(self.calls)}"}

    fake = Fake()
    monkeypatch.setattr("app.publishers.graph", fake)
    monkeypatch.setattr("app.publishing.enqueue", publishing.run_job)
    monkeypatch.setattr("app.publishers.time.sleep", lambda _: None)
    return fake


def connect(client) -> dict[str, str]:
    """Runs the Facebook login round-trip; returns {platform: account id}."""
    url = client.get("/api/v1/social/facebook/connect").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    back = client.get("/api/v1/social/facebook/callback", params={"code": "abc", "state": state}, follow_redirects=False)
    assert back.status_code == 303 and "connected=" in back.headers["location"], back.headers["location"]
    return {a["platform"]: a["id"] for a in client.get("/api/v1/social").json()}


def approved_post(client, **body):
    post = make_post(client, **body)
    assert client.post(f"/api/v1/posts/{post['id']}/approve").status_code == 200
    return post


def publish(client, post, accounts, **extra):
    return client.post(f"/api/v1/posts/{post['id']}/publish", json={"account_ids": accounts, **extra})


def jobs(client, post):
    return client.get(f"/api/v1/posts/{post['id']}").json()["publishing"]


def make_due():
    with owner_engine.begin() as connection:
        connection.exec_driver_sql("UPDATE publishing_jobs SET scheduled_at = now() - interval '1 minute' WHERE status = 'scheduled'")


def run_due(monkeypatch):
    monkeypatch.setattr(worker.publish_job, "delay", lambda job_id, tenant_id: worker.publish_job(job_id, tenant_id))
    return worker.publish_due()


# --- connecting accounts ----------------------------------------------------------


def test_connect_stores_page_and_instagram_with_encrypted_tokens(doctor, meta):  # noqa: F811
    client = doctor()
    url = client.get("/api/v1/social/facebook/connect").json()["url"]
    assert url.startswith("https://www.facebook.com/") and "pages_manage_posts" in url and "client_id=test-app" in url

    accounts = connect(client)
    assert set(accounts) == {"facebook", "instagram"}
    listing = client.get("/api/v1/social").json()
    assert {a["name"] for a in listing} == {"Sunrise Clinic", "@sunrise"}
    assert PAGE_TOKEN not in str(listing)  # tokens never leave the server

    with session_scope(client.get("/api/v1/auth/me").json()["tenant_id"]) as s:
        stored = s.scalars(select(SocialAccount)).all()
    assert all(PAGE_TOKEN.encode() not in bytes(a.token_ciphertext) for a in stored)  # not plain text at rest
    assert social.decrypt(stored[0].token_ciphertext) == PAGE_TOKEN


def test_connect_rejects_cancelled_forged_and_cross_user_callbacks(doctor, meta):  # noqa: F811
    a, b = doctor(A), doctor(B)
    state_a = parse_qs(urlparse(a.get("/api/v1/social/facebook/connect").json()["url"]).query)["state"][0]

    def location(client, **params):
        return client.get("/api/v1/social/facebook/callback", params=params, follow_redirects=False).headers["location"]

    assert "error=cancelled" in location(a, error="access_denied")
    assert "error=expired" in location(a, code="abc", state=state_a[:-2] + "00")  # tampered signature
    assert "error=expired" in location(b, code="abc", state=state_a)  # another doctor's login
    assert a.get("/api/v1/social").json() == [] and b.get("/api/v1/social").json() == []


def test_disconnect_and_tenant_privacy(doctor, meta):  # noqa: F811
    a, b = doctor(A), doctor(B)
    accounts = connect(a)
    assert b.get("/api/v1/social").json() == []
    assert b.delete(f"/api/v1/social/{accounts['facebook']}").status_code == 404
    assert a.delete(f"/api/v1/social/{accounts['facebook']}").status_code == 204
    assert [x["platform"] for x in a.get("/api/v1/social").json()] == ["instagram"]


# --- publishing -------------------------------------------------------------------


def test_only_an_approved_version_can_be_published(doctor, ai, meta):  # noqa: F811
    client = doctor()
    accounts = connect(client)
    post = make_post(client)
    assert publish(client, post, [accounts["facebook"]]).status_code == 409  # not approved yet
    assert meta.sent("POST", "/photos") == []

    client.post(f"/api/v1/posts/{post['id']}/approve")
    assert publish(client, post, [accounts["facebook"]]).status_code == 202

    now = client.get(f"/api/v1/posts/{post['id']}").json()
    assert now["status"] == "published"
    job = now["publishing"][0]
    assert (job["platform"], job["status"], job["url"]) == ("facebook", "published", "https://facebook.com/p/1")

    sent = meta.sent("POST", "/page1/photos")[0]
    assert sent["token"] == PAGE_TOKEN
    caption = sent["data"]["caption"]
    assert "Fever worries every parent" in caption and "#fever" in caption and "General health education" in caption
    assert sent["files"]["source"][1].startswith(b"\xff\xd8\xff")  # the rendered JPEG

    assert "published" in {n["kind"] for n in client.get("/api/v1/notifications").json()["items"]}
    # Asking again cannot post twice.
    assert publish(client, post, [accounts["facebook"]]).status_code == 409
    assert len(meta.sent("POST", "/page1/photos")) == 1


def test_scheduled_post_waits_for_its_time(doctor, ai, meta, monkeypatch):  # noqa: F811
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    later = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    assert publish(client, post, [accounts["facebook"]], when=later).status_code == 202

    assert client.get(f"/api/v1/posts/{post['id']}").json()["status"] == "scheduled"
    assert run_due(monkeypatch) == 0 and meta.sent("POST", "/photos") == []

    make_due()
    assert run_due(monkeypatch) == 1
    assert jobs(client, post)[0]["status"] == "published"
    assert run_due(monkeypatch) == 0  # nothing left; no double send


def test_editing_a_scheduled_post_cancels_it(doctor, ai, meta, monkeypatch):  # noqa: F811
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    later = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    publish(client, post, [accounts["facebook"]], when=later)

    client.put(f"/api/v1/posts/{post['id']}/caption", json={"language": "en", "caption": "Changed my mind."})
    now = client.get(f"/api/v1/posts/{post['id']}").json()
    assert now["status"] == "awaiting_approval" and now["publishing"][0]["status"] == "cancelled"

    make_due()
    assert run_due(monkeypatch) == 0 and meta.sent("POST", "/photos") == []


def test_guard_refuses_a_job_whose_approval_is_no_longer_valid(doctor, ai, meta, monkeypatch):  # noqa: F811
    """Even if a scheduled job somehow survives, the check at send time stops it."""
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    publish(client, post, [accounts["facebook"]], when=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
    with owner_engine.begin() as connection:  # simulate the approval being withdrawn behind the job's back
        connection.exec_driver_sql("UPDATE approval_requests SET status = 'superseded'")
    make_due()

    assert run_due(monkeypatch) == 1
    job = jobs(client, post)[0]
    assert job["status"] == "cancelled" and "no longer the approved one" in job["error"]
    assert meta.sent("POST", "/photos") == []


def test_temporary_failures_retry_then_give_up(doctor, ai, meta, monkeypatch):  # noqa: F811
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    meta.error = PublishError("Please retry later", transient=True)
    publish(client, post, [accounts["facebook"]])

    job = jobs(client, post)[0]
    assert job["status"] == "scheduled" and job["error"] == "Please retry later"  # waiting for retry 1
    assert client.get(f"/api/v1/posts/{post['id']}").json()["status"] == "scheduled"
    for _ in range(3):
        make_due()
        run_due(monkeypatch)
    job = jobs(client, post)[0]
    assert job["status"] == "failed"
    assert len(meta.sent("POST", "/page1/photos")) == 4  # first try + three retries
    assert client.get(f"/api/v1/posts/{post['id']}").json()["status"] == "publishing_failed"

    # The doctor can retry once the problem is over.
    meta.error = None
    assert client.post(f"/api/v1/publishing/{job['id']}/retry").status_code == 202
    assert jobs(client, post)[0]["status"] == "published"


def test_expired_token_asks_for_reconnect_and_does_not_retry(doctor, ai, meta):  # noqa: F811
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    meta.error = PublishError("Error validating access token", reauth=True)
    publish(client, post, [accounts["facebook"]])

    job = jobs(client, post)[0]
    assert job["status"] == "failed" and "reconnected" in job["error"]
    assert len(meta.sent("POST", "/page1/photos")) == 1
    statuses = {a["platform"]: a["status"] for a in client.get("/api/v1/social").json()}
    assert statuses["facebook"] == "needs_reconnect"
    assert publish(client, post, [accounts["facebook"]]).status_code == 409  # cannot schedule to a broken account
    assert "publishing_failed" in {n["kind"] for n in client.get("/api/v1/notifications").json()["items"]}

    meta.error = None
    connect(client)  # signing in again repairs the same account
    assert client.post(f"/api/v1/publishing/{job['id']}/retry").status_code == 202
    assert jobs(client, post)[0]["status"] == "published"


def test_instagram_needs_public_images_and_publishes_single_image(doctor, ai, meta, monkeypatch):  # noqa: F811
    client = doctor(post_formats=["single_image"])
    accounts = connect(client)
    post = approved_post(client)
    publish(client, post, [accounts["instagram"]])
    job = jobs(client, post)[0]
    assert job["status"] == "failed" and "public address" in job["error"]  # local dev storage
    assert meta.sent("POST", "/ig1/media") == []

    monkeypatch.setattr(settings, "s3_endpoint_url", "https://storage.example.com")
    assert client.post(f"/api/v1/publishing/{job['id']}/retry").status_code == 202
    assert jobs(client, post)[0]["url"] == "https://instagram.com/p/1"
    media = meta.sent("POST", "/ig1/media")
    assert len(media) == 1  # single-image container
    assert media[0]["data"]["image_url"].startswith("http")
    assert "Fever worries every parent" in media[0]["data"]["caption"]
    assert len(meta.sent("POST", "/ig1/media_publish")) == 1


def test_facebook_data_deletion_callback_verifies_signature():
    import base64
    import hashlib
    import hmac
    import json
    from fastapi.testclient import TestClient
    from app.main import app

    payload = base64.urlsafe_b64encode(json.dumps({"user_id": "fb-user-123"}).encode()).decode().rstrip("=")
    sig = hmac.new(settings.meta_app_secret.encode(), payload.encode(), hashlib.sha256).digest()
    encoded_sig = base64.urlsafe_b64encode(sig).decode().rstrip("=")
    client = TestClient(app)

    good = client.post("/api/v1/social/facebook/data-deletion", data={"signed_request": f"{encoded_sig}.{payload}"})
    assert good.status_code == 200
    body = good.json()
    assert body["confirmation_code"].startswith("DEL-")
    assert body["confirmation_code"] in body["url"]

    bad = client.post("/api/v1/social/facebook/data-deletion", data={"signed_request": f"bad.{payload}"})
    assert bad.status_code in (400, 403)


def test_plan_limits_accounts_per_post(doctor, ai, meta):  # noqa: F811
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    response = publish(client, post, list(accounts.values()))  # the trial plan allows one
    assert response.status_code == 402 and "1 account" in response.json()["detail"]


def test_unpublish_removes_from_facebook_and_explains_instagram(doctor, ai, meta, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "s3_endpoint_url", "https://storage.example.com")
    client = doctor()
    accounts = connect(client)
    post = approved_post(client)
    publish(client, post, [accounts["facebook"]])
    publish(client, post, [accounts["instagram"]])

    result = {j["platform"]: j for j in client.post(f"/api/v1/posts/{post['id']}/unpublish").json()}
    assert result["facebook"]["status"] == "removed" and meta.sent("DELETE", "/page1_post1")
    assert result["instagram"]["status"] == "published" and "Instagram app" in result["instagram"]["error"]


def test_other_tenants_cannot_publish_or_use_your_accounts(doctor, ai, meta):  # noqa: F811
    a, b = doctor(A), doctor(B)
    a_accounts = connect(a)
    post_a, post_b = approved_post(a), approved_post(b)
    assert publish(b, post_a, [a_accounts["facebook"]]).status_code == 404  # A's post
    assert publish(b, post_b, [a_accounts["facebook"]]).status_code == 404  # A's account
    assert b.post(f"/api/v1/posts/{post_a['id']}/unpublish").status_code == 404
    assert meta.sent("POST", "/photos") == []


# --- WhatsApp share kit -----------------------------------------------------------


def test_share_kit_is_only_for_approved_versions(doctor, ai):  # noqa: F811
    a, b = doctor(A), doctor(B)
    post = make_post(a)
    assert a.get(f"/api/v1/posts/{post['id']}/share").status_code == 409  # not approved

    a.post(f"/api/v1/posts/{post['id']}/approve")
    kit = a.get(f"/api/v1/posts/{post['id']}/share").json()
    assert "Fever worries every parent" in kit["caption"] and "#fever" in kit["caption"]
    assert kit["images"] == [f"/api/v1/posts/{post['id']}/share/en/1"]
    image = a.get(kit["images"][0])
    assert image.headers["content-type"] == "image/jpeg" and image.content.startswith(b"\xff\xd8\xff")
    assert b.get(f"/api/v1/posts/{post['id']}/share").status_code == 404
    assert b.get(kit["images"][0]).status_code == 404

    # An edit withdraws approval, and with it the share kit.
    a.put(f"/api/v1/posts/{post['id']}/caption", json={"language": "en", "caption": "New words."})
    assert a.get(f"/api/v1/posts/{post['id']}/share").status_code == 409


# --- the Graph adapter's error handling -------------------------------------------


@pytest.mark.parametrize(
    ("status", "error", "transient", "reauth"),
    [
        (400, {"code": 190, "message": "Error validating access token"}, False, True),
        (400, {"code": 4, "message": "Application request limit reached"}, True, False),
        (500, {"code": 2, "message": "Temporary issue", "is_transient": True}, True, False),
        (400, {"code": 100, "message": "Invalid parameter"}, False, False),
    ],
)
def test_graph_errors_are_classified(monkeypatch, status, error, transient, reauth):
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(status, json={"error": error}))
    with pytest.raises(PublishError) as raised:
        publishers.graph("POST", "/page1/feed", token="t", data={"message": "x"})
    assert (raised.value.transient, raised.value.reauth) == (transient, reauth)


def test_a_timeout_is_never_retried_automatically(monkeypatch):
    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "request", timeout)
    with pytest.raises(PublishError) as raised:
        publishers.graph("POST", "/page1/feed", token="t", data={"message": "x"})
    assert not raised.value.transient and "Check the page" in str(raised.value)
