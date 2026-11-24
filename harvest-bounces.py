#!/usr/bin/env python3
"""harvest-bounces.py — find hard-bounce notices in the mailbox and suppress
those addresses before the monthly issue goes out.

Why this exists: the monthly sender has no idea which mailboxes rejected last
month's issue. Without this step the same dead addresses are mailed again every
month, which is exactly the pattern receiving providers punish with bulk
filtering. Suppression is written to the server (newsletter_suppressions) via
the authenticated cron endpoint, so nothing has to be re-typed by hand.

Only PERMANENT failures are suppressed. A 4.x.x "delivery deferred" notice means
the mailbox exists but was busy or greylisted - that subscriber must keep their
seat, so those are deliberately left alone. Auto-replies (out of office) are not
bounces at all and are ignored.

Bounces from the hosted sender land in INBOX.Trash (the mailbox rules file them
there), so that folder is scanned too, read-only. Repeats are harmless: the
endpoint ignores addresses already suppressed.

Usage:
  python harvest-bounces.py                # scan 75 days, suppress what it finds
  python harvest-bounces.py --dry-run      # report only, change nothing
  python harvest-bounces.py --days 30 -v   # window + per-message decisions
  python harvest-bounces.py --self-test    # offline parser check, no mailbox
"""

import email
import imaplib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
FOLDERS = ("INBOX", "INBOX.Trash")
OWN_DOMAIN = "blueseasfishing.com"
DEFAULT_DAYS = 75

BOUNCE_SENDER = re.compile(r"(mailer-daemon|postmaster|mail-daemon|maildelivery)", re.I)
BOUNCE_SUBJECT = re.compile(
    r"(undeliver|delivery (failed|deferred|delayed|status|has failed|incomplete)|returned mail|failure notice"
    r"|could ?n[o']t be delivered|was ?n[o']t delivered|message not delivered|delivery failure)",
    re.I,
)
AUTOREPLY_SUBJECT = re.compile(
    r"(automatic reply|auto[- ]?reply|out of (the )?office|abwesenheit|autoreply|r[ée]ponse automatique)",
    re.I,
)
TRANSIENT_HINT = re.compile(
    r"(deferred|delayed|will (be )?retr|temporar|try again later|greylist|quota)", re.I
)
BODY_PATTERNS = (
    r"final-recipient:\s*[^;]*;?\s*<?([\w.+-]+@[\w.-]+)",
    r"your message (?:to|for) ([\w.+-]+@[\w.-]+)",
    r"could ?n[o']t be delivered to ([\w.+-]+@[\w.-]+)",
    r"was ?n[o']t delivered to ([\w.+-]+@[\w.-]+)",
    r"does not exist\.?\s*<?([\w.+-]+@[\w.-]+)",
    r"recipient(?: address)? (?:was )?rejected\.?\s*<?([\w.+-]+@[\w.-]+)",
)
ADDR = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I)
LOCAL_BOUNCE_SENDER = re.compile(r"^(mailer-daemon|postmaster|no-?reply)@", re.I)


def subject_of(msg) -> str:
    try:
        return str(make_header(decode_header(msg.get("Subject", ""))))
    except Exception:
        return msg.get("Subject", "") or ""


