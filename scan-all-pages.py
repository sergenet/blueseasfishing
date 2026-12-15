#!/usr/bin/env python3
"""scan-all-pages.py - check EVERY sitemap URL for the things that make
Search Console report "fix failed".

For each URL it reads only the first part of the response (the <head>), so the
scan stays light. It reports:
  * non-200 responses
  * pages carrying <meta name="robots" content="...noindex...">
  * pages whose canonical points somewhere other than themselves

Read-only: GET requests only.
"""
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from urllib.request import Request, urlopen

BASE = "https://www.blueseasfishing.com"
UA = {"User-Agent": "Mozilla/5.0 (compatible; indexing-audit/1.0)"}
HEAD_BYTES = 20000
WORKERS = 16
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}

canon_re = re.compile(rb'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', re.I)
canon_re2 = re.compile(rb'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']', re.I)
robots_re = re.compile(rb'<meta[^>]+name=["\']robots["\'][^>]*content=["\']([^"\']+)', re.I)


def load_urls():
    urls = set()
    for sm in ("sitemap.xml", "sitemap-index.xml"):
        root = ET.fromstring(urlopen(Request(f"{BASE}/{sm}", headers=UA), timeout=30).read())
        locs = [e.text.strip() for e in root.findall(".//sm:loc", NS) if e.text]
        if sm == "sitemap-index.xml":
            for sub in locs:
                subroot = ET.fromstring(urlopen(Request(sub, headers=UA), timeout=30).read())
                urls.update(e.text.strip() for e in subroot.findall(".//sm:loc", NS) if e.text)
        else:
            urls.update(locs)
    return sorted(urls)


def norm(u):
    p = urlparse(u)
    return f"{p.netloc.lower().replace('www.', '')}{(p.path or '/').rstrip('/') or '/'}"


def check(url):
    try:
        with urlopen(Request(url, headers=UA), timeout=30) as resp:
            status = resp.status
            head = resp.read(HEAD_BYTES)
    except Exception as exc:  # noqa: BLE001
        return {"url": url, "status": f"ERR:{type(exc).__name__}", "canonical": None, "noindex": False}

    m = canon_re.search(head) or canon_re2.search(head)
    canonical = m.group(1).decode("utf-8", "replace") if m else None
    r = robots_re.search(head)
    return {
        "url": url,
        "status": status,
        "canonical": canonical,
        "noindex": bool(r and b"noindex" in r.group(1).lower()),
    }


def main():
    urls = load_urls()
    print(f"scanning {len(urls)} urls with {WORKERS} workers...")
    done = 0
    results = []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for res in pool.map(check, urls):
            results.append(res)
            done += 1
            if done % 250 == 0:
                print(f"  {done}/{len(urls)}")

    print("\nstatus codes: " + str(dict(Counter(str(r["status"]) for r in results))))

    bad = [r for r in results if r["status"] != 200]
    print(f"\nNON-200 ({len(bad)}):")
    for r in bad[:40]:
        print(f"  {r['status']}  {r['url']}")

    noidx = [r for r in results if r["noindex"]]
    print(f"\nLISTED IN SITEMAP BUT NOINDEX ({len(noidx)}):")
    for r in noidx:
        print(f"  {r['url']}")

    mismatch = [r for r in results if r["status"] == 200 and r["canonical"]
                and norm(r["canonical"]) != norm(r["url"])]
    print(f"\nCANONICAL POINTS ELSEWHERE ({len(mismatch)}):")
    for r in mismatch[:60]:
        print(f"  {r['url']}\n     -> {r['canonical']}")

    nocon = [r for r in results if r["status"] == 200 and not r["canonical"]]
    print(f"\nNO CANONICAL AT ALL ({len(nocon)}):")
    for r in nocon[:40]:
        print(f"  {r['url']}")

    if len(sys.argv) > 1:
        import json
        with open(sys.argv[1], "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1)
        print(f"\nfull results written to {sys.argv[1]}")


if __name__ == "__main__":
    main()
