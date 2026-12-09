"""The post pipeline: research -> verify -> write -> safety review -> design -> awaiting approval.

Each step runs outside a database transaction (they take seconds to minutes) and
the post's status is updated as it goes, so the doctor can see where it is. The
pipeline never publishes; it stops at `awaiting_approval`.

Every new version, whoever made it, goes through `store_version`, which is the
single place that supersedes earlier approvals and opens a fresh pending one.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import billing, content, design, feedback, notify, pricing, research, safety, storage
from app.config import settings
from app.db import audit, session_scope
from app.llm import Usage
from app.models import (
    ApprovalFeedback, ApprovalRequest, ContentPost, ContentTopic, ContentVersion, DoctorBranding, DoctorProfile,
    GeneratedAsset, PublishingJob, ResearchClaim, ResearchSession, SafetyFlag, Specialty, Subscription,
    SubscriptionPlan, UsageRecord, User,
)  # fmt: skip

log = logging.getLogger(__name__)

SUPPORTED_FORMATS = ["single_image"]
RUNNABLE = ("topic_submitted", "failed", "needs_attention")
DEFAULT_DISCLAIMER = "General health education. Not a substitute for seeing your doctor."


def plan_limits(s: Session, tenant_id: uuid.UUID, *, lock: bool = False) -> dict:
    """The tenant's plan limits; 402 unless the subscription or trial is current."""
    query = (
        select(Subscription, SubscriptionPlan)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
    )
    if lock:
        query = query.with_for_update(of=Subscription)
    row = s.execute(query).first()
    today = datetime.now(timezone.utc).date()
    if not row or row[0].status not in ("trialing", "active") or row[0].period_end < today:
        raise HTTPException(402, "Your subscription is not active")
    return row[1].limits


def enforce_post_quota(s: Session, tenant_id: uuid.UUID) -> dict:
    """Transactionally lock the subscription and verify post quota before creating/retrying a post.

    - Trial accounts: lifetime cap (default 5 posts); failed posts do not consume quota.
    - Paid subscriptions: monthly cap; failed posts do not consume quota.
    """
    row = s.execute(
        select(Subscription, SubscriptionPlan)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
        .with_for_update(of=Subscription)
    ).first()
    today = datetime.now(timezone.utc).date()
    if not row or row[0].status not in ("trialing", "active") or row[0].period_end < today:
        raise HTTPException(402, "Your subscription is not active")
    sub, plan = row
    is_trial = billing.is_trial_subscription(plan.code, sub.status)
    if is_trial and settings.require_phone_for_trial:
        owner_verified = s.scalar(
            select(User.phone_verified_at)
            .where(User.tenant_id == tenant_id, User.role == "owner")
            .limit(1)
        )
        if owner_verified is None:
            raise HTTPException(
                403,
                "Verify your mobile number via SMS OTP to unlock your 5 free trial posts (1 free trial per mobile number).",
            )
    limit = billing.post_limit_for(plan, is_trial)
    used = billing.count_billable_posts(s, tenant_id, is_trial=is_trial)
    if used >= limit:
        if is_trial:
            raise HTTPException(
                402,
                f"Trial post limit reached ({limit} posts). Upgrade to a paid subscription to keep generating posts.",
            )
        raise HTTPException(402, f"Monthly post limit reached for your plan ({limit} posts).")
    return plan.limits


def create_post(s: Session, doctor: DoctorProfile, topic: ContentTopic, fmt: str | None = None) -> ContentPost:
    """Turns an accepted topic into a post waiting for the pipeline. Enforces trial/monthly quota transactionally."""
    limits = enforce_post_quota(s, doctor.tenant_id)
    if topic.status != "accepted":
        raise HTTPException(409, f"Topic is {topic.status}; only accepted topics can become posts")
    # Every generated post is always a single image (1080x1080).
    if fmt and fmt != "single_image":
        raise HTTPException(422, "Only single_image posts are supported")
    allowed = limits.get("languages")
    languages = [code for code in doctor.languages if not allowed or code in allowed] or list(allowed or [])[:1]
    post = ContentPost(
        tenant_id=doctor.tenant_id,
        doctor_id=doctor.id,
        topic_id=topic.id,
        title=topic.title,
        format="single_image",
        languages=languages,
        status="topic_submitted",
        progress_stage="queued",
        progress_message="Queued for trusted medical research…",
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
    post.progress_stage = "ready"
    post.progress_message = "Draft ready for clinical review and approval."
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


def _safe_storage_get(key: str | None) -> bytes | None:
    """Fetch an optional S3 object (logo/photo/cached illustration); never fail generation if missing."""
    if not key:
        return None
    try:
        return storage.get(key)
    except Exception as exc:
        log.warning("optional storage object %s unavailable (%s); continuing without it", key, type(exc).__name__)
        return None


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
        sub_row = s.execute(
            select(Subscription.status, SubscriptionPlan.code)
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .where(Subscription.tenant_id == tenant_id)
        ).first()
        is_trial = bool(sub_row and billing.is_trial_subscription(sub_row[1], sub_row[0]))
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
                logo=_safe_storage_get(branding.logo_key),
                photo=_safe_storage_get(branding.photo_key),
                doctor_name=doctor.display_name,
                qualifications=doctor.qualifications,
                specialty=specialty,
                clinic=doctor.clinic_name,
                disclaimer=doctor.disclaimer or DEFAULT_DISCLAIMER,
                trial_watermark=bool(is_trial and settings.watermark_trial_posters),
            ),
        )


