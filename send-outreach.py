#!/usr/bin/env python3
"""
send-outreach.py - send the widget-outreach pitches from the site's OWN
Namecheap mailbox (contact@blueseasfishing.com) over SMTP, and update
internal-docs/outreach-tracker.xlsx only for emails the server actually
accepted (the tracker previously showed "sent" for mail that never left -
this script closes that hole).

Credentials are read from the git-ignored .env NEXT TO THIS FILE, with
mail_creds.py as a fallback (that file still held an outdated password, which
is why sends were failing with "535 Incorrect authentication data"):

    MAIL_HOST = "mail.blueseasfishing.com"    # cPanel SMTP host
    MAIL_PORT = 465                           # 465 = implicit SSL, 587 = STARTTLS
    MAIL_USE_SSL = true                       # false when using port 587
    MAIL_USER = "contact@blueseasfishing.com" # the mailbox, not the cPanel username
    BSF_MAIL_PASS = "..."                     # the MAILBOX password (not FTP)

Never paste the password into chat and never commit .env.

Usage:
    python send-outreach.py            # DRY RUN - prints exactly what would be sent
    python send-outreach.py --send     # actually dispatches

X-Head Fishing Charters has no published email - that pitch must go through
https://www.xheadfishingcharters.com/contact manually (see WIDGET-OUTREACH.md).
"""

import os
import sys
import time
import smtplib
import datetime
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid
from pathlib import Path

BASE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- credentials
def _env_value(key: str, default: str = "") -> str:
    """One KEY=value from the git-ignored .env beside this script, or the env."""
    value = os.environ.get(key, "")
    if value:
        return value
    try:
        for line in (BASE / ".env").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return default


def _credentials():
    """.env first (current password), mail_creds.py only as a legacy fallback."""
    host = _env_value("MAIL_HOST", "mail.blueseasfishing.com")
    user = _env_value("MAIL_USER", "contact@blueseasfishing.com")
    port = int(_env_value("MAIL_PORT", "465"))
    use_ssl = _env_value("MAIL_USE_SSL", "true").lower() not in ("0", "false", "no")
    pwd = _env_value("BSF_MAIL_PASS")
    if not pwd:
        try:
            from mail_creds import (MAIL_HOST as h, MAIL_PORT as p,
                                    MAIL_USE_SSL as u, MAIL_USER as m,
                                    MAIL_PASSWORD as pw)
            host, port, use_ssl, user, pwd = h, int(p), bool(u), m, pw
        except ImportError:
            sys.exit("No mailbox credentials found. Add BSF_MAIL_PASS to .env beside\n"
                     "this script (never commit it, never paste it in chat).")
    if not str(pwd).strip():
        sys.exit("BSF_MAIL_PASS is empty. Put the contact@ mailbox password in .env\n"
                 "beside this script and try again.")
    return host, port, use_ssl, user, pwd


MAIL_HOST, MAIL_PORT, MAIL_USE_SSL, MAIL_USER, MAIL_PASSWORD = _credentials()

# ------------------------------------------------------------------- messages

# Bodies are the BATCH 2 drafts from internal-docs/WIDGET-OUTREACH.md
# (personalized, demo-first, no "free" in the subject - per the Sep 28
# post-mortem). Keep in sync with that file.
OUTREACH = [
    {
        "site": "Precision Backcountry Charters",
        "to": "ikemeier98@gmail.com",
        "subject": 'The "what was that fish?" question from your hogfish clients',
        "body": """Hi Capt. Michael,

Your site says redfish, kingfish, snook, hogfish - and hogfish is the one that always
gets a "what IS that?" from clients. We built a tool that answers it: upload a catch
photo, get the likely species in seconds, plus bait tips and a full profile from a
548-species database. Demo takes 30 seconds:
https://www.blueseasfishing.com/fish-id-widget.html

It can live right on your site as a small embed - two lines of HTML, we host and
maintain everything on our side, no signup. The only cost is a small "Powered by
Blue Seas Fishing" line inside it.

Want me to build a version styled to match precisionbackcountrycharters.com? Takes me
a minute and it's yours to paste in.

Serge
Blue Seas Fishing""",
    },
    {
        "site": "Steady Action Fishing Charters",
        "to": "captjasonp@gmail.com",
        "subject": "Instant fish IDs for Steady Action's trip reports",
        "body": """Hi Capt. Jason,

You've been running Tampa Bay charters since 2004, and your trip reports are exactly
where clients ask "what was that fish we just boated?" We built an AI fish-ID tool
that answers on the spot: upload a photo, get the species plus bait suggestions,
linked to full profiles for 548 species. Try it with any fish photo - 30 seconds:
https://www.blueseasfishing.com/fish-id-widget.html

It embeds on your site with two lines of HTML; we host and maintain everything. Free
to you - the only price is a small attribution line inside the widget.

Happy to style it to match your bay-boat branding if you're interested.

Serge
Blue Seas Fishing""",
    },
]

