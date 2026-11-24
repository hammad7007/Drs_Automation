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
from app.models import ContentPost, Invoice, PublishingJob, Subscription, SubscriptionPlan, User
from app.onboarding import get_doctor

router = APIRouter(prefix="/api/v1", tags=["billing"])

CYCLE_DAYS = {"monthly": 30, "annual": 365}  # ponytail: fixed-length periods, not calendar months
INVOICE_DUE_DAYS = 7
REMIND_DAYS_BEFORE = 5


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
        used = s.scalar(
            select(func.count())
            .select_from(ContentPost)
            .where(func.date_trunc("month", ContentPost.created_at) == func.date_trunc("month", func.now()))
        )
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
        return {
            "plan": {"code": plan.code, "name": plan.name, "limits": plan.limits},
            "status": "expired" if sub.period_end < _today() and sub.status in ("trialing", "active") else sub.status,
            "cycle": sub.cycle,
            "period_end": sub.period_end,
            "posts_this_month": used,
            "posts_limit": plan.limits.get("posts_per_month", 0),
            # Only plans an admin has priced and switched on can be chosen.
            "plans": [
                {"code": p.code, "name": p.name, "limits": p.limits, "currency": p.prices.get("currency", ""),
                 "monthly": price_of(p, "monthly"), "annual": price_of(p, "annual")}  # fmt: skip
                for p in plans
                if price_of(p, "monthly") or price_of(p, "annual")
            ],
            "invoices": [invoice_out(invoice, name) for invoice, name in invoices],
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


def record_payment(s: Session, invoice: Invoice) -> Subscription:
    """Marks the invoice paid and switches the tenant to the plan it paid for. Caller writes the payment row."""
    sub = s.scalars(select(Subscription).where(Subscription.tenant_id == invoice.tenant_id)).one()
    today = _today()
    renewing = sub.status == "active" and sub.plan_id == invoice.plan_id and sub.period_end >= today
    start = sub.period_end if renewing else today  # a renewal extends; a new plan starts today
    sub.plan_id, sub.status, sub.cycle = invoice.plan_id, "active", invoice.cycle
    sub.period_start = sub.period_start if renewing else today
    sub.period_end = start + timedelta(days=CYCLE_DAYS[invoice.cycle])
    invoice.status, invoice.paid_at = "paid", datetime.now(timezone.utc)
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
            select(Subscription, User.id)
            .join(User, (User.tenant_id == Subscription.tenant_id) & (User.role == "owner"))
            .where(Subscription.status.in_(("trialing", "active")), Subscription.period_end <= today + timedelta(days=REMIND_DAYS_BEFORE))
        ).all()
        for sub, owner in rows:
            if sub.period_end < today:
                sub.status = "expired"
                notify.notify(s, sub.tenant_id, owner, "subscription_expired",
                              "Your plan has ended. Choose a plan to keep creating and publishing posts.")  # fmt: skip
                expired += 1
            elif sub.period_end == today + timedelta(days=REMIND_DAYS_BEFORE):  # exactly once per period
                notify.notify(s, sub.tenant_id, owner, "subscription_expiring",
                              f"Your plan ends on {sub.period_end}. Choose a plan to continue without interruption.")  # fmt: skip
                reminded += 1
        tenants = {sub.tenant_id for sub, _ in rows}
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
