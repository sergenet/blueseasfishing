#!/usr/bin/env python3
"""suppress-bounces.py — push a harvested hard-bounce list into the newsletter
suppression table so future issues skip those mailboxes.

The addresses are POSTed to api/newsletter-cron.php?action=suppress (authenticated
with CRON_KEY) rather than uploaded as a file: a list of subscriber addresses
must never sit inside the web root where anyone could fetch it.

Duplicates are ignored server-side, so re-running with the same file is safe.

Usage:
  python suppress-bounces.py <list.txt>            # lines of addresses, '#' comments ignored
  python suppress-bounces.py <list.txt> --note "why these are dead"
  python suppress-bounces.py --check               # print current counts only

The note is stored with every row and is what a later audit sees when it asks
why an address was dropped, so pass one whenever the evidence is not obvious.
"""

import json
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

SITE_URL = "https://www.blueseasfishing.com"
ENDPOINT = SITE_URL + "/api/newsletter-cron.php"


def local_cron_key() -> str:
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('BSF_CRON_KEY','User')"],
        capture_output=True, text=True,
    )
    return (r.stdout or "").strip()


def call(url: str, data: dict | None = None) -> tuple[int, dict | str]:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    try:
        with urllib.request.urlopen(url, data=body, timeout=120) as r:
            raw, code = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read().decode("utf-8", "replace"), e.code
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, raw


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
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    key = local_cron_key()
    if not key:
        print("ERROR: BSF_CRON_KEY not found (user env). Run set-cron-key.py first.")
        return 1

    if "--check" in sys.argv or not args:
        code, status = call(f"{ENDPOINT}?key={urllib.parse.quote(key)}")
        print(f"status HTTP {code}:")
        print(json.dumps(status, indent=2) if isinstance(status, dict) else status)
        return 0 if code == 200 else 1

    src = Path(args[0]).expanduser()
    if not src.is_file():
        print(f"ERROR: list not found: {src}")
        return 1
    emails = read_addresses(src)
    if not emails:
        print("ERROR: no addresses found in the list.")
        return 1
    print(f"POSTing {len(emails)} addresses from {src.name} ...")

    note = f"hard bounce from {src.stem}"
    if "--note" in sys.argv:
        i = sys.argv.index("--note")
        if i + 1 >= len(sys.argv):
            print("ERROR: --note needs a value")
            return 1
        note = sys.argv[i + 1].strip()

    code, resp = call(
        f"{ENDPOINT}?key={urllib.parse.quote(key)}&action=suppress",
        {"emails": "\n".join(emails), "note": note},
    )
    print(f"HTTP {code}")
    print(json.dumps(resp, indent=2) if isinstance(resp, dict) else resp)
    if code != 200 or not isinstance(resp, dict) or not resp.get("ok"):
        return 1

    added = resp["data"]["added"]
    dupe = resp["data"]["already_suppressed"]
    print(f"\nadded {added}, already suppressed {dupe}, total now {resp['data']['suppressed_total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