TRACKER = BASE / "internal-docs" / "outreach-tracker.xlsx"


def render(msg):
    m = MIMEText(msg["body"], "plain", "utf-8")
    m["Subject"] = msg["subject"]
    m["From"] = MAIL_USER
    m["To"] = msg["to"]
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid()
    return m


SENT_DIR = BASE / "internal-docs" / "sent-log"


def save_local_copy(mime, site):
    """Keep a .eml copy on this computer so there's always a local record."""
    try:
        SENT_DIR.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in site)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        p = SENT_DIR / f"{stamp}-{safe}.eml"
        p.write_bytes(mime.as_bytes())
        print(f"    local copy saved: internal-docs\\sent-log\\{p.name}")
    except Exception as e:
        print(f"    (local copy could not be saved: {e})")


def save_server_sent_copy(mime):
    """Append the message to the mailbox's Sent folder over IMAP, so it shows
    up in webmail / your phone exactly like an email you sent by hand.
    SMTP alone never files a Sent copy - that's why the folder looked empty.
    Best-effort: a failure here never means the email wasn't sent."""
    import imaplib
    try:
        imap = imaplib.IMAP4_SSL(MAIL_HOST)
        imap.login(MAIL_USER, MAIL_PASSWORD)
    except Exception as e:
        print(f"    (server Sent copy skipped - IMAP login failed: {e})")
        return False
    try:
        for folder in ("Sent", "INBOX.Sent", "Sent Items", "[Gmail]/Sent Mail"):
            try:
                typ, _ = imap.append(
                    folder, "\\Seen",
                    imaplib.Time2Internaldate(time.time()),
                    mime.as_bytes(),
                )
                if typ == "OK":
                    print(f"    copy filed in the server Sent folder")
                    return True
            except Exception:
                continue
        print("    (server Sent copy skipped - no Sent folder found on the server)")
        return False
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def mark_tracker(msg):
    """Flip the matching row to sent - only called after SMTP accepted it."""
    try:
        import openpyxl
    except ImportError:
        print("  (openpyxl missing - update the tracker by hand)")
        return
    wb = openpyxl.load_workbook(TRACKER)
    ws = wb["Tracker"]
    today = datetime.date.today().isoformat()
    for row in ws.iter_rows(min_row=2):
        if row[1].value and msg["site"].split()[0] in str(row[1].value):
            row[8].value = "sent"
            row[9].value = today
            row[11].value = f"Batch 2 sent via SMTP ({MAIL_USER})"
            break
    wb.save(TRACKER)


def main():
    send = "--send" in sys.argv
    print(f"Mode: {'SEND' if send else 'DRY RUN (pass --send to dispatch)'}")
    print(f"From: {MAIL_USER} via {MAIL_HOST}:{MAIL_PORT} "
          f"({'SSL' if MAIL_USE_SSL else 'STARTTLS'})\n")

    sent_ok = 0
    for msg in OUTREACH:
        print(f"--- {msg['site']} -> {msg['to']}")
        print(f"    Subject: {msg['subject']}")
        if not send:
            print("    [dry run] body:\n")
            for line in msg["body"].splitlines():
                print(f"      {line}")
            print()
            continue
        mime = render(msg)
        try:
            if MAIL_USE_SSL:
                with smtplib.SMTP_SSL(MAIL_HOST, MAIL_PORT, timeout=30) as s:
                    s.login(MAIL_USER, MAIL_PASSWORD)
                    s.sendmail(MAIL_USER, [msg["to"]], mime.as_string())
            else:
                with smtplib.SMTP(MAIL_HOST, MAIL_PORT, timeout=30) as s:
                    s.starttls()
                    s.login(MAIL_USER, MAIL_PASSWORD)
                    s.sendmail(MAIL_USER, [msg["to"]], mime.as_string())
            print("    OK - accepted by server; tracker updated")
            mark_tracker(msg)
            save_local_copy(mime, msg["site"])
            save_server_sent_copy(mime)
            sent_ok += 1
        except smtplib.SMTPAuthenticationError:
            sys.exit("    AUTH FAILED - the mailbox password in .env (BSF_MAIL_PASS) is\n"
                     "    not current. (cPanel email passwords are separate from the\n"
                     "    FTP/cPanel login; reset it in cPanel > Email Accounts if\n"
                     "    unsure.) Nothing was sent.")
        except Exception as e:
            print(f"    FAILED: {e} - NOT marked sent in the tracker")

    if send:
        print(f"\nDone: {sent_ok}/{len(OUTREACH)} accepted.")
        print("Reminder: X-Head still needs the /contact form filled manually.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
