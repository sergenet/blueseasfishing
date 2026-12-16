#!/usr/bin/env python3
"""
send-followup.py - Send ONE polite, properly threaded follow-up (6 days after
initial pitch) from contact@blueseasfishing.com via SMTP, setting In-Reply-To
and References headers from the original saved .eml in internal-docs/sent-log/
so the bump lands directly inside the original email thread.

Usage:
    python send-followup.py --sent-date 2026-12-07            # DRY RUN
    python send-followup.py --sent-date 2026-12-07 --send     # DISPATCH
"""

import os
import sys
import time
import email
import smtplib
import imaplib
import argparse
import datetime
from email.header import decode_header
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from pathlib import Path

import openpyxl

BASE = Path(__file__).resolve().parent
TRACKER = BASE / "internal-docs" / "outreach-tracker.xlsx"
SENT_DIR = BASE / "internal-docs" / "sent-log"


def _env_value(key: str, default: str = "") -> str:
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
    host = _env_value("MAIL_HOST", "mail.blueseasfishing.com")
    user = _env_value("MAIL_USER", "contact@blueseasfishing.com")
    port = int(_env_value("MAIL_PORT", "465"))
    use_ssl = _env_value("MAIL_USE_SSL", "true").lower() not in ("0", "false", "no")
    pwd = _env_value("BSF_MAIL_PASS")
    if not str(pwd).strip():
        sys.exit("BSF_MAIL_PASS missing in .env.")
    return host, port, use_ssl, user, pwd


def _dec(val):
    if not val:
        return ""
    return "".join(
        t.decode(e or "utf-8", errors="replace") if isinstance(t, bytes) else str(t)
        for t, e in decode_header(val)
    )


def greeting_for(contact_name: str) -> str:
    c = (contact_name or "").strip()
    if not c or c.startswith("("):
        return "Hi team"
    if c.lower().startswith("capt."):
        parts = c.split()
        return f"Hi {parts[0]} {parts[1]}" if len(parts) >= 2 else "Hi Captain"
    if "&" in c:
        # e.g., "Dan & Sarah Spies" -> "Hi Dan and Sarah"
        left = c.split("&")[0].strip()
        right = c.split("&")[1].strip().split()[0]
        return f"Hi {left} and {right}"
    if any(w in c.lower() for w in ("team", "crew", "officers")):
        return f"Hi {c}"
    return f"Hi {c.split()[0]}"


def load_original_emls(sent_date: str):
    prefix = sent_date.replace("-", "")
    by_to = {}
    for p in sorted(SENT_DIR.glob(f"{prefix}-*.eml")):
        if "-followup-" in p.name:
            continue
        m = email.message_from_bytes(p.read_bytes())
        to_addr = parseaddr(m.get("To", ""))[1].lower()
        if to_addr:
            by_to[to_addr] = {
                "subject": _dec(m.get("Subject")),
                "message_id": (m.get("Message-ID") or "").strip(),
            }
    return by_to


def collect_targets(sent_date: str):
    orig_emls = load_original_emls(sent_date)
    wb = openpyxl.load_workbook(TRACKER, read_only=True)
    ws = wb["Tracker"]
    targets = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        site, contact, em, status, dt, fu = row[1], row[3], row[4], row[8], row[9], row[10]
        if str(dt or "").strip() != sent_date:
            continue
        st = str(status or "").strip().lower()
        if st != "sent":
            continue
        if fu and str(fu).strip():
            continue
        em_l = str(em or "").strip().lower()
        orig = orig_emls.get(em_l, {})
        orig_subj = orig.get("subject") or f"Fish-ID widget for {site}"
        subj = orig_subj if orig_subj.lower().startswith("re:") else f"Re: {orig_subj}"
        greet = greeting_for(str(contact or ""))
        body = (
            f"{greet},\n\n"
            "Just floating this back to the top of your inbox in case it got buried. "
            "The 30-second demo is right here — drop in any catch photo and watch it name the species:\n"
            "https://www.blueseasfishing.com/fish-id-widget.html\n\n"
            "Happy to style it to match your site in a minute if you'd like to try it. "
            "If it's not a fit, no worries at all — this is my only follow-up.\n\n"
            "Serge\n"
            "Blue Seas Fishing"
        )
        targets.append({
            "site": str(site),
            "contact": str(contact or ""),
            "to": em_l,
            "subject": subj,
            "in_reply_to": orig.get("message_id", ""),
            "body": body,
        })
    wb.close()
    return targets


