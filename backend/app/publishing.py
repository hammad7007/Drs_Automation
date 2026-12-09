"""Publishing: jobs, scheduling, retries, the approved-version guard, unpublish, and the WhatsApp share kit.

A publishing job names one exact content version and the approval the doctor gave
for it. Immediately before anything is sent, `run_job` checks that this approval
is still `approved` and that the version is still the post's current one. If not,
the job is cancelled. Nothing else in the system sends content to a platform.
"""
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import notify, pipeline, publishers, social, storage
from app.auth import Principal, tenant_user
from app.config import settings
from app.db import audit, session_scope
from app.models import (
    ApprovalRequest, ContentPost, ContentVersion, DoctorProfile, GeneratedAsset, PublishingJob, PublishingLog,
    SocialAccount,
)  # fmt: skip

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["publishing"])

RETRY_AFTER = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15)]  # then give up
STUCK_AFTER = timedelta(minutes=15)
PUBLISHABLE = ("approved", "scheduled", "published", "publishing_failed", "unpublished")


class PublishIn(BaseModel):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    language: str | None = Field(default=None, max_length=10)
    when: datetime | None = None  # omit to publish now


def _now() -> datetime:
    return datetime.now(timezone.utc)


def public_storage() -> str:
    """The address Instagram would download images from."""
    return settings.s3_public_endpoint_url or settings.s3_endpoint_url


def enqueue(job_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    from app.worker import publish_job  # imported here so the API starts without a broker connection

    publish_job.delay(str(job_id), str(tenant_id))


def caption_text(content: dict) -> str:
    return "\n\n".join(part for part in (content["caption"], " ".join(content["hashtags"]), content["disclaimer"]) if part)


def approved_version(s: Session, post: ContentPost) -> ApprovalRequest:
    """The approval of the post's current version, or 409. The only gate to publishing and sharing."""
    approval = s.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.version_id == post.current_version_id, ApprovalRequest.status == "approved"
        )
    )
    if approval is None:
        raise HTTPException(409, "This version has not been approved")
    return approval


def _log(s: Session, job: PublishingJob, event: str, detail: str | None = None) -> None:
    s.add(PublishingLog(tenant_id=job.tenant_id, job_id=job.id, event=event, detail=(detail or "")[:1000] or None))


def refresh_post_status(s: Session, post: ContentPost) -> None:
    """Derives the post's status from the jobs of its current version."""
    if post.status not in PUBLISHABLE:
        return
    s.flush()
    states = set(s.scalars(select(PublishingJob.status).where(PublishingJob.version_id == post.current_version_id)))
    if states & {"scheduled", "publishing"}:
        post.status = "scheduled"
    elif "failed" in states:
        post.status = "publishing_failed"
    elif "published" in states:
        post.status = "published"
    elif "removed" in states:
        post.status = "unpublished"
    else:
        post.status = "approved"


def _job_out(job: PublishingJob) -> dict:
    return {
        "id": job.id, "platform": job.platform, "account": job.account_name, "language": job.language,
        "status": job.status, "scheduled_at": job.scheduled_at, "published_at": job.published_at,
        "url": job.external_url, "error": job.error, "attempts": job.attempts,
    }  # fmt: skip


def jobs_for(s: Session, post_id: uuid.UUID) -> list[dict]:
    jobs = s.scalars(select(PublishingJob).where(PublishingJob.post_id == post_id).order_by(PublishingJob.created_at))
    return [_job_out(j) for j in jobs]


def _locked_post(s: Session, post_id: uuid.UUID) -> ContentPost:
    post = s.get(ContentPost, post_id, with_for_update=True)  # row-level security hides other tenants' rows
    if post is None:
        raise HTTPException(404, "Post not found")
    return post


