import logging
from email.message import EmailMessage

import aiosmtplib

from app.config import settings

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(settings.smtp_host)


async def send_email(to: str, subject: str, text: str, html: str | None = None) -> None:
    """Send one email through the configured SMTP server.

    SMTP_USE_TLS=true means implicit TLS (usually port 465); otherwise the
    connection is upgraded with STARTTLS, so credentials never travel in clear.
    """
    msg = EmailMessage()
    msg["From"] = settings.smtp_from or settings.smtp_user or "nesto@localhost"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")

    await aiosmtplib.send(
        msg,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user or None,
        password=settings.smtp_password or None,
        use_tls=settings.smtp_use_tls,
        start_tls=not settings.smtp_use_tls,
        timeout=30,
    )
