"""Subscriptions paid by bank transfer, and the doctor's own analytics.

Flow: the doctor picks a plan -> an invoice with the bank details is issued ->
they transfer the money -> an admin records the payment -> the plan is active.
Plans, prices and limits are rows edited in the admin dashboard, never code.
"""
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app import notify
from app.auth import Principal, tenant_user
from app.config import settings
from app.db import audit, session_scope
from app.models import (
    ContentPost, Invoice, PublishingJob, Subscription, SubscriptionEvent, SubscriptionPlan, User,
)  # fmt: skip
from app.onboarding import get_doctor

router = APIRouter(prefix="/api/v1", tags=["billing"])

CYCLE_DAYS = {"monthly": 30, "annual": 365}  # ponytail: fixed-length periods, not calendar months
INVOICE_DUE_DAYS = 7
REMIND_DAYS_BEFORE = 5
DEFAULT_REVISIONS_PER_POST = 5
DEFAULT_TRIAL_REVISIONS_PER_POST = 2


def is_trial_subscription(plan_code: str, status: str) -> bool:
    return plan_code == "trial" or status == "trialing"


def post_limit_for(plan: SubscriptionPlan, is_trial: bool) -> int:
    limits = plan.limits or {}
    if "posts_per_month" in limits:
        return int(limits["posts_per_month"])
    if is_trial and "posts_total" in limits:
        return int(limits["posts_total"])
    return 0


def revision_limit_for(plan: SubscriptionPlan, is_trial: bool) -> int:
    limits = plan.limits or {}
    if "revisions_per_post" in limits:
        return int(limits["revisions_per_post"])
    return DEFAULT_TRIAL_REVISIONS_PER_POST if is_trial else DEFAULT_REVISIONS_PER_POST


def count_billable_posts(s: Session, tenant_id: uuid.UUID, *, is_trial: bool) -> int:
    """Count posts that consume quota.

    - Failed posts (`status == 'failed'`) never consume quota.
    - Trial accounts have a lifetime cap (does not reset across month boundaries).
    - Paid subscriptions have a monthly cap (resets each calendar month).
    """
    query = (
        select(func.count())
        .select_from(ContentPost)
        .where(
            ContentPost.tenant_id == tenant_id,
            ContentPost.status != "failed",
        )
    )
    if not is_trial:
        query = query.where(func.date_trunc("month", ContentPost.created_at) == func.date_trunc("month", func.now()))
    return int(s.scalar(query) or 0)


def quota_snapshot(s: Session, tenant_id: uuid.UUID) -> dict | None:
    """Authoritative subscription + quota summary for `/auth/me` and `/subscription`."""
    row = s.execute(
        select(Subscription, SubscriptionPlan)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
    ).first()
    if not row:
        return None
    sub, plan = row
    effective_status = "expired" if sub.period_end < _today() and sub.status in ("trialing", "active") else sub.status
    is_trial = is_trial_subscription(plan.code, sub.status)
    used = count_billable_posts(s, tenant_id, is_trial=is_trial)
    limit = post_limit_for(plan, is_trial)
    remaining = max(0, limit - used)
    return {
        "plan": plan.code,
        "plan_name": plan.name,
        "status": effective_status,
        "is_trial": is_trial,
        "cycle": sub.cycle,
        "period_start": sub.period_start,
        "period_end": sub.period_end,
        "posts_used": used,
        "posts_limit": limit,
        "posts_remaining": remaining,
        "limit_reached": remaining == 0,
        "quota_scope": "trial_lifetime" if is_trial else "monthly",
        "revisions_per_post": revision_limit_for(plan, is_trial),
    }


class PlanRequest(BaseModel):
    plan_code: str
    cycle: Literal["monthly", "annual"]


def _today() -> date:
    return datetime.now(timezone.utc).date()


def price_of(plan: SubscriptionPlan, cycle: str) -> Decimal | None:
    value = plan.prices.get(cycle)
    return Decimal(str(value)) if value not in (None, "", 0) else None


def invoice_out(invoice: Invoice, plan_name: str) -> dict:
    return {
        "id": invoice.id, "number": invoice.number, "plan": plan_name, "cycle": invoice.cycle,
        "amount": invoice.amount, "currency": invoice.currency, "status": invoice.status,
        "issued_on": invoice.created_at.date(), "due_date": invoice.due_date, "paid_at": invoice.paid_at,
        # What the doctor needs to pay: where to send it, and the reference that identifies the payment.
        "bank_details": settings.bank_details, "payment_reference": invoice.number,
    }  # fmt: skip


