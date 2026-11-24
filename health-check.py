#!/usr/bin/env python3
"""health-check.py — weekly watchdog for the newsletter's two silent failure modes.

1. RELAY AUTH. When the mailbox password changes, the server's stored SMTP
   password goes stale and every send quietly falls back to unauthenticated
   mail() instead of failing loudly. This script logs in with the local
   credential, so a mismatch is caught before the next issue goes out.

2. SUBSCRIBER DROP. A form regression, a bad deploy or a stray DELETE can shrink
   the list without any error anywhere. The count is compared with the last
   healthy check, and a drop of 5% (and at least 5 subscribers) alerts.

Quiet by design: no news is a silent exit 0. Anything wrong is emailed to the
mailbox and exits 1, so a scheduled task shows Last Run Failed.

  python health-check.py            # check, alert if something is wrong
  python health-check.py --dry-run  # print the verdict, send nothing
  python health-check.py --reset    # re-baseline the subscriber count
"""

import argparse
import importlib.util
import json
import smtplib
import sys
from datetime import datetime
from pathlib import Path

import mail_creds as mc

BASE = Path(__file__).resolve().parent
STATE = BASE / ".health-state.json"
DROP_PERCENT = 5.0
DROP_MIN = 5  # a 4 -> 0 swing is noise on a list this size, not an incident


def _suppress_module():
    spec = importlib.util.spec_from_file_location("suppress_bounces", BASE / "suppress-bounces.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_auth() -> tuple[bool, str]:
    """Log in to the mailbox; proves the credential works right now."""
    try:
        if mc.MAIL_USE_SSL:
            s = smtplib.SMTP_SSL(mc.MAIL_HOST, mc.MAIL_PORT, timeout=30)
        else:
            s = smtplib.SMTP(mc.MAIL_HOST, mc.MAIL_PORT, timeout=30)
            s.starttls()
    except Exception as e:
        return False, f"cannot reach {mc.MAIL_HOST}:{mc.MAIL_PORT} ({type(e).__name__}: {e})"
    try:
        s.login(mc.MAIL_USER, mc.MAIL_PASSWORD)
        return True, "relay login accepted"
    except smtplib.SMTPAuthenticationError as e:
        return False, f"relay rejected the password (535): {e}"
    except Exception as e:
        return False, f"relay login error ({type(e).__name__}: {e})"
    finally:
        try:
            s.quit()
        except Exception:
            pass


def check_list() -> tuple[dict | None, str]:
    try:
        sb = _suppress_module()
        key = sb.local_cron_key()
        if not key:
            return None, "BSF_CRON_KEY not set in the user environment"
        import urllib.parse
        code, resp = sb.call(f"{sb.ENDPOINT}?key={urllib.parse.quote(key)}")
        if code != 200 or not isinstance(resp, dict) or not resp.get("ok"):
            return None, f"status endpoint returned HTTP {code}"
        return resp["data"], ""
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(subscribers: int, suppressed: int) -> None:
    STATE.write_text(json.dumps({
        "subscribers": subscribers,
        "suppressed": suppressed,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Weekly newsletter health check.")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    problems: list[str] = []

    auth_ok, auth_detail = check_auth()
    if not auth_ok:
        problems.append("RELAY AUTH: " + auth_detail)

    status, err = check_list()
    if status is None:
        problems.append("SERVER STATUS: " + err)
        subscribers = suppressed = None
    else:
        subscribers = int(status.get("subscribers", 0))
        suppressed = int(status.get("suppressed", 0))
        if status.get("send_mode") != "smtp":
            problems.append(
                f"SEND MODE: server reports '{status.get('send_mode')}', so mail is not "
                "going through the authenticated relay"
            )

    state = load_state()
    previous = state.get("subscribers")
    dropped = 0
    if subscribers is not None and isinstance(previous, int) and not args.reset:
        dropped = previous - subscribers
        threshold = max(DROP_MIN, int(previous * DROP_PERCENT / 100))
        if dropped >= threshold:
            problems.append(
                f"SUBSCRIBER DROP: {previous} -> {subscribers} since "
                f"{state.get('checked_at', 'the last check')} (lost {dropped}, "
                f"threshold {threshold})"
            )

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not problems:
        if subscribers is not None and (args.reset or previous != subscribers):
            save_state(subscribers, suppressed)
        print(f"{stamp} OK - auth fine, {subscribers} subscribers, {suppressed} suppressed")
        return 0

    body = "\n".join([
        "Blue Seas Fishing - newsletter health check",
        stamp,
        "",
        "Problems found:",
        *[f"  - {p}" for p in problems],
        "",
        f"Subscribers now: {subscribers if subscribers is not None else 'unknown'}",
        f"Previous check:  {previous if isinstance(previous, int) else 'no baseline yet'}",
        f"Suppressed:      {suppressed if suppressed is not None else 'unknown'}",
        "",
        "If the relay password changed: update BSF_MAIL_PASS in .env, then run",
        "  python set-smtp-relay.py",
        "so the server uses it too.",
        "",
        "Run by the weekly scheduled task 'BlueSeas Newsletter Health'.",
    ])
    subject = "Newsletter health: " + ("relay auth failing" if not auth_ok else "subscriber drop")

    print(body)
    if args.dry_run:
        print("\n[dry run] no alert email sent")
        return 1

    import mailer
    ok, detail = mailer.send_mail(subject, body)
    print(f"\nalert email: {detail if ok else 'FAILED - ' + detail}")
    # Do not move the baseline while something is wrong: the drop must stay
    # visible on the next run until it is explained or a --reset is deliberate.
    return 1


if __name__ == "__main__":
    sys.exit(main())