def _record(job: Job, kind: str, usage: Usage) -> None:
    cost = pricing.estimate_cost_decimal(
        kind, usage.model, usage.input_tokens, usage.output_tokens, usage.units
    )
    with session_scope(job.tenant_id) as s:
        s.add(
            UsageRecord(
                tenant_id=job.tenant_id,
                user_id=job.user_id,
                post_id=job.post_id,
                kind=kind,
                provider=usage.provider,
                model=usage.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                units=usage.units,
                duration_ms=usage.duration_ms,
                estimated_cost_usd=cost,
            )
        )


def _progress(job: Job, stage: str, message: str) -> None:
    with session_scope(job.tenant_id) as s:
        post = s.get(ContentPost, job.post_id)
        if post:
            post.progress_stage = stage
            post.progress_message = message[:240]


def _set(
    job: Job,
    status: str,
    error: str | None = None,
    *,
    stage: str | None = None,
    message: str | None = None,
) -> None:
    with session_scope(job.tenant_id) as s:
        post = s.get(ContentPost, job.post_id)
        post.status, post.error = status, error
        if stage is not None:
            post.progress_stage = stage
        if message is not None:
            post.progress_message = message[:240]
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
        _set(
            job,
            "failed",
            f"{type(error).__name__}: {error}"[:500],
            stage="failed",
            message="Generation failed. No post quota was deducted — you can retry safely.",
        )
    finally:
        notify.deliver(tenant_id)


