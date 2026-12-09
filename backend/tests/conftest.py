import os
from pathlib import Path

# Tests always run against the dedicated test database, never DATABASE_URL from the
# shell or .env: the fixtures below truncate tables.
_DEV = "@localhost:5433/doccontent_test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", f"postgresql+psycopg://doccontent_app:dev_app_password{_DEV}"
)
os.environ["MIGRATION_DATABASE_URL"] = os.environ.get(
    "TEST_MIGRATION_DATABASE_URL", f"postgresql+psycopg://postgres:dev_owner_password{_DEV}"
)
os.environ["ENV"] = "development"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["COOKIE_SECURE"] = "false"
os.environ["PLATFORM_ADMIN_EMAILS"] = "admin@platform-ops.com"
os.environ["SMTP_HOST"] = ""
os.environ["OPENAI_API_KEY"] = ""  # tests never call the real provider
os.environ["WAHA_BASE_URL"] = ""
os.environ["WHATSAPP_PROVIDER"] = "auto"
os.environ["META_APP_ID"] = "test-app"  # tests never call Meta either
os.environ["META_APP_SECRET"] = "test-secret"
os.environ["TOKEN_ENCRYPTION_KEY"] = "kq5vV1c0m0m3mYb0yU3v2r8w1n6t4s7p9x0z2a4c6e8="
os.environ["APP_URL"] = "http://localhost:3000"
os.environ["AUTH_REQUESTS_PER_IP_PER_HOUR"] = "100000"  # every test signs in from the same address
os.environ["MAX_TRIALS_PER_IP_30D"] = "100000"  # multi-doctor test suites share testclient IP
os.environ["REQUIRE_PHONE_FOR_TRIAL"] = "false"  # explicitly enabled in anti-abuse tests
os.environ["BANK_DETAILS"] = "Test Bank, Account 0001"
os.environ["S3_ENDPOINT_URL"] = os.environ.get("TEST_S3_ENDPOINT_URL", "http://localhost:9000")
os.environ["S3_PUBLIC_ENDPOINT_URL"] = ""
os.environ["S3_ACCESS_KEY"] = os.environ.get("TEST_S3_ACCESS_KEY", "dev")
os.environ["S3_SECRET_KEY"] = os.environ.get("TEST_S3_SECRET_KEY", "dev")
os.environ["S3_BUCKET"] = "doccontent-test"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

from app import storage  # noqa: E402
from app.main import app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
owner_engine = create_engine(os.environ["MIGRATION_DATABASE_URL"])


@pytest.fixture(scope="session", autouse=True)
def migrated():
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    storage.ensure_bucket()


@pytest.fixture(autouse=True)
def clean(migrated):
    with owner_engine.begin() as connection:
        connection.exec_driver_sql(
            "TRUNCATE tenants, users, sessions, login_codes, doctor_profiles, subscriptions, audit_logs, research_cache CASCADE"
        )


@pytest.fixture
def codes(monkeypatch):
    """Captures login codes instead of emailing them."""
    sent: dict[str, str] = {}
    monkeypatch.setattr("app.auth.send_code", lambda email, code: sent.__setitem__(email, code))
    return sent


@pytest.fixture
def login(codes):
    def _login(email: str) -> TestClient:
        client = TestClient(app)
        assert client.post("/api/v1/auth/request-code", json={"email": email}).status_code == 204
        response = client.post("/api/v1/auth/verify", json={"email": email, "code": codes[email]})
        assert response.status_code == 200, response.text
        return client

    return _login
