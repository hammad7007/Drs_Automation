"""Tests for dedicated Super Admin username + Argon2id password authentication and Audit Logs."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import auth
from app.config import settings
from app.db import session_scope
from app.main import app, validate_production_config
from app.models import SessionRow, User


def _seed_superadmin(monkeypatch, username="rootadmin", password="StrongAdmin!Password#2026"):
    monkeypatch.setattr(settings, "superadmin_username", username)
    monkeypatch.setattr(settings, "superadmin_password", password)
    auth._ADMIN_FAIL_FALLBACK.clear()
    auth._clear_admin_failures("testclient", username)
    auth.ensure_superadmin()
    return username, password


def test_argon2id_hashing_and_idempotent_superadmin_seeding(monkeypatch):
    h1 = auth.hash_password("UltraSecure#Pass99")
    h2 = auth.hash_password("UltraSecure#Pass99")
    assert h1.startswith("argon2id$") and h1 != h2
    assert "UltraSecure" not in h1
    assert auth.verify_password("UltraSecure#Pass99", h1) is True
    assert auth.verify_password("WrongPass", h1) is False

    username, password = _seed_superadmin(monkeypatch)
    # Simulate multiple application restarts — must NOT create duplicate accounts.
    auth.ensure_superadmin()
    auth.ensure_superadmin()

    with session_scope(bypass=True) as s:
        rows = s.scalars(select(User).where(func.lower(User.username) == username.lower())).all()
        assert len(rows) == 1
        user = rows[0]
        assert user.role == "platform_admin" and user.admin_role == "super_admin"
        assert user.password_hash and user.password_hash.startswith("argon2id$")
        assert password not in user.password_hash


def test_superadmin_login_session_expiry_logout_and_audit_logs(monkeypatch):
    username, password = _seed_superadmin(monkeypatch)
    client = TestClient(app)

    # Unauthenticated access to admin endpoints is rejected.
    assert client.get("/api/v1/admin/metrics").status_code == 401
    assert client.get("/api/v1/admin/audit-logs").status_code == 401

    # Invalid password & unknown user both return generic 401.
    bad1 = client.post("/api/v1/auth/admin/login", json={"username": username, "password": "wrong-password"})
    bad2 = client.post("/api/v1/auth/admin/login", json={"username": "no_such_admin", "password": "wrong-password"})
    assert bad1.status_code == 401 and bad2.status_code == 401
    assert bad1.json()["detail"] == bad2.json()["detail"] == "Invalid username or password"

    # Cross-origin POST is blocked (CSRF protection).
    csrf = client.post(
        "/api/v1/auth/admin/login",
        json={"username": username, "password": password},
        headers={"Origin": "https://evil.example.com"},
    )
    assert csrf.status_code == 403

    # Valid Super Admin login sets HttpOnly cookie and grants full admin access.
    ok = client.post("/api/v1/auth/admin/login", json={"username": username, "password": password})
    assert ok.status_code == 200
    cookie_header = ok.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie_header and "samesite=lax" in cookie_header
    assert "password" not in ok.text.lower()

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == "platform_admin"
    assert me.json()["admin_role"] == "super_admin"
    assert me.json()["username"] == username

    assert client.get("/api/v1/admin/metrics").status_code == 200
    logs = client.get("/api/v1/admin/audit-logs").json()
    actions = {row["action"] for row in logs}
    assert {"superadmin.initialized", "admin.login.failed", "admin.login.success"}.issubset(actions)

    # Session expiration immediately blocks admin routes.
    with session_scope(bypass=True) as s:
        s.execute(update(SessionRow).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    assert client.get("/api/v1/admin/metrics").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401

    # Re-login and verify logout invalidates the server-side session completely.
    assert client.post("/api/v1/auth/admin/login", json={"username": username, "password": password}).status_code == 200
    saved_cookie = client.cookies.get(auth.COOKIE)
    assert saved_cookie
    assert client.post("/api/v1/auth/logout").status_code == 204
    # Replaying the logged-out session cookie must fail.
    replay = TestClient(app, cookies={auth.COOKIE: saved_cookie})
    assert replay.get("/api/v1/admin/metrics").status_code == 401


def test_superadmin_bruteforce_lockout_and_doctor_isolation(login, monkeypatch):
    username, password = _seed_superadmin(monkeypatch, username="lockadmin", password="LockAdmin!Password#2026")
    monkeypatch.setattr(settings, "admin_login_max_attempts", 3)
    client = TestClient(app)

    for _ in range(3):
        assert client.post("/api/v1/auth/admin/login", json={"username": username, "password": "bad"}).status_code == 401
    locked = client.post("/api/v1/auth/admin/login", json={"username": username, "password": password})
    assert locked.status_code == 429

    # Normal doctor login works normally and cannot access any admin API.
    doctor = login("dr.normal@clinic.com")
    assert doctor.get("/api/v1/auth/me").json()["role"] == "owner"
    assert doctor.get("/api/v1/admin/metrics").status_code == 403
    assert doctor.get("/api/v1/admin/users").status_code == 403
    assert doctor.get("/api/v1/admin/audit-logs").status_code == 403


def test_production_rejects_weak_superadmin_password(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "secret_key", "a" * 40)
    monkeypatch.setattr(settings, "cookie_secure", True)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "superadmin_password", "admin123")
    try:
        validate_production_config()
        assert False, "Expected weak SUPERADMIN_PASSWORD to raise RuntimeError"
    except RuntimeError as exc:
        assert "SUPERADMIN_PASSWORD" in str(exc)
