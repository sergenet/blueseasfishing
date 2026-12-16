#!/usr/bin/env python3
"""mailer.py — send a short plain-text note from the site's own mailbox.

Shared by send-report.py and health-check.py. Credentials come from
mail_creds.py, which resolves them from the git-ignored .env, so no password
lives in this file. Delivery goes through the authenticated mailbox (the same
path the newsletter uses) so the note also lands in the Sent folder.
"""

import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import mail_creds as mc


def send_mail(subject: str, body: str, to: str = "") -> tuple[bool, str]:
    """Send one plain-text message. Returns (ok, detail)."""
    recipient = (to or mc.MAIL_USER).strip()
    domain = mc.MAIL_USER.split("@")[-1] if "@" in mc.MAIL_USER else "blueseasfishing.com"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mc.MAIL_USER
    msg["To"] = recipient
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    msg.set_content(body, subtype="plain", charset="utf-8")
    try:
        if mc.MAIL_USE_SSL:
            with smtplib.SMTP_SSL(mc.MAIL_HOST, mc.MAIL_PORT, timeout=30) as s:
                s.login(mc.MAIL_USER, mc.MAIL_PASSWORD)
                s.sendmail(mc.MAIL_USER, [recipient], msg.as_string())
        else:
            with smtplib.SMTP(mc.MAIL_HOST, mc.MAIL_PORT, timeout=30) as s:
                s.starttls()
                s.login(mc.MAIL_USER, mc.MAIL_PASSWORD)
                s.sendmail(mc.MAIL_USER, [recipient], msg.as_string())
        return True, "accepted"
    except smtplib.SMTPAuthenticationError as e:
        return False, f"AUTH failed: {e}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