@router.get("/subscription")
def subscription(principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        current = s.execute(
            select(Subscription, SubscriptionPlan)
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .where(Subscription.tenant_id == principal.tenant_id)
        ).one()
        sub, plan = current
        is_trial = is_trial_subscription(plan.code, sub.status)
        used = count_billable_posts(s, principal.tenant_id, is_trial=is_trial)
        limit = post_limit_for(plan, is_trial)
        remaining = max(0, limit - used)
        plans = s.scalars(
            select(SubscriptionPlan)
            .where(SubscriptionPlan.active, SubscriptionPlan.code != "trial")
            .order_by(SubscriptionPlan.created_at)
        ).all()
        invoices = s.execute(
            select(Invoice, SubscriptionPlan.name)
            .join(SubscriptionPlan, SubscriptionPlan.id == Invoice.plan_id)
            .order_by(Invoice.created_at.desc())
            .limit(24)
        ).all()
        events = s.scalars(
            select(SubscriptionEvent)
            .where(SubscriptionEvent.tenant_id == principal.tenant_id)
            .order_by(SubscriptionEvent.created_at.desc())
            .limit(20)
        ).all()
        return {
            "plan": {"code": plan.code, "name": plan.name, "limits": plan.limits},
            "status": "expired" if sub.period_end < _today() and sub.status in ("trialing", "active") else sub.status,
            "is_trial": is_trial,
            "cycle": sub.cycle,
            "period_start": sub.period_start,
            "period_end": sub.period_end,
            "posts_this_month": used,
            "posts_used": used,
            "posts_limit": limit,
            "posts_remaining": remaining,
            "limit_reached": remaining == 0,
            "quota_scope": "trial_lifetime" if is_trial else "monthly",
            "revisions_per_post": revision_limit_for(plan, is_trial),
            # Only plans an admin has priced and switched on can be chosen, sorted low -> high price.
            "plans": [
                {"code": p.code, "name": p.name, "limits": p.limits, "currency": p.prices.get("currency", ""),
                 "monthly": price_of(p, "monthly"), "annual": price_of(p, "annual")}  # fmt: skip
                for p in sorted(
                    plans,
                    key=lambda p: (
                        price_of(p, "monthly") or price_of(p, "annual") or Decimal(0),
                        post_limit_for(p, False),
                    ),
                )
                if price_of(p, "monthly") or price_of(p, "annual")
            ],
            "invoices": [invoice_out(invoice, name) for invoice, name in invoices],
            "history": [
                {
                    "id": e.id,
                    "event": e.event,
                    "from_plan": e.from_plan,
                    "to_plan": e.to_plan,
                    "from_period_end": e.from_period_end,
                    "to_period_end": e.to_period_end,
                    "note": e.note,
                    "created_at": e.created_at,
                }
                for e in events
            ],
        }


@router.post("/subscription/request", status_code=201)
def request_plan(body: PlanRequest, principal: Principal = Depends(tenant_user)) -> dict:
    """Choose, renew, upgrade or downgrade: issues an invoice to pay by bank transfer."""
    if principal.role != "owner":
        raise HTTPException(403, "Only the account owner can change the plan")
    with session_scope(principal.tenant_id) as s:
        plan = s.scalar(
            select(SubscriptionPlan).where(
                SubscriptionPlan.code == body.plan_code, SubscriptionPlan.active, SubscriptionPlan.code != "trial"
            )
        )
        amount = price_of(plan, body.cycle) if plan else None
        if amount is None:
            raise HTTPException(404, "That plan is not available")
        # One open invoice at a time: asking again replaces the unpaid one.
        s.execute(update(Invoice).where(Invoice.status == "issued").values(status="cancelled"))
        number = s.scalar(text("SELECT 'INV-' || to_char(now(), 'YYYYMM') || '-' || lpad(nextval('invoice_number_seq')::text, 5, '0')"))
        invoice = Invoice(
            tenant_id=principal.tenant_id, number=number, plan_id=plan.id, cycle=body.cycle, amount=amount,
            currency=plan.prices.get("currency", ""), status="issued", due_date=_today() + timedelta(days=INVOICE_DUE_DAYS),
        )  # fmt: skip
        s.add(invoice)
        s.flush()
        audit(s, "invoice.issued", tenant_id=principal.tenant_id, user_id=principal.user_id, detail={"number": number})
        return invoice_out(invoice, plan.name)


def record_payment(s: Session, invoice: Invoice, *, actor_user_id: uuid.UUID | None = None) -> Subscription:
    """Marks the invoice paid and switches the tenant to the plan it paid for. Caller writes the payment row."""
    sub = s.scalars(select(Subscription).where(Subscription.tenant_id == invoice.tenant_id).with_for_update()).one()
    old_plan = s.get(SubscriptionPlan, sub.plan_id)
    new_plan = s.get(SubscriptionPlan, invoice.plan_id)
    old_period_end = sub.period_end
    today = _today()
    renewing = sub.status == "active" and sub.plan_id == invoice.plan_id and sub.period_end >= today
    start = sub.period_end if renewing else today  # a renewal extends; a new plan starts today
    sub.plan_id, sub.status, sub.cycle = invoice.plan_id, "active", invoice.cycle
    sub.period_start = sub.period_start if renewing else today
    sub.period_end = start + timedelta(days=CYCLE_DAYS[invoice.cycle])
    invoice.status, invoice.paid_at = "paid", datetime.now(timezone.utc)
    s.add(
        SubscriptionEvent(
            tenant_id=invoice.tenant_id,
            subscription_id=sub.id,
            actor_user_id=actor_user_id,
            event="renewed" if renewing else "upgraded",
            from_plan=old_plan.code if old_plan else None,
            to_plan=new_plan.code if new_plan else None,
            from_period_end=old_period_end,
            to_period_end=sub.period_end,
            note=f"Invoice {invoice.number} ({invoice.cycle})",
        )
    )
    owner = s.scalar(select(User.id).where(User.tenant_id == invoice.tenant_id, User.role == "owner"))
    if owner:
        notify.notify(s, invoice.tenant_id, owner, "payment_received",
                      f"Payment for {invoice.number} received. Your plan is active until {sub.period_end}.")  # fmt: skip
    return sub


def expire_subscriptions() -> dict[str, int]:
    """Daily: remind owners a few days before the period ends, and mark ended periods as expired."""
    today = _today()
    reminded = expired = 0
    with session_scope(bypass=True) as s:
        rows = s.execute(
            select(Subscription, SubscriptionPlan.code, User.id)
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .join(User, (User.tenant_id == Subscription.tenant_id) & (User.role == "owner"))
            .where(Subscription.status.in_(("trialing", "active")), Subscription.period_end <= today + timedelta(days=REMIND_DAYS_BEFORE))
        ).all()
        for sub, plan_code, owner in rows:
            if sub.period_end < today:
                sub.status = "expired"
                s.add(
                    SubscriptionEvent(
                        tenant_id=sub.tenant_id,
                        subscription_id=sub.id,
                        event="expired",
                        from_plan=plan_code,
                        to_plan=plan_code,
                        from_period_end=sub.period_end,
                        to_period_end=sub.period_end,
                        note="Subscription period ended",
                    )
                )
                notify.notify(s, sub.tenant_id, owner, "subscription_expired",
                              "Your plan has ended. Choose a plan to keep creating and publishing posts.")  # fmt: skip
                expired += 1
            elif sub.period_end == today + timedelta(days=REMIND_DAYS_BEFORE):  # exactly once per period
                notify.notify(s, sub.tenant_id, owner, "subscription_expiring",
                              f"Your plan ends on {sub.period_end}. Choose a plan to continue without interruption.")  # fmt: skip
                reminded += 1
        tenants = {sub.tenant_id for sub, _, _ in rows}
    for tenant_id in tenants:
        notify.deliver(tenant_id)
    return {"reminded": reminded, "expired": expired}


@router.get("/analytics")
def analytics(principal: Principal = Depends(tenant_user)) -> dict:
    """The doctor's content pipeline in numbers. Platform engagement (likes, reach) is not collected."""
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        mine = ContentPost.doctor_id == doctor.id
        by_status = dict(s.execute(select(ContentPost.status, func.count()).where(mine).group_by(ContentPost.status)).all())
        month = func.to_char(func.date_trunc("month", PublishingJob.published_at), "YYYY-MM")
        published = s.execute(
            select(month, PublishingJob.platform, func.count())
            .join(ContentPost, ContentPost.id == PublishingJob.post_id)
            .where(mine, PublishingJob.status == "published",
                   PublishingJob.published_at >= func.now() - text("interval '6 months'"))  # fmt: skip
            .group_by(month, PublishingJob.platform)
            .order_by(month)
        ).all()
        # How long drafts wait for the doctor: created -> first decision.
        waiting = s.scalar(
            text(
                "SELECT round(avg(extract(epoch FROM a.decided_at - v.created_at)) / 3600, 1) "
                "FROM approval_requests a JOIN content_versions v ON v.id = a.version_id "
                "JOIN content_posts p ON p.id = a.post_id "
                "WHERE p.doctor_id = :doctor AND a.decided_at IS NOT NULL"
            ),
            {"doctor": doctor.id},
        )
        return {
            "posts_by_status": by_status,
            "total_posts": sum(by_status.values()),
            "published_by_month": [{"month": m, "platform": p, "count": c} for m, p, c in published],
            "average_hours_to_decision": waiting,
        }
