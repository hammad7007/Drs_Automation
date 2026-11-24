"""Background jobs.

Worker:  uv run celery -A app.worker worker --loglevel=info   (add --pool=solo on Windows)
Beat:    uv run celery -A app.worker beat --loglevel=info
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from celery import Celery
from celery.schedules import crontab
from fastapi import HTTPException
from sqlalchemy import func, select

from app import billing, notify, pipeline, publishing, topics
from app.auth import Principal
from app.config import settings
from app.db import session_scope
from app.models import ContentTopic, DoctorProfile

log = logging.getLogger(__name__)

celery = Celery("doccontent", broker=settings.redis_url)
celery.conf.update(
    task_acks_late=True,  # a crashed worker's job is redelivered; the pipeline's status check makes that safe
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={
        "queue-due-posts": {"task": "app.worker.queue_due_posts", "schedule": crontab(minute=0)},
        "publish-due": {"task": "app.worker.publish_due", "schedule": crontab()},  # every minute
        "expire-subscriptions": {"task": "app.worker.expire_subscriptions", "schedule": crontab(hour=1, minute=30)},
        # 02:00 UTC = 07:00 in Pakistan
        "suggest-daily-topics": {"task": "app.worker.suggest_daily_topics", "schedule": crontab(hour=2, minute=0)},
    },
)


@celery.task(name="app.worker.run_post")
def run_post(post_id: str, tenant_id: str) -> None:
    pipeline.run(uuid.UUID(post_id), uuid.UUID(tenant_id))


@celery.task(name="app.worker.publish_job")
def publish_job(job_id: str, tenant_id: str) -> None:
    publishing.run_job(uuid.UUID(job_id), uuid.UUID(tenant_id))


@celery.task(name="app.worker.publish_due")
def publish_due() -> int:
    """Every minute: send scheduled posts whose time has come, and retries that are due."""
    due = publishing.due_jobs()
    for job_id, tenant_id in due:
        publish_job.delay(str(job_id), str(tenant_id))
    return len(due)


@celery.task(name="app.worker.expire_subscriptions")
def expire_subscriptions() -> dict:
    return billing.expire_subscriptions()


@celery.task(name="app.worker.revise_post")
def revise_post(post_id: str, tenant_id: str, feedback_id: str) -> None:
    pipeline.revise(uuid.UUID(post_id), uuid.UUID(tenant_id), uuid.UUID(feedback_id))


@celery.task(name="app.worker.suggest_daily_topics")
def suggest_daily_topics() -> int:
    """Daily: three fresh topic ideas for every doctor who has not paused suggestions and is running low."""
    with session_scope(bypass=True) as s:
        doctors = s.execute(
            select(DoctorProfile.user_id, DoctorProfile.tenant_id, DoctorProfile.id).where(
                DoctorProfile.onboarding_completed_at.is_not(None), DoctorProfile.auto_suggest_paused.is_(False)
            )
        ).all()
    served = 0
    for user_id, tenant_id, doctor_id in doctors:
        principal = Principal(user_id, tenant_id, "doctor")
        try:
            with session_scope(tenant_id) as s:
                waiting = s.scalar(
                    select(func.count())
                    .select_from(ContentTopic)
                    .where(ContentTopic.doctor_id == doctor_id, ContentTopic.status == "suggested")
                )
                if waiting >= 3:
                    continue
                _, context = topics._ai_context(s, principal)
            ideas = topics._ideas(principal, context, 3, datetime.now(timezone.utc).strftime("%B %Y"))
            saved = topics._save_ideas(principal, doctor_id, ideas, source="ai", status="suggested")
            if saved:
                with session_scope(tenant_id) as s:
                    notify.notify(s, tenant_id, user_id, "topics_suggested", f"{len(saved)} new topic ideas to review.")
                served += 1
        except HTTPException as skipped:  # inactive subscription, daily limit, provider unavailable
            log.info("no suggestions for doctor %s: %s", doctor_id, skipped.detail)
    return served


@celery.task(name="app.worker.queue_due_posts")
def queue_due_posts() -> int:
    """Hourly: start a post for every calendar topic due within the lead time. Safe to re-run."""
    horizon = datetime.now(timezone.utc).date() + timedelta(days=settings.generate_days_ahead)
    with session_scope(bypass=True) as s:
        due = s.execute(
            select(ContentTopic.id, ContentTopic.tenant_id).where(
                ContentTopic.status == "accepted",
                ContentTopic.scheduled_for <= horizon,
                ContentTopic.scheduled_for >= datetime.now(timezone.utc).date(),
            )
        ).all()
    queued = 0
    for topic_id, tenant_id in due:
        try:
            with session_scope(tenant_id) as s:
                topic = s.get(ContentTopic, topic_id, with_for_update=True)
                if topic is None or topic.status != "accepted":
                    continue  # another run got there first
                post = pipeline.create_post(s, s.get(DoctorProfile, topic.doctor_id), topic)
                post_id = post.id
            run_post.delay(str(post_id), str(tenant_id))
            queued += 1
        except HTTPException as skipped:  # inactive subscription or quota reached
            log.info("topic %s not queued: %s", topic_id, skipped.detail)
    return queued