@router.post("/posts/{post_id}/publish", status_code=202)
def schedule(post_id: uuid.UUID, body: PublishIn, principal: Principal = Depends(tenant_user)) -> list[dict]:
    """Publish the approved version to the chosen accounts, now or at a set time."""
    due = []
    with session_scope(principal.tenant_id) as s:
        post = _locked_post(s, post_id)
        if post.status not in PUBLISHABLE:
            raise HTTPException(409, f"Post is {post.status}; approve it before publishing")
        approval = approved_version(s, post)
        limits = pipeline.plan_limits(s, principal.tenant_id)
        if len(set(body.account_ids)) > limits.get("social_accounts", 1):
            raise HTTPException(402, f"Your plan allows {limits.get('social_accounts', 1)} account(s) per post")
        language = body.language or post.languages[0]
        if language not in post.languages:
            raise HTTPException(422, "This post has no content in that language")
        when = max(body.when or _now(), _now())
        if when > _now() + timedelta(days=60):
            raise HTTPException(422, "Schedule within the next 60 days")

        for account_id in dict.fromkeys(body.account_ids):
            account = s.get(SocialAccount, account_id)
            if account is None or account.doctor_id != post.doctor_id:
                raise HTTPException(404, "Account not found")
            if account.status != "connected":
                raise HTTPException(409, f"{account.name} needs to be reconnected")
            if account.platform == "instagram" and post.format == "text":
                raise HTTPException(422, "Instagram posts need an image; this is a text-only post")
            # One job per version, account and language: scheduling twice cannot post twice.
            key = hashlib.sha256(f"{post.current_version_id}:{account.id}:{language}".encode()).hexdigest()
            job = s.scalar(select(PublishingJob).where(PublishingJob.idempotency_key == key))
            if job and job.status in ("published", "publishing"):
                raise HTTPException(409, f"Already published to {account.name}")
            if job is None:
                job = PublishingJob(
                    tenant_id=principal.tenant_id, post_id=post.id, version_id=post.current_version_id,
                    approval_id=approval.id, social_account_id=account.id, platform=account.platform,
                    account_name=account.name, language=language, idempotency_key=key,
                )  # fmt: skip
                s.add(job)
            job.status, job.scheduled_at, job.attempts, job.error = "scheduled", when, 0, None
            s.flush()
            _log(s, job, "scheduled", when.isoformat())
            if when <= _now():
                due.append(job.id)
        post.status = "scheduled"
        audit(s, "post.scheduled", tenant_id=principal.tenant_id, user_id=principal.user_id,
              detail={"post_id": str(post.id), "accounts": [str(a) for a in body.account_ids]})  # fmt: skip
        result = jobs_for(s, post.id)
    for job_id in due:
        try:
            enqueue(job_id, principal.tenant_id)
        except Exception:  # the every-minute sweep will pick it up
            log.exception("could not queue publishing job %s", job_id)
    return result


