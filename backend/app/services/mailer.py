import logging
from email.message import EmailMessage

import aiosmtplib

from app.services import server_settings

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(server_settings.smtp().host)


async def send_email(to: str, subject: str, text: str, html: str | None = None) -> None:
    """Send one email through the mail server set on the Settings page.

    "Implicit TLS" there means TLS from the first byte (usually port 465); otherwise the
    connection is upgraded with STARTTLS, so credentials never travel in clear.
    """
    smtp = server_settings.smtp()
    msg = EmailMessage()
    msg["From"] = smtp.sender or smtp.user or "nesto@localhost"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")

    await aiosmtplib.send(
        msg,
        hostname=smtp.host,
        port=smtp.port,
        username=smtp.user or None,
        password=smtp.password or None,
        use_tls=smtp.use_tls,
        start_tls=not smtp.use_tls,
        timeout=30,
    )
