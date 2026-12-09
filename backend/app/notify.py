"""Notifications: always stored for the in-app list; the important ones are also emailed.

WhatsApp delivery is not built: it needs a Meta WhatsApp Business number and approved
message templates. When that exists it is one more branch in `deliver`.
"""
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import mail
from app.auth import Principal, tenant_user
from app.config import settings
from app.db import session_scope
from app.models import Notification, User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])

# kind -> title. Kinds listed in EMAILED also go out by email.
TITLES = {
    "draft_ready": "Your post is ready to review",
    "revision_ready": "Your requested changes are ready to review",
    "needs_attention": "A post needs your attention",
    "failed": "A post could not be created",
    "topics_suggested": "New topic suggestions are waiting",
    "published": "Your post was published",
    "publishing_failed": "A post could not be published",
    "subscription_expiring": "Your plan is about to end",
    "subscription_expired": "Your plan has ended",
    "subscription_updated": "Your subscription was updated",
    "payment_received": "Payment received",
}
EMAILED = set(TITLES) - {"topics_suggested"}


def notify(s: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, kind: str, body: str, post_id: uuid.UUID | None = None) -> None:
    s.add(Notification(tenant_id=tenant_id, user_id=user_id, kind=kind, title=TITLES[kind], body=body, post_id=post_id))


def deliver(tenant_id: uuid.UUID) -> None:
    """Emails this tenant's notifications that have not been emailed yet. Call after the transaction commits."""
    with session_scope(tenant_id) as s:
        pending = s.execute(
            select(Notification, User.email)
            .join(User, User.id == Notification.user_id)
            .where(Notification.emailed_at.is_(None), Notification.kind.in_(EMAILED), User.email.is_not(None))
        ).all()
        for notification, email in pending:
            try:
                post_link = f"{settings.app_url}/posts?id={notification.post_id}" if notification.post_id else f"{settings.app_url}/posts"
                mail.send(email, notification.title, f"{notification.body}\n\nOpen Prolume: {post_link}")
                notification.emailed_at = datetime.now(timezone.utc)
            except Exception:  # a mail problem must never break the pipeline; it is retried on the next delivery
                log.exception("could not email notification %s", notification.id)


@router.get("")
def list_notifications(principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        mine = Notification.user_id == principal.user_id
        rows = s.scalars(select(Notification).where(mine).order_by(Notification.created_at.desc()).limit(50)).all()
        unread = s.scalar(select(func.count()).select_from(Notification).where(mine, Notification.read_at.is_(None)))
    return {
        "unread": unread,
        "items": [
            {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "post_id": n.post_id,
             "read": n.read_at is not None, "created_at": n.created_at}  # fmt: skip
            for n in rows
        ],
    }


@router.post("/read", status_code=204)
def mark_all_read(principal: Principal = Depends(tenant_user)) -> None:
    with session_scope(principal.tenant_id) as s:
        s.execute(
            update(Notification)
            .where(Notification.user_id == principal.user_id, Notification.read_at.is_(None))
            .values(read_at=datetime.now(timezone.utc))
        )


@router.post("/{notification_id}/read", status_code=204)
def mark_one_read(notification_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> None:
    """Mark a single notification as read (and any unread notifications pointing to the same post)."""
    now = datetime.now(timezone.utc)
    with session_scope(principal.tenant_id) as s:
        row = s.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == principal.user_id,
            )
        )
        if row is None:
            return
        if row.post_id is not None:
            s.execute(
                update(Notification)
                .where(
                    Notification.user_id == principal.user_id,
                    Notification.post_id == row.post_id,
                    Notification.read_at.is_(None),
                )
                .values(read_at=now)
            )
        elif row.read_at is None:
            row.read_at = now
