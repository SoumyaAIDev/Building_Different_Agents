"""Send email through SMTP (Mailpit in development)."""

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmailError(Exception):
    pass


def send_email(recipient: str, subject: str, content: str) -> None:
    settings = get_settings()

    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(content)

    try:
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=20,
        ) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()

            if settings.smtp_username and settings.smtp_password:
                smtp.login(
                    settings.smtp_username,
                    settings.smtp_password.get_secret_value(),
                )

            smtp.send_message(message)

    except (smtplib.SMTPException, OSError) as exc:
        raise EmailError(f"Could not send email: {exc}") from exc

    logger.info("Email sent to %s", recipient)