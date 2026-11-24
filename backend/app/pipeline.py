"""The post pipeline: research -> verify -> write -> safety review -> design -> awaiting approval.

Each step runs outside a database transaction (they take seconds to minutes) and
the post's status is updated as it goes, so the doctor can see where it is. The
pipeline never publishes; it stops at `awaiting_approval`.

Every new version, whoever made it, goes through `store_version`, which is the
single place that supersedes earlier approvals and opens a fresh pending one.
"""
import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import content, design, feedback, notify, research, safety, storage
from app.config import settings
from app.db import audit, session_scope
from app.llm import Usage
from app.models import (
    ApprovalFeedback, ApprovalRequest, ContentPost, ContentTopic, ContentVersion, DoctorBranding, DoctorProfile,
    GeneratedAsset, PublishingJob, ResearchClaim, ResearchSession, SafetyFlag, Specialty, Subscription,
    SubscriptionPlan, UsageRecord,
)  # fmt: skip

log = logging.getLogger(__name__)

SUPPORTED_FORMATS = ["single_image", "carousel", "text"]
RUNNABLE = ("topic_submitted", "failed", "needs_attention")
DEFAULT_DISCLAIMER = "General health education. Not a substitute for seeing your doctor."


def plan_limits(s: Session, tenant_id: uuid.UUID) -> dict:
    """The tenant's plan limits; 402 unless the subscription or trial is current."""
    plan = s.execute(
        select(Subscription.status, Subscription.period_end, SubscriptionPlan.limits)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
    ).first()
    today = datetime.now(timezone.utc).date()
    if not plan or plan.status not in ("trialing", "active") or plan.period_end < today:
        raise HTTPException(402, "Your subscription is not active")
    return plan.limits


def create_post(s: Session, doctor: DoctorProfile, topic: ContentTopic, fmt: str | None = None) -> ContentPost:
    """Turns an accepted topic into a post waiting for the pipeline. Enforces the monthly quota."""
    limits = plan_limits(s, doctor.tenant_id)
    if topic.status != "accepted":
        raise HTTPException(409, f"Topic is {topic.status}; only accepted topics can become posts")
    made_this_month = s.scalar(
        select(func.count())
        .select_from(ContentPost)
        .where(
            ContentPost.tenant_id == doctor.tenant_id,
            func.date_trunc("month", ContentPost.created_at) == func.date_trunc("month", func.now()),
        )
    )
    if made_this_month >= limits.get("posts_per_month", 0):
        raise HTTPException(402, "Monthly post limit reached for your plan")
    # A plan may restrict formats and languages; a plan without those keys allows all of them.
    formats = [f for f in SUPPORTED_FORMATS if f in limits.get("formats", SUPPORTED_FORMATS)]
    if fmt and fmt not in formats:
        raise HTTPException(402, f"Your plan does not include the {fmt.replace('_', ' ')} format")
    allowed = limits.get("languages")
    languages = [code for code in doctor.languages if not allowed or code in allowed] or list(allowed or [])[:1]
    post = ContentPost(
        tenant_id=doctor.tenant_id,
        doctor_id=doctor.id,
        topic_id=topic.id,
        title=topic.title,
        format=fmt or next((f for f in doctor.post_formats if f in formats), formats[0] if formats else "text"),
        languages=languages,
        status="topic_submitted",
        scheduled_for=topic.scheduled_for,
    )
    topic.status = "used"
    s.add(post)
    s.flush()
    return post


