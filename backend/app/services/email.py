"""Outgoing e-mail over SMTP (disabled when SMTP_HOST is empty)."""
import html
import logging
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import make_msgid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Notification, User
from app.models.enums import NotificationType
from app.services.time_utils import utcnow

log = logging.getLogger(__name__)


def send_email(to: str, subject: str, text: str, html_body: str | None = None) -> None:
    """Send one message. Raises OSError (smtplib errors included) on failure, for retrying."""
    if not settings.email_enabled:
        raise RuntimeError("E-mail is not configured (SMTP_HOST is empty)")
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain="mycalendar")
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    timeout = settings.smtp_timeout_seconds
    if settings.smtp_ssl:
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=timeout, context=ssl.create_default_context()
        )
    else:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=timeout)
    with smtp:
        if settings.smtp_starttls and not settings.smtp_ssl:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)


def _render(n: Notification, user: User) -> tuple[str, str, str]:
    link = f"{settings.app_url.rstrip('/')}/dashboard/" + (
        "tasks" if n.type == NotificationType.task_due else "calendar"
    )
    subject = f"Reminder: {n.title}" if n.type == NotificationType.event_reminder else n.title
    text = f"Hi {user.full_name},\n\n{n.title}\n{n.body or ''}\n\nOpen My Calendar: {link}\n\n" \
        "You receive this because e-mail notifications are on in your settings."
    e = html.escape
    body = f"""<!doctype html><html><body style="font-family:system-ui,sans-serif;color:#111">
<p>Hi {e(user.full_name)},</p>
<p style="font-size:16px;margin:16px 0 4px"><strong>{e(n.title)}</strong></p>
<p style="color:#555;margin:0 0 16px">{e(n.body or '')}</p>
<p><a href="{e(link)}" style="background:#111;color:#fff;padding:8px 14px;border-radius:6px;text-decoration:none">
Open My Calendar</a></p>
<p style="color:#888;font-size:12px">You receive this because e-mail notifications are on in your settings.</p>
</body></html>"""
    return subject, text, body


def send_notification_email(db: Session, notification_id: uuid.UUID) -> bool:
    """E-mail one notification at most once. Returns True if a message was sent."""
    n = db.scalar(select(Notification).where(Notification.id == notification_id).with_for_update())
    if n is None or n.emailed_at is not None:
        db.rollback()
        return False
    user = db.get(User, n.user_id)
    if user is None or not user.is_active or not (user.preferences and user.preferences.email_notifications):
        db.rollback()
        return False
    subject, text, body = _render(n, user)
    send_email(user.email, subject, text, body)  # raises -> retried, row lock released on rollback
    n.emailed_at = utcnow()
    db.commit()
    log.info("E-mailed notification %s", n.id)
    return True
