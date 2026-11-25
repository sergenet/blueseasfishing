#!/usr/bin/env python3
"""health-check.py — weekly watchdog for the newsletter's silent failure modes.

1. RELAY AUTH. When the mailbox password changes, the server's stored SMTP
   password goes stale and every send quietly falls back to unauthenticated
   mail() instead of failing loudly. This script logs in with the local
   credential, so a mismatch is caught before the next issue goes out.

2. SUBSCRIBER DROP. A form regression, a bad deploy or a stray DELETE can shrink
   the list without any error anywhere. The count is compared with the last
   healthy check, and a drop of 5% (and at least 5 subscribers) alerts.

3. UNCONFIRMED FLOOD. Both lists are double opt-in, so a bot that fills the form
   only creates 'pending' rows that never send. That is the system working — but
   it also hides the bot completely: the confirmed count stays flat while a pile
   of unconfirmed rows grows. A jump in pending is therefore the only visible
   trace of a form being hammered, and it is worth knowing before a send rather
   than discovering it months later.

4. RETIREMENTS. Rows past the 14-day link life are deleted by api/pending-sweep.php
   and the count is tallied by the server. A quiet week retires a handful; a jump
   means a wave arrived two weeks earlier and is now expiring. This is the check
   that still catches a wave the flood alert missed — one the check was failing
   during, or a slow trickle that never crossed the per-run jump threshold but
   added up.

5. SEND INCOMPLETE. The sender logs how many sendable subscribers it had not
   reached when a batch ended. A run whose task was killed (sleep, reboot,
   closed laptop) writes no report and no exit code, so this is the only check
   that notices the issue went out to part of the list.

Quiet by design: no news is a silent exit 0. Anything wrong is emailed to the
mailbox and exits 1, so a scheduled task shows Last Run Failed.

  python health-check.py            # check, alert if something is wrong
  python health-check.py --dry-run  # print the verdict, send nothing
  python health-check.py --reset    # re-baseline every counter
"""

import argparse
import importlib.util
import json
import smtplib
import sys
from datetime import datetime, timedelta
from pathlib import Path

import mail_creds as mc

BASE = Path(__file__).resolve().parent
STATE = BASE / ".health-state.json"
DROP_PERCENT = 5.0
DROP_MIN = 5      # a 4 -> 0 swing is noise on a list this size, not an incident
PENDING_SPIKE = 10  # new unconfirmed signups since the last healthy check
PENDING_BLOAT_MIN = 25  # below this, unconfirmed rows are just people mid-flow
RETIRE_SPIKE = 10   # unconfirmed signups retired in the last 7 days
RETIRE_FACTOR = 2.0  # ...and at least double the last reading, so a slow drip is quiet
RETIRE_CHART_DAYS = 30  # the strip in the alert email
SEND_STALE_DAYS = 45    # an unfinished send older than this is a closed issue, not a live fault
# ASCII only on purpose: this body is printed to a Windows console (cp1252) by
# run-health.ps1 as well as emailed, and a stray block character crashes the
# print. One character per day, scaled to the busiest day in the window.
_CHART_RAMP = ((0.34, ":"), (0.67, "-"), (0.99, "="), (1.01, "#"))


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


def _status(sb, url: str) -> tuple[dict | None, str]:
    import urllib.parse
    try:
        code, resp = sb.call(f"{url}?key={urllib.parse.quote(sb.local_cron_key())}")
        if code != 200 or not isinstance(resp, dict) or not resp.get("ok"):
            return None, f"status endpoint returned HTTP {code}"
        return resp["data"], ""
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def check_lists() -> tuple[dict | None, dict | None, list[str]]:
    """Monthly status carries the list-wide numbers; weekly adds the brief list."""
    problems: list[str] = []
    try:
        sb = _suppress_module()
        if not sb.local_cron_key():
            return None, None, ["SERVER STATUS: BSF_CRON_KEY not set in the user environment"]
        monthly, err = _status(sb, sb.ENDPOINT)
        if monthly is None:
            problems.append("SERVER STATUS (monthly): " + err)
        weekly, err = _status(sb, sb.SITE_URL + "/api/weekly-brief-cron.php")
        if weekly is None:
            problems.append("SERVER STATUS (brief): " + err)
        return monthly, weekly, problems
    except Exception as e:
        return None, None, [f"SERVER STATUS: {type(e).__name__}: {e}"]