def body_text(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try:
                    return part.get_payload(decode=True).decode("utf-8", "replace")
                except Exception:
                    continue
        return ""
    try:
        return (msg.get_payload(decode=True) or b"").decode("utf-8", "replace")
    except Exception:
        return ""


def addresses_in(text: str) -> set:
    return {a.lower() for a in ADDR.findall(text or "")}


def usable(addr: str) -> bool:
    """Addresses worth suppressing: real syntax, not us, not a daemon."""
    if "@" not in addr:
        return False
    domain = addr.rsplit("@", 1)[1].lower()
    if domain == OWN_DOMAIN or domain.endswith("." + OWN_DOMAIN):
        return False
    if LOCAL_BOUNCE_SENDER.match(addr):
        return False
    return True


def dsn_failures(msg):
    """(permanent, transient) recipients from message/delivery-status parts."""
    perm, temp = set(), set()
    for part in msg.walk():
        if part.get_content_type() != "message/delivery-status":
            continue
        blocks = part.get_payload() or []
        for block in blocks:
            if not hasattr(block, "get"):
                continue
            status = (block.get("Status") or "").strip()
            target = block.get("Final-Recipient") or block.get("Original-Recipient") or ""
            found = ADDR.findall(target or "")
            if not found:
                continue
            addr = found[0].lower()
            if status.startswith("5."):
                perm.add(addr)
            elif status.startswith("4."):
                temp.add(addr)
    return perm, temp


def classify(msg):
    """Return (permanent_addresses, transient_addresses, reason_string)."""
    subj = subject_of(msg)
    if AUTOREPLY_SUBJECT.search(subj):
        return set(), set(), "autoreply-ignored"

    frm = (msg.get("From") or "").lower()
    perm, temp = dsn_failures(msg)

    if perm:
        return perm, temp, "dsn-5xx"
    if temp:
        return set(), temp, "dsn-4xx-deferred"

    failed_header = msg.get("X-Failed-Recipients") or ""
    header_addrs = addresses_in(failed_header)

    looks_like_bounce = bool(BOUNCE_SENDER.search(frm)) and bool(BOUNCE_SUBJECT.search(subj))
    if not looks_like_bounce:
        return set(), set(), "not-a-bounce"
    if TRANSIENT_HINT.search(subj):
        return set(), header_addrs, "subject-deferred"

    if header_addrs:
        return header_addrs, set(), "x-failed-recipients"

    body = body_text(msg)
    found = set()
    for pat in BODY_PATTERNS:
        for m in re.finditer(pat, body, re.I):
            found.add(m.group(1).lower())
    if found:
        return found, set(), "body-pattern"
    return set(), set(), "bounce-but-no-recipient"


def _env_value(key: str) -> str:
    """Read one KEY=value line from the git-ignored .env beside this script."""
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
    return ""


def mail_settings():
    """IMAP credentials: .env first, legacy mail_creds.py as a fallback.

    The current mailbox password lives in the git-ignored .env as BSF_MAIL_PASS
    rather than in tracked source. mail_creds.py is still honoured because
    send-outreach.py imports it, but it can fall out of date (it did when the
    mailbox password was last changed), so it is only consulted last."""
    host = _env_value("MAIL_HOST") or "mail.blueseasfishing.com"
    user = _env_value("MAIL_USER") or "contact@blueseasfishing.com"
    pwd = _env_value("BSF_MAIL_PASS")
    if not pwd:
        try:
            from mail_creds import MAIL_PASSWORD as legacy_pwd
            pwd = legacy_pwd
        except Exception:
            pwd = ""
    if not pwd:
        raise SystemExit(
            "ERROR: no mailbox password found. Add BSF_MAIL_PASS to .env beside this script."
        )
    return host, user, pwd


def scan(days: int, verbose: bool = False):
    host, user, password = mail_settings()

    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%d-%b-%Y")
    print(f"Scanning {user} for bounces since {since} ({days}-day window) ...")
    imap = imaplib.IMAP4_SSL(host, timeout=60)
    perm_all, temp_all = set(), set()
    scanned = 0
    try:
        try:
            imap.login(user, password)
        except imaplib.IMAP4.error as e:
            print(f"ERROR: IMAP login rejected ({e}). The password in BSF_MAIL_PASS")
            print("       (.env) may be stale; mail_creds.py is only a fallback.")
            raise
        for folder in FOLDERS:
            try:
                typ, data = imap.select(folder, readonly=True)
                if typ != "OK":
                    print(f"  {folder}: cannot select ({typ}) - skipped")
                    continue
            except Exception as e:
                print(f"  {folder}: {e} - skipped")
                continue
            typ, data = imap.search(None, f"(SINCE {since})")
            ids = data[0].split() if typ == "OK" else []
            print(f"  {folder}: {len(ids)} message(s) in window")
            for mid in ids:
                typ, d = imap.fetch(mid, "(BODY.PEEK[])")
                if typ != "OK" or not d or not isinstance(d[0], tuple):
                    continue
                msg = email.message_from_bytes(d[0][1])
                scanned += 1
                perm, temp, why = classify(msg)
                perm = {a for a in perm if usable(a)}
                temp = {a for a in temp if usable(a)}
                if verbose and (perm or temp):
                    print(f"    [{folder}:{mid.decode()}] {why}: perm={sorted(perm)} temp={sorted(temp)}")
                perm_all |= perm
                temp_all |= temp
                temp_all -= perm
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    temp_all -= perm_all
    print(f"Scanned {scanned} message(s).")
    return perm_all, temp_all


def post_suppressions(addresses, note: str):
    """Returns (exit_code, summary). summary feeds --json-out for the pipeline."""
    if not addresses:
        print("Nothing new to suppress.")
        return 0, {"permanent": 0, "added": 0, "already": 0, "total": 0}
    spec = importlib.util.spec_from_file_location(
        "suppress_bounces", BASE / "suppress-bounces.py"
    )
    sb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sb)
    key = sb.local_cron_key()
    if not key:
        print("ERROR: BSF_CRON_KEY not found (user env).")
        return 1, {"permanent": len(addresses), "added": 0, "already": 0, "total": 0}
    code, resp = sb.call(
        f"{sb.ENDPOINT}?key={sb.urllib.parse.quote(key)}&action=suppress",
        {"emails": "\n".join(sorted(addresses)), "note": note[:255]},
    )
    if code != 200 or not isinstance(resp, dict) or not resp.get("ok"):
        print(f"ERROR: suppression POST failed (HTTP {code}): {resp}")
        return 1, {"permanent": len(addresses), "added": 0, "already": 0, "total": 0}
    d = resp["data"]
    print(
        f"Suppressed: {d['added']} new, {d['already_suppressed']} already known, "
        f"{d['invalid_count']} rejected as invalid; {d['suppressed_total']} total."
    )
    return 0, {
        "permanent": len(addresses),
        "added": d["added"],
        "already": d["already_suppressed"],
        "total": d["suppressed_total"],
    }


