#!/usr/bin/env python3
"""upload-one.py - upload a single site file over FTP.

Built for small corrective edits (robots.txt, one page) where running the whole
site sync would be needless churn. Credentials come from deploy.py.

Usage:
  python upload-one.py <local-path-relative-to-site> [<remote-name>]
  python upload-one.py robots.txt

Example:
  python upload-one.py robots.txt
"""
import ftplib
import io
import sys
from pathlib import Path

import deploy

BASE = Path(__file__).resolve().parent
SITE = BASE / "blueseas-fishing-working-website" / "blueseasfishing.com"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2

    local = SITE / sys.argv[1]
    remote = sys.argv[2] if len(sys.argv) > 2 else sys.argv[1].replace("\\", "/")

    if not local.is_file():
        print(f"missing local file: {local}")
        return 1

    payload = local.read_bytes()
    ftp = ftplib.FTP(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=60)
    try:
        ftp.storbinary(f"STOR {remote}", io.BytesIO(payload))
        size = ftp.size(remote)
    finally:
        try:
            ftp.quit()
        except Exception:  # noqa: BLE001
            ftp.close()

    ok = size == len(payload)
    print(f"uploaded {sys.argv[1]} -> {remote}: remote={size} local={len(payload)} "
          f"{'OK' if ok else 'MISMATCH'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
