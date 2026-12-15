#!/usr/bin/env python3
"""audit-suppressions.py — read-only reconciliation probe for the bounce list.

POSTs the saved bounce addresses to a self-deleting PHP shim that answers, from
the live database: which of them are still active newsletter subscribers, which
are on the weekly brief list, and which are currently suppressed. Nothing is
written — the shim only runs SELECTs and deletes itself.

Why this exists: the suppression table only tells you how many addresses are
held, never whether the ones on a saved bounce list are still live subscribers
(or still suppressed). Without that split, "should these be suppressed?" is a
guess. This answers it from the database in one call and writes nothing.

Usage:
  python audit-suppressions.py                       # saved 2026-11-01 list
  python audit-suppressions.py <list.txt>            # any list of addresses
"""

import ftplib
import json
import sys
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import deploy  # noqa: E402  FTP creds

LOCAL_PHP = BASE / "scratch" / "_bsf-audit.php"
DEFAULT_LIST = BASE / "unified-control-room" / "bounce-list-2026-11-01-newsletter.txt"
REMOTE_PHP = "tmp/bsf-audit.php"
SITE_URL = "https://www.blueseasfishing.com"

PHP = r"""<?php
@set_time_limit(90);
require __DIR__ . '/../api/db-config.php';
header('Content-Type: application/json');

$raw = file_get_contents('php://input');
$list = array_values(array_unique(array_filter(
    array_map(function ($a) { return strtolower(trim($a)); }, preg_split('/[\s,;]+/', (string)$raw)),
    'strlen'
)));
if (!$list) { echo json_encode(['ok' => false, 'error' => 'no addresses supplied']); @unlink(__FILE__); exit; }

$in = implode(',', array_fill(0, count($list), '?'));
try {
    $db = bsfDb();
    $out = ['ok' => true, 'checked' => count($list), 'active_total' => (int)$db->query(
        "SELECT COUNT(*) FROM newsletter_subscribers WHERE status='active'")->fetchColumn()];

    $q = $db->prepare("SELECT email, status, COALESCE(NULLIF(state_slug,''),'') AS st
                       FROM newsletter_subscribers WHERE email IN ($in)");
    $q->execute($list);
    $out['newsletter'] = $q->fetchAll(PDO::FETCH_ASSOC);

    try {
        $q = $db->prepare("SELECT email, status FROM weekly_brief_subscribers WHERE email IN ($in)");
        $q->execute($list);
        $out['weekly'] = $q->fetchAll(PDO::FETCH_ASSOC);
    } catch (Throwable $e) {
        $out['weekly'] = ['error' => $e->getMessage()];
    }

    $q = $db->prepare("SELECT email, reason, note, created_at FROM newsletter_suppressions WHERE email IN ($in)");
    $q->execute($list);
    $out['suppressed'] = $q->fetchAll(PDO::FETCH_ASSOC);
    $out['suppressed_total'] = (int)$db->query("SELECT COUNT(*) FROM newsletter_suppressions")->fetchColumn();
    echo json_encode($out);
} catch (Throwable $e) {
    echo json_encode(['ok' => false, 'error' => get_class($e) . ': ' . $e->getMessage()]);
}
@unlink(__FILE__);
"""


def read_addresses(path: Path) -> list[str]:
    out, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        low = line.lower()
        if low not in seen:
            seen.add(low)
            out.append(low)
    return out


def main() -> int:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LIST
    addresses = read_addresses(src)
    print(f"{len(addresses)} addresses from {src.name}")

    LOCAL_PHP.write_text(PHP, encoding="utf-8", newline="\n")
    ftp = ftplib.FTP(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS)
    try:
        ftp.cwd("tmp")
    except ftplib.error_perm:
        ftp.mkd("tmp")
        ftp.cwd("tmp")
    ftp.cwd("/")
    with open(LOCAL_PHP, "rb") as fh:
        ftp.storbinary(f"STOR {REMOTE_PHP}", fh)
    ftp.quit()
    LOCAL_PHP.unlink()

    req = urllib.request.Request(
        f"{SITE_URL}/{REMOTE_PHP}",
        data="\n".join(addresses).encode(),
        method="POST",
        headers={"Content-Type": "text/plain"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read().decode("utf-8", "replace")
    try:
        data = json.loads(body)
    except ValueError:
        print(f"ERROR: non-JSON response: {body[:400]}")
        return 1
    print(json.dumps(data, indent=2))
    if not data.get("ok"):
        return 1

    newsletter = data.get("newsletter") or []
    active = sorted(a["email"] for a in newsletter if a.get("status") == "active")
    other = sorted((a["email"], a.get("status")) for a in newsletter if a.get("status") != "active")
    weekly = data.get("weekly")
    weekly_active = sorted(w["email"] for w in weekly if isinstance(w, dict) and w.get("status") == "active") \
        if isinstance(weekly, list) else []
    print("\n-- summary --")
    print(f"still active newsletter subscribers : {len(active)}")
    for a in active:
        print(f"   ACTIVE  {a}")
    print(f"rows present but not active         : {len(other)}")
    for a, s in other:
        print(f"   {s:13s} {a}")
    print(f"active weekly-brief subscribers     : {len(weekly_active)}")
    for a in weekly_active:
        print(f"   WEEKLY  {a}")
    print(f"currently suppressed                : {len(data.get('suppressed') or [])} "
          f"of {data.get('suppressed_total')} total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
