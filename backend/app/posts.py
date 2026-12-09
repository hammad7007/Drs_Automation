"""Posts: start generation from a topic, follow progress, review, approve, reject, request changes."""
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app import billing, pipeline, safety, storage
from app.auth import Principal, tenant_user
from app.db import audit, session_scope
from app.models import (
    ApprovalFeedback, ApprovalRequest, ContentPost, ContentTopic, ContentVersion, GeneratedAsset, Notification,
    PublishingJob, ResearchClaim, ResearchSession, SafetyFlag, ShareLog, Subscription, SubscriptionPlan,
)  # fmt: skip
from app.onboarding import get_doctor

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/posts", tags=["posts"])

# States in which the doctor may still change the post. Changing a scheduled post cancels its schedule.
REVIEWABLE = ("awaiting_approval", "approved", "scheduled")
DEFAULT_REVISIONS_PER_POST = 5  # overridden by plan limits["revisions_per_post"]


class PostIn(BaseModel):
    topic_id: uuid.UUID
    format: Literal["single_image"] = "single_image"


class FeedbackIn(BaseModel):
    text: str = Field(min_length=3, max_length=1000)


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class CaptionIn(BaseModel):
    language: str = Field(max_length=10)
    caption: str = Field(min_length=1, max_length=3000)


