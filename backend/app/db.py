import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuditLog

engine = create_engine(settings.database_url, pool_pre_ping=True)


@contextmanager
def session_scope(tenant_id: uuid.UUID | None = None, *, bypass: bool = False) -> Iterator[Session]:
    """One transaction, scoped to one tenant by Postgres row-level security.

    The settings are transaction-local, so nothing leaks through the connection
    pool. With no tenant and no bypass, tenant-owned tables appear empty.
    `bypass=True` is only for auth lookups (before the tenant is known) and
    platform-admin routes.
    """
    with Session(engine, expire_on_commit=False) as session, session.begin():
        session.execute(
            text(
                "SELECT set_config('app.tenant_id', :tenant, true), "
                "set_config('app.bypass_rls', :bypass, true)"
            ),
            {"tenant": str(tenant_id) if tenant_id else "", "bypass": "on" if bypass else "off"},
        )
        yield session


def audit(
    session: Session,
    action: str,
    *,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    detail: dict | None = None,
) -> None:
    session.add(AuditLog(tenant_id=tenant_id, user_id=user_id, action=action, detail=detail))
