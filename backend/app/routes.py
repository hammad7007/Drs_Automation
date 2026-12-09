"""Platform-admin API: RBAC, dashboard KPIs, user management, AI token/cost monitoring,
subscription lifecycle management, plans, invoices/payments, issues, CSV exports, and system health.

RBAC hierarchy (stored on users.admin_role for platform_admin accounts):
- support_ops: read-only operational visibility across users, usage, subscriptions, issues, exports.
- admin: operational mutations (activate/deactivate/suspend users & tenants, manage subscriptions, record payments).
- super_admin: full governance (plans & pricing, assigning admin roles).
"""
import csv
import io
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

import redis
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select, text

from app import billing, notify, pricing, storage
from app.auth import ADMIN_ROLE_RANK, Principal, require_admin
from app.config import settings
from app.db import audit, engine, session_scope
from app.models import (
    ApprovalFeedback, AuditLog, ContentPost, ContentVersion, DoctorProfile, Invoice, Payment, PublishingJob,
    ResearchCache, SafetyFlag, SessionRow, Subscription, SubscriptionEvent, SubscriptionPlan, Tenant, UsageRecord, User,
)  # fmt: skip

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

admin_read = require_admin("support_ops")
admin_write = require_admin("admin")
super_admin_only = require_admin("super_admin")

PROBLEM_STATES = ("failed", "needs_attention", "publishing_failed")
THIS_MONTH = func.date_trunc("month", func.now())


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _costs(s, tenant_id: uuid.UUID | None = None, *, since: datetime | None = None) -> dict:
    """AI usage with estimated USD cost from actual provider tokens + AI_PRICES."""
    prices = pricing.load_prices()
    query = select(
        UsageRecord.kind,
        UsageRecord.model,
        func.sum(UsageRecord.input_tokens),
        func.sum(UsageRecord.output_tokens),
        func.sum(UsageRecord.units),
        func.count(),
    )
    if since is not None:
        query = query.where(UsageRecord.created_at >= since)
    else:
        query = query.where(func.date_trunc("month", UsageRecord.created_at) == THIS_MONTH)
    if tenant_id:
        query = query.where(UsageRecord.tenant_id == tenant_id)
    rows, total, unpriced = [], 0.0, set()
    for kind, model, tokens_in, tokens_out, units, calls in s.execute(query.group_by(UsageRecord.kind, UsageRecord.model)):
        cost = pricing.estimate_cost_usd(kind, model, int(tokens_in), int(tokens_out), int(units), prices=prices)
        if cost is not None:
            total += cost
        else:
            unpriced.add(model)
        rows.append(
            {
                "kind": kind,
                "model": model,
                "calls": int(calls),
                "input_tokens": int(tokens_in),
                "output_tokens": int(tokens_out),
                "units": int(units),
                "estimated_cost_usd": None if cost is None else round(cost, 4),
            }
        )
    return {"rows": rows, "estimated_total_usd": round(total, 2), "models_without_a_price": sorted(unpriced)}


