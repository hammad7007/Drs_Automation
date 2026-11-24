import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError

from app.db import engine, session_scope
from app.main import app
from app.models import AuditLog, DoctorProfile, Tenant, User

A, B, ADMIN = "dr.a@clinic-a.com", "dr.b@clinic-b.com", "admin@platform-ops.com"


def _tenant_id(client: TestClient) -> uuid.UUID:
    return uuid.UUID(client.get("/api/v1/auth/me").json()["tenant_id"])


def test_first_login_creates_tenant_on_free_trial(login):
    me = login(A).get("/api/v1/auth/me").json()
    assert me["role"] == "owner"
    assert me["subscription"]["plan"] == "trial"
    assert me["subscription"]["status"] == "trialing"


def test_second_login_reuses_the_account(login):
    assert _tenant_id(login(A)) == _tenant_id(login(A))


def test_tenants_cannot_read_each_other_through_the_api(login):
    a, b = login(A), login(B)
    assert a.put("/api/v1/profile", json={"display_name": "Dr A", "specialty_code": "pediatrics"}).status_code == 200
    assert b.get("/api/v1/profile").status_code == 404
    assert b.put("/api/v1/profile", json={"display_name": "Dr B"}).status_code == 200
    assert a.get("/api/v1/profile").json()["display_name"] == "Dr A"
    assert b.get("/api/v1/profile").json()["display_name"] == "Dr B"


def test_database_enforces_isolation_even_without_filters(login):
    a, b = login(A), login(B)
    a.put("/api/v1/profile", json={"display_name": "Dr A"})
    b.put("/api/v1/profile", json={"display_name": "Dr B"})
    tenant_a, tenant_b = _tenant_id(a), _tenant_id(b)

    # Unfiltered queries only ever return the current tenant's rows.
    with session_scope(tenant_a) as s:
        assert s.scalars(select(DoctorProfile.display_name)).all() == ["Dr A"]
        assert s.scalars(select(Tenant.id)).all() == [tenant_a]
        assert s.scalars(select(User.email)).all() == [A]
        # Writes aimed at another tenant touch nothing.
        changed = s.execute(
            update(DoctorProfile).where(DoctorProfile.tenant_id == tenant_b).values(display_name="hacked")
        ).rowcount
        assert changed == 0

    # No tenant set: tenant-owned tables look empty.
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(DoctorProfile)) == 0
        assert s.scalar(select(func.count()).select_from(User)) == 0

    # Inserting a row for another tenant is rejected by the policy.
    with pytest.raises(DBAPIError, match="row-level security"):
        with session_scope(tenant_a) as s:
            s.add(AuditLog(tenant_id=tenant_b, action="forged"))

    assert b.get("/api/v1/profile").json()["display_name"] == "Dr B"


def test_app_database_role_cannot_bypass_row_level_security():
    with engine.connect() as connection:
        row = connection.exec_driver_sql(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        ).one()
    assert tuple(row) == (False, False)


def test_audit_log_is_append_only(login):
    login(A)
    with session_scope(bypass=True) as s:
        assert s.scalar(select(func.count()).select_from(AuditLog)) >= 2  # signup + login
    for statement in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"):
        with pytest.raises(DBAPIError, match="permission denied"):
            with session_scope(bypass=True) as s:
                s.execute(text(statement))


def test_wrong_and_reused_codes_are_rejected(codes):
    client = TestClient(app)
    client.post("/api/v1/auth/request-code", json={"email": A})
    wrong = "000000" if codes[A] != "000000" else "111111"
    assert client.post("/api/v1/auth/verify", json={"email": A, "code": wrong}).status_code == 401
    assert client.post("/api/v1/auth/verify", json={"email": A, "code": codes[A]}).status_code == 200
    assert client.post("/api/v1/auth/verify", json={"email": A, "code": codes[A]}).status_code == 401


def test_code_is_locked_after_too_many_wrong_guesses(codes):
    client = TestClient(app)
    client.post("/api/v1/auth/request-code", json={"email": A})
    wrong = "000000" if codes[A] != "000000" else "111111"
    for _ in range(5):
        assert client.post("/api/v1/auth/verify", json={"email": A, "code": wrong}).status_code == 401
    assert client.post("/api/v1/auth/verify", json={"email": A, "code": codes[A]}).status_code == 401


def test_code_requests_are_rate_limited(codes):
    client = TestClient(app)
    statuses = [client.post("/api/v1/auth/request-code", json={"email": A}).status_code for _ in range(6)]
    assert statuses == [204] * 5 + [429]


def test_logout_ends_the_session(login):
    a = login(A)
    assert a.post("/api/v1/auth/logout").status_code == 204
    assert a.get("/api/v1/auth/me").status_code == 401


def test_unauthenticated_requests_are_rejected():
    client = TestClient(app)
    assert client.get("/api/v1/profile").status_code == 401
    assert client.get("/api/v1/admin/tenants").status_code == 401


def test_admin_routes_require_platform_admin(login):
    doctor = login(A)
    assert doctor.get("/api/v1/admin/tenants").status_code == 403

    admin = login(ADMIN)
    assert admin.get("/api/v1/auth/me").json()["role"] == "platform_admin"
    listing = admin.get("/api/v1/admin/tenants").json()
    assert [t["name"] for t in listing["items"]] == [A]
    assert listing["items"][0]["subscription_status"] == "trialing"
    # Platform admins have no tenant data of their own.
    assert admin.get("/api/v1/profile").status_code == 403