def enqueue(post_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    from app.worker import run_post  # imported here so the API starts without a broker connection

    run_post.delay(str(post_id), str(tenant_id))


def enqueue_revision(post_id: uuid.UUID, tenant_id: uuid.UUID, feedback_id: uuid.UUID) -> None:
    from app.worker import revise_post

    revise_post.delay(str(post_id), str(tenant_id), str(feedback_id))


def _start(post_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    try:
        enqueue(post_id, tenant_id)
    except Exception:
        log.exception("could not queue post %s", post_id)
        with session_scope(tenant_id) as s:
            post = s.get(ContentPost, post_id)
            post.status, post.error = "failed", "The job queue is unavailable. Try again shortly."


def _summary(post: ContentPost) -> dict:
    return {
        "id": post.id,
        "title": post.title,
        "format": post.format,
        "languages": post.languages,
        "status": post.status,
        "progress_stage": post.progress_stage,
        "progress_message": post.progress_message,
        "generation_ms": post.generation_ms,
        "error": post.error,
        "scheduled_for": post.scheduled_for,
        "created_at": post.created_at,
    }


def _revisions_used(s: Session, post_id: uuid.UUID) -> int:
    """Count completed or in-flight revisions; failed revisions never consume a credit."""
    return int(
        s.scalar(
            select(func.count())
            .select_from(ApprovalFeedback)
            .where(
                ApprovalFeedback.post_id == post_id,
                ApprovalFeedback.kind == "changes",
                or_(ApprovalFeedback.resulting_version_id.is_not(None), ApprovalFeedback.response.is_(None)),
            )
        )
        or 0
    )


def _revision_limit(s: Session, tenant_id: uuid.UUID) -> tuple[int, bool]:
    row = s.execute(
        select(Subscription.status, SubscriptionPlan)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
    ).first()
    if not row:
        return DEFAULT_REVISIONS_PER_POST, False
    status, plan = row
    is_trial = billing.is_trial_subscription(plan.code, status)
    return billing.revision_limit_for(plan, is_trial), is_trial


def _post(s: Session, post_id: uuid.UUID, *, lock: bool = False) -> ContentPost:
    post = s.get(ContentPost, post_id, with_for_update=lock)  # row-level security hides other tenants' rows
    if post is None:
        raise HTTPException(404, "Post not found")
    return post


def _reviewable(s: Session, post_id: uuid.UUID, allowed: tuple[str, ...] = REVIEWABLE) -> tuple[ContentPost, ApprovalRequest]:
    """The post (locked) and the approval record of the version currently in front of the doctor."""
    post = _post(s, post_id, lock=True)
    if post.status not in allowed:
        raise HTTPException(409, f"Post is {post.status}; this action is not available")
    approval = s.scalars(select(ApprovalRequest).where(ApprovalRequest.version_id == post.current_version_id)).one()
    return post, approval


def _decide(approval: ApprovalRequest, status: str, principal: Principal) -> None:
    approval.status, approval.decided_by, approval.decided_at = status, principal.user_id, datetime.now(timezone.utc)


@router.post("", status_code=202)
def create(body: PostIn, principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        topic = s.get(ContentTopic, body.topic_id)
        if topic is None:
            raise HTTPException(404, "Topic not found")
        post = pipeline.create_post(s, doctor, topic, body.format)
        result = _summary(post)
    _start(post.id, principal.tenant_id)
    return result


@router.post("/{post_id}/retry", status_code=202)
def retry(post_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        post = _post(s, post_id, lock=True)
        if post.status not in ("failed", "needs_attention"):
            raise HTTPException(409, f"Post is {post.status}; nothing to retry")
        if post.status == "failed":
            # Failed posts do not consume quota; ensure a slot is available before retrying.
            pipeline.enforce_post_quota(s, principal.tenant_id)
        else:
            pipeline.plan_limits(s, principal.tenant_id)
        post.progress_stage = "queued"
        post.progress_message = "Retrying generation from trusted medical sources…"
        post.error = None
        result = _summary(post)
    _start(post_id, principal.tenant_id)
    return result


@router.post("/{post_id}/approve")
def approve(post_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> dict:
    """Explicit approval of exactly the version on screen. Staff accounts cannot approve."""
    if principal.role == "staff":
        raise HTTPException(403, "Only a doctor can approve medical content")
    with session_scope(principal.tenant_id) as s:
        post, approval = _reviewable(s, post_id, ("awaiting_approval",))
        _decide(approval, "approved", principal)
        post.status, post.error = "approved", None
        audit(s, "post.approved", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"post_id": str(post.id), "version_id": str(approval.version_id)})  # fmt: skip
        return _summary(post)


@router.post("/{post_id}/reject")
def reject(post_id: uuid.UUID, body: RejectIn, principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        post, approval = _reviewable(s, post_id)
        _decide(approval, "rejected", principal)
        post.status, post.error = "rejected", None
        if body.reason:
            s.add(ApprovalFeedback(tenant_id=principal.tenant_id, post_id=post.id, approval_id=approval.id,
                                   user_id=principal.user_id, kind="rejection", text=body.reason))  # fmt: skip
        audit(s, "post.rejected", tenant_id=principal.tenant_id, user_id=principal.user_id, detail={"post_id": str(post.id)})
        return _summary(post)


@router.post("/{post_id}/feedback", status_code=202)
def request_changes(post_id: uuid.UUID, body: FeedbackIn, principal: Principal = Depends(tenant_user)) -> dict:
    """Plain-language change request ("make it simpler", "use Urdu", "change the image").

    Asking for changes to an approved post withdraws that approval.
    """
    with session_scope(principal.tenant_id) as s:
        post, approval = _reviewable(s, post_id)
        pipeline.plan_limits(s, principal.tenant_id)
        limit, is_trial = _revision_limit(s, principal.tenant_id)
        used = _revisions_used(s, post.id)
        if used >= limit:
            if is_trial:
                raise HTTPException(
                    429,
                    f"Trial revision limit reached ({limit} revisions per post). Edit the caption yourself or upgrade your plan.",
                )
            raise HTTPException(429, "Revision limit for this post reached. Edit the caption yourself or reject the post.")
        _decide(approval, "changes_requested", principal)
        note = ApprovalFeedback(tenant_id=principal.tenant_id, post_id=post.id, approval_id=approval.id,
                                user_id=principal.user_id, kind="changes", text=body.text.strip())  # fmt: skip
        s.add(note)
        post.status, post.error = "changes_requested", None
        post.progress_stage = "revising"
        post.progress_message = "Queued your revision request…"
        s.flush()
        result, note_id = _summary(post), note.id
    try:
        enqueue_revision(post_id, principal.tenant_id, note_id)
    except Exception:
        log.exception("could not queue revision for post %s", post_id)
        with session_scope(principal.tenant_id) as s:
            post, approval = _reviewable(s, post_id, ("changes_requested",))
            post.status, post.error = "awaiting_approval", "The job queue is unavailable. Try again shortly."
            approval.status, approval.decided_by, approval.decided_at = "pending", None, None
            result = _summary(post)
    return result


@router.put("/{post_id}/caption")
def edit_caption(post_id: uuid.UUID, body: CaptionIn, principal: Principal = Depends(tenant_user)) -> dict:
    """The doctor's own edit. It is a new version, so any earlier approval no longer applies."""
    with session_scope(principal.tenant_id) as s:
        post, approval = _reviewable(s, post_id)
        current = s.get(ContentVersion, post.current_version_id)
        if body.language not in post.languages or body.language not in current.content:
            raise HTTPException(422, "This post has no content in that language")
        content = {**current.content, body.language: {**current.content[body.language], "caption": body.caption.strip()}}
        # The images do not contain the caption, so the new version reuses them.
        assets = [
            {"kind": a.kind, "language": a.language, "position": a.position, "storage_key": a.storage_key,
             "width": a.width, "height": a.height}  # fmt: skip
            for a in s.scalars(select(GeneratedAsset).where(GeneratedAsset.version_id == current.id))
        ]
        flags = [
            (f.category, f.severity, f.message)
            for f in s.scalars(select(SafetyFlag).where(SafetyFlag.version_id == current.id))
            if f.category != "medication_dosage"
        ]
        captions = " ".join(content[language]["caption"] for language in post.languages)
        if match := safety.DOSE.search(captions):
            flags.append(("medication_dosage", "high", f'The content mentions a dose ("{match.group(0)}"). Check it or remove it.'))
        version = pipeline.store_version(s, post, uuid.uuid4(), content, assets, flags, "doctor")
        s.add(ApprovalFeedback(tenant_id=principal.tenant_id, post_id=post.id, approval_id=approval.id,
                               user_id=principal.user_id, kind="edit", text=f"Edited the {body.language} caption",
                               resulting_version_id=version.id))  # fmt: skip
        return _summary(post)


@router.post("/{post_id}/duplicate", status_code=201)
def duplicate_as_topic(post_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> dict:
    """Create a fresh accepted topic from an existing post so the doctor can reuse or adapt it."""
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        post = _post(s, post_id)
        topic = ContentTopic(
            tenant_id=principal.tenant_id,
            doctor_id=doctor.id,
            title=post.title[:200],
            notes=f"Reused from post created on {post.created_at.date().isoformat()}",
            source="manual",
            status="accepted",
        )
        s.add(topic)
        s.flush()
        audit(s, "post.duplicated_as_topic", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"post_id": str(post.id), "topic_id": str(topic.id)})  # fmt: skip
        return {
            "id": topic.id,
            "title": topic.title,
            "notes": topic.notes,
            "source": topic.source,
            "status": topic.status,
            "scheduled_for": topic.scheduled_for,
            "created_at": topic.created_at,
        }


@router.get("")
def list_posts(
    q: str | None = Query(default=None, max_length=120),
    status: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(tenant_user),
) -> list[dict]:
    with session_scope(principal.tenant_id) as s:
        doctor = get_doctor(s, principal)
        query = select(ContentPost).where(ContentPost.doctor_id == doctor.id)
        if q:
            query = query.where(ContentPost.title.icontains(q.strip(), autoescape=True))
        if status:
            query = query.where(ContentPost.status == status)
        posts = s.scalars(query.order_by(ContentPost.created_at.desc()).limit(limit).offset(offset))
        return [_summary(p) for p in posts]


@router.get("/{post_id}")
def get_post(
    post_id: uuid.UUID,
    version: int | None = Query(default=None, ge=1, description="Show an earlier version instead of the current one"),
    principal: Principal = Depends(tenant_user),
) -> dict:
    """Everything the doctor needs to review: draft, images, safety flags, research, sources and history."""
    with session_scope(principal.tenant_id) as s:
        post = _post(s, post_id)
        # Auto-mark any unread notifications for this post as read when the doctor opens it.
        s.execute(
            update(Notification)
            .where(
                Notification.user_id == principal.user_id,
                Notification.post_id == post.id,
                Notification.read_at.is_(None),
            )
            .values(read_at=datetime.now(timezone.utc))
        )
        rev_limit, is_trial = _revision_limit(s, principal.tenant_id)
        rev_used = _revisions_used(s, post.id)
        shares = s.scalars(
            select(ShareLog).where(ShareLog.post_id == post.id).order_by(ShareLog.created_at.desc()).limit(30)
        ).all()
        result = {
            **_summary(post),
            "revisions_used": rev_used,
            "revisions_limit": rev_limit,
            "revisions_remaining": max(0, rev_limit - rev_used),
            "is_trial": is_trial,
            "version": None,
            "assets": [],
            "flags": [],
            "research": None,
            "history": [],
            "share_logs": [
                {
                    "id": sh.id,
                    "channel": sh.channel,
                    "language": sh.language,
                    "recipient": sh.recipient,
                    "status": sh.status,
                    "external_id": sh.external_id,
                    "error": sh.error,
                    "created_at": sh.created_at,
                }
                for sh in shares
            ],
        }
        jobs = s.scalars(select(PublishingJob).where(PublishingJob.post_id == post.id).order_by(PublishingJob.created_at))
        result["publishing"] = [
            {"id": j.id, "platform": j.platform, "account": j.account_name, "language": j.language, "status": j.status,
             "scheduled_at": j.scheduled_at, "published_at": j.published_at, "url": j.external_url, "error": j.error}  # fmt: skip
            for j in jobs
        ]

        session = s.scalar(
            select(ResearchSession).where(ResearchSession.post_id == post.id).order_by(ResearchSession.created_at.desc())
        )
        if session:
            claims = s.scalars(
                select(ResearchClaim).where(ResearchClaim.session_id == session.id).order_by(ResearchClaim.position)
            )
            result["research"] = {
                "summary": session.summary,
                "conflicts": session.conflicts,
                "claims": [
                    {"claim": c.claim, "quote": c.quote, "source_url": c.source_url, "source_title": c.source_title,
                     "verified": c.verification == "verified", "note": c.note}  # fmt: skip
                    for c in claims
                ],
            }

        versions = s.scalars(
            select(ContentVersion).where(ContentVersion.post_id == post.id).order_by(ContentVersion.version_no)
        ).all()
        approvals = {
            a.version_id: a.status for a in s.scalars(select(ApprovalRequest).where(ApprovalRequest.post_id == post.id))
        }
        notes = s.scalars(
            select(ApprovalFeedback).where(ApprovalFeedback.post_id == post.id).order_by(ApprovalFeedback.created_at)
        ).all()
        approval_versions = {
            a.id: a.version_id for a in s.scalars(select(ApprovalRequest).where(ApprovalRequest.post_id == post.id))
        }
        result["history"] = [
            {
                "number": v.version_no,
                "created_by": v.created_by,
                "created_at": v.created_at,
                "approval": approvals.get(v.id),
                "current": v.id == post.current_version_id,
                # what the doctor said about this version, and what was done about it
                "feedback": [
                    {"kind": n.kind, "text": n.text, "response": n.response}
                    for n in notes
                    if approval_versions.get(n.approval_id) == v.id
                ],
            }
            for v in versions
        ]

        shown = next((v for v in versions if v.version_no == version), None) if version else None
        if version and shown is None:
            raise HTTPException(404, "Version not found")
        shown = shown or next((v for v in versions if v.id == post.current_version_id), None)
        if shown:
            result["version"] = {"id": shown.id, "number": shown.version_no, "content": shown.content,
                                 "created_by": shown.created_by, "created_at": shown.created_at,
                                 "approval": approvals.get(shown.id), "current": shown.id == post.current_version_id}  # fmt: skip
            assets = s.scalars(
                select(GeneratedAsset)
                .where(GeneratedAsset.version_id == shown.id, GeneratedAsset.kind == "slide")
                .order_by(GeneratedAsset.language, GeneratedAsset.position)
            )
            result["assets"] = [
                {"language": a.language, "position": a.position, "url": storage.url(a.storage_key)} for a in assets
            ]
            flags = s.scalars(select(SafetyFlag).where(SafetyFlag.version_id == shown.id))
            order = {"high": 0, "warning": 1, "info": 2}
            result["flags"] = sorted(
                ({"category": f.category, "severity": f.severity, "message": f.message} for f in flags),
                key=lambda f: order[f["severity"]],
            )
        return result


@router.get("/{post_id}/download")
def download_poster(
    post_id: uuid.UUID,
    language: str = Query(default="en", max_length=10),
    version: int | None = Query(default=None, ge=1),
    principal: Principal = Depends(tenant_user),
) -> Response:
    """Same-origin authenticated JPEG download with Content-Disposition: attachment (avoids S3 cross-origin limits)."""
    with session_scope(principal.tenant_id) as s:
        post = _post(s, post_id)
        target_version_id = post.current_version_id
        if version is not None:
            v = s.scalar(
                select(ContentVersion.id).where(ContentVersion.post_id == post.id, ContentVersion.version_no == version)
            )
            if v is None:
                raise HTTPException(404, "Version not found")
            target_version_id = v
        if target_version_id is None:
            raise HTTPException(404, "No rendered poster available yet")
        asset = s.scalar(
            select(GeneratedAsset)
            .where(
                GeneratedAsset.version_id == target_version_id,
                GeneratedAsset.kind == "slide",
                GeneratedAsset.language == language,
            )
            .order_by(GeneratedAsset.position)
            .limit(1)
        )
        if asset is None:
            asset = s.scalar(
                select(GeneratedAsset)
                .where(GeneratedAsset.version_id == target_version_id, GeneratedAsset.kind == "slide")
                .order_by(GeneratedAsset.language, GeneratedAsset.position)
                .limit(1)
            )
        if asset is None:
            raise HTTPException(404, "Poster image not found")
        key = asset.storage_key
        lang_tag = asset.language or language
        slug = re.sub(r"[^a-z0-9]+", "-", post.title.lower()).strip("-")[:60] or "poster"

    try:
        data = storage.get(key)
    except Exception as exc:
        raise HTTPException(404, "Poster file is no longer in storage") from exc
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-{lang_tag}.jpg"',
            "Cache-Control": "private, max-age=300",
        },
    )