def _csv_response(filename: str, headers: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- AI token & cost monitoring ----------------------------------------------------


@router.get("/usage")
def usage(
    days: int = Query(default=30, ge=1, le=365),
    period: Literal["daily", "weekly", "monthly"] = Query(default="daily"),
    principal: Principal = Depends(admin_read),
) -> dict:
    """Comprehensive AI provider status, token consumption, cost per user/model/workflow, and trends."""
    prices = pricing.load_prices()
    since = datetime.now(timezone.utc) - timedelta(days=days)
    sums = (
        func.sum(UsageRecord.input_tokens),
        func.sum(UsageRecord.output_tokens),
        func.sum(UsageRecord.units),
        func.count(),
        func.avg(UsageRecord.duration_ms),
    )

    with session_scope(bypass=True) as s:
        # 1. Daily series (kept for backward compatibility) + requested period series
        daily: dict[str, dict] = {}
        day_col = func.date(UsageRecord.created_at)
        for when, kind, model, tokens_in, tokens_out, units, calls, _ in s.execute(
            select(day_col, UsageRecord.kind, UsageRecord.model, *sums)
            .where(UsageRecord.created_at >= since)
            .group_by(day_col, UsageRecord.kind, UsageRecord.model)
            .order_by(day_col)
        ):
            row = daily.setdefault(
                str(when),
                {"date": str(when), "calls": 0, "input_tokens": 0, "output_tokens": 0, "tokens": 0, "estimated_cost_usd": 0.0},
            )
            c_val = pricing.estimate_cost_usd(kind, model, int(tokens_in), int(tokens_out), int(units), prices=prices) or 0.0
            row["calls"] += int(calls)
            row["input_tokens"] += int(tokens_in)
            row["output_tokens"] += int(tokens_out)
            row["tokens"] += int(tokens_in) + int(tokens_out)
            row["estimated_cost_usd"] = round(row["estimated_cost_usd"] + c_val, 4)

        trunc_unit = {"daily": "day", "weekly": "week", "monthly": "month"}[period]
        bucket_col = func.date_trunc(trunc_unit, UsageRecord.created_at)
        series_map: dict[str, dict] = {}
        for bucket, kind, model, tokens_in, tokens_out, units, calls, _ in s.execute(
            select(bucket_col, UsageRecord.kind, UsageRecord.model, *sums)
            .where(UsageRecord.created_at >= since)
            .group_by(bucket_col, UsageRecord.kind, UsageRecord.model)
            .order_by(bucket_col)
        ):
            label = bucket.date().isoformat() if hasattr(bucket, "date") else str(bucket)[:10]
            row = series_map.setdefault(
                label,
                {"date": label, "calls": 0, "input_tokens": 0, "output_tokens": 0, "tokens": 0, "estimated_cost_usd": 0.0},
            )
            c_val = pricing.estimate_cost_usd(kind, model, int(tokens_in), int(tokens_out), int(units), prices=prices) or 0.0
            row["calls"] += int(calls)
            row["input_tokens"] += int(tokens_in)
            row["output_tokens"] += int(tokens_out)
            row["tokens"] += int(tokens_in) + int(tokens_out)
            row["estimated_cost_usd"] = round(row["estimated_cost_usd"] + c_val, 4)

        # 2. Per-model & per-workflow cost breakdown over the selected window
        by_model: dict[str, dict] = {}
        by_workflow: dict[str, dict] = {}
        window_in = window_out = window_calls = 0
        window_cost = 0.0
        for kind, model, tokens_in, tokens_out, units, calls, avg_ms in s.execute(
            select(UsageRecord.kind, UsageRecord.model, *sums)
            .where(UsageRecord.created_at >= since)
            .group_by(UsageRecord.kind, UsageRecord.model)
        ):
            ti, to, un, ca = int(tokens_in), int(tokens_out), int(units), int(calls)
            c_val = pricing.estimate_cost_usd(kind, model, ti, to, un, prices=prices) or 0.0
            window_in += ti
            window_out += to
            window_calls += ca
            window_cost += c_val

            m = by_model.setdefault(
                model,
                {"model": model, "calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0, "_ms_sum": 0.0},
            )
            m["calls"] += ca
            m["input_tokens"] += ti
            m["output_tokens"] += to
            m["total_tokens"] += ti + to
            m["estimated_cost_usd"] = round(m["estimated_cost_usd"] + c_val, 4)
            m["_ms_sum"] += float(avg_ms or 0) * ca

            w = by_workflow.setdefault(
                kind,
                {"kind": kind, "calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0, "_ms_sum": 0.0},
            )
            w["calls"] += ca
            w["input_tokens"] += ti
            w["output_tokens"] += to
            w["total_tokens"] += ti + to
            w["estimated_cost_usd"] = round(w["estimated_cost_usd"] + c_val, 4)
            w["_ms_sum"] += float(avg_ms or 0) * ca

        model_rows = sorted(
            [
                {k: v for k, v in m.items() if k != "_ms_sum"} | {"avg_duration_ms": int(m["_ms_sum"] / m["calls"]) if m["calls"] else 0}
                for m in by_model.values()
            ],
            key=lambda r: r["estimated_cost_usd"],
            reverse=True,
        )
        workflow_rows = sorted(
            [
                {k: v for k, v in w.items() if k != "_ms_sum"} | {"avg_duration_ms": int(w["_ms_sum"] / w["calls"]) if w["calls"] else 0}
                for w in by_workflow.values()
            ],
            key=lambda r: r["estimated_cost_usd"],
            reverse=True,
        )

        # 3. Per-tenant (this month — preserved for compatibility)
        tenants: dict[str, dict] = {}
        for name, kind, model, tokens_in, tokens_out, units, calls, _ in s.execute(
            select(Tenant.name, UsageRecord.kind, UsageRecord.model, *sums)
            .join(Tenant, Tenant.id == UsageRecord.tenant_id)
            .where(func.date_trunc("month", UsageRecord.created_at) == THIS_MONTH)
            .group_by(Tenant.name, UsageRecord.kind, UsageRecord.model)
        ):
            row = tenants.setdefault(name, {"tenant": name, "calls": 0, "tokens": 0, "estimated_cost_usd": 0.0})
            row["calls"] += int(calls)
            row["tokens"] += int(tokens_in) + int(tokens_out)
            row["estimated_cost_usd"] = round(
                row["estimated_cost_usd"]
                + (pricing.estimate_cost_usd(kind, model, int(tokens_in), int(tokens_out), int(units), prices=prices) or 0.0),
                4,
            )

        # 4. Per-doctor / top expensive users in the selected window
        post_counts = dict(
            s.execute(
                select(ContentPost.tenant_id, func.count())
                .where(ContentPost.created_at >= since, ContentPost.status != "failed")
                .group_by(ContentPost.tenant_id)
            ).all()
        )
        rev_counts = dict(
            s.execute(
                select(ApprovalFeedback.tenant_id, func.count())
                .where(
                    ApprovalFeedback.created_at >= since,
                    ApprovalFeedback.kind == "changes",
                    ApprovalFeedback.resulting_version_id.is_not(None),
                )
                .group_by(ApprovalFeedback.tenant_id)
            ).all()
        )
        user_usage: dict[uuid.UUID, dict] = {}
        for tid, tname, uid, email, phone, dname, pcode, kind, model, tokens_in, tokens_out, units, calls in s.execute(
            select(
                Tenant.id,
                Tenant.name,
                User.id,
                User.email,
                User.phone,
                DoctorProfile.display_name,
                SubscriptionPlan.code,
                UsageRecord.kind,
                UsageRecord.model,
                func.sum(UsageRecord.input_tokens),
                func.sum(UsageRecord.output_tokens),
                func.sum(UsageRecord.units),
                func.count(),
            )
            .join(Tenant, Tenant.id == UsageRecord.tenant_id)
            .outerjoin(User, (User.tenant_id == Tenant.id) & (User.role == "owner"))
            .outerjoin(DoctorProfile, DoctorProfile.tenant_id == Tenant.id)
            .outerjoin(Subscription, Subscription.tenant_id == Tenant.id)
            .outerjoin(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .where(UsageRecord.created_at >= since)
            .group_by(
                Tenant.id, Tenant.name, User.id, User.email, User.phone, DoctorProfile.display_name,
                SubscriptionPlan.code, UsageRecord.kind, UsageRecord.model,
            )
        ):
            u = user_usage.setdefault(
                tid,
                {
                    "tenant_id": tid,
                    "user_id": uid,
                    "display_name": dname or tname,
                    "email": email,
                    "phone": phone,
                    "plan": pcode or "trial",
                    "posts": int(post_counts.get(tid, 0)),
                    "revisions": int(rev_counts.get(tid, 0)),
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "models": set(),
                    "estimated_cost_usd": 0.0,
                },
            )
            ti, to, un, ca = int(tokens_in), int(tokens_out), int(units), int(calls)
            u["calls"] += ca
            u["input_tokens"] += ti
            u["output_tokens"] += to
            u["total_tokens"] += ti + to
            u["models"].add(model)
            u["estimated_cost_usd"] = round(
                u["estimated_cost_usd"] + (pricing.estimate_cost_usd(kind, model, ti, to, un, prices=prices) or 0.0),
                4,
            )

        top_users = sorted(
            [
                {
                    **{k: v for k, v in u.items() if k != "models"},
                    "models": sorted(u["models"]),
                    "avg_cost_per_post_usd": round(u["estimated_cost_usd"] / u["posts"], 4) if u["posts"] else None,
                }
                for u in user_usage.values()
            ],
            key=lambda r: r["estimated_cost_usd"],
            reverse=True,
        )[:50]

        month = _costs(s)
        posts_month = int(
            s.scalar(
                select(func.count()).select_from(ContentPost).where(func.date_trunc("month", ContentPost.created_at) == THIS_MONTH)
            )
            or 0
        )
        posts_window = int(
            s.scalar(
                select(func.count())
                .select_from(ContentPost)
                .where(ContentPost.created_at >= since, ContentPost.status != "failed")
            )
            or 0
        )
        avg_gen_ms = s.scalar(
            select(func.avg(ContentPost.generation_ms)).where(
                ContentPost.created_at >= since, ContentPost.generation_ms.is_not(None)
            )
        )
        cache_entries = int(s.scalar(select(func.count()).select_from(ResearchCache)) or 0)
        cache_hits = int(s.scalar(select(func.coalesce(func.sum(ResearchCache.hit_count), 0))) or 0)

    key = settings.openai_api_key
    active_user_count = len(user_usage)
    return {
        "provider": {
            "name": "OpenAI",
            "key_configured": bool(key),
            "key_ending": key[-4:] if len(key) >= 12 else None,
            "text_model": settings.openai_model,
            "fast_model": settings.openai_fast_model,
            "image_model": settings.openai_image_model,
            "image_quality": settings.openai_image_quality,
            "research_cache_ttl_days": settings.research_cache_ttl_days,
            "price_list": prices,
        },
        "this_month": {
            **month,
            "calls": sum(r["calls"] for r in month["rows"]),
            "input_tokens": sum(r["input_tokens"] for r in month["rows"]),
            "output_tokens": sum(r["output_tokens"] for r in month["rows"]),
            "posts": posts_month,
            "estimated_cost_per_post_usd": round(month["estimated_total_usd"] / posts_month, 3) if posts_month else None,
        },
        "window": {
            "days": days,
            "period": period,
            "calls": window_calls,
            "input_tokens": window_in,
            "output_tokens": window_out,
            "total_tokens": window_in + window_out,
            "estimated_total_usd": round(window_cost, 4),
            "posts": posts_window,
            "active_users": active_user_count,
            "avg_cost_per_post_usd": round(window_cost / posts_window, 4) if posts_window else None,
            "avg_cost_per_user_usd": round(window_cost / active_user_count, 4) if active_user_count else None,
            "avg_generation_ms": int(avg_gen_ms) if avg_gen_ms else None,
        },
        "cache_stats": {"entries": cache_entries, "total_hits": cache_hits},
        "daily": list(daily.values()),
        "series": list(series_map.values()),
        "by_model": model_rows,
        "by_workflow": workflow_rows,
        "tenants": sorted(tenants.values(), key=lambda r: r["estimated_cost_usd"], reverse=True)[:25],
        "top_users": top_users,
    }


# --- Dashboard KPIs ----------------------------------------------------------------


@router.get("/metrics")
def metrics(
    days: int = Query(default=30, ge=1, le=365),
    principal: Principal = Depends(admin_read),
) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    today = _today()
    with session_scope(bypass=True) as s:
        subs = dict(s.execute(select(Subscription.status, func.count()).group_by(Subscription.status)).all())
        posts = dict(s.execute(select(ContentPost.status, func.count()).group_by(ContentPost.status)).all())

        # Count effective trial, active paid, expired, expiring within 7 days
        trial_users = paid_users = expired_subs = expiring_soon = 0
        for sub_status, period_end, plan_code in s.execute(
            select(Subscription.status, Subscription.period_end, SubscriptionPlan.code)
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        ):
            effective = "expired" if period_end < today and sub_status in ("trialing", "active") else sub_status
            if effective == "expired":
                expired_subs += 1
            elif effective == "trialing" or plan_code == "trial":
                trial_users += 1
            elif effective == "active":
                paid_users += 1
            if effective in ("trialing", "active") and today <= period_end <= today + timedelta(days=7):
                expiring_soon += 1

        total_tenants = int(s.scalar(select(func.count()).select_from(Tenant)) or 0)
        active_users = int(
            s.scalar(
                select(func.count())
                .select_from(User)
                .outerjoin(Tenant, Tenant.id == User.tenant_id)
                .where(User.role != "platform_admin", User.is_active, Tenant.status == "active")
            )
            or 0
        )

        # Monthly recurring revenue: active paid subscriptions at their plan's current price, per currency.
        mrr: dict[str, float] = {}
        for prices_json, cycle in s.execute(
            select(SubscriptionPlan.prices, Subscription.cycle)
            .join(Subscription, Subscription.plan_id == SubscriptionPlan.id)
            .where(Subscription.status == "active", Subscription.period_end >= func.current_date())
        ):
            monthly = float(prices_json.get("monthly") or 0) if cycle == "monthly" else float(prices_json.get("annual") or 0) / 12
            currency = prices_json.get("currency", "")
            mrr[currency] = round(mrr.get(currency, 0) + monthly, 2)

        revenue_collected: dict[str, float] = {}
        for currency, amount in s.execute(
            select(Invoice.currency, func.sum(Payment.amount))
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .where(Payment.created_at >= since)
            .group_by(Invoice.currency)
        ):
            revenue_collected[currency or ""] = round(float(amount or 0), 2)

        window_costs = _costs(s, since=since)
        window_tokens = sum(r["input_tokens"] + r["output_tokens"] for r in window_costs["rows"])
        posts_window = int(
            s.scalar(
                select(func.count())
                .select_from(ContentPost)
                .where(ContentPost.created_at >= since, ContentPost.status != "failed")
            )
            or 0
        )
        avg_gen_ms = s.scalar(
            select(func.avg(ContentPost.generation_ms)).where(ContentPost.generation_ms.is_not(None))
        )
        cache_hits = int(s.scalar(select(func.coalesce(func.sum(ResearchCache.hit_count), 0))) or 0)
        conversion_rate = round((paid_users / total_tenants) * 100.0, 1) if total_tenants else 0.0

        return {
            "admin_role": principal.admin_role or "super_admin",
            "window_days": days,
            "doctors": int(s.scalar(select(func.count()).select_from(DoctorProfile)) or 0),
            "tenants": total_tenants,
            "active_users": active_users,
            "trial_users": trial_users,
            "paid_users": paid_users,
            "expired_subscriptions": expired_subs,
            "expiring_soon_7d": expiring_soon,
            "conversion_rate_pct": conversion_rate,
            "subscriptions": subs,
            "monthly_recurring_revenue": mrr,
            "revenue_collected": revenue_collected,
            "invoices_awaiting_payment": int(
                s.scalar(select(func.count()).select_from(Invoice).where(Invoice.status == "issued")) or 0
            ),
            "posts_total": sum(posts.values()),
            "posts_awaiting_approval": posts.get("awaiting_approval", 0),
            "posts_published": posts.get("published", 0),
            "posts_with_problems": sum(posts.get(state, 0) for state in PROBLEM_STATES),
            "publishing_jobs_failed": int(
                s.scalar(select(func.count()).select_from(PublishingJob).where(PublishingJob.status == "failed")) or 0
            ),
            "high_safety_flags_30_days": int(
                s.scalar(
                    select(func.count())
                    .select_from(SafetyFlag)
                    .where(SafetyFlag.severity == "high", SafetyFlag.created_at >= func.now() - text("interval '30 days'"))
                )
                or 0
            ),
            "ai_usage_this_month": _costs(s),
            "total_tokens_window": window_tokens,
            "total_ai_cost_window_usd": window_costs["estimated_total_usd"],
            "avg_cost_per_post_usd": round(window_costs["estimated_total_usd"] / posts_window, 4) if posts_window else None,
            "avg_cost_per_user_usd": round(window_costs["estimated_total_usd"] / active_users, 4) if active_users else None,
            "avg_generation_ms": int(avg_gen_ms) if avg_gen_ms else None,
            "research_cache_hits": cache_hits,
        }


@router.get("/health")
def health(principal: Principal = Depends(admin_read)) -> dict:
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
    result["ai_provider"] = f"configured ({settings.openai_model} + {settings.openai_fast_model})" if settings.openai_api_key else "no API key"
    result["facebook_connect"] = "configured" if settings.meta_app_id and settings.token_encryption_key else "not configured"
    if settings.waha_configured and settings.whatsapp_provider.lower() in ("waha", "auto"):
        from app import whatsapp as wa_mod

        st = wa_mod._waha_get_status(settings.waha_base_url.rstrip("/"), settings.waha_session, settings.waha_api_key.strip() or None)
        state_str = st.get("status", "OFFLINE")
        result["whatsapp_provider"] = f"WAHA (self-hosted) · {settings.waha_base_url} · session \"{settings.waha_session}\" ({state_str})"
    elif settings.whatsapp_configured:
        result["whatsapp_provider"] = "Meta WhatsApp Business Cloud API (configured)"
    else:
        result["whatsapp_provider"] = "Share Hub active (configure WAHA or Meta Cloud API)"
    result["google_login"] = "configured" if settings.google_configured else "not configured"
    result["sms_login"] = "configured" if settings.sms_configured else ("development preview" if settings.env == "development" else "not configured")
    result["email"] = "configured" if settings.smtp_host else "not configured (emails are only logged in development)"
    return result


# --- A. User Management ------------------------------------------------------------


class UserStatusIn(BaseModel):
    action: Literal["activate", "deactivate", "suspend"]


class AdminRoleIn(BaseModel):
    admin_role: Literal["super_admin", "admin", "support_ops"]


@router.get("/users")
def list_users(
    q: str | None = Query(default=None, max_length=120),
    tier: Literal["trial", "paid", "expired", "admin", "flagged"] | None = Query(default=None),
    status: Literal["active", "deactivated", "suspended"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(admin_read),
) -> dict:
    """List registered doctors & accounts with subscription tier, post counts, AI token/cost totals, and abuse flags."""
    prices = pricing.load_prices()
    today = _today()
    with session_scope(bypass=True) as s:
        rows = s.execute(
            select(
                User.id,
                User.tenant_id,
                User.email,
                User.phone,
                User.phone_verified_at,
                User.signup_ip_hash,
                User.role,
                User.admin_role,
                User.is_active,
                User.created_at,
                Tenant.name,
                Tenant.status,
                DoctorProfile.display_name,
                DoctorProfile.clinic_name,
                DoctorProfile.contact_phone,
                Subscription.status,
                Subscription.period_end,
                SubscriptionPlan.code,
                SubscriptionPlan.name,
            )
            .outerjoin(Tenant, Tenant.id == User.tenant_id)
            .outerjoin(DoctorProfile, DoctorProfile.user_id == User.id)
            .outerjoin(Subscription, Subscription.tenant_id == User.tenant_id)
            .outerjoin(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .order_by(User.created_at.desc())
        ).all()

        # Pre-compute duplicate-signal counts across distinct practices for abuse visibility.
        ip_tenants: dict[str, set[uuid.UUID]] = {}
        clinic_phone_tenants: dict[str, set[uuid.UUID]] = {}
        for r in rows:
            tid_r, ip_h, c_phone = r[1], r[5], r[14]
            if tid_r is None:
                continue
            if ip_h:
                ip_tenants.setdefault(ip_h, set()).add(tid_r)
            if c_phone:
                digits = "".join(ch for ch in c_phone if ch.isdigit())
                if len(digits) >= 7:
                    clinic_phone_tenants.setdefault(digits[-10:], set()).add(tid_r)

        # Pre-aggregate posts, revisions, and AI usage per tenant
        posts_by_tenant = dict(
            s.execute(
                select(ContentPost.tenant_id, func.count())
                .where(ContentPost.status != "failed")
                .group_by(ContentPost.tenant_id)
            ).all()
        )
        revs_by_tenant = dict(
            s.execute(
                select(ApprovalFeedback.tenant_id, func.count())
                .where(ApprovalFeedback.kind == "changes", ApprovalFeedback.resulting_version_id.is_not(None))
                .group_by(ApprovalFeedback.tenant_id)
            ).all()
        )
        usage_by_tenant: dict[uuid.UUID, dict] = {}
        for tid, kind, model, ti, to, un in s.execute(
            select(
                UsageRecord.tenant_id,
                UsageRecord.kind,
                UsageRecord.model,
                func.sum(UsageRecord.input_tokens),
                func.sum(UsageRecord.output_tokens),
                func.sum(UsageRecord.units),
            ).group_by(UsageRecord.tenant_id, UsageRecord.kind, UsageRecord.model)
        ):
            acc = usage_by_tenant.setdefault(tid, {"in": 0, "out": 0, "cost": 0.0})
            ti_i, to_i, un_i = int(ti), int(to), int(un)
            acc["in"] += ti_i
            acc["out"] += to_i
            acc["cost"] += pricing.estimate_cost_usd(kind, model, ti_i, to_i, un_i, prices=prices) or 0.0

        items = []
        q_lower = q.strip().lower() if q else None
        for r in rows:
            (
                uid, tid, email, phone, phone_verified_at, signup_ip_hash, role, admin_role, is_active, created_at,
                tname, tstatus, dname, clinic_name, contact_phone, sub_status, period_end, plan_code, plan_name,
            ) = r
            effective_sub = (
                "expired"
                if (period_end is not None and period_end < today and sub_status in ("trialing", "active"))
                else sub_status
            )
            is_trial = bool(role != "platform_admin" and (plan_code == "trial" or sub_status == "trialing"))
            if tstatus == "suspended":
                acct_status = "suspended"
            elif not is_active:
                acct_status = "deactivated"
            else:
                acct_status = "active"

            abuse_flags: list[str] = []
            if role != "platform_admin":
                if signup_ip_hash and len(ip_tenants.get(signup_ip_hash, ())) > 1:
                    abuse_flags.append(f"Shared IP ({len(ip_tenants[signup_ip_hash])} accounts)")
                if contact_phone:
                    digits = "".join(ch for ch in contact_phone if ch.isdigit())
                    if len(digits) >= 7 and len(clinic_phone_tenants.get(digits[-10:], ())) > 1:
                        abuse_flags.append("Shared clinic phone")
                if is_trial and phone_verified_at is None:
                    abuse_flags.append("Phone unverified")

            if tier == "admin" and role != "platform_admin":
                continue
            if tier == "trial" and (role == "platform_admin" or not is_trial or effective_sub == "expired"):
                continue
            if tier == "paid" and (role == "platform_admin" or is_trial or effective_sub != "active"):
                continue
            if tier == "expired" and effective_sub != "expired":
                continue
            if tier == "flagged" and not abuse_flags:
                continue
            if status and acct_status != status:
                continue

            display = dname or tname or email or phone or "Unnamed"
            if q_lower:
                haystack = " ".join(filter(None, [display, clinic_name, email, phone, plan_name])).lower()
                if q_lower not in haystack:
                    continue

            u_stats = usage_by_tenant.get(tid, {"in": 0, "out": 0, "cost": 0.0}) if tid else {"in": 0, "out": 0, "cost": 0.0}
            items.append(
                {
                    "id": uid,
                    "tenant_id": tid,
                    "display_name": display,
                    "clinic_name": clinic_name,
                    "email": email,
                    "phone": phone,
                    "phone_verified": phone_verified_at is not None,
                    "abuse_flags": abuse_flags,
                    "role": role,
                    "admin_role": admin_role or ("super_admin" if role == "platform_admin" else None),
                    "is_active": is_active,
                    "tenant_status": tstatus,
                    "account_status": acct_status,
                    "created_at": created_at,
                    "plan_code": plan_code,
                    "plan_name": plan_name,
                    "subscription_status": effective_sub,
                    "is_trial": is_trial,
                    "period_end": period_end,
                    "posts_generated": int(posts_by_tenant.get(tid, 0)) if tid else 0,
                    "revisions_count": int(revs_by_tenant.get(tid, 0)) if tid else 0,
                    "input_tokens": u_stats["in"],
                    "output_tokens": u_stats["out"],
                    "total_tokens": u_stats["in"] + u_stats["out"],
                    "estimated_cost_usd": round(u_stats["cost"], 4),
                }
            )
        audit(s, "admin.users.listed", user_id=principal.user_id)

    total = len(items)
    return {"items": items[offset : offset + limit], "total": total, "limit": limit, "offset": offset}


@router.get("/users/{user_id}")
def user_detail(user_id: uuid.UUID, principal: Principal = Depends(admin_read)) -> dict:
    """Detailed view of a doctor/user: profile, quota, post history with per-post tokens & cost, and activity log."""
    prices = pricing.load_prices()
    with session_scope(bypass=True) as s:
        user = s.get(User, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        tenant = s.get(Tenant, user.tenant_id) if user.tenant_id else None
        doctor = s.scalar(select(DoctorProfile).where(DoctorProfile.user_id == user.id))
        quota = billing.quota_snapshot(s, user.tenant_id) if user.tenant_id else None

        posts_out = []
        usage_by_model: dict[str, dict] = {}
        if user.tenant_id:
            posts = s.scalars(
                select(ContentPost)
                .where(ContentPost.tenant_id == user.tenant_id)
                .order_by(ContentPost.created_at.desc())
                .limit(50)
            ).all()
            post_ids = [p.id for p in posts]
            post_usage: dict[uuid.UUID, dict] = {}
            if post_ids:
                for pid, kind, model, ti, to, un in s.execute(
                    select(
                        UsageRecord.post_id,
                        UsageRecord.kind,
                        UsageRecord.model,
                        func.sum(UsageRecord.input_tokens),
                        func.sum(UsageRecord.output_tokens),
                        func.sum(UsageRecord.units),
                    )
                    .where(UsageRecord.post_id.in_(post_ids))
                    .group_by(UsageRecord.post_id, UsageRecord.kind, UsageRecord.model)
                ):
                    acc = post_usage.setdefault(pid, {"in": 0, "out": 0, "cost": 0.0, "models": set()})
                    ti_i, to_i, un_i = int(ti), int(to), int(un)
                    acc["in"] += ti_i
                    acc["out"] += to_i
                    acc["models"].add(model)
                    acc["cost"] += pricing.estimate_cost_usd(kind, model, ti_i, to_i, un_i, prices=prices) or 0.0
            rev_per_post = dict(
                s.execute(
                    select(ApprovalFeedback.post_id, func.count())
                    .where(
                        ApprovalFeedback.post_id.in_(post_ids) if post_ids else text("false"),
                        ApprovalFeedback.kind == "changes",
                        ApprovalFeedback.resulting_version_id.is_not(None),
                    )
                    .group_by(ApprovalFeedback.post_id)
                ).all()
            ) if post_ids else {}

            for p in posts:
                pu = post_usage.get(p.id, {"in": 0, "out": 0, "cost": 0.0, "models": set()})
                posts_out.append(
                    {
                        "id": p.id,
                        "title": p.title,
                        "status": p.status,
                        "languages": p.languages,
                        "generation_ms": p.generation_ms,
                        "revisions": int(rev_per_post.get(p.id, 0)),
                        "input_tokens": pu["in"],
                        "output_tokens": pu["out"],
                        "total_tokens": pu["in"] + pu["out"],
                        "models": sorted(pu["models"]),
                        "estimated_cost_usd": round(pu["cost"], 4),
                        "created_at": p.created_at,
                    }
                )

            for kind, model, ti, to, un, calls in s.execute(
                select(
                    UsageRecord.kind,
                    UsageRecord.model,
                    func.sum(UsageRecord.input_tokens),
                    func.sum(UsageRecord.output_tokens),
                    func.sum(UsageRecord.units),
                    func.count(),
                )
                .where(UsageRecord.tenant_id == user.tenant_id)
                .group_by(UsageRecord.kind, UsageRecord.model)
            ):
                ti_i, to_i, un_i, ca_i = int(ti), int(to), int(un), int(calls)
                c_val = pricing.estimate_cost_usd(kind, model, ti_i, to_i, un_i, prices=prices) or 0.0
                m = usage_by_model.setdefault(
                    model,
                    {"model": model, "calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0},
                )
                m["calls"] += ca_i
                m["input_tokens"] += ti_i
                m["output_tokens"] += to_i
                m["total_tokens"] += ti_i + to_i
                m["estimated_cost_usd"] = round(m["estimated_cost_usd"] + c_val, 4)

        activity = s.scalars(
            select(AuditLog)
            .where(or_(AuditLog.user_id == user.id, AuditLog.tenant_id == user.tenant_id) if user.tenant_id else AuditLog.user_id == user.id)
            .order_by(AuditLog.created_at.desc())
            .limit(40)
        ).all()

        audit(s, "admin.user.viewed", tenant_id=user.tenant_id, user_id=principal.user_id, detail={"target_user_id": str(user.id)})
        return {
            "id": user.id,
            "tenant_id": user.tenant_id,
            "display_name": (doctor.display_name if doctor else None) or (tenant.name if tenant else user.email or user.phone),
            "clinic_name": doctor.clinic_name if doctor else None,
            "qualifications": doctor.qualifications if doctor else None,
            "email": user.email,
            "phone": user.phone,
            "role": user.role,
            "admin_role": user.admin_role or ("super_admin" if user.role == "platform_admin" else None),
            "is_active": user.is_active,
            "tenant_status": tenant.status if tenant else None,
            "created_at": user.created_at,
            "subscription": quota,
            "usage_by_model": sorted(usage_by_model.values(), key=lambda x: x["estimated_cost_usd"], reverse=True),
            "posts": posts_out,
            "activity": [
                {"action": a.action, "detail": a.detail, "created_at": a.created_at}
                for a in activity
            ],
        }


@router.post("/users/{user_id}/status")
def set_user_status(
    user_id: uuid.UUID,
    body: UserStatusIn,
    principal: Principal = Depends(admin_write),
) -> dict:
    """Activate, deactivate, or suspend a doctor/user account (revoking sessions on deactivate/suspend)."""
    if user_id == principal.user_id and body.action != "activate":
        raise HTTPException(422, "You cannot deactivate or suspend your own admin account")
    with session_scope(bypass=True) as s:
        user = s.get(User, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        if user.role == "platform_admin" and (principal.admin_role or "super_admin") != "super_admin":
            raise HTTPException(403, "Only a super admin can change another platform admin's status")
        tenant = s.get(Tenant, user.tenant_id) if user.tenant_id else None
        if body.action == "activate":
            user.is_active = True
            if tenant:
                tenant.status = "active"
        elif body.action == "deactivate":
            user.is_active = False
            s.execute(delete(SessionRow).where(SessionRow.user_id == user.id))
        elif body.action == "suspend":
            user.is_active = False
            if tenant:
                tenant.status = "suspended"
            s.execute(delete(SessionRow).where(SessionRow.user_id == user.id))
        audit(
            s,
            f"admin.user.{body.action}",
            tenant_id=user.tenant_id,
            user_id=principal.user_id,
            detail={"target_user_id": str(user.id), "action": body.action},
        )
        return {
            "id": user.id,
            "is_active": user.is_active,
            "tenant_status": tenant.status if tenant else None,
        }


@router.post("/users/{user_id}/admin-role")
def set_admin_role(
    user_id: uuid.UUID,
    body: AdminRoleIn,
    principal: Principal = Depends(super_admin_only),
) -> dict:
    """Assign RBAC role (super_admin, admin, support_ops) to a platform admin account."""
    if body.admin_role not in ADMIN_ROLE_RANK:
        raise HTTPException(422, "Invalid admin role")
    with session_scope(bypass=True) as s:
        user = s.get(User, user_id)
        if user is None or user.role != "platform_admin":
            raise HTTPException(404, "Platform admin user not found")
        if user.id == principal.user_id and body.admin_role != "super_admin":
            others = s.scalar(
                select(func.count())
                .select_from(User)
                .where(
                    User.role == "platform_admin",
                    User.is_active,
                    User.id != user.id,
                    or_(User.admin_role == "super_admin", User.admin_role.is_(None)),
                )
            )
            if not others:
                raise HTTPException(422, "Cannot demote the last active super admin")
        old_role = user.admin_role
        user.admin_role = body.admin_role
        audit(
            s,
            "admin.role.changed",
            user_id=principal.user_id,
            detail={"target_user_id": str(user.id), "from": old_role, "to": body.admin_role},
        )
        return {"id": user.id, "admin_role": user.admin_role}


# --- C. Subscription Management ----------------------------------------------------


class SubscriptionManageIn(BaseModel):
    action: Literal["change_plan", "extend", "activate", "deactivate"]
    plan_code: str | None = None
    cycle: Literal["monthly", "annual"] | None = None
    extend_days: int | None = Field(default=None, ge=1, le=365)
    note: str | None = Field(default=None, max_length=300)


@router.get("/subscriptions")
def list_subscriptions(
    status: Literal["trialing", "active", "expired", "cancelled", "past_due"] | None = Query(default=None),
    expiring_days: int | None = Query(default=None, ge=1, le=60),
    q: str | None = Query(default=None, max_length=100),
    principal: Principal = Depends(admin_read),
) -> list[dict]:
    """Monitor all trial, active paid, expired, and soon-to-expire subscriptions."""
    today = _today()
    with session_scope(bypass=True) as s:
        rows = s.execute(
            select(
                Subscription,
                SubscriptionPlan,
                Tenant.name,
                Tenant.status,
                User.email,
                User.phone,
                DoctorProfile.display_name,
            )
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .join(Tenant, Tenant.id == Subscription.tenant_id)
            .outerjoin(User, (User.tenant_id == Tenant.id) & (User.role == "owner"))
            .outerjoin(DoctorProfile, DoctorProfile.tenant_id == Tenant.id)
            .order_by(Subscription.period_end.asc())
        ).all()

        # Latest invoice & total paid per tenant
        latest_invoice: dict[uuid.UUID, str] = {}
        for tid, inv_status in s.execute(select(Invoice.tenant_id, Invoice.status).order_by(Invoice.created_at.desc())):
            latest_invoice.setdefault(tid, inv_status)
        paid_totals = dict(
            s.execute(select(Payment.tenant_id, func.sum(Payment.amount)).group_by(Payment.tenant_id)).all()
        )

        out = []
        q_lower = q.strip().lower() if q else None
        for sub, plan, tname, tstatus, email, phone, dname in rows:
            effective = "expired" if sub.period_end < today and sub.status in ("trialing", "active") else sub.status
            if status and effective != status:
                continue
            days_left = (sub.period_end - today).days
            if expiring_days is not None and not (effective in ("trialing", "active") and 0 <= days_left <= expiring_days):
                continue
            display = dname or tname
            if q_lower:
                hay = " ".join(filter(None, [display, tname, email, phone, plan.name, plan.code])).lower()
                if q_lower not in hay:
                    continue
            is_trial = billing.is_trial_subscription(plan.code, sub.status)
            used = billing.count_billable_posts(s, sub.tenant_id, is_trial=is_trial)
            limit = billing.post_limit_for(plan, is_trial)
            out.append(
                {
                    "tenant_id": sub.tenant_id,
                    "tenant_name": tname,
                    "doctor_name": display,
                    "email": email,
                    "phone": phone,
                    "tenant_status": tstatus,
                    "plan_code": plan.code,
                    "plan_name": plan.name,
                    "is_trial": is_trial,
                    "status": effective,
                    "cycle": sub.cycle,
                    "period_start": sub.period_start,
                    "period_end": sub.period_end,
                    "days_remaining": days_left,
                    "posts_used": used,
                    "posts_limit": limit,
                    "posts_remaining": max(0, limit - used),
                    "revisions_per_post": billing.revision_limit_for(plan, is_trial),
                    "latest_invoice_status": latest_invoice.get(sub.tenant_id),
                    "total_paid": float(paid_totals.get(sub.tenant_id) or 0),
                }
            )
    return out


@router.post("/subscriptions/{tenant_id}/manage")
def manage_subscription(
    tenant_id: uuid.UUID,
    body: SubscriptionManageIn,
    principal: Principal = Depends(admin_write),
) -> dict:
    """Directly upgrade/downgrade a doctor's plan, extend expiry, or activate/deactivate their subscription."""
    today = _today()
    with session_scope(bypass=True) as s:
        sub = s.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id).with_for_update())
        if sub is None:
            raise HTTPException(404, "Subscription not found")
        old_plan = s.get(SubscriptionPlan, sub.plan_id)
        old_period_end = sub.period_end
        owner = s.scalar(select(User.id).where(User.tenant_id == tenant_id, User.role == "owner"))

        if body.action == "change_plan":
            if not body.plan_code:
                raise HTTPException(422, "plan_code is required")
            new_plan = s.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == body.plan_code))
            if new_plan is None:
                raise HTTPException(404, "Plan not found")
            sub.plan_id = new_plan.id
            if new_plan.code == "trial":
                sub.status = "trialing"
                sub.cycle = None
                days = body.extend_days or new_plan.trial_days or 14
            else:
                sub.status = "active"
                sub.cycle = body.cycle or "monthly"
                days = body.extend_days or billing.CYCLE_DAYS[sub.cycle]
            sub.period_start = today
            sub.period_end = today + timedelta(days=days)
            event_name = "admin_plan_changed"
            new_plan_code = new_plan.code
            msg = f"Your subscription has been updated to {new_plan.name}, active until {sub.period_end}."
        elif body.action == "extend":
            days = body.extend_days or 30
            base = sub.period_end if sub.period_end >= today else today
            sub.period_end = base + timedelta(days=days)
            if sub.status == "expired":
                sub.status = "trialing" if (old_plan and old_plan.code == "trial") else "active"
            event_name = "admin_extended"
            new_plan_code = old_plan.code if old_plan else None
            msg = f"Your subscription was extended by {days} days until {sub.period_end}."
        elif body.action == "activate":
            sub.status = "trialing" if (old_plan and old_plan.code == "trial") else "active"
            if sub.period_end < today:
                sub.period_end = today + timedelta(days=body.extend_days or 30)
            event_name = "admin_activated"
            new_plan_code = old_plan.code if old_plan else None
            msg = f"Your subscription is active until {sub.period_end}."
        else:  # deactivate
            sub.status = "cancelled"
            event_name = "admin_deactivated"
            new_plan_code = old_plan.code if old_plan else None
            msg = "Your subscription has been deactivated by an administrator."

        s.add(
            SubscriptionEvent(
                tenant_id=tenant_id,
                subscription_id=sub.id,
                actor_user_id=principal.user_id,
                event=event_name,
                from_plan=old_plan.code if old_plan else None,
                to_plan=new_plan_code,
                from_period_end=old_period_end,
                to_period_end=sub.period_end,
                note=body.note or f"Status: {sub.status}" + (f" ({sub.cycle})" if sub.cycle else ""),
            )
        )
        audit(
            s,
            f"admin.subscription.{body.action}",
            tenant_id=tenant_id,
            user_id=principal.user_id,
            detail={"plan": new_plan_code, "status": sub.status, "period_end": str(sub.period_end), "note": body.note},
        )
        if owner:
            notify.notify(s, tenant_id, owner, "subscription_updated", msg)
        result = {
            "tenant_id": tenant_id,
            "plan_code": new_plan_code,
            "status": sub.status,
            "cycle": sub.cycle,
            "period_end": sub.period_end,
        }
    notify.deliver(tenant_id)
    return result


@router.get("/subscriptions/{tenant_id}/history")
def subscription_history(tenant_id: uuid.UUID, principal: Principal = Depends(admin_read)) -> dict:
    with session_scope(bypass=True) as s:
        events = s.scalars(
            select(SubscriptionEvent)
            .where(SubscriptionEvent.tenant_id == tenant_id)
            .order_by(SubscriptionEvent.created_at.desc())
            .limit(50)
        ).all()
        payments = s.execute(
            select(Payment, Invoice.number, Invoice.currency, SubscriptionPlan.name)
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .join(SubscriptionPlan, SubscriptionPlan.id == Invoice.plan_id)
            .where(Payment.tenant_id == tenant_id)
            .order_by(Payment.created_at.desc())
            .limit(50)
        ).all()
        return {
            "events": [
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
            "payments": [
                {
                    "id": p.id,
                    "invoice_number": number,
                    "plan": plan_name,
                    "amount": float(p.amount),
                    "currency": currency,
                    "reference": p.reference,
                    "received_on": p.received_on,
                    "created_at": p.created_at,
                }
                for p, number, currency, plan_name in payments
            ],
        }


# --- CSV Exports -------------------------------------------------------------------


@router.get("/export/{kind}")
def export_csv(
    kind: Literal["users", "usage", "subscriptions", "invoices"],
    days: int = Query(default=30, ge=1, le=365),
    principal: Principal = Depends(admin_read),
) -> Response:
    """Download operational CSV reports for users, AI usage/costs, subscriptions, or invoices."""
    if kind == "users":
        data = list_users(q=None, tier=None, status=None, limit=200, offset=0, principal=principal)["items"]
        return _csv_response(
            "prolume-users.csv",
            [
                "Display Name", "Clinic", "Email", "Phone", "Role", "Account Status", "Plan", "Subscription Status",
                "Trial", "Period End", "Posts", "Revisions", "Input Tokens", "Output Tokens", "Total Tokens",
                "Estimated AI Cost (USD)", "Registered At",
            ],
            [
                [
                    u["display_name"], u["clinic_name"], u["email"], u["phone"], u["role"], u["account_status"],
                    u["plan_name"], u["subscription_status"], u["is_trial"], u["period_end"], u["posts_generated"],
                    u["revisions_count"], u["input_tokens"], u["output_tokens"], u["total_tokens"],
                    u["estimated_cost_usd"], u["created_at"].isoformat(),
                ]
                for u in data
            ],
        )
    if kind == "usage":
        data = usage(days=days, period="daily", principal=principal)
        return _csv_response(
            f"prolume-ai-usage-{days}d.csv",
            [
                "Doctor / Practice", "Email", "Phone", "Plan", "Posts", "Revisions", "AI Calls",
                "Input Tokens", "Output Tokens", "Total Tokens", "Estimated Cost (USD)", "Avg Cost / Post (USD)",
                "Models Used",
            ],
            [
                [
                    u["display_name"], u["email"], u["phone"], u["plan"], u["posts"], u["revisions"], u["calls"],
                    u["input_tokens"], u["output_tokens"], u["total_tokens"], u["estimated_cost_usd"],
                    u["avg_cost_per_post_usd"], ", ".join(u["models"]),
                ]
                for u in data["top_users"]
            ],
        )
    if kind == "subscriptions":
        data = list_subscriptions(status=None, expiring_days=None, q=None, principal=principal)
        return _csv_response(
            "prolume-subscriptions.csv",
            [
                "Doctor / Practice", "Email", "Phone", "Plan", "Tier", "Status", "Cycle", "Start", "Expiry",
                "Days Remaining", "Posts Used", "Posts Limit", "Latest Invoice", "Total Paid",
            ],
            [
                [
                    s["doctor_name"], s["email"], s["phone"], s["plan_name"], "Trial" if s["is_trial"] else "Paid",
                    s["status"], s["cycle"], s["period_start"], s["period_end"], s["days_remaining"],
                    s["posts_used"], s["posts_limit"], s["latest_invoice_status"], s["total_paid"],
                ]
                for s in data
            ],
        )
    # invoices
    data = list_invoices(status=None, limit=200, offset=0, principal=principal)
    return _csv_response(
        "prolume-invoices.csv",
        ["Invoice Number", "Tenant", "Plan", "Cycle", "Amount", "Currency", "Status", "Issued On", "Due Date", "Paid At"],
        [
            [
                i["number"], i["tenant"], i["plan"], i["cycle"], i["amount"], i["currency"], i["status"],
                i["issued_on"], i["due_date"], i["paid_at"].isoformat() if i["paid_at"] else "",
            ]
            for i in data
        ],
    )


# --- tenants ----------------------------------------------------------------------


@router.get("/tenants")
def list_tenants(
    q: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, pattern="^(trialing|active|past_due|expired|cancelled)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(admin_read),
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
def tenant_detail(tenant_id: uuid.UUID, principal: Principal = Depends(admin_read)) -> dict:
    with session_scope(bypass=True) as s:
        tenant = s.get(Tenant, tenant_id)
        if tenant is None:
            raise HTTPException(404, "Tenant not found")
        users = s.execute(select(User.email, User.phone, User.role, User.is_active).where(User.tenant_id == tenant_id)).all()
        posts = dict(
            s.execute(
                select(ContentPost.status, func.count()).where(ContentPost.tenant_id == tenant_id).group_by(ContentPost.status)
            ).all()
        )
        audit(s, "admin.tenant.viewed", tenant_id=tenant_id, user_id=principal.user_id)
        return {
            "id": tenant.id, "name": tenant.name, "status": tenant.status, "created_at": tenant.created_at,
            "users": [{"email": e, "phone": p, "role": r, "active": a} for e, p, r, a in users],
            "posts_by_status": posts,
            "ai_usage_this_month": _costs(s, tenant_id),
        }  # fmt: skip


@router.post("/tenants/{tenant_id}/{action}")
def set_tenant_status(tenant_id: uuid.UUID, action: str, principal: Principal = Depends(admin_write)) -> dict:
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


# --- plans (super_admin write) -----------------------------------------------------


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
        for key in ("posts_per_month", "posts_total", "social_accounts", "revisions_per_post", "ai_topic_requests_per_day"):
            if key in value and (not isinstance(value[key], int) or value[key] < 0):
                raise ValueError(f"{key} must be a whole number, 0 or more")
        for key in ("formats", "languages"):
            if key in value and not (isinstance(value[key], list) and all(isinstance(v, str) for v in value[key])):
                raise ValueError(f"{key} must be a list of codes")
        if "formats" in value and set(value["formats"]) - {"single_image"}:
            raise ValueError("Only single_image format is supported")
        return value


def _plan_out(plan: SubscriptionPlan, subscribers: int = 0) -> dict:
    return {"code": plan.code, "name": plan.name, "limits": plan.limits, "prices": plan.prices,
            "trial_days": plan.trial_days, "active": plan.active, "subscribers": subscribers}  # fmt: skip


@router.get("/plans")
def list_plans(principal: Principal = Depends(admin_read)) -> list[dict]:
    with session_scope(bypass=True) as s:
        counts = dict(s.execute(select(Subscription.plan_id, func.count()).group_by(Subscription.plan_id)).all())
        plans = s.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.created_at))
        return [_plan_out(p, counts.get(p.id, 0)) for p in plans]


@router.put("/plans/{code}")
def save_plan(code: str, body: PlanIn, principal: Principal = Depends(super_admin_only)) -> dict:
    """Create or change a plan (super_admin only). Changes to limits apply to current subscribers immediately."""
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
    principal: Principal = Depends(admin_read),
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
def record_payment(invoice_id: uuid.UUID, body: PaymentIn, principal: Principal = Depends(admin_write)) -> dict:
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
        sub = billing.record_payment(s, invoice, actor_user_id=principal.user_id)
        audit(s, "admin.payment.recorded", tenant_id=invoice.tenant_id, user_id=principal.user_id,
              detail={"invoice": invoice.number, "amount": str(body.amount), "reference": body.reference})  # fmt: skip
        result = {"invoice": invoice.number, "status": invoice.status, "plan_active_until": sub.period_end}
        tenant_id = invoice.tenant_id
    notify.deliver(tenant_id)
    return result


@router.post("/invoices/{invoice_id}/cancel")
def cancel_invoice(invoice_id: uuid.UUID, principal: Principal = Depends(admin_write)) -> dict:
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
def issues(principal: Principal = Depends(admin_read)) -> dict:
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


@router.get("/audit-logs")
def list_audit_logs(
    action: str | None = Query(default=None, max_length=80),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(admin_read),
) -> list[dict]:
    """Recent security and administrative audit trail entries, newest first."""
    from app.models import AuditLog

    with session_scope(bypass=True) as s:
        query = (
            select(
                AuditLog.id,
                AuditLog.action,
                AuditLog.detail,
                AuditLog.created_at,
                User.username,
                User.email,
                User.role,
                Tenant.name,
            )
            .outerjoin(User, User.id == AuditLog.user_id)
            .outerjoin(Tenant, Tenant.id == AuditLog.tenant_id)
        )
        if action:
            query = query.where(AuditLog.action.icontains(action.strip(), autoescape=True))
        if q:
            term = q.strip()
            query = query.where(
                or_(
                    AuditLog.action.icontains(term, autoescape=True),
                    User.username.icontains(term, autoescape=True),
                    User.email.icontains(term, autoescape=True),
                    Tenant.name.icontains(term, autoescape=True),
                )
            )
        rows = s.execute(query.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        {
            "id": r[0],
            "action": r[1],
            "detail": r[2],
            "created_at": r[3],
            "actor": r[4] or r[5] or "system",
            "actor_role": r[6],
            "tenant": r[7],
        }
        for r in rows
    ]