def store_version(
    s: Session, post: ContentPost, version_id: uuid.UUID, body: dict, assets: list[dict], flags: list[tuple[str, str, str]],
    created_by: str,
) -> ContentVersion:  # fmt: skip
    """Adds a version and puts it in front of the doctor.

    Any earlier pending or approved approval is superseded here, so an approval can
    only ever refer to the exact content the doctor saw.
    """
    number = (s.scalar(select(func.max(ContentVersion.version_no)).where(ContentVersion.post_id == post.id)) or 0) + 1
    version = ContentVersion(
        id=version_id, tenant_id=post.tenant_id, post_id=post.id, version_no=number, content=body,
        content_hash=hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(), created_by=created_by,
    )  # fmt: skip
    s.add(version)
    s.flush()
    for asset in assets:
        s.add(GeneratedAsset(tenant_id=post.tenant_id, version_id=version_id, **asset))
    for category, severity, message in flags:
        s.add(SafetyFlag(tenant_id=post.tenant_id, version_id=version_id, category=category, severity=severity,
                         message=message[:1000]))  # fmt: skip
    s.execute(
        update(ApprovalRequest)
        .where(ApprovalRequest.post_id == post.id, ApprovalRequest.status.in_(("pending", "approved")))
        .values(status="superseded")
    )
    # Anything scheduled was for the old version; it must not go out.
    s.execute(
        update(PublishingJob)
        .where(PublishingJob.post_id == post.id, PublishingJob.status == "scheduled")
        .values(status="cancelled", error="A newer version replaced the one that was scheduled.")
    )
    s.add(ApprovalRequest(tenant_id=post.tenant_id, post_id=post.id, version_id=version_id, status="pending"))
    post.current_version_id = version_id
    post.status, post.error = "awaiting_approval", None
    audit(s, "post.awaiting_approval", tenant_id=post.tenant_id,
          detail={"post_id": str(post.id), "version": number, "by": created_by})  # fmt: skip
    return version


@dataclass
class Source:
    """A verified claim and where it came from."""

    claim: str
    url: str
    title: str


@dataclass
class Job:
    post_id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    topic: str
    fmt: str
    languages: list[str]
    specialty: str
    audience: str
    profile: str
    brand: design.Brand


def _claim(post_id: uuid.UUID, tenant_id: uuid.UUID, allowed: tuple[str, ...], to_status: str | None = None) -> Job | None:
    """Locks the post, checks it is in an expected state (so a redelivered job is a no-op) and gathers inputs."""
    with session_scope(tenant_id) as s:
        post = s.scalar(select(ContentPost).where(ContentPost.id == post_id).with_for_update())
        if post is None or post.status not in allowed:
            return None
        if to_status:
            post.status, post.error = to_status, None
        doctor = s.get(DoctorProfile, post.doctor_id)
        branding = s.scalars(select(DoctorBranding).where(DoctorBranding.doctor_id == doctor.id)).one()
        specialty = s.scalar(select(Specialty.name).where(Specialty.id == doctor.specialty_id)) or "General medicine"
        audience = doctor.target_audience or "the general public"
        return Job(
            post_id=post.id,
            tenant_id=tenant_id,
            user_id=doctor.user_id,
            topic=post.title,
            fmt=post.format,
            languages=list(post.languages),
            specialty=specialty,
            audience=audience,
            profile="\n".join(
                [
                    f"Name: {doctor.display_name}",
                    f"Specialty: {specialty}",
                    f"Clinic: {doctor.clinic_name or 'not given'}",
                    f"Audience: {audience}",
                    f"Tone: {doctor.tone or 'warm and clear'}",
                    f"Content preferences: {doctor.content_preferences or 'none given'}",
                    f"Topics to avoid: {doctor.topics_to_avoid or 'none given'}",
                ]
            ),
            brand=design.Brand(
                primary_color=branding.primary_color,
                secondary_color=branding.secondary_color,
                accent_color=branding.accent_color,
                heading_font=branding.heading_font,
                body_font=branding.body_font,
                logo=storage.get(branding.logo_key) if branding.logo_key else None,
                doctor_name=doctor.display_name,
                clinic=doctor.clinic_name,
                disclaimer=doctor.disclaimer or DEFAULT_DISCLAIMER,
            ),
        )


def _record(job: Job, kind: str, usage: Usage) -> None:
    with session_scope(job.tenant_id) as s:
        s.add(
            UsageRecord(
                tenant_id=job.tenant_id, kind=kind, provider=usage.provider, model=usage.model,
                input_tokens=usage.input_tokens, output_tokens=usage.output_tokens, units=usage.units,
            )  # fmt: skip
        )


def _set(job: Job, status: str, error: str | None = None) -> None:
    with session_scope(job.tenant_id) as s:
        post = s.get(ContentPost, job.post_id)
        post.status, post.error = status, error
        audit(s, f"post.{status}", tenant_id=job.tenant_id, detail={"post_id": str(job.post_id)})
        if status in ("needs_attention", "failed"):
            notify.notify(s, job.tenant_id, job.user_id, status, f"{post.title}: {error}", post.id)