# ---------------------------------------------------------------- fixtures --
FIXTURES = [
    (
        "gmail 5.1.1",
        {
            "From": "Mail Delivery Subsystem <mailer-daemon@googlemail.com>",
            "Subject": "Delivery Status Notification (Failure)",
            "Content-Type": 'multipart/report; report-type=delivery-status; boundary="b1"',
        },
        """--b1
Content-Type: text/plain

Address not found.
--b1
Content-Type: message/delivery-status

Reporting-MTA: dns; googlemail.com

Final-Recipient: rfc822; dead.one@example.com
Action: failed
Status: 5.1.1
--b1--
""",
        {"dead.one@example.com"},
        set(),
    ),
    (
        "greylisted 4.2.2",
        {
            "From": "postmaster@hostedemail.com",
            "Subject": "4.2.2 Automatically rejected mail",
            "Content-Type": 'multipart/report; report-type=delivery-status; boundary="b2"',
        },
        """--b2
Content-Type: text/plain

Deferred.
--b2
Content-Type: message/delivery-status

Final-Recipient: rfc822; busy.but.real@example.com
Action: delayed
Status: 4.2.2
--b2--
""",
        set(),
        {"busy.but.real@example.com"},
    ),
    (
        "exim deferred by subject only",
        {
            "From": "Mail Delivery System <Mailer-Daemon@premium303.web-hosting.com>",
            "Subject": "Mail delivery deferred: returning message to sender",
            "X-Failed-Recipients": "slow.mailbox@example.com",
        },
        "This message was created automatically by mail delivery software.\n"
        "A message that you sent has not yet been delivered.\n",
        set(),
        {"slow.mailbox@example.com"},
    ),
    (
        "exim hard fail by header",
        {
            "From": "Mail Delivery System <Mailer-Daemon@premium303.web-hosting.com>",
            "Subject": "Mail delivery failed: returning message to sender",
            "X-Failed-Recipients": "gone@example.com",
        },
        "A message that you sent could not be delivered to one or more of its\n"
        "recipients. The following address(es) failed:\n\ngone@example.com\n",
        {"gone@example.com"},
        set(),
    ),
    (
        "out of office",
        {
            "From": "Out of Office <bob@example.com>",
            "Subject": "Automatic reply: What's biting in Alabama - November 2026",
        },
        "I am away until Monday.\n",
        set(),
        set(),
    ),
    (
        "exchange undeliverable, body only",
        {
            "From": "postmaster@corp.example.com",
            "Subject": "Undeliverable: What's biting in Alabama - November 2026",
        },
        "Your message to nobody@example.org couldn't be delivered.\n"
        "The email account that you tried to reach does not exist.\n",
        {"nobody@example.org"},
        set(),
    ),
    (
        "our own address ignored",
        {
            "From": "Mail Delivery System <Mailer-Daemon@premium303.web-hosting.com>",
            "Subject": "Mail delivery failed: returning message to sender",
            "X-Failed-Recipients": "contact@blueseasfishing.com",
        },
        "failed\n",
        set(),
        set(),
    ),
]


