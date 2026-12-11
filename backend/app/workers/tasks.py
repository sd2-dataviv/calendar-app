from app.db.session import SessionLocal
from app.services import reminders
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.dispatch_due_reminders")
def dispatch_due_reminders() -> int:
    with SessionLocal() as db:
        return reminders.dispatch_due_reminders(db)
