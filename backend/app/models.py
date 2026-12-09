"""ORM models for the tables created in migrations/versions/0001_foundation.py."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Updated:
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Tenant(Updated, Base):
    __tablename__ = "tenants"
    name: Mapped[str]
    kind: Mapped[str] = mapped_column(default="solo")
    status: Mapped[str] = mapped_column(default="active")


class User(Updated, Base):
    __tablename__ = "users"
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"))
    email: Mapped[str | None]
    canonical_email: Mapped[str | None]
    phone: Mapped[str | None]
    phone_verified_at: Mapped[datetime | None]
    signup_ip_hash: Mapped[str | None]
    username: Mapped[str | None]
    password_hash: Mapped[str | None]
    google_sub: Mapped[str | None]
    role: Mapped[str]
    admin_role: Mapped[str | None]
    is_active: Mapped[bool] = mapped_column(default=True)


class TrialClaim(Base):
    __tablename__ = "trial_claims"
    phone_hash: Mapped[str]
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    ip_hash: Mapped[str | None]


class SessionRow(Base):
    __tablename__ = "sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str]
    expires_at: Mapped[datetime]


class LoginCode(Base):
    __tablename__ = "login_codes"
    email: Mapped[str | None]
    phone: Mapped[str | None]
    channel: Mapped[str] = mapped_column(default="email")
    code_hash: Mapped[str]
    attempts: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Specialty(Base):
    __tablename__ = "specialties"
    code: Mapped[str]
    name: Mapped[str]


class SubscriptionPlan(Updated, Base):
    __tablename__ = "subscription_plans"
    code: Mapped[str]
    name: Mapped[str]
    limits: Mapped[dict] = mapped_column(JSONB, default=dict)
    prices: Mapped[dict] = mapped_column(JSONB, default=dict)
    trial_days: Mapped[int] = mapped_column(default=0)
    active: Mapped[bool] = mapped_column(default=True)


class Subscription(Updated, Base):
    __tablename__ = "subscriptions"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subscription_plans.id"))
    status: Mapped[str]
    cycle: Mapped[str | None]
    period_start: Mapped[date]
    period_end: Mapped[date]


class Invoice(Base):
    __tablename__ = "invoices"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    number: Mapped[str]
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subscription_plans.id"))
    cycle: Mapped[str]
    amount: Mapped[Decimal]
    currency: Mapped[str]
    status: Mapped[str]
    due_date: Mapped[date]
    paid_at: Mapped[datetime | None]


class Payment(Base):
    __tablename__ = "payments"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"))
    amount: Mapped[Decimal]
    method: Mapped[str] = mapped_column(default="bank_transfer")
    reference: Mapped[str | None]
    received_on: Mapped[date]
    recorded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class DoctorProfile(Updated, Base):
    __tablename__ = "doctor_profiles"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    specialty_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("specialties.id"))
    display_name: Mapped[str]
    qualifications: Mapped[str | None]
    bio: Mapped[str | None]
    clinic_name: Mapped[str | None]
    contact_phone: Mapped[str | None]
    contact_email: Mapped[str | None]
    target_audience: Mapped[str | None]
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text), default=lambda: ["en"])
    tone: Mapped[str | None]
    posts_per_week: Mapped[int] = mapped_column(default=3)
    post_formats: Mapped[list[str]] = mapped_column(ARRAY(Text), default=lambda: ["single_image"])
    platforms: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    content_preferences: Mapped[str | None]
    topics_to_avoid: Mapped[str | None]
    disclaimer: Mapped[str | None]
    auto_suggest_paused: Mapped[bool] = mapped_column(default=False)
    onboarding_completed_at: Mapped[datetime | None]


class DoctorBranding(Updated, Base):
    __tablename__ = "doctor_branding"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    logo_key: Mapped[str | None]
    photo_key: Mapped[str | None]
    primary_color: Mapped[str] = mapped_column(default="#0F766E")
    secondary_color: Mapped[str] = mapped_column(default="#134E4A")
    accent_color: Mapped[str] = mapped_column(default="#F59E0B")
    heading_font: Mapped[str] = mapped_column(default="Inter")
    body_font: Mapped[str] = mapped_column(default="Inter")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    kind: Mapped[str]
    filename: Mapped[str]
    content_type: Mapped[str]
    size_bytes: Mapped[int]
    storage_key: Mapped[str]


class ContentTopic(Updated, Base):
    __tablename__ = "content_topics"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    title: Mapped[str]
    notes: Mapped[str | None]
    source: Mapped[str]
    status: Mapped[str]
    scheduled_for: Mapped[date | None]


class UsageRecord(Base):
    __tablename__ = "usage_records"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    post_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_posts.id"))
    kind: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    units: Mapped[int] = mapped_column(default=0)
    duration_ms: Mapped[int] = mapped_column(default=0)
    estimated_cost_usd: Mapped[Decimal | None]


class ContentPost(Updated, Base):
    __tablename__ = "content_posts"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    topic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_topics.id"))
    title: Mapped[str]
    format: Mapped[str]
    languages: Mapped[list[str]] = mapped_column(ARRAY(Text))
    status: Mapped[str]
    error: Mapped[str | None]
    progress_stage: Mapped[str | None]
    progress_message: Mapped[str | None]
    generation_ms: Mapped[int | None]
    current_version_id: Mapped[uuid.UUID | None]
    scheduled_for: Mapped[date | None]


class ContentVersion(Base):
    __tablename__ = "content_versions"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id"))
    version_no: Mapped[int]
    content: Mapped[dict] = mapped_column(JSONB)
    content_hash: Mapped[str]
    created_by: Mapped[str]


class GeneratedAsset(Base):
    __tablename__ = "generated_assets"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_versions.id"))
    kind: Mapped[str]
    language: Mapped[str | None]
    position: Mapped[int] = mapped_column(default=0)
    storage_key: Mapped[str]
    width: Mapped[int]
    height: Mapped[int]


class SafetyFlag(Base):
    __tablename__ = "safety_flags"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_versions.id"))
    category: Mapped[str]
    severity: Mapped[str]
    message: Mapped[str]


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id"))
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_versions.id"))
    status: Mapped[str]
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None]


class ApprovalFeedback(Base):
    __tablename__ = "approval_feedback"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id"))
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approval_requests.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str]
    text: Mapped[str]
    response: Mapped[str | None]
    resulting_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_versions.id"))


class Notification(Base):
    __tablename__ = "notifications"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    post_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_posts.id"))
    read_at: Mapped[datetime | None]
    emailed_at: Mapped[datetime | None]


class SocialAccount(Updated, Base):
    __tablename__ = "social_accounts"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    platform: Mapped[str]
    external_id: Mapped[str]
    name: Mapped[str]
    token_ciphertext: Mapped[bytes]
    status: Mapped[str] = mapped_column(default="connected")


class PublishingJob(Updated, Base):
    __tablename__ = "publishing_jobs"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id"))
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_versions.id"))
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approval_requests.id"))
    social_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("social_accounts.id"))
    platform: Mapped[str]
    account_name: Mapped[str]
    language: Mapped[str]
    idempotency_key: Mapped[str]
    status: Mapped[str] = mapped_column(default="scheduled")
    attempts: Mapped[int] = mapped_column(default=0)
    scheduled_at: Mapped[datetime] = mapped_column(server_default=func.now())
    published_at: Mapped[datetime | None]
    external_post_id: Mapped[str | None]
    external_url: Mapped[str | None]
    error: Mapped[str | None]


class PublishingLog(Base):
    __tablename__ = "publishing_logs"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publishing_jobs.id"))
    event: Mapped[str]
    detail: Mapped[str | None]


class ResearchSession(Base):
    __tablename__ = "research_sessions"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id"))
    summary: Mapped[str]
    conflicts: Mapped[list] = mapped_column(JSONB, default=list)
    model: Mapped[str]


class ResearchClaim(Base):
    __tablename__ = "research_claims"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("research_sessions.id"))
    position: Mapped[int]
    claim: Mapped[str]
    quote: Mapped[str]
    source_url: Mapped[str]
    source_title: Mapped[str]
    verification: Mapped[str]
    note: Mapped[str | None]
    page_hash: Mapped[str | None]
    fetched_at: Mapped[datetime | None]


class ResearchCache(Base):
    __tablename__ = "research_cache"
    cache_key: Mapped[str]
    topic: Mapped[str]
    specialty: Mapped[str]
    market: Mapped[str]
    summary: Mapped[str]
    conflicts: Mapped[list] = mapped_column(JSONB, default=list)
    claims: Mapped[list] = mapped_column(JSONB, default=list)
    model: Mapped[str]
    hit_count: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime]


class SubscriptionEvent(Base):
    __tablename__ = "subscription_events"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    subscription_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subscriptions.id"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    event: Mapped[str]
    from_plan: Mapped[str | None]
    to_plan: Mapped[str | None]
    from_period_end: Mapped[date | None]
    to_period_end: Mapped[date | None]
    note: Mapped[str | None]


class ShareLog(Base):
    __tablename__ = "share_logs"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("content_posts.id"))
    version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("content_versions.id"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    channel: Mapped[str]
    recipient: Mapped[str | None]
    language: Mapped[str] = mapped_column(default="en")
    status: Mapped[str]
    external_id: Mapped[str | None]
    error: Mapped[str | None]


class WhatsAppConfig(Updated, Base):
    __tablename__ = "whatsapp_configs"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    provider: Mapped[str] = mapped_column(default="cloud_api")
    phone_number_id: Mapped[str | None]
    business_account_id: Mapped[str | None]
    display_phone: Mapped[str | None]
    verified_name: Mapped[str | None]
    waha_base_url: Mapped[str | None]
    waha_session: Mapped[str | None] = mapped_column(default="default")
    token_ciphertext: Mapped[bytes | None]
    status: Mapped[str] = mapped_column(default="connected")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    tenant_id: Mapped[uuid.UUID | None]
    user_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    detail: Mapped[dict | None] = mapped_column(JSONB)
