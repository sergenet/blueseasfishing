#!/usr/bin/env python3
"""set-smtp-relay.py — one-shot: adds SMTP_HOST / SMTP_PORT / SMTP_USER /
SMTP_PASS to the server Node .env via the established PHP bridge (same
mechanism as set-cron-key.py), so the newsletter crons deliver through the
Namecheap relay instead of anonymous mail().

Credentials come from the git-ignored .env (BSF_MAIL_PASS) with mail_creds.py
as fallback — mail_creds.py still held the pre-change password, and writing
that back to the server is exactly the AUTH 535 failure this script repairs.
Values are NEVER printed. The temp PHP deletes itself after running.

Usage:  python set-smtp-relay.py
"""
import base64
import ftplib
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import deploy  # FTP_HOST / FTP_USER / FTP_PASS

BASE = Path(__file__).resolve().parent
LOCAL_PHP = BASE / "_bsf-smtp-setup.php"
REMOTE_PHP = "tmp/bsf-smtp-setup.php"
SITE_URL = "https://www.blueseasfishing.com"


def env_value(key: str) -> str:
    """One KEY=value from the git-ignored .env beside this script (or the env)."""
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


def mailbox_credentials():
    """Current mailbox credentials: .env first, legacy mail_creds.py after."""
    host = env_value("MAIL_HOST")
    user = env_value("MAIL_USER") or "contact@blueseasfishing.com"
    port = env_value("MAIL_PORT") or "465"
    pwd = env_value("BSF_MAIL_PASS")
    if not pwd:
        try:
            from mail_creds import MAIL_HOST as h, MAIL_PORT as p, MAIL_USER as u, MAIL_PASSWORD as pw
            host, port, user, pwd = h, str(p), u, pw
        except ImportError:
            print("ERROR: no BSF_MAIL_PASS in .env and mail_creds.py not found.")
            return None
    if not str(pwd).strip():
        print("ERROR: the mailbox password is empty.")
        return None
    return host or "mail.blueseasfishing.com", port, user, pwd


def main() -> int:
    creds = mailbox_credentials()
    if creds is None:
        return 1
    MAIL_HOST, MAIL_PORT, MAIL_USER, MAIL_PASSWORD = creds

    # base64 so quotes/backslashes in the password can never break the PHP
    def b64(v: str) -> str:
        return base64.b64encode(str(v).encode("utf-8")).decode("ascii")

    print(f"Source mailbox: {MAIL_USER} @ {MAIL_HOST}:{MAIL_PORT} "
          f"(password read, {len(str(MAIL_PASSWORD))} chars, not shown)")

    php = f"""<?php
$envFile = '/home/sergbcqk/api/.env';
$lines = is_file($envFile) ? file($envFile, FILE_IGNORE_NEW_LINES) : [];
$want = [
    'SMTP_HOST' => base64_decode('{b64(MAIL_HOST)}'),
    'SMTP_PORT' => base64_decode('{b64(MAIL_PORT)}'),
    'SMTP_USER' => base64_decode('{b64(MAIL_USER)}'),
    'SMTP_PASS' => base64_decode('{b64(MAIL_PASSWORD)}'),
];
$found = array_fill_keys(array_keys($want), false);
foreach ($lines as $i => $line) {{
    foreach ($want as $k => $v) {{
        if (preg_match('/^' . $k . '\\\\s*=/', $line)) {{ $lines[$i] = $k . '=' . $v; $found[$k] = true; }}
    }}
}}
foreach ($want as $k => $v) if (!$found[$k]) $lines[] = $k . '=' . $v;
file_put_contents($envFile, implode("\\n", $lines) . "\\n", LOCK_EX);
@unlink(__FILE__);
echo 'OK env updated (' . implode(', ', array_keys($want)) . ')';
"""
    LOCAL_PHP.write_text(php, encoding="utf-8", newline="\n")

    print(f"Connecting to {deploy.FTP_HOST} ...")
    ftp = ftplib.FTP_TLS(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=60)
    try:
        ftp.prot_p()
    except ftplib.error_perm:
        pass
    try:
        ftp.cwd("tmp")
    except ftplib.error_perm:
        ftp.mkd("tmp")
        ftp.cwd("tmp")
    ftp.cwd("/")
    with open(LOCAL_PHP, "rb") as fh:
        ftp.storbinary(f"STOR {REMOTE_PHP}", fh, blocksize=32768)
    ftp.quit()
    LOCAL_PHP.unlink()

    try:
        with urllib.request.urlopen(f"{SITE_URL}/{REMOTE_PHP}", timeout=60) as r:
            body = r.read().decode("utf-8", "replace")
    except Exception as e:
        body = str(e)
    print(f"server said: {body}")
    if not body.startswith("OK"):
        print("WARNING: .env update did not confirm; check the tmp/ script manually.")
        return 1

    # Confirm the temp bridge deleted itself. Ask FTP, not HTTP: a WAF or a
    # transient 503 right after the file unlinks itself makes the HTTP status
    # lie, and a false alarm here looked like a leftover credentials file.
    leftover = None
    try:
        check = ftplib.FTP_TLS(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=60)
        try:
            check.prot_p()
        except ftplib.error_perm:
            pass
        try:
            check.size(REMOTE_PHP)
            leftover = True
        except Exception:
            leftover = False
        check.quit()
    except Exception as e:
        print(f"could not verify the temp bridge was removed ({e}); check {REMOTE_PHP}")

    if leftover is None:
        return 1
    print("temp script still on the server!" if leftover else "temp script removed")
    return 1 if leftover else 0


if __name__ == "__main__":
    raise SystemExit(main())
