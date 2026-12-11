from celery import Celery

from app.core.config import settings

celery_app = Celery("calendar", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "dispatch-due-reminders": {
            "task": "app.workers.tasks.dispatch_due_reminders",
            "schedule": float(settings.reminder_poll_seconds),
            "options": {"expires": float(settings.reminder_poll_seconds)},
        },
        "send-digests": {
            "task": "app.workers.tasks.send_digests",
            "schedule": 60.0,
            "options": {"expires": 60.0},
        },
        "send-pending-emails": {
            "task": "app.workers.tasks.send_pending_emails",
            "schedule": float(settings.reminder_poll_seconds),
            "options": {"expires": float(settings.reminder_poll_seconds)},
        },
    },
)