def run_job(job_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """Publishes one job. Safe to call twice: only a `scheduled`, due job is ever sent."""
    with session_scope(tenant_id) as s:
        job = s.get(PublishingJob, job_id, with_for_update=True)
        if job is None or job.status != "scheduled" or job.scheduled_at > _now():
            return
        post = s.get(ContentPost, job.post_id)
        approval = s.get(ApprovalRequest, job.approval_id)
        # THE GUARD: exactly the version the doctor approved, and it is still the current one.
        if approval.status != "approved" or approval.version_id != job.version_id or post.current_version_id != job.version_id:
            job.status, job.error = "cancelled", "This version is no longer the approved one."
            _log(s, job, "cancelled", job.error)
            refresh_post_status(s, post)
            return
        account = s.get(SocialAccount, job.social_account_id) if job.social_account_id else None
        if account is None or account.status != "connected":
            job.status, job.error = "failed", "The account is not connected. Reconnect it and retry."
            _log(s, job, "failed", job.error)
            refresh_post_status(s, post)
            return
        job.status = "publishing"  # committed before the request, so a second worker skips this job
        job.attempts += 1
        attempt = job.attempts
        _log(s, job, "publishing", f"attempt {attempt}")
        platform, external_id, token = account.platform, account.external_id, social.decrypt(account.token_ciphertext)
        caption = caption_text(s.get(ContentVersion, job.version_id).content[job.language])
        keys = s.scalars(
            select(GeneratedAsset.storage_key)
            .where(GeneratedAsset.version_id == job.version_id, GeneratedAsset.kind == "slide",
                   GeneratedAsset.language == job.language)  # fmt: skip
            .order_by(GeneratedAsset.position)
        ).all()

    outcome: tuple[str, str] | publishers.PublishError
    try:
        if not keys:
            raise publishers.PublishError("This post does not have a rendered image for the selected language.")
        image_keys = keys[:1]  # always publish a single image
        if platform == "facebook":
            outcome = publishers.publish_facebook(external_id, token, caption, [storage.get(key) for key in image_keys])
        elif public_storage() and (
            not public_storage().startswith("https://")
            or "localhost" in public_storage()
            or "127.0.0.1" in public_storage()
        ):
            raise publishers.PublishError(
                "Instagram downloads images from a public address, which local development storage cannot provide."
            )
        else:
            outcome = publishers.publish_instagram(external_id, token, caption, [storage.url(key, 3600) for key in image_keys])
    except publishers.PublishError as error:
        outcome = error
    except Exception as error:  # unknown outcome: never retry blindly, it could post twice
        log.exception("publishing job %s crashed", job_id)
        outcome = publishers.PublishError(f"Unexpected error ({type(error).__name__}). Check the page before retrying.")

    with session_scope(tenant_id) as s:
        job = s.get(PublishingJob, job_id, with_for_update=True)
        post = s.get(ContentPost, job.post_id)
        user_id = s.get(DoctorProfile, post.doctor_id).user_id
        if isinstance(outcome, tuple):
            job.status, job.external_post_id, job.external_url = "published", outcome[0], outcome[1]
            job.published_at, job.error = _now(), None
            _log(s, job, "published", outcome[1])
            notify.notify(s, tenant_id, user_id, "published", f"{post.title} — {job.account_name}", post.id)
        elif outcome.transient and attempt <= len(RETRY_AFTER):
            job.status, job.scheduled_at, job.error = "scheduled", _now() + RETRY_AFTER[attempt - 1], str(outcome)
            _log(s, job, "retry_scheduled", str(outcome))
        else:
            job.status, job.error = "failed", str(outcome)
            _log(s, job, "failed", str(outcome))
            if outcome.reauth:
                account = s.get(SocialAccount, job.social_account_id)
                account.status = "needs_reconnect"
                job.error = f"{job.account_name} needs to be reconnected."
            notify.notify(s, tenant_id, user_id, "publishing_failed", f"{post.title} — {job.account_name}: {job.error}", post.id)
        refresh_post_status(s, post)
    notify.deliver(tenant_id)


def due_jobs() -> list[tuple[uuid.UUID, uuid.UUID]]:
    """Jobs to send now. Also fails jobs stuck in `publishing` (a worker died mid-request)."""
    with session_scope(bypass=True) as s:
        stuck = s.scalars(
            select(PublishingJob).where(PublishingJob.status == "publishing", PublishingJob.updated_at < _now() - STUCK_AFTER)
        ).all()
        for job in stuck:
            job.status, job.error = "failed", "Publishing was interrupted. Check the page before retrying."
            _log(s, job, "failed", job.error)
            refresh_post_status(s, s.get(ContentPost, job.post_id))
        return list(
            s.execute(
                select(PublishingJob.id, PublishingJob.tenant_id).where(
                    PublishingJob.status == "scheduled", PublishingJob.scheduled_at <= _now()
                )
            ).all()
        )


@router.post("/publishing/{job_id}/retry", status_code=202)
def retry(job_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> dict:
    with session_scope(principal.tenant_id) as s:
        job = s.get(PublishingJob, job_id, with_for_update=True)
        if job is None:
            raise HTTPException(404, "Publishing job not found")
        if job.status != "failed":
            raise HTTPException(409, f"Job is {job.status}; nothing to retry")
        post = s.get(ContentPost, job.post_id)
        approved_version(s, post)
        job.status, job.scheduled_at, job.attempts, job.error = "scheduled", _now(), 0, None
        _log(s, job, "retry_requested")
        refresh_post_status(s, post)
        result = _job_out(job)
    try:
        enqueue(job_id, principal.tenant_id)
    except Exception:
        log.exception("could not queue publishing job %s", job_id)
    return result


@router.post("/posts/{post_id}/unpublish")
def unpublish(post_id: uuid.UUID, principal: Principal = Depends(tenant_user)) -> list[dict]:
    """Takes a post down where the platform allows it, and cancels anything still scheduled."""
    with session_scope(principal.tenant_id) as s:
        post = _locked_post(s, post_id)
        jobs = s.scalars(select(PublishingJob).where(PublishingJob.post_id == post.id)).all()
        for job in jobs:
            if job.status == "scheduled":
                job.status, job.error = "cancelled", "Cancelled by the doctor."
                _log(s, job, "cancelled", job.error)
            elif job.status == "published" and job.platform == "facebook":
                account = s.get(SocialAccount, job.social_account_id) if job.social_account_id else None
                try:
                    if account is None:
                        raise publishers.PublishError("The account is no longer connected.")
                    publishers.delete_facebook(job.external_post_id, social.decrypt(account.token_ciphertext))
                    job.status, job.error = "removed", None
                    _log(s, job, "removed")
                except publishers.PublishError as error:
                    job.error = f"Could not remove it: {error}. Delete it on Facebook."
                    _log(s, job, "remove_failed", str(error))
            elif job.status == "published":
                # Instagram's publishing API has no delete.
                job.error = "Instagram does not allow removal through the API. Delete it in the Instagram app."
                _log(s, job, "remove_manual")
        audit(s, "post.unpublished", tenant_id=principal.tenant_id, user_id=principal.user_id, detail={"post_id": str(post.id)})
        refresh_post_status(s, post)
        return jobs_for(s, post.id)


# --- WhatsApp share kit ---------------------------------------------------------------
# There is no official way to post into an existing WhatsApp group, so the doctor shares
# the approved post from their own phone. Only an approved version can be fetched here.


def _share_assets(s: Session, post: ContentPost, language: str) -> list[GeneratedAsset]:
    approved_version(s, post)
    if language not in post.languages:
        raise HTTPException(422, "This post has no content in that language")
    return list(
        s.scalars(
            select(GeneratedAsset)
            .where(GeneratedAsset.version_id == post.current_version_id, GeneratedAsset.kind == "slide",
                   GeneratedAsset.language == language)  # fmt: skip
            .order_by(GeneratedAsset.position)
        )
    )


@router.get("/posts/{post_id}/share")
def share_kit(post_id: uuid.UUID, language: str | None = Query(default=None, max_length=10),
              principal: Principal = Depends(tenant_user)) -> dict:  # fmt: skip
    with session_scope(principal.tenant_id) as s:
        post = s.get(ContentPost, post_id)
        if post is None:
            raise HTTPException(404, "Post not found")
        language = language or post.languages[0]
        assets = _share_assets(s, post, language)
        content = s.get(ContentVersion, post.current_version_id).content[language]
        return {
            "language": language,
            "caption": caption_text(content),
            # Served by this API (same origin) so the phone's share sheet can attach the files.
            "images": [f"/api/v1/posts/{post.id}/share/{language}/{asset.position}" for asset in assets],
        }


@router.get("/posts/{post_id}/share/{language}/{position}")
def share_image(post_id: uuid.UUID, language: str, position: int, principal: Principal = Depends(tenant_user)) -> Response:
    with session_scope(principal.tenant_id) as s:
        post = s.get(ContentPost, post_id)
        if post is None:
            raise HTTPException(404, "Post not found")
        asset = next((a for a in _share_assets(s, post, language) if a.position == position), None)
        if asset is None:
            raise HTTPException(404, "Image not found")
        key = asset.storage_key
    return Response(storage.get(key), media_type="image/jpeg",
                    headers={"Content-Disposition": f'inline; filename="post-{position}.jpg"'})  # fmt: skip
