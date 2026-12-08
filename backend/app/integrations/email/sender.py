"""Minimal SMTP adapter; tokens are sent only to the intended address."""

import smtplib
from email.message import EmailMessage

from app.core.config import Settings


def send_token(address: str, purpose: str, token: str) -> None:
    settings = Settings()
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = address
    message["Subject"] = f"PrepZentra {purpose}"
    message.set_content(
        f"Your {purpose} token is: {token}\nIf you did not request this, ignore this message."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
