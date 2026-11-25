#!/usr/bin/env python3
"""scan-inodes.py — count hosted inodes per directory over FTP.

Namecheap counts one inode per file and one per directory, mail and cPanel
internals included, so hitting the backup limit is usually thousands of small
generated files rather than a few big ones.

Pure-FTPd here supports `LIST -R`, which returns the whole visible tree in one
round trip, so this is fast; per-directory MLSD was minutes of latency per
thousand folders. The walk is cached to logs/inode-listing.txt.

Usage:
  python scan-inodes.py            # use today's cached listing
  python scan-inodes.py --fresh    # re-list from the server
  python scan-inodes.py --json     # machine-readable summary
"""
import ftplib
import json
import os
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
LISTING = BASE / 'logs' / 'inode-listing.txt'
SUMMARY = BASE / 'logs' / 'inode-summary.json'

# Trees that should never be on a web host, or are pure build output.
DISPOSABLE = (
    'android-project/app/build/',
    'android-project/.gradle/',
    'android-project/build/',
    '.gradle/',
    'node_modules/',
)


def fetch_listing():
    import deploy

    ftp = ftplib.FTP(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=120)
    lines = []
    try:
        ftp.retrlines('LIST -R', lines.append)
    finally:
        try:
            ftp.quit()
        except Exception:
            pass
    LISTING.parent.mkdir(exist_ok=True)
    LISTING.write_text('\n'.join(lines), encoding='utf-8')
    return lines


def parse(lines):
    """Turn `LIST -R` output into (files, dirs) with sizes and paths."""
    cur = '.'
    files = []
    dirs = []
    for line in lines:
        if not line or line.startswith('total '):
            continue
        if line.endswith(':') and not line.startswith(('-', 'd', 'l')):
            cur = line[:-1].rstrip('/') or '.'
            continue
        parts = line.split(None, 8)
        if len(parts) < 9:
            continue
        perm, _links, _owner, _group, size, _month, _day, _time, name = parts
        path = os.path.join(cur, name).replace('\\', '/')
        while path.startswith('./'):
            path = path[2:]
        if perm.startswith('d'):
            dirs.append(path)
        elif perm.startswith('-'):
            try:
                size = int(size)
            except ValueError:
                size = 0
            files.append((path, size))
    return files, dirs


def summarise(files, dirs):
    by_top = Counter()
    by_top_dirs = Counter()
    by_dir = Counter()
    by_ext = Counter()
    disposable = Counter()
    for path in dirs:
        top = path.split('/')[0]
        by_top[top] += 1
        by_top_dirs[top] += 1
    for path, _size in files:
        top = path.split('/')[0]
        by_top[top] += 1
        by_dir[path.rsplit('/', 1)[0] if '/' in path else '.'] += 1
        by_ext[os.path.splitext(path)[1].lower() or '<none>'] += 1
        for prefix in DISPOSABLE:
            if path.startswith(prefix):
                disposable[prefix] += 1
                break
    biggest = sorted(((s, p) for p, s in files), reverse=True)[:15]
    return {
        'files': len(files),
        'dirs': len(dirs),
        'visible_inodes': len(files) + len(dirs),
        'files_bytes': sum(s for _p, s in files),
        'by_top': by_top.most_common(20),
        'by_top_dirs': dict(by_top_dirs),
        'by_dir': by_dir.most_common(20),
        'by_ext': by_ext.most_common(15),
        'disposable': disposable.most_common(),
        'biggest': biggest,
    }


def report(summary, limit=200000, account_inodes=148345):
    vis = summary['visible_inodes']
    print(f"Visible web root: {vis:,} inodes "
          f"({summary['files']:,} files + {summary['dirs']:,} dirs, "
          f"{summary['files_bytes'] / 1e6:.0f} MB)")
    print(f"Reported account wide: {account_inodes:,} inodes "
          f"({account_inodes / limit * 100:.0f}% of the {limit:,} backup limit)")
    print(f"Outside this FTP root: {account_inodes - vis:,} "
          f"({(account_inodes - vis) / account_inodes * 100:.0f}% of the account)")

    print('\nTop-level directories')
    for name, count in summary['by_top']:
        print(f"  {count:>7,}  {name}")

    print('\nBusiest directories')
    for name, count in summary['by_dir'][:12]:
        print(f"  {count:>7,}  {name}")

    print('\nBy extension')
    for ext, count in summary['by_ext'][:10]:
        print(f"  {count:>7,}  {ext}")

    if summary['disposable']:
        print('\nDiscardable trees')
        for prefix, count in summary['disposable']:
            print(f"  {count:>7,}  {prefix}")

    print('\nLargest files')
    for size, path in summary['biggest'][:10]:
        print(f"  {size / 1e6:8.2f} MB  {path}")


def main():
    if LISTING.exists() and '--fresh' not in sys.argv:
        lines = LISTING.read_text(encoding='utf-8').splitlines()
        print(f'Using cached listing {LISTING} (--fresh to re-list)')
    else:
        lines = fetch_listing()

    summary = summarise(*parse(lines))
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    if '--json' in sys.argv:
        print(json.dumps(summary, indent=2))
        return 0
    report(summary)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
