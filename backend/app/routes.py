"""Platform-admin API: metrics, tenants, plans, invoices and payments, problems, system health.

Every route requires the platform_admin role and reads across tenants on purpose;
every change is written to the audit log.
"""
import json
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

import redis
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text

from app import billing, notify, storage
from app.auth import Principal, platform_admin
from app.config import settings
from app.db import audit, engine, session_scope
from app.models import (
    ContentPost, DoctorProfile, Invoice, Payment, PublishingJob, SafetyFlag, ContentVersion, Subscription,
    SubscriptionPlan, Tenant, UsageRecord, User,
)  # fmt: skip

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

PROBLEM_STATES = ("failed", "needs_attention", "publishing_failed")
THIS_MONTH = func.date_trunc("month", func.now())


def _costs(s, tenant_id: uuid.UUID | None = None) -> dict:
    """AI usage this month, with an estimated cost from the configured price list (AI_PRICES)."""
    prices = json.loads(settings.ai_prices)
    query = select(
        UsageRecord.kind, UsageRecord.model, func.sum(UsageRecord.input_tokens), func.sum(UsageRecord.output_tokens),
        func.sum(UsageRecord.units), func.count(),
    ).where(func.date_trunc("month", UsageRecord.created_at) == THIS_MONTH)  # fmt: skip
    if tenant_id:
        query = query.where(UsageRecord.tenant_id == tenant_id)
    rows, total, unpriced = [], 0.0, set()
    for kind, model, tokens_in, tokens_out, units, calls in s.execute(query.group_by(UsageRecord.kind, UsageRecord.model)):
        price = prices.get(model)
        cost = None
        if price:
            cost = (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000
            if kind == "research":
                cost += units * prices.get("web_search", 0)
            total += cost
        else:
            unpriced.add(model)
        rows.append({"kind": kind, "model": model, "calls": calls, "input_tokens": tokens_in, "output_tokens": tokens_out,
                     "units": units, "estimated_cost_usd": None if cost is None else round(cost, 4)})  # fmt: skip
    return {"rows": rows, "estimated_total_usd": round(total, 2), "models_without_a_price": sorted(unpriced)}


def _price(prices: dict, kind: str, model: str, tokens_in: int, tokens_out: int, units: int) -> float | None:
    price = prices.get(model)
    if not price:
        return None
    cost = (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000
    return cost + (units * prices.get("web_search", 0) if kind == "research" else 0)


@router.get("/usage")
def usage(days: int = Query(default=30, ge=7, le=90), principal: Principal = Depends(platform_admin)) -> dict:
    """AI provider status, tokens and estimated cost: this month, per day and per tenant."""
    prices = json.loads(settings.ai_prices)
    sums = (func.sum(UsageRecord.input_tokens), func.sum(UsageRecord.output_tokens), func.sum(UsageRecord.units), func.count())
    with session_scope(bypass=True) as s:
        daily: dict[str, dict] = {}
        day = func.date(UsageRecord.created_at)
        for when, kind, model, tokens_in, tokens_out, units, calls in s.execute(
            select(day, UsageRecord.kind, UsageRecord.model, *sums)
            .where(UsageRecord.created_at >= func.now() - text(f"interval '{days} days'"))
            .group_by(day, UsageRecord.kind, UsageRecord.model)
            .order_by(day)
        ):
            row = daily.setdefault(str(when), {"date": str(when), "calls": 0, "tokens": 0, "estimated_cost_usd": 0.0})
            row["calls"] += calls
            row["tokens"] += tokens_in + tokens_out
            row["estimated_cost_usd"] = round(row["estimated_cost_usd"] + (_price(prices, kind, model, tokens_in, tokens_out, units) or 0), 4)

        tenants: dict[str, dict] = {}
        for name, kind, model, tokens_in, tokens_out, units, calls in s.execute(
            select(Tenant.name, UsageRecord.kind, UsageRecord.model, *sums)
            .join(Tenant, Tenant.id == UsageRecord.tenant_id)
            .where(func.date_trunc("month", UsageRecord.created_at) == THIS_MONTH)
            .group_by(Tenant.name, UsageRecord.kind, UsageRecord.model)
        ):
            row = tenants.setdefault(name, {"tenant": name, "calls": 0, "tokens": 0, "estimated_cost_usd": 0.0})
            row["calls"] += calls
            row["tokens"] += tokens_in + tokens_out
            row["estimated_cost_usd"] = round(row["estimated_cost_usd"] + (_price(prices, kind, model, tokens_in, tokens_out, units) or 0), 4)

        month = _costs(s)
        posts = s.scalar(
            select(func.count()).select_from(ContentPost).where(func.date_trunc("month", ContentPost.created_at) == THIS_MONTH)
        )
    key = settings.openai_api_key
    return {
        "provider": {
            "name": "OpenAI",
            "key_configured": bool(key),
            # Enough to tell which key is in use, never the key itself.
            "key_ending": key[-4:] if len(key) >= 12 else None,
            "text_model": settings.openai_model,
            "image_model": settings.openai_image_model,
            "price_list": prices,
        },
        "this_month": {
            **month,
            "calls": sum(r["calls"] for r in month["rows"]),
            "input_tokens": sum(r["input_tokens"] for r in month["rows"]),
            "output_tokens": sum(r["output_tokens"] for r in month["rows"]),
            "posts": posts,
            "estimated_cost_per_post_usd": round(month["estimated_total_usd"] / posts, 3) if posts else None,
        },
        "daily": list(daily.values()),
        "tenants": sorted(tenants.values(), key=lambda r: r["estimated_cost_usd"], reverse=True)[:25],
    }


@router.get("/metrics")
def metrics(principal: Principal = Depends(platform_admin)) -> dict:
    with session_scope(bypass=True) as s:
        subs = dict(s.execute(select(Subscription.status, func.count()).group_by(Subscription.status)).all())
        posts = dict(s.execute(select(ContentPost.status, func.count()).group_by(ContentPost.status)).all())
        # Monthly recurring revenue: active paid subscriptions at their plan's current price, per currency.
        mrr: dict[str, float] = {}
        for prices, cycle in s.execute(
            select(SubscriptionPlan.prices, Subscription.cycle)
            .join(Subscription, Subscription.plan_id == SubscriptionPlan.id)
            .where(Subscription.status == "active", Subscription.period_end >= func.current_date())
        ):
            monthly = float(prices.get("monthly") or 0) if cycle == "monthly" else float(prices.get("annual") or 0) / 12
            currency = prices.get("currency", "")
            mrr[currency] = round(mrr.get(currency, 0) + monthly, 2)
        return {
            "doctors": s.scalar(select(func.count()).select_from(DoctorProfile)),
            "tenants": s.scalar(select(func.count()).select_from(Tenant)),
            "subscriptions": subs,
            "monthly_recurring_revenue": mrr,
            "invoices_awaiting_payment": s.scalar(select(func.count()).select_from(Invoice).where(Invoice.status == "issued")),
            "posts_total": sum(posts.values()),
            "posts_awaiting_approval": posts.get("awaiting_approval", 0),
            "posts_published": posts.get("published", 0),
            "posts_with_problems": sum(posts.get(state, 0) for state in PROBLEM_STATES),
            "publishing_jobs_failed": s.scalar(
                select(func.count()).select_from(PublishingJob).where(PublishingJob.status == "failed")
            ),
            "high_safety_flags_30_days": s.scalar(
                select(func.count())
                .select_from(SafetyFlag)
                .where(SafetyFlag.severity == "high", SafetyFlag.created_at >= func.now() - text("interval '30 days'"))
            ),
            "ai_usage_this_month": _costs(s),
        }


@router.get("/health")
def health(principal: Principal = Depends(platform_admin)) -> dict:
    """Is each thing the product depends on reachable right now?"""
    result: dict = {}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        result["database"] = "ok"
    except Exception as error:
        result["database"] = f"down: {type(error).__name__}"
    try:
        queue = redis.Redis.from_url(settings.redis_url, socket_timeout=2)
        queue.ping()
        result["queue"] = "ok"
        result["jobs_waiting"] = queue.llen("celery")
    except Exception as error:
        result["queue"] = f"down: {type(error).__name__}"
    try:
        storage._client.head_bucket(Bucket=settings.s3_bucket)
        result["storage"] = "ok"
    except Exception as error:
        result["storage"] = f"down: {type(error).__name__}"
    result["ai_provider"] = "configured" if settings.openai_api_key else "no API key"
    result["facebook_connect"] = "configured" if settings.meta_app_id and settings.token_encryption_key else "not configured"
    result["email"] = "configured" if settings.smtp_host else "not configured (emails are only logged in development)"
    return result


# --- tenants ----------------------------------------------------------------------


@router.get("/tenants")
def list_tenants(
    q: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, pattern="^(trialing|active|past_due|expired|cancelled)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(platform_admin),
) -> dict:
    with session_scope(bypass=True) as s:
        posts = (
            select(ContentPost.tenant_id, func.count().label("n"))
            .where(func.date_trunc("month", ContentPost.created_at) == THIS_MONTH)
            .group_by(ContentPost.tenant_id)
            .subquery()
        )
        query = (
            select(Tenant.id, Tenant.name, Tenant.kind, Tenant.status, Tenant.created_at, Subscription.status,
                   SubscriptionPlan.name, Subscription.period_end, func.coalesce(posts.c.n, 0))  # fmt: skip
            .outerjoin(Subscription, Subscription.tenant_id == Tenant.id)
            .outerjoin(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .outerjoin(posts, posts.c.tenant_id == Tenant.id)
            .order_by(Tenant.created_at.desc())
        )
        if q:
            query = query.where(Tenant.name.icontains(q, autoescape=True))
        if status:
            query = query.where(Subscription.status == status)
        total = s.scalar(select(func.count()).select_from(query.subquery()))
        rows = s.execute(query.limit(limit).offset(offset)).all()
        audit(s, "admin.tenants.listed", user_id=principal.user_id)
    return {
        "items": [
            {"id": r[0], "name": r[1], "kind": r[2], "status": r[3], "created_at": r[4], "subscription_status": r[5],
             "plan": r[6], "period_end": r[7], "posts_this_month": r[8]}  # fmt: skip
            for r in rows
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/tenants/{tenant_id}")
def tenant_detail(tenant_id: uuid.UUID, principal: Principal = Depends(platform_admin)) -> dict:
    with session_scope(bypass=True) as s:
        tenant = s.get(Tenant, tenant_id)
        if tenant is None:
            raise HTTPException(404, "Tenant not found")
        users = s.execute(select(User.email, User.role, User.is_active).where(User.tenant_id == tenant_id)).all()
        posts = dict(
            s.execute(
                select(ContentPost.status, func.count()).where(ContentPost.tenant_id == tenant_id).group_by(ContentPost.status)
            ).all()
        )
        audit(s, "admin.tenant.viewed", tenant_id=tenant_id, user_id=principal.user_id)
        return {
            "id": tenant.id, "name": tenant.name, "status": tenant.status, "created_at": tenant.created_at,
            "users": [{"email": e, "role": r, "active": a} for e, r, a in users],
            "posts_by_status": posts,
            "ai_usage_this_month": _costs(s, tenant_id),
        }  # fmt: skip


@router.post("/tenants/{tenant_id}/{action}")
def set_tenant_status(tenant_id: uuid.UUID, action: str, principal: Principal = Depends(platform_admin)) -> dict:
    """Suspend: the tenant's users are signed out and nothing of theirs is generated or published."""
    if action not in ("suspend", "activate"):
        raise HTTPException(404, "Unknown action")
    with session_scope(bypass=True) as s:
        tenant = s.get(Tenant, tenant_id)
        if tenant is None:
            raise HTTPException(404, "Tenant not found")
        tenant.status = "suspended" if action == "suspend" else "active"
        audit(s, f"admin.tenant.{action}", tenant_id=tenant_id, user_id=principal.user_id)
        return {"id": tenant.id, "status": tenant.status}


# --- plans ------------------------------------------------------------------------


class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    limits: dict
    prices: dict
    trial_days: int = Field(default=0, ge=0, le=365)
    active: bool = False

    @field_validator("prices")
    @classmethod
    def _prices(cls, value: dict) -> dict:
        if set(value) - {"currency", "monthly", "annual"}:
            raise ValueError("prices may contain currency, monthly and annual")
        for cycle in ("monthly", "annual"):
            if cycle in value and (not isinstance(value[cycle], (int, float)) or value[cycle] < 0):
                raise ValueError(f"{cycle} must be a number, 0 or more")
        return value

    @field_validator("limits")
    @classmethod
    def _limits(cls, value: dict) -> dict:
        for key in ("posts_per_month", "social_accounts", "revisions_per_post", "ai_topic_requests_per_day"):
            if key in value and (not isinstance(value[key], int) or value[key] < 0):
                raise ValueError(f"{key} must be a whole number, 0 or more")
        for key in ("formats", "languages"):
            if key in value and not (isinstance(value[key], list) and all(isinstance(v, str) for v in value[key])):
                raise ValueError(f"{key} must be a list of codes")
        return value


def _plan_out(plan: SubscriptionPlan, subscribers: int = 0) -> dict:
    return {"code": plan.code, "name": plan.name, "limits": plan.limits, "prices": plan.prices,
            "trial_days": plan.trial_days, "active": plan.active, "subscribers": subscribers}  # fmt: skip


@router.get("/plans")
def list_plans(principal: Principal = Depends(platform_admin)) -> list[dict]:
    with session_scope(bypass=True) as s:
        counts = dict(s.execute(select(Subscription.plan_id, func.count()).group_by(Subscription.plan_id)).all())
        plans = s.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.created_at))
        return [_plan_out(p, counts.get(p.id, 0)) for p in plans]


@router.put("/plans/{code}")
def save_plan(code: str, body: PlanIn, principal: Principal = Depends(platform_admin)) -> dict:
    """Create or change a plan. Changes to limits apply to current subscribers immediately."""
    if not code.replace("_", "").isalnum() or len(code) > 40:
        raise HTTPException(422, "Plan code: letters, digits and underscores only")
    if body.active and code != "trial" and not (body.prices.get("monthly") or body.prices.get("annual")):
        raise HTTPException(422, "Set a monthly or annual price before switching the plan on")
    with session_scope(bypass=True) as s:
        plan = s.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == code))
        if plan is None:
            plan = SubscriptionPlan(code=code)
            s.add(plan)
        if code == "trial" and not body.active:
            raise HTTPException(422, "The trial plan must stay on: new accounts start on it")
        plan.name, plan.limits, plan.prices = body.name, body.limits, body.prices
        plan.trial_days, plan.active = body.trial_days, body.active
        audit(s, "admin.plan.saved", user_id=principal.user_id, detail={"code": code, **body.model_dump()})
        s.flush()
        return _plan_out(plan)


# --- invoices and payments --------------------------------------------------------


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0)
    reference: str | None = Field(default=None, max_length=200)
    received_on: date


