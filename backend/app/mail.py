"""Outgoing email. SMTP when configured; in development without SMTP, mail is written to the log."""
import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

log = logging.getLogger(__name__)


def send(to: str, subject: str, body: str) -> None:
    if settings.smtp_host:
        message = EmailMessage()
        message["From"] = settings.mail_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    elif settings.env == "development":
        log.warning("DEVELOPMENT ONLY - email to %s: %s | %s", to, subject, body)
    else:
        raise RuntimeError("SMTP_HOST is not configured; cannot send email")
