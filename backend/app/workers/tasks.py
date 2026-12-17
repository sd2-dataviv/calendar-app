import logging
import uuid

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import digests, reminders
from app.services import email as email_service
from app.workers.celery_app import celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="app.workers.tasks.dispatch_due_reminders")
def dispatch_due_reminders() -> int:
    queue: list[uuid.UUID] = []
    with SessionLocal() as db:
        count = reminders.dispatch_due_reminders(db, email_queue=queue if settings.email_enabled else None)
    # Enqueued only after the notifications are committed.
    for notification_id in queue:
        send_notification_email.delay(str(notification_id))
    return count


@celery_app.task(
    name="app.workers.tasks.send_notification_email",
    autoretry_for=(OSError,),
    retry_backoff=30,
    retry_backoff_max=600,
    max_retries=5,
)
def send_notification_email(notification_id: str) -> bool:
    with SessionLocal() as db:
        return email_service.send_notification_email(db, uuid.UUID(notification_id))


@celery_app.task(
    name="app.workers.tasks.send_invitation_email",
    autoretry_for=(OSError,),
    retry_backoff=30,
    retry_backoff_max=600,
    max_retries=5,
)
def send_invitation_email(to: str, subject: str, text: str, reply_to: str, invite_ics: str | None = None) -> None:
    """To an attendee who has no account here (the others get a notification)."""
    email_service.send_email(to, subject, text, reply_to=reply_to, invite_ics=invite_ics)


@celery_app.task(name="app.workers.tasks.send_digests")
def send_digests() -> int:
    queue: list[uuid.UUID] = []
    with SessionLocal() as db:
        count = digests.send_digests(db, email_queue=queue if settings.email_enabled else None)
    for notification_id in queue:
        send_notification_email.delay(str(notification_id))
    return count


@celery_app.task(name="app.workers.tasks.send_pending_emails")
def send_pending_emails() -> int:
    """E-mails held back by quiet hours, raised outside the worker, or whose send failed."""
    if not settings.email_enabled:
        return 0
    with SessionLocal() as db:
        ids = email_service.claim_pending_emails(db)
    for notification_id in ids:
        send_notification_email.delay(str(notification_id))
    return len(ids)