def render(msg, mail_user):
    m = EmailMessage()
    domain = mail_user.split("@")[-1] if "@" in mail_user else "blueseasfishing.com"
    m["Subject"] = msg["subject"]
    m["From"] = mail_user
    m["To"] = msg["to"]
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=domain)
    if msg.get("in_reply_to"):
        m["In-Reply-To"] = msg["in_reply_to"]
        m["References"] = msg["in_reply_to"]
    m.set_content(msg["body"], subtype="plain", charset="utf-8")
    return m


def save_local_copy(mime, site):
    SENT_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in site)[:55]
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    p = SENT_DIR / f"{stamp}-followup-{safe}.eml"
    p.write_bytes(mime.as_bytes())
    print(f"    local copy saved: internal-docs\\sent-log\\{p.name}")


def save_server_sent_copy(mime, host, user, pwd):
    try:
        imap = imaplib.IMAP4_SSL(host)
        imap.login(user, pwd)
    except Exception as e:
        print(f"    (server Sent copy skipped - IMAP login failed: {e})")
        return False
    try:
        for folder in ("INBOX.Sent", "Sent", "Sent Items"):
            try:
                typ, _ = imap.append(
                    folder, "\\Seen",
                    imaplib.Time2Internaldate(time.time()),
                    mime.as_bytes(),
                )
                if typ == "OK":
                    print("    copy filed in the server Sent folder")
                    return True
            except Exception:
                continue
        return False
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def mark_followup(target_email: str):
    wb = openpyxl.load_workbook(TRACKER)
    ws = wb["Tracker"]
    today = datetime.date.today().isoformat()
    for row in ws.iter_rows(min_row=2):
        em = str(row[4].value or "").strip().lower()
        if em == target_email:
            row[8].value = "follow-up"
            row[10].value = today
            break
    wb.save(TRACKER)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sent-date", default="2026-12-07", help="Original Date sent (YYYY-MM-DD)")
    parser.add_argument("--send", action="store_true", help="Actually dispatch follow-ups")
    args = parser.parse_args()

    host, port, use_ssl, user, pwd = _credentials()
    targets = collect_targets(args.sent_date)

    print(f"Mode: {'SEND' if args.send else 'DRY RUN (pass --send to dispatch)'}")
    print(f"From: {user} via {host}:{port}")
    print(f"Targets sent on {args.sent_date} needing 1st follow-up: {len(targets)}\n")

    sent_ok = 0
    for idx, msg in enumerate(targets, 1):
        threaded = "THREADED" if msg["in_reply_to"] else "NEW-THREAD"
        print(f"[{idx}/{len(targets)}] {msg['site']} -> {msg['to']} ({threaded})")
        print(f"    Subject: {msg['subject']}")
        if not args.send:
            print(f"    Greeting: {msg['body'].splitlines()[0]}")
            continue
        mime = render(msg, user)
        try:
            if use_ssl:
                with smtplib.SMTP_SSL(host, port, timeout=30) as s:
                    s.login(user, pwd)
                    s.sendmail(user, [msg["to"]], mime.as_string())
            else:
                with smtplib.SMTP(host, port, timeout=30) as s:
                    s.starttls()
                    s.login(user, pwd)
                    s.sendmail(user, [msg["to"]], mime.as_string())
            print("    OK - accepted by server; tracker updated")
            mark_followup(msg["to"])
            save_local_copy(mime, msg["site"])
            save_server_sent_copy(mime, host, user, pwd)
            sent_ok += 1
            if idx < len(targets):
                time.sleep(3)
        except Exception as e:
            print(f"    FAILED: {e} - NOT marked follow-up in tracker")

    if args.send:
        print(f"\nDone: {sent_ok}/{len(targets)} threaded follow-ups accepted.")


if __name__ == "__main__":
    main()