def _run(job: Job) -> uuid.UUID | None:
    started = time.perf_counter()
    # 1. Research: check verified public medical research cache first (zero user/patient data).
    _progress(job, "researching", "Checking verified medical guidelines (WHO, NHS, CDC, AAP)…")
    cached = None
    with session_scope(bypass=True) as s:
        cached = research.lookup_cache(s, job.topic, job.specialty)

    if cached is not None:
        found, claims, research_model = cached
        _progress(job, "verifying_sources", "Loaded verified medical evidence from cache…")
    else:
        # Cost optimization: run web research on the fast model first (~20x cheaper input tokens),
        # since verify() independently fetches and checks every quote verbatim against trusted pages.
        # Escalate once to the flagship model ONLY if too few claims pass verbatim verification.
        found, usage = research.research(job.topic, job.specialty, job.audience, model=settings.openai_fast_model)
        _record(job, "research", usage)
        research_model = usage.model
        _progress(job, "verifying_sources", "Verifying quotes directly against trusted source pages…")
        claims = research.verify(found.claims)
        verified_only = [c for c in claims if c.verified]
        if (
            len(verified_only) < settings.min_verified_claims
            and settings.openai_model
            and settings.openai_model != settings.openai_fast_model
        ):
            _progress(job, "researching", "Expanding medical source search for additional verified citations…")
            found_fb, usage_fb = research.research(job.topic, job.specialty, job.audience, model=settings.openai_model)
            _record(job, "research", usage_fb)
            claims_fb = research.verify(found_fb.claims)
            verified_fb = [c for c in claims_fb if c.verified]
            if len(verified_fb) >= len(verified_only):
                found, claims, verified_only, research_model = found_fb, claims_fb, verified_fb, usage_fb.model
        if len(verified_only) >= settings.min_verified_claims:
            with session_scope(bypass=True) as s:
                research.save_cache(s, job.topic, job.specialty, found, verified_only, research_model)

    with session_scope(job.tenant_id) as s:
        session = ResearchSession(
            tenant_id=job.tenant_id, post_id=job.post_id, summary=found.summary,
            conflicts=found.conflicts, model=research_model,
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
        _set(
            job,
            "needs_attention",
            f"Only {len(sources)} of {len(claims)} researched claims could be confirmed on trusted sources. "
            "Try rewording the topic.",
            stage="needs_attention",
            message="Not enough verified clinical quotes found. Try rewording the topic.",
        )
        return None

    # 2. Write from verified claims only.
    _set(
        job,
        "content_generation",
        stage="writing_draft",
        message="Drafting patient-friendly medical copy from verified facts…",
    )
    english, usage = content.write(job.topic, [s.claim for s in sources], job.profile)
    _record(job, "content", usage)
    return _produce(
        job, english, sources, found.conflicts, len(claims) - len(sources), started_at=started
    )


def _produce(
    job: Job, english: content.Draft, sources: list[Source], conflicts: list[str], unverified: int, *,
    illustration: bytes | None = None, image_note: str = "", extra_flags: tuple = (),
    feedback_id: uuid.UUID | None = None, response: str | None = None,
    started_at: float | None = None,
) -> uuid.UUID:  # fmt: skip
    """Translate, review, design and store a version of `english`. Shared by first drafts and revisions.

    Runs translation, clinical safety review, and illustration generation concurrently to cut wall-clock latency.
    """
    _progress(job, "producing", "Running clinical safety check, translation & medical artwork…")
    extra_languages = [lang for lang in job.languages if lang != "en"]
    drafts: dict[str, content.Draft] = {"en": english}
    claim_texts = [s.claim for s in sources]

    with ThreadPoolExecutor(max_workers=max(2, len(extra_languages) + 2)) as pool:
        trans_futures = {lang: pool.submit(content.translate, english, lang) for lang in extra_languages}
        safety_future = pool.submit(safety.review, english, claim_texts)
        image_future = pool.submit(design.illustrate, english.title, job.brand, image_note) if illustration is None else None

        for lang, future in trans_futures.items():
            drafts[lang], usage = future.result()
            _record(job, "translation", usage)

        model_flags, usage = safety_future.result()
        _record(job, "safety", usage)

        if image_future is not None:
            illustration, usage = image_future.result()
            _record(job, "image", usage)

    # Safety review of the English text (the translation must not add facts).
    rule_flags = safety.rule_flags(english, conflicts, unverified)
    # The fixed rules are the safety net: keep one only when the reviewer raised nothing in that category,
    # so the doctor is not shown the same point twice.
    raised = {flag.category for flag in model_flags}
    flags = [*extra_flags, *(f for f in rule_flags if f.category not in raised), *model_flags]

    _progress(job, "rendering_poster", "Rendering 1080×1080 poster with clinic branding & typography…")
    slides = design.render(drafts, job.languages, "single_image", job.brand, illustration)

    # References come from the verified sources the writer used; the model never writes a URL.
    body = {language: {**draft.model_dump(), "disclaimer": job.brand.disclaimer} for language, draft in drafts.items()}
    body["references"] = [
        {"number": n, "claim": source.claim, "url": source.url, "title": source.title}
        for n, source in enumerate(sources, start=1)
        if n in english.used_claims
    ]
    version_id = uuid.uuid4()
    # The illustration is kept as PNG for reuse; slides are JPEG because Instagram only accepts JPEG.
    uploads = [("illustration", None, 0, illustration, 1024, "png")] if illustration else []
    uploads += [("slide", slide.language, slide.position, slide.image, design.SIZE, "jpg") for slide in slides]
    assets = []
    for kind, language, position, image, size, ext in uploads:
        key = f"{job.tenant_id}/posts/{job.post_id}/{version_id}/{kind}-{language or 'all'}-{position}.{ext}"
        storage.put(key, image, "image/png" if ext == "png" else "image/jpeg")
        assets.append({"kind": kind, "language": language, "position": position, "storage_key": key,
                       "width": size, "height": size})  # fmt: skip

    elapsed_ms = int((time.perf_counter() - started_at) * 1000) if started_at is not None else None
    with session_scope(job.tenant_id) as s:
        post = s.get(ContentPost, job.post_id)
        post.languages = job.languages
        if elapsed_ms is not None:
            post.generation_ms = elapsed_ms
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

        _progress(job, "revising", "Applying your requested edits and verifying claims…")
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
            illustration=_safe_storage_get(old_image) if keep_image else None,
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
                post.progress_stage = "ready"
                post.progress_message = "Revision failed — previous version restored."
                post.error = f"Your changes could not be applied ({type(error).__name__}). The previous version is unchanged."
                # Mark the failed feedback so it does not consume a revision credit.
                note = s.get(ApprovalFeedback, feedback_id)
                if note and note.resulting_version_id is None:
                    note.response = "Revision failed and was not counted against your limit."
                s.execute(
                    update(ApprovalRequest)
                    .where(ApprovalRequest.version_id == post.current_version_id)
                    .values(status="pending", decided_by=None, decided_at=None)
                )
    finally:
        notify.deliver(tenant_id)
