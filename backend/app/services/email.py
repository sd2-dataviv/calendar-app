"""Outgoing e-mail over SMTP (disabled when SMTP_HOST is empty)."""
import html
import logging
import smtplib
import ssl
import uuid
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Notification, User
from app.models.enums import NotificationType
from app.services.notify import EMAIL_GIVE_UP, EMAIL_LEASE, email_wanted
from app.services.time_utils import utcnow

LINKS = {
    NotificationType.task_due: "tasks",
    NotificationType.weekly_report: "analytics",
    NotificationType.calendar_shared: "settings",
}
SUBJECT_PREFIX = {NotificationType.event_reminder: "Reminder: "}

log = logging.getLogger(__name__)


def send_email(
    to: str, subject: str, text: str, html_body: str | None = None, *, reply_to: str | None = None,
    invite_ics: str | None = None,
) -> None:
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
    if reply_to:
        msg["Reply-To"] = reply_to
    if invite_ics:
        msg.add_attachment(invite_ics.encode(), maintype="text", subtype="calendar", filename="invitation.ics")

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
    link = f"{settings.app_url.rstrip('/')}/dashboard/" + LINKS.get(n.type, "calendar")
    subject = SUBJECT_PREFIX.get(n.type, "") + n.title
    text = f"Hi {user.full_name},\n\n{n.title}\n{n.body or ''}\n\nOpen My Calendar: {link}\n\n" \
        "You receive this because e-mail notifications are on in your settings."
    e = html.escape
    body_html = "<br>".join(e(line) for line in (n.body or "").splitlines())
    body = f"""<!doctype html><html><body style="font-family:system-ui,sans-serif;color:#111">
<p>Hi {e(user.full_name)},</p>
<p style="font-size:16px;margin:16px 0 4px"><strong>{e(n.title)}</strong></p>
<p style="color:#555;margin:0 0 16px;line-height:1.5">{body_html}</p>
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
    if user is None or not user.is_active or not email_wanted(user.preferences, n.type):
        n.email_after = None  # the user opted out meanwhile: stop the sweep from retrying
        db.commit()
        return False
    subject, text, body = _render(n, user)
    send_email(user.email, subject, text, body)  # raises -> retried, row lock released on rollback
    n.emailed_at = utcnow()
    db.commit()
    log.info("E-mailed notification %s", n.id)
    return True


def claim_pending_emails(db: Session, now: datetime | None = None, batch_size: int = 200) -> list[uuid.UUID]:
    """Notifications whose e-mail is due (held back by quiet hours, or a send that didn't succeed).

    Claimed rows are leased so concurrent sweeps don't queue them twice; e-mails that couldn't
    be sent within EMAIL_GIVE_UP of being created are dropped.
    """
    now = now or utcnow()
    rows = list(
        db.scalars(
            select(Notification)
            .where(Notification.emailed_at.is_(None), Notification.email_after <= now)
            .order_by(Notification.email_after)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    ids = []
    for n in rows:
        if n.created_at < now - EMAIL_GIVE_UP:
            n.email_after = None
            continue
        n.email_after = now + EMAIL_LEASE
        ids.append(n.id)
    db.commit()
    return ids
