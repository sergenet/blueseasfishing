#!/usr/bin/env python3
"""scan-inodes.py — count hosted inodes per directory over FTP.

Namecheap counts one inode per file and one per directory, mail and cPanel
internals included, so hitting the backup limit is usually thousands of small
generated files rather than a few big ones.

Pure-FTPd here supports `LIST -R`, but it stops after 10,000 entries and says
nothing about it — a single whole-account listing silently looks like a complete
walk that happens to total exactly 10,000. So the root is listed once for its
own entries and then every top-level folder is listed separately, which keeps
each listing under the cap. The walk is cached to logs/inode-entries.json.

Usage:
  python scan-inodes.py            # use the cached walk
  python scan-inodes.py --fresh    # re-list from the server
  python scan-inodes.py --json     # machine-readable summary
"""
import ftplib
import json
import os
import posixpath
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
CACHE = BASE / 'logs' / 'inode-entries.json'
SUMMARY = BASE / 'logs' / 'inode-summary.json'

# Pure-FTPd returns at most this many entries for one LIST -R before truncating.
ENTRY_CAP = 10000

# Trees that should never be on a web host, or are pure build output.
DISPOSABLE = (
    'android-project/app/build/',
    'android-project/.gradle/',
    'android-project/build/',
)


def connect():
    import deploy

    try:
        ftp = ftplib.FTP_TLS(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=120)
        try:
            ftp.prot_p()
        except ftplib.error_perm:
            pass
    except (ftplib.error_perm, ConnectionRefusedError, EOFError):
        ftp = ftplib.FTP(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=120)
    return ftp


def parse_block(lines, base):
    """Parse one `LIST -R` output into (files, dirs) as (path, size) / path."""
    cur = base
    files, dirs = [], []
    for line in lines:
        if not line or line.startswith('total '):
            continue
        if line.endswith(':') and not line.startswith(('-', 'd', 'l')):
            hdr = line[:-1].strip().rstrip('/')
            if hdr.startswith('./'):
                hdr = hdr[2:]
            cur = base if hdr in ('', '.') else posixpath.join(base, hdr)
            continue
        parts = line.split(None, 8)
        if len(parts) < 9:
            continue
        perm, size, name = parts[0], parts[4], parts[8]
        if name in ('.', '..'):
            continue
        path = posixpath.join(cur, name) if cur else name
        if perm.startswith('d'):
            dirs.append(path)
        elif perm.startswith('-'):
            files.append((path, int(size) if size.isdigit() else 0))
    return files, dirs


def walk_chunk(session, base):
    """List one folder's whole subtree, reconnecting if the session drops.

    `session` is a one-element list holding the live FTP connection so a
    reconnect here is visible to the next chunk.
    """
    for attempt in range(3):
        try:
            if base:
                session[0].cwd(base)
            lines = []
            session[0].retrlines('LIST -R', lines.append)
            if base:
                session[0].cwd('/')
            return parse_block(lines, base)
        except (EOFError, OSError) as exc:
            if attempt == 2:
                raise
            print(f'  reconnecting after {type(exc).__name__} on {base or "."}',
                  file=sys.stderr)
            try:
                session[0].close()
            except Exception:
                pass
            session[0] = connect()
    return [], []


def fetch_entries():
    """Return (files, dirs, capped) for the whole account root, chunked."""
    session = [connect()]
    files, dirs = [], []
    capped = []

    # Root's own entries first (mlsd has no cap and costs one round trip).
    for name, facts in session[0].mlsd('/'):
        if name in ('.', '..'):
            continue
        if facts.get('type') == 'dir':
            dirs.append(name)
        else:
            size = facts.get('size', '0')
            files.append((name, int(size) if str(size).isdigit() else 0))

    top_dirs = list(dirs)
    print(f'walking {len(top_dirs)} top-level folders '
          f'(one LIST -R each, cap {ENTRY_CAP:,}) ...', file=sys.stderr)
    for i, top in enumerate(top_dirs, 1):
        sub_files, sub_dirs = walk_chunk(session, top)
        if len(sub_files) + len(sub_dirs) >= ENTRY_CAP - 1:
            capped.append(top)
        files.extend(sub_files)
        dirs.extend(sub_dirs)
        if i % 10 == 0:
            print(f'  {i}/{len(top_dirs)} folders, {len(files) + len(dirs):,} inodes',
                  file=sys.stderr)

    try:
        session[0].quit()
    except Exception:
        pass
    return files, dirs, capped


def load_cache():
    data = json.loads(CACHE.read_text(encoding='utf-8'))
    files = [(p, s) for p, s in data['files']]
    dirs = data['dirs']
    return files, dirs, data.get('capped', [])


def save_cache(files, dirs, capped):
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps({
        'capped': capped,
        'files': files,
        'dirs': dirs,
    }), encoding='utf-8')


def summarise(files, dirs):
    by_top = Counter()
    by_dir = Counter()
    by_ext = Counter()
    disposable = Counter()
    for path in dirs:
        by_top[path.split('/')[0]] += 1
    for path, _size in files:
        by_top[path.split('/')[0]] += 1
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
        'by_top': by_top.most_common(25),
        'by_dir': by_dir.most_common(20),
        'by_ext': by_ext.most_common(15),
        'disposable': disposable.most_common(),
        'biggest': biggest,
    }


def report(summary, capped, limit=200000, account_inodes=148345):
    vis = summary['visible_inodes']
    print(f"Visible to this FTP login: {vis:,} inodes "
          f"({summary['files']:,} files + {summary['dirs']:,} dirs, "
          f"{summary['files_bytes'] / 1e6:.0f} MB)")
    print(f"Reported account-wide:     {account_inodes:,} inodes "
          f"({account_inodes / limit * 100:.0f}% of the {limit:,} backup limit)")
    print(f"Outside this FTP login:    {account_inodes - vis:,} "
          f"({(account_inodes - vis) / account_inodes * 100:.0f}% of the account)")
    if capped:
        print(f"WARNING: hit the {ENTRY_CAP:,}-entry cap in: {', '.join(capped)} "
              "- those counts are low.")

    print('\nTop-level directories')
    for name, count in summary['by_top']:
        print(f"  {count:>9,}  {name}")

    print('\nBusiest directories')
    for name, count in summary['by_dir'][:12]:
        print(f"  {count:>9,}  {name}")

    print('\nBy extension')
    for ext, count in summary['by_ext'][:10]:
        print(f"  {count:>9,}  {ext}")

    if summary['disposable']:
        print('\nDiscardable trees')
        for prefix, count in summary['disposable']:
            print(f"  {count:>9,}  {prefix}")

    print('\nLargest files')
    for size, path in summary['biggest'][:10]:
        print(f"  {size / 1e6:8.2f} MB  {path}")


def main():
    if CACHE.exists() and '--fresh' not in sys.argv:
        files, dirs, capped = load_cache()
        print(f'Using cached walk {CACHE} (--fresh to re-list)', file=sys.stderr)
    else:
        files, dirs, capped = fetch_entries()
        save_cache(files, dirs, capped)

    summary = summarise(files, dirs)
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    if '--json' in sys.argv:
        print(json.dumps(summary, indent=2))
        return 0
    report(summary, capped)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