def retirement_chart(daily, days: int = RETIRE_CHART_DAYS) -> str:
    """The last `days` days of retirements as one line of ASCII bars.

    A month of numbers gives you a total; the strip gives you the shape, which is
    the difference between one burst and a steady drip. ASCII rather than block
    characters because the same string is printed to a cp1252 console by the
    scheduled task. Zero days are '.'.
    """
    if daily is None:
        return "Retirements: unavailable (the server status endpoint did not answer)."

    today = datetime.now().date()
    start = today - timedelta(days=days - 1)
    counts: dict = {}
    for row in daily or []:
        try:
            day = datetime.strptime(str(row.get("d")), "%Y-%m-%d").date()
            counts[day] = int(row.get("n") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
    values = [counts.get(start + timedelta(days=i), 0) for i in range(days)]
    total = sum(values)
    if total <= 0:
        return f"Retirements, last {days} days: none."

    peak = max(values)
    peak_day = start + timedelta(days=values.index(peak))

    def bar(value: int) -> str:
        if value <= 0:
            return "."
        ratio = value / peak
        for limit, char in _CHART_RAMP:
            if ratio <= limit:
                return char
        return "#"

    strip = "".join(bar(v) for v in values)
    return "\n".join([
        f"Retirements, last {days} days: {total} total, peak {peak} on "
        f"{peak_day.strftime('%d %b')}",
        f"  [{strip}]",
        f"  {start.strftime('%d %b')} -> {today.strftime('%d %b')}   "
        ". none / : low / - half / = high / # peak day",
    ])


def snapshot_change_lines(current: dict, previous: dict) -> list:
    """Counters that actually moved since the last healthy check.

    The alert already says what is wrong; repeating five unchanged totals under
    it is noise that makes a real change harder to spot. Only counters with both
    an old and a new reading are compared, and a moved counter is shown as
    old -> new so the direction is unambiguous.
    """
    lines = []
    for label, cur, prev in (
        ("Subscribers", current.get("subscribers"), previous.get("subscribers")),
        ("Unconfirmed (monthly)", current.get("pending", None), previous.get("pending")),
        ("Unconfirmed (brief)", current.get("brief_pending"), previous.get("pending_brief")),
        ("Brief subscribers", current.get("brief_active"), previous.get("brief_active")),
        ("Retired, last 7 days", current.get("retired_7d"), previous.get("retired_7d")),
    ):
        if isinstance(cur, int) and isinstance(prev, int) and cur != prev:
            lines.append(f"  {label}: {prev} -> {cur}")
    return lines


def incomplete_send_problem(last_send) -> str | None:
    """An issue whose last batch left sendable subscribers un-attempted.

    The sender records what it had not reached when a batch ended, so this needs
    no baseline: 0 means the list was covered. It catches the one case the
    report's exit code cannot, because a task killed mid-send (sleep, reboot,
    closed laptop) writes neither a report nor an exit code — the issue would sit
    half-delivered with nobody told until someone opened /admin.
    """
    if not isinstance(last_send, dict):
        return None
    try:
        unreached = int(last_send.get("unreached") or 0)
    except (TypeError, ValueError):
        return None
    if unreached <= 0:
        return None
    sent_at = str(last_send.get("sent_at") or "")
    try:
        last = datetime.fromisoformat(sent_at)
    except ValueError:
        last = None
    if last is not None and (datetime.now() - last).days > SEND_STALE_DAYS:
        return None  # old enough that the issue is closed; do not nag forever
    label = f"{last_send.get('stamp', '?')} {last_send.get('issue', 'issue')}"
    return (
        f"SEND INCOMPLETE: the {label} issue still has {unreached} sendable subscriber(s) it "
        f"never attempted ({last_send.get('recipients', '?')} delivered, "
        f"{last_send.get('failed', '?')} failed, last batch {sent_at or 'unknown'}). "
        "Re-running the monthly task continues from its saved cursor, so nobody gets a second "
        "copy. A send that is running right now clears this on the batch that finishes it."
    )


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(snapshot: dict) -> None:
    STATE.write_text(json.dumps({
        **snapshot,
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

    monthly, weekly, status_problems = check_lists()
    problems.extend(status_problems)

    subscribers = suppressed = sendable = pending = None
    if monthly is not None:
        subscribers = int(monthly.get("subscribers", 0))
        suppressed = int(monthly.get("suppressed", 0))
        sendable = int(monthly.get("sendable", 0))
        pending = int(monthly.get("pending", 0))
        if monthly.get("send_mode") != "smtp":
            problems.append(
                f"SEND MODE: server reports '{monthly.get('send_mode')}', so mail is not "
                "going through the authenticated relay"
            )

    brief_active = brief_pending = None
    if weekly is not None:
        brief_active = int(weekly.get("subscribers", 0))
        brief_pending = int(weekly.get("pending", 0))

    retired_monthly = retired_brief = None
    if monthly is not None and isinstance(monthly.get("retired_7d"), (int, str)):
        try:
            retired_monthly = int(monthly.get("retired_7d"))
        except (TypeError, ValueError):
            retired_monthly = None
    if weekly is not None and isinstance(weekly.get("retired_7d"), (int, str)):
        try:
            retired_brief = int(weekly.get("retired_7d"))
        except (TypeError, ValueError):
            retired_brief = None
    retired_counts = [v for v in (retired_monthly, retired_brief) if isinstance(v, int)]
    retired_total = sum(retired_counts) if retired_counts else None

    retired_daily = monthly.get("retired_daily_30d") if monthly is not None else None

    if monthly is not None:
        send_problem = incomplete_send_problem(monthly.get("last_send"))
        if send_problem:
            problems.append(send_problem)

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

    counts = [v for v in (pending, brief_pending) if isinstance(v, int)]
    pending_total = sum(counts) if counts else None
    prev_pending = state.get("pending")
    if pending_total is not None and isinstance(prev_pending, int) and not args.reset:
        grown = pending_total - prev_pending
        if grown >= PENDING_SPIKE:
            problems.append(
                f"UNCONFIRMED FLOOD: {pending_total} signups waiting for a confirmation click "
                f"(was {prev_pending} at {state.get('checked_at', 'the last check')}, "
                f"+{grown}). They never receive mail, so the list is safe, but a jump this "
                "size is a bot filling the form, not readers arriving."
            )

    prev_retired = state.get("retired_7d")
    if retired_total is not None and not args.reset:
        doubled = not isinstance(prev_retired, int) or retired_total >= prev_retired * RETIRE_FACTOR
        if retired_total >= RETIRE_SPIKE and doubled:
            problems.append(
                f"RETIREMENTS SPIKE: {retired_total} unconfirmed signup(s) retired in the last 7 "
                f"days (was {prev_retired if isinstance(prev_retired, int) else 'no baseline'} at "
                f"{state.get('checked_at', 'the last check')}). Retirements lag signups by the "
                "14-day link life, so this is a wave that arrived about two weeks ago and has now "
                "expired. Nobody was mailed, but the signup form was being filled by something that "
                "cannot read a mailbox."
            )

    if (isinstance(pending, int) and isinstance(subscribers, int) and subscribers >= PENDING_BLOAT_MIN
            and pending >= max(PENDING_BLOAT_MIN, subscribers * 2)):
        problems.append(
            f"UNCONFIRMED OUTNUMBER CONFIRMED: {pending} pending vs {subscribers} active on the "
            "monthly list. Almost nobody is completing the confirmation step, which means the "
            "form is being filled by something that cannot read the mailbox."
        )

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    snapshot = {
        "subscribers": subscribers,
        "suppressed": suppressed,
        "sendable": sendable,
        "pending": pending_total,
        "pending_monthly": pending,
        "pending_brief": brief_pending,
        "brief_active": brief_active,
        "retired_7d": retired_total,
        "retired_7d_monthly": retired_monthly,
        "retired_7d_brief": retired_brief,
    }

    if not problems:
        if subscribers is not None and (args.reset or previous != subscribers
                                        or prev_pending != pending_total
                                        or prev_retired != retired_total):
            save_state(snapshot)
        print(f"{stamp} OK - auth fine, {subscribers} subscribers "
              f"({sendable} sendable), {suppressed} suppressed, "
              f"{pending} unconfirmed, {retired_total} retired this week, "
              f"brief {brief_active} ({brief_pending} unconfirmed)")
        return 0

    # Only what moved. A routine week should read in three lines, not fifteen.
    changed = snapshot_change_lines({
        "subscribers": subscribers,
        "pending": pending_total,
        "brief_pending": brief_pending,
        "brief_active": brief_active,
        "retired_7d": retired_total,
    }, state)
    if not changed:
        changed = [
            f"No change since the last check ({subscribers if subscribers is not None else 'unknown'} subscribers, "
            f"{sendable if sendable is not None else 'unknown'} sendable, "
            f"{suppressed if suppressed is not None else 'unknown'} suppressed, "
            f"{pending if pending is not None else 'unknown'} unconfirmed)."
        ]
    else:
        when = str(state.get("checked_at") or "the last check").replace("T", " ")[:16]
        changed = [f"Changed since the last check ({when}):"] + changed

    # Advice only for the problem that is actually present: an auth alert has no
    # business explaining bot waves, and vice versa.
    signup_related = any(p.startswith(("UNCONFIRMED", "RETIREMENTS")) for p in problems)
    # A drop or a retirement spike is a question about history, which lives in one
    # place. Auth and send-mode problems do not need it.
    wants_history = any(p.startswith(("SUBSCRIBER DROP", "RETIREMENTS", "SEND INCOMPLETE"))
                        for p in problems)
    parts = [
        "Blue Seas Fishing - newsletter health check",
        stamp,
        "",
        "Problems found:",
        *[f"  - {p}" for p in problems],
        "",
        retirement_chart(retired_daily),
        "",
        *changed,
        "",
    ]
    if wants_history:
        parts += ["Issue history: https://www.blueseasfishing.com/admin", ""]
    if signup_related:
        parts += [
            "Unconfirmed rows are never mailed and never appear in a send, so a bot wave",
            "costs nothing but server work. If the numbers keep climbing, look at the",
            "signup form (honeypot field, per-IP throttle) rather than at the list.",
            "",
        ]
    if not auth_ok:
        parts += [
            "If the relay password changed: update BSF_MAIL_PASS in .env, then run",
            "  python set-smtp-relay.py",
            "so the server uses it too.",
            "",
        ]
    parts.append("Run by the weekly scheduled task 'BlueSeas Newsletter Health'.")
    body = "\n".join(parts)

    subject = "Newsletter health: " + (
        "relay auth failing" if not auth_ok
        else f"{pending_total} unconfirmed signups" if pending_total is not None and any(
            p.startswith("UNCONFIRMED") for p in problems)
        else f"{retired_total} signups retired" if retired_total is not None and any(
            p.startswith("RETIREMENTS") for p in problems)
        else "issue not fully sent" if any(p.startswith("SEND INCOMPLETE") for p in problems)
        else "subscriber drop"
    )

    print(f"Subject: {subject}\n")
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