def run(post_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """Full pipeline for a new (or retried) post."""
    job = _claim(post_id, tenant_id, RUNNABLE, "research_in_progress")
    if job is None:
        return
    try:
        _run(job)
    except Exception as error:  # the post must never be left "in progress"
        log.exception("pipeline failed for post %s", post_id)
        _set(job, "failed", f"{type(error).__name__}: {error}"[:500])
    finally:
        notify.deliver(tenant_id)


def _run(job: Job) -> uuid.UUID | None:
    # 1. Research, then check every quote against its source page ourselves.
    found, usage = research.research(job.topic, job.specialty, job.audience)
    _record(job, "research", usage)
    claims = research.verify(found.claims)
    with session_scope(job.tenant_id) as s:
        session = ResearchSession(
            tenant_id=job.tenant_id, post_id=job.post_id, summary=found.summary,
            conflicts=found.conflicts, model=usage.model,
        )  # fmt: skip
        s.add(session)
        s.flush()
        for position, claim in enumerate(claims, start=1):
            s.add(
                ResearchClaim(
                    tenant_id=job.tenant_id, session_id=session.id, position=position, claim=claim.claim,
                    quote=claim.quote, source_url=claim.source_url, source_title=claim.source_title,
                    verification="verified" if claim.verified else "unverified", note=claim.note,
                    page_hash=claim.page_hash, fetched_at=claim.fetched_at,
                )  # fmt: skip
            )
    sources = [Source(c.claim, c.source_url, c.source_title) for c in claims if c.verified]
    if len(sources) < settings.min_verified_claims:
        _set(job, "needs_attention",
             f"Only {len(sources)} of {len(claims)} researched claims could be confirmed on trusted sources. "
             "Try rewording the topic.")  # fmt: skip
        return None

    # 2. Write from verified claims only.
    _set(job, "content_generation")
    english, usage = content.write(job.topic, [s.claim for s in sources], job.profile)
    _record(job, "content", usage)
    return _produce(job, english, sources, found.conflicts, len(claims) - len(sources))


def _produce(
    job: Job, english: content.Draft, sources: list[Source], conflicts: list[str], unverified: int, *,
    illustration: bytes | None = None, image_note: str = "", extra_flags: tuple = (),
    feedback_id: uuid.UUID | None = None, response: str | None = None,
) -> uuid.UUID:  # fmt: skip
    """Translate, review, design and store a version of `english`. Shared by first drafts and revisions."""
    drafts = {"en": english}
    for language in job.languages:
        if language != "en":
            drafts[language], usage = content.translate(english, language)
            _record(job, "translation", usage)

    # Safety review of the English text (the translation must not add facts).
    rule_flags = safety.rule_flags(english, conflicts, unverified)
    model_flags, usage = safety.review(english, [s.claim for s in sources])
    _record(job, "safety", usage)
    # The fixed rules are the safety net: keep one only when the reviewer raised nothing in that category,
    # so the doctor is not shown the same point twice.
    raised = {flag.category for flag in model_flags}
    flags = [*extra_flags, *(f for f in rule_flags if f.category not in raised), *model_flags]

    slides = []
    if job.fmt != "text":
        if illustration is None:
            illustration, usage = design.illustrate(english.title, job.brand, image_note)
            _record(job, "image", usage)
        slides = design.render(drafts, job.languages, job.fmt, job.brand, illustration)

    # References come from the verified sources the writer used; the model never writes a URL.
    body = {language: {**draft.model_dump(), "disclaimer": job.brand.disclaimer} for language, draft in drafts.items()}
    body["references"] = [
        {"number": n, "claim": source.claim, "url": source.url, "title": source.title}
        for n, source in enumerate(sources, start=1)
        if n in english.used_claims
    ]
    version_id = uuid.uuid4()
    # The illustration is kept as PNG for reuse; slides are JPEG because Instagram only accepts JPEG.
    uploads = [("illustration", None, 0, illustration, 1024, "png")] if illustration and job.fmt != "text" else []
    uploads += [("slide", slide.language, slide.position, slide.image, design.SIZE, "jpg") for slide in slides]
    assets = []
    for kind, language, position, image, size, ext in uploads:
        key = f"{job.tenant_id}/posts/{job.post_id}/{version_id}/{kind}-{language or 'all'}-{position}.{ext}"
        storage.put(key, image, "image/png" if ext == "png" else "image/jpeg")
        assets.append({"kind": kind, "language": language, "position": position, "storage_key": key,
                       "width": size, "height": size})  # fmt: skip

    with session_scope(job.tenant_id) as s:
        post = s.get(ContentPost, job.post_id)
        post.languages = job.languages
        store_version(s, post, version_id, body, assets, [(f.category, f.severity, f.message) for f in flags], "ai")
        if feedback_id:
            note = s.get(ApprovalFeedback, feedback_id)
            note.response, note.resulting_version_id = response, version_id
        notify.notify(s, job.tenant_id, job.user_id, "revision_ready" if feedback_id else "draft_ready", post.title, post.id)
    return version_id


def revise(post_id: uuid.UUID, tenant_id: uuid.UUID, feedback_id: uuid.UUID) -> None:
    """Applies the doctor's requested changes and produces a new version for approval."""
    job = _claim(post_id, tenant_id, ("changes_requested",))
    if job is None:
        return
    try:
        with session_scope(tenant_id) as s:
            note = s.get(ApprovalFeedback, feedback_id)
            if note is None or note.resulting_version_id:
                return  # already applied (redelivered job)
            request = note.text
            post = s.get(ContentPost, post_id)
            english = content.Draft.model_validate(s.get(ContentVersion, post.current_version_id).content["en"])
            session = s.scalar(
                select(ResearchSession).where(ResearchSession.post_id == post_id).order_by(ResearchSession.created_at.desc())
            )
            claims = s.scalars(
                select(ResearchClaim).where(ResearchClaim.session_id == session.id).order_by(ResearchClaim.position)
            ).all()
            sources = [Source(c.claim, c.source_url, c.source_title) for c in claims if c.verification == "verified"]
            conflicts, unverified = list(session.conflicts), len(claims) - len(sources)
            old_image = s.scalar(
                select(GeneratedAsset.storage_key).where(
                    GeneratedAsset.version_id == post.current_version_id, GeneratedAsset.kind == "illustration"
                )
            )

        revision, usage = feedback.revise(english, [s.claim for s in sources], job.languages, request)
        _record(job, "revision", usage)

        if revision.new_topic.strip():
            # A different topic needs its own research: start again under the same post.
            job.topic = revision.new_topic.strip()[:200]
            with session_scope(tenant_id) as s:
                s.get(ContentPost, post_id).title = job.topic
            _set(job, "research_in_progress")
            version_id = _run(job)
            with session_scope(tenant_id) as s:
                note = s.get(ApprovalFeedback, feedback_id)
                note.response, note.resulting_version_id = f'Started again with the topic "{job.topic}".', version_id
            return

        job.languages = revision.languages
        extra = ()
        if revision.could_not_do.strip():
            extra = (safety.Flag(category="feedback_note", severity="info", message=revision.could_not_do.strip()),)
        keep_image = old_image and not revision.regenerate_image
        _produce(
            job, revision.draft, sources, conflicts, unverified,
            illustration=storage.get(old_image) if keep_image else None,
            image_note=revision.image_instruction, extra_flags=extra,
            feedback_id=feedback_id, response=revision.summary,
        )  # fmt: skip
    except Exception as error:
        # The version the doctor was looking at is untouched: put it back in front of them.
        log.exception("revision failed for post %s", post_id)
        with session_scope(tenant_id) as s:
            post = s.get(ContentPost, post_id)
            if post.status in ("changes_requested", "research_in_progress", "content_generation"):
                post.status = "awaiting_approval"
                post.error = f"Your changes could not be applied ({type(error).__name__}). The previous version is unchanged."
                s.execute(
                    update(ApprovalRequest)
                    .where(ApprovalRequest.version_id == post.current_version_id)
                    .values(status="pending", decided_by=None, decided_at=None)
                )
    finally:
        notify.deliver(tenant_id)