def self_test() -> int:
    failures = 0
    for name, headers, raw, want_perm, want_temp in FIXTURES:
        headers = {**headers, "Content-Type": headers.get("Content-Type", 'text/plain')}
        if "boundary" in headers["Content-Type"]:
            msg = email.message_from_string(
                "".join(f"{k}: {v}\n" for k, v in headers.items()) + "\n" + raw
            )
        else:
            msg = email.message_from_string(
                "".join(f"{k}: {v}\n" for k, v in headers.items()) + "\n" + raw
            )
        perm, temp, why = classify(msg)
        perm = {a for a in perm if usable(a)}
        temp = {a for a in temp if usable(a)} - perm
        ok = perm == want_perm and temp == want_temp
        print(f"  {'PASS' if ok else 'FAIL'}  {name:34s} [{why}] perm={sorted(perm)} temp={sorted(temp)}")
        if not ok:
            print(f"        expected perm={sorted(want_perm)} temp={sorted(want_temp)}")
            failures += 1
    print(f"\n{len(FIXTURES) - failures}/{len(FIXTURES)} parser cases passed.")
    return 0 if failures == 0 else 1


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()

    days = DEFAULT_DAYS
    if "--days" in sys.argv:
        i = sys.argv.index("--days")
        raw = sys.argv[i + 1] if i + 1 < len(sys.argv) else ""
        try:
            days = int(raw)
        except ValueError:
            print(f"ERROR: --days needs a whole number of days (got {raw!r}).")
            return 2
        if days < 1:
            print("ERROR: --days must be at least 1.")
            return 2
    verbose = "-v" in sys.argv or "--verbose" in sys.argv
    dry = "--dry-run" in sys.argv

    try:
        perm, temp = scan(days, verbose)
    except Exception as e:
        print(f"ERROR: mailbox scan failed: {e}")
        return 1

    if temp:
        print(f"Left alone (temporary failures, not suppressed): {len(temp)}")
        for a in sorted(temp)[:10]:
            print(f"  {a}")

    json_out = ""
    if "--json-out" in sys.argv:
        j = sys.argv.index("--json-out")
        if j + 1 < len(sys.argv):
            json_out = sys.argv[j + 1]

    if not perm:
        print("No permanent bounces found - nothing to suppress.")
        if json_out:
            Path(json_out).write_text(
                json.dumps({"permanent": 0, "added": 0, "already": 0, "total": 0}), encoding="utf-8"
            )
        return 0

    print(f"Permanent failures: {len(perm)}")
    for a in sorted(perm)[:20]:
        print(f"  {a}")
    if len(perm) > 20:
        print(f"  ... and {len(perm) - 20} more")

    audit = BASE / "logs" / f"bounce-harvest-{datetime.now().strftime('%Y-%m-%d')}.txt"
    audit.parent.mkdir(exist_ok=True)
    audit.write_text(
        f"# hard bounces harvested {datetime.now().isoformat(timespec='seconds')}\n"
        + "\n".join(sorted(perm))
        + "\n",
        encoding="utf-8",
    )
    print(f"Audit list written to {audit}")

    if dry:
        print("Dry run - nothing sent to the server.")
        rc, info = 0, {"permanent": len(perm), "added": 0, "already": 0, "total": 0}
    else:
        rc, info = post_suppressions(perm, "harvested from bounce notices")

    if json_out:
        Path(json_out).write_text(json.dumps(info), encoding="utf-8")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
