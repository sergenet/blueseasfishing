#!/usr/bin/env python3
"""send-report.py — email a short list-health report after a newsletter send.

Run by run-monthly.ps1 and run-weekly.ps1 once their resumable send loops
finish, so the numbers that matter arrive in the inbox instead of only in the
task transcript:

  * delivered / failed for this issue (passed in by the pipeline)
  * how many addresses the pre-send harvest newly suppressed (monthly only)
  * unconfirmed signups waiting right now, and how many were retired as expired
  * the list as the server sees it right now (subscribers, sendable)
  * which transport actually delivered

Usage (normally called by the pipeline, not by hand):
  python send-report.py --sent 120 --failed 2 --suppressed-new 41
  python send-report.py --kind weekly --sent 74 --failed 0
  python send-report.py --sent 120 --failed 2 --dry-run     # print, do not email
"""

import argparse
import importlib.util
import urllib.parse
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent

ENDPOINTS = {
    "monthly": "newsletter-cron.php",
    "weekly": "weekly-brief-cron.php",
}


def _suppress_module():
    """Reuse suppress-bounces.py for the CRON_KEY + JSON GET helper."""
    spec = importlib.util.spec_from_file_location("suppress_bounces", BASE / "suppress-bounces.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _health_module():
    """Reuse health-check.py's retirement strip, so the alert email and this
    report cannot drift into two different charts of the same data."""
    spec = importlib.util.spec_from_file_location("health_check", BASE / "health-check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def server_status(kind: str) -> dict:
    sb = _suppress_module()
    key = sb.local_cron_key()
    if not key:
        raise RuntimeError("BSF_CRON_KEY not set in the user environment")
    base = sb.ENDPOINT.rsplit("/", 1)[0]  # .../api
    url = f"{base}/{ENDPOINTS[kind]}?key={urllib.parse.quote(key)}"
    code, resp = sb.call(url)
    if code != 200 or not isinstance(resp, dict) or not resp.get("ok"):
        raise RuntimeError(f"status endpoint returned HTTP {code}: {resp}")
    return resp["data"]


def attempted_gap(sent: int, failed: int, status: dict):
    """Sendable addresses this run never attempted, or None if the server has no
    sendable figure to compare against.

    Delivered + failed is what the run actually attempted. Anything still
    sendable beyond that was skipped: a stopped batch loop, or subscribers who
    signed up mid-send and landed past the resumable cursor.
    """
    try:
        expected = int(status.get("sendable"))
    except (TypeError, ValueError):
        return None
    return expected - (sent + failed)


def build_report(sent: int, failed: int, suppressed_new: int, status: dict, kind: str) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    subs = status.get("subscribers", "?")
    sendable = status.get("sendable", "?")
    transport = status.get("transport") or status.get("send_mode", "?")
    # Signups that never clicked the confirmation link: inert, never mailed, but
    # worth seeing next to delivered/failed because a flood of them is the only
    # trace a bot filling the form leaves.
    pending = status.get("pending", "?")
    oldest = status.get("pending_oldest_days")
    retired = status.get("retired_30d", "?")
    pending_note = f"   (oldest waiting {oldest}d)" if oldest else "   (none waiting)"

    # Delivered + failed is what the run actually attempted. Compared with what is
    # sendable right now, a shortfall means the send stopped before the list ran
    # out — the one failure mode that looks like success in a "120 sent" subject.
    attempted = sent + failed
    gap = attempted_gap(sent, failed, status)
    if gap is None:
        unreached = "Unreached:         ?   (no sendable count from the server)"
    elif gap > 0:
        unreached = (f"Unreached:         {gap}   PARTIAL SEND - these were never attempted; "
                     "re-run the send to finish the list")
    else:
        unreached = "Unreached:         0   (the whole sendable list was attempted)"
    lines = [
        "Blue Seas Fishing - " + ("monthly issue report" if kind == "monthly" else "weekly bite brief report"),
        now,
        "",
    ]
    if kind == "weekly":
        lines += [
            f"Week:              {status.get('week', '?')}",
            f"Delivered:         {sent}",
            f"Failed:            {failed}",
            "",
            "Brief list right now",
            f"  Subscribers:     {subs}",
            f"  Sendable:        {sendable}",
            f"  Transport:       {transport}",
        ]
        try:
            skipped = int(subs) - int(sendable)
        except (TypeError, ValueError):
            skipped = None
        if skipped:
            lines.append(f"  Skipped:         {skipped}   (hard bounces suppressed)")
        lines.append("")
        progress = status.get("progress") or []
        if progress:
            lines.append("This week's sends by region")
            for row in progress[:6]:
                lines.append(
                    f"  {row.get('region', '?')}: {row.get('recipients', '?')} recipient(s)"
                )
            lines.append("")
    else:
        lines += [
            f"Delivered:         {sent}",
            f"Failed:            {failed}",
            f"Attempted:         {attempted}   (delivered + failed)",
            unreached,
            f"Newly suppressed:  {suppressed_new}   (hard bounces removed before this send)",
            "",
            "List right now",
            f"  Subscribers:     {subs}",
            f"  Suppressed:      {status.get('suppressed', '?')}",
            f"  Sendable:        {sendable}",
            f"  Unconfirmed:     {pending}" + pending_note,
            f"  Retired:         {retired}   (unconfirmed signups past the 14-day link life, last 30 days)",
            f"  Transport:       {transport}",
            "",
        ]
        # Delivered / failed / retired shape in one email: the strip says whether
        # the month's retirements arrived as one wave or a steady trickle.
        if "retired_daily_30d" in status:
            lines.append(_health_module().retirement_chart(status.get("retired_daily_30d")))
            lines.append("")
        recent = status.get("recent_sends") or []
        if recent:
            lines.append("Recent server sends")
            for row in recent[:3]:
                # A logged shortfall is history, not a live fault, but leaving it
                # off would make a partial issue read like a complete one here.
                short = row.get("unreached") or 0
                try:
                    short = int(short)
                except (TypeError, ValueError):
                    short = 0
                lines.append(
                    f"  {row.get('stamp', '?')}  {row.get('issue', '?')}  "
                    f"{row.get('recipients', '?')} recipient(s)  {row.get('sent_at', '')}"
                    + (f"  ({short} NOT REACHED)" if short > 0 else "")
                )
            lines.append("")

    if failed:
        lines.append("Failures are logged with the address and transport error in api/error_log.")
        lines.append("")
    lines.append("Dashboard: https://www.blueseasfishing.com/")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Email a newsletter list-health report.")
    ap.add_argument("--kind", choices=sorted(ENDPOINTS), default="monthly")
    ap.add_argument("--sent", type=int, default=0)
    ap.add_argument("--failed", type=int, default=0)
    ap.add_argument("--suppressed-new", type=int, default=0)
    ap.add_argument("--to", default="")
    ap.add_argument("--dry-run", action="store_true", help="print the report, send nothing")
    args = ap.parse_args()

    try:
        status = server_status(args.kind)
    except Exception as e:
        print(f"ERROR: could not read server status: {e}")
        return 1

    body = build_report(args.sent, args.failed, args.suppressed_new, status, args.kind)
    # Only the monthly issue has a whole-list figure to compare against (the
    # weekly brief goes out per region), so the partial-send gate is monthly.
    gap = attempted_gap(args.sent, args.failed, status) if args.kind == "monthly" else None
    partial = gap is not None and gap > 0
    label = "Monthly issue" if args.kind == "monthly" else "Weekly brief"
    subject = f"{label}: {args.sent} sent, {args.failed} failed"
    if args.kind == "monthly" and args.suppressed_new:
        subject += f", {args.suppressed_new} suppressed"
    if partial:
        subject += f", {gap} NOT REACHED"

    if args.dry_run:
        print(f"Subject: {subject}\n\n{body}")
        return 0  # a rehearsal reports; it never fails the pipeline

    import mailer
    ok, detail = mailer.send_mail(subject, body, args.to)
    if not ok:
        print(f"ERROR: report email failed: {detail}")
        return 1
    print(f"Report emailed to {args.to or 'the mailbox'}: {detail}")
    if partial:
        # Exit code 2 is reserved for "the send did not cover the list" so the
        # calling task can fail the run without confusing it with a mail error.
        print(f"PARTIAL SEND: {gap} sendable subscriber(s) were never attempted.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
