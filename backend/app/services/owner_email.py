"""Private SMTP notifications, independent of authentication."""
import re
import smtplib
import ssl
from email.message import EmailMessage

def validate_email_settings(s):
    def address(value):
        return isinstance(value, str) and re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', value) is not None
    if not s.PLATFORM_EMAIL_USERNAME or s.PLATFORM_EMAIL_USERNAME != s.PLATFORM_EMAIL_USERNAME.strip().lower():
        raise RuntimeError('Configure the lowercase owner username for email notifications.')
    if not address(s.PLATFORM_EMAIL_RECIPIENT) or not address(s.SMTP_FROM):
        raise RuntimeError('Configure valid private SMTP sender and owner recipient addresses.')
    if not s.SMTP_HOST or not s.SMTP_USERNAME or not s.SMTP_PASSWORD or not s.SMTP_PASSWORD.get_secret_value():
        raise RuntimeError('Configure SMTP credentials before enabling email notifications.')
    if s.SMTP_SECURITY not in ('starttls', 'tls') or not 1 <= s.SMTP_PORT <= 65535:
        raise RuntimeError('SMTP requires TLS and a valid port.')
    if not s.PLATFORM_SESSION_SECRET or not s.PLATFORM_SESSION_SECRET.get_secret_value():
        raise RuntimeError('Owner session secret is required.')


def deliver(s, subject, body):
    message = EmailMessage()
    message['From'] = s.SMTP_FROM
    message['To'] = s.PLATFORM_EMAIL_RECIPIENT
    message['Subject'] = subject
    message.set_content(body)
    context = ssl.create_default_context()
    if s.SMTP_SECURITY == 'tls':
        client = smtplib.SMTP_SSL(s.SMTP_HOST, s.SMTP_PORT, timeout=10, context=context)
    else:
        client = smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORT, timeout=10)
    with client:
        if s.SMTP_SECURITY == 'starttls':
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        client.login(s.SMTP_USERNAME, s.SMTP_PASSWORD.get_secret_value())
        client.send_message(message)


def notify_owner_login(settings):
    """Best-effort notification after a successful sign-in; never affects login."""
    import logging
    from datetime import datetime, timezone
    try:
        deliver(settings, 'StreamVolt owner sign-in', 'A Platform Owner sign-in succeeded at ' + datetime.now(timezone.utc).isoformat() + '. If this was not you, review your account security using your trusted StreamVolt console.')
    except Exception:
        logging.getLogger(__name__).warning('Owner sign-in email notification failed')
