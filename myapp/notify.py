"""Outgoing email. Credentials come from the environment, never from code:

    ALUMNIHUB_EMAIL_ADDRESS   Gmail address to send from
    ALUMNIHUB_EMAIL_PASSWORD  Google App Password for that address
    ALUMNIHUB_EVENT_EMAILS    comma-separated addresses told about new events

If they aren't set, emails are skipped (and logged) instead of crashing the page.
"""
import logging
import os
import smtplib
from email.message import EmailMessage

logger = logging.getLogger(__name__)


def send_email(subject, body, recipients):
    address = os.environ.get("ALUMNIHUB_EMAIL_ADDRESS")
    password = os.environ.get("ALUMNIHUB_EMAIL_PASSWORD")
    recipients = [r for r in recipients if r]
    if not (address and password and recipients):
        logger.info("Email not sent (email not configured or no recipients): %s", subject)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = address
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as smtp:
            smtp.login(address, password)
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as e:
        logger.warning("Email failed: %s", e)
        return False


def event_recipients():
    return [e.strip() for e in os.environ.get("ALUMNIHUB_EVENT_EMAILS", "").split(",") if e.strip()]