@router.get("/invoices")
def list_invoices(
    status: str | None = Query(default=None, pattern="^(issued|paid|cancelled)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(platform_admin),
) -> list[dict]:
    with session_scope(bypass=True) as s:
        query = (
            select(Invoice, SubscriptionPlan.name, Tenant.name)
            .join(SubscriptionPlan, SubscriptionPlan.id == Invoice.plan_id)
            .join(Tenant, Tenant.id == Invoice.tenant_id)
            .order_by(Invoice.created_at.desc())
        )
        if status:
            query = query.where(Invoice.status == status)
        return [
            {**billing.invoice_out(invoice, plan), "tenant": tenant, "tenant_id": invoice.tenant_id}
            for invoice, plan, tenant in s.execute(query.limit(limit).offset(offset))
        ]


@router.post("/invoices/{invoice_id}/pay")
def record_payment(invoice_id: uuid.UUID, body: PaymentIn, principal: Principal = Depends(platform_admin)) -> dict:
    """Record a bank transfer you have received. This activates the plan the invoice was for."""
    with session_scope(bypass=True) as s:
        invoice = s.get(Invoice, invoice_id, with_for_update=True)
        if invoice is None:
            raise HTTPException(404, "Invoice not found")
        if invoice.status != "issued":
            raise HTTPException(409, f"Invoice is already {invoice.status}")
        if body.amount < invoice.amount:
            raise HTTPException(422, f"The invoice is for {invoice.amount} {invoice.currency}")
        if body.received_on > datetime.now(timezone.utc).date():
            raise HTTPException(422, "received_on cannot be in the future")
        s.add(Payment(tenant_id=invoice.tenant_id, invoice_id=invoice.id, amount=body.amount, reference=body.reference,
                      received_on=body.received_on, recorded_by=principal.user_id))  # fmt: skip
        sub = billing.record_payment(s, invoice)
        audit(s, "admin.payment.recorded", tenant_id=invoice.tenant_id, user_id=principal.user_id,
              detail={"invoice": invoice.number, "amount": str(body.amount), "reference": body.reference})  # fmt: skip
        result = {"invoice": invoice.number, "status": invoice.status, "plan_active_until": sub.period_end}
        tenant_id = invoice.tenant_id
    notify.deliver(tenant_id)
    return result


@router.post("/invoices/{invoice_id}/cancel")
def cancel_invoice(invoice_id: uuid.UUID, principal: Principal = Depends(platform_admin)) -> dict:
    with session_scope(bypass=True) as s:
        invoice = s.get(Invoice, invoice_id, with_for_update=True)
        if invoice is None:
            raise HTTPException(404, "Invoice not found")
        if invoice.status != "issued":
            raise HTTPException(409, f"Invoice is already {invoice.status}")
        invoice.status = "cancelled"
        audit(s, "admin.invoice.cancelled", tenant_id=invoice.tenant_id, user_id=principal.user_id,
              detail={"invoice": invoice.number})  # fmt: skip
        return {"invoice": invoice.number, "status": invoice.status}


# --- problems that need a person ---------------------------------------------------


@router.get("/issues")
def issues(principal: Principal = Depends(platform_admin)) -> dict:
    """Failed generation, failed publishing and high-severity safety flags, newest first."""
    with session_scope(bypass=True) as s:
        posts = s.execute(
            select(ContentPost.id, ContentPost.title, ContentPost.status, ContentPost.error, ContentPost.updated_at, Tenant.name)
            .join(Tenant, Tenant.id == ContentPost.tenant_id)
            .where(ContentPost.status.in_(PROBLEM_STATES))
            .order_by(ContentPost.updated_at.desc())
            .limit(50)
        ).all()
        jobs = s.execute(
            select(PublishingJob.id, PublishingJob.platform, PublishingJob.account_name, PublishingJob.error,
                   PublishingJob.updated_at, ContentPost.title, Tenant.name)  # fmt: skip
            .join(ContentPost, ContentPost.id == PublishingJob.post_id)
            .join(Tenant, Tenant.id == PublishingJob.tenant_id)
            .where(PublishingJob.status == "failed")
            .order_by(PublishingJob.updated_at.desc())
            .limit(50)
        ).all()
        flags = s.execute(
            select(SafetyFlag.category, SafetyFlag.message, SafetyFlag.created_at, ContentPost.title, ContentPost.status, Tenant.name)
            .join(ContentVersion, ContentVersion.id == SafetyFlag.version_id)
            .join(ContentPost, ContentPost.id == ContentVersion.post_id)
            .join(Tenant, Tenant.id == SafetyFlag.tenant_id)
            .where(SafetyFlag.severity == "high")
            .order_by(SafetyFlag.created_at.desc())
            .limit(50)
        ).all()
    return {
        "posts": [{"id": r[0], "title": r[1], "status": r[2], "error": r[3], "at": r[4], "tenant": r[5]} for r in posts],
        "publishing": [{"id": r[0], "platform": r[1], "account": r[2], "error": r[3], "at": r[4], "post": r[5],
                        "tenant": r[6]} for r in jobs],  # fmt: skip
        "safety_flags": [{"category": r[0], "message": r[1], "at": r[2], "post": r[3], "post_status": r[4],
                          "tenant": r[5]} for r in flags],  # fmt: skip
    }
