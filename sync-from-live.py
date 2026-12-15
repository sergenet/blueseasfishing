"""Fetch the live site over FTP into the repo tree, making the repo match prod.

Rules:
  * Only files present on the server are written (prod is authoritative).
  * Files that exist locally but not on the server are reported, not deleted,
    unless --prune is passed.
  * tools/, api/, config/, includes/ and dotfiles are never touched: they are
    local-only tooling and backend code, not part of the published site.
  * Skips anything the deploy path excludes so we do not resurrect junk.

Usage: python sync-from-live.py [--apply] [--prune]
Without --apply it only reports what would change.
"""
import ftplib
import io
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, r'C:\Projects\BlueSeasFishing-Website\blueseasfishing')
import deploy  # noqa: E402

SITE = Path(r'C:\Projects\BlueSeasFishing-Website\blueseasfishing\blueseas-fishing-working-website\blueseasfishing.com')
APPLY = '--apply' in sys.argv
PRUNE = '--prune' in sys.argv

# local-only trees: never overwritten from, never pruned
SKIP_DIRS = {'tools', 'api', 'config', 'includes', 'node_modules', '__pycache__',
             'android-project', 'ios-project', '.git', '.idxwork', 'backup-p0-20261031-214210'}
SKIP_FILES = {'deploy.py', 'deploy-site.py', 'server.js', 'package.json',
              'package-lock.json', 'blueseas_fishing.db'}


def connect():
    for attempt in (1, 2, 3):
        try:
            ftp = ftplib.FTP(deploy.FTP_HOST, deploy.FTP_USER, deploy.FTP_PASS, timeout=120)
            ftp.voidcmd('TYPE I')
            return ftp
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2)


def walk(ftp, path='/'):
    """Yield (remote_path, size) for every file under path."""
    out = []
    try:
        entries = list(ftp.mlsd(path))
    except Exception:
        # fall back to NLST if MLSD unsupported
        for name in ftp.nlst(path):
            base = name.rsplit('/', 1)[-1]
            if base in ('.', '..'):
                continue
            try:
                ftp.cwd(name)
                ftp.cwd('/')
                out.extend(walk(ftp, name))
            except ftplib.error_perm:
                try:
                    out.append((name, ftp.size(name)))
                except Exception:
                    pass
        return out
    for name, facts in entries:
        if name in ('.', '..'):
            continue
        full = (path.rstrip('/') + '/' + name)
        if facts.get('type') == 'dir':
            out.extend(walk(ftp, full))
        elif facts.get('type') == 'file':
            out.append((full, int(facts.get('size', 0))))
    return out


def rel_of(remote):
    r = remote.lstrip('/')
    return Path(r.replace('/', os.sep))


def excluded(rel: Path):
    parts = rel.parts
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return True
    if rel.name in SKIP_FILES:
        return True
    if rel.name.startswith('.') and rel.name != '.htaccess':
        return True
    if ' - Copy' in rel.name or 'gallery-solid' in rel.name:
        return True
    return False


def main():
    ftp = connect()
    print(f'connected to {deploy.FTP_HOST}')
    try:
        remote = walk(ftp)
    except Exception as e:
        print(f'walk failed: {e}')
        ftp.quit()
        return 1
    print(f'remote files: {len(remote)}')

    fetch, same, local_only = [], 0, []
    remote_set = set()
    for rpath, size in remote:
        rel = rel_of(rpath)
        remote_set.add(rel.as_posix())
        if excluded(rel):
            continue
        lp = SITE / rel
        if lp.exists() and lp.stat().st_size == size:
            same += 1
            continue
        fetch.append((rpath, rel, size))

    for dirpath, dirnames, files in os.walk(SITE):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.')]
        for f in files:
            p = Path(dirpath) / f
            rel = p.relative_to(SITE)
            if excluded(rel):
                continue
            if rel.as_posix() not in remote_set:
                local_only.append(rel)

    print(f'  already identical : {same}')
    print(f'  to download       : {len(fetch)}')
    print(f'  local-only files  : {len(local_only)}')

    if not APPLY:
        print('\n--dry-run sample of downloads:')
        for rpath, rel, size in fetch[:15]:
            print(f'   {size:>9}  {rel.as_posix()}')
        print('\nsample of local-only (would be left alone unless --prune):')
        for rel in local_only[:15]:
            print(f'   {rel.as_posix()}')
        ftp.quit()
        return 0

    written = failed = 0
    for i, (rpath, rel, size) in enumerate(fetch, 1):
        lp = SITE / rel
        lp.parent.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        try:
            ftp.retrbinary(f'RETR {rpath}', buf.write)
            data = buf.getvalue()
            if len(data) != size:
                print(f'  ! size mismatch {rel.as_posix()}: got {len(data)} want {size}')
            lp.write_bytes(data)
            written += 1
        except Exception as e:
            failed += 1
            print(f'  ! {rel.as_posix()}: {e}')
            if failed % 3 == 0:
                try:
                    ftp.quit()
                except Exception:
                    pass
                ftp = connect()
        if i % 200 == 0:
            print(f'  ... {i}/{len(fetch)} ({written} written, {failed} failed)', flush=True)

    pruned = 0
    if PRUNE:
        for rel in local_only:
            try:
                (SITE / rel).unlink()
                pruned += 1
            except Exception as e:
                print(f'  ! prune {rel.as_posix()}: {e}')

    try:
        ftp.quit()
    except Exception:
        pass
    print(f'\ndone: {written} downloaded, {failed} failed, {pruned} pruned')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
