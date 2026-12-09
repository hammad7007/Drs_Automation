from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text

from app import auth, billing, notify, onboarding, posts, publishing, routes, social, storage, topics, whatsapp
from app.config import settings
from app.db import engine


def validate_production_config() -> None:
    """Fail fast on insecure or broken production settings."""
    if settings.env != "production":
        return
    problems: list[str] = []
    if not settings.secret_key or settings.secret_key == "replace-me" or len(settings.secret_key) < 32:
        problems.append("SECRET_KEY must be a strong random value (at least 32 characters)")
    if not settings.cookie_secure:
        problems.append("COOKIE_SECURE must be true in production")
    if not settings.smtp_host:
        problems.append("SMTP_HOST must be configured in production so sign-in codes can be delivered")
    if settings.superadmin_password and (
        len(settings.superadmin_password) < 12
        or settings.superadmin_password.lower() in {"admin", "admin123", "password", "change-me", "your_secure_password"}
    ):
        problems.append("SUPERADMIN_PASSWORD must be a strong password (at least 12 characters)")
    if problems:
        raise RuntimeError("Invalid production configuration: " + "; ".join(problems))


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_production_config()
    auth.ensure_superadmin()
    if settings.env == "development":
        storage.ensure_bucket()  # production buckets are provisioned by the operator
    yield


is_prod = settings.env == "production"
app = FastAPI(
    title="Prolume API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None if is_prod else "/docs",
    redoc_url=None if is_prod else "/redoc",
    openapi_url=None if is_prod else "/openapi.json",
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


for module in (auth, onboarding, topics, posts, publishing, social, notify, billing, routes, whatsapp):
    app.include_router(module.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/health/ready", tags=["system"])
def readiness() -> dict:
    """Checks database and job queue connectivity for production load balancers."""
    checks: dict[str, str] = {}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as error:
        raise HTTPException(503, f"database unavailable: {type(error).__name__}") from error
    try:
        redis.Redis.from_url(settings.redis_url, socket_timeout=2).ping()
        checks["redis"] = "ok"
    except Exception as error:
        raise HTTPException(503, f"redis unavailable: {type(error).__name__}") from error
    return {"status": "ready", **checks}
