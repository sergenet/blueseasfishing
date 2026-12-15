#!/usr/bin/env python3
"""audit-indexing.py - find the real causes of "fix failed" in Search Console.

Checks, against the live site:
  1. every sitemap advertised in robots.txt actually exists and parses
  2. the monolithic sitemap.xml and the sitemap-index's parts agree
  3. a spread of URLs (across all languages) returns 200
  4. each sampled page has a canonical that points at itself
  5. no sampled page is accidentally marked noindex
  6. hreflang alternates on sample pages resolve to 200

Read-only: it only issues GET requests.
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
from urllib.request import Request, urlopen

BASE = "https://www.blueseasfishing.com"
UA = {"User-Agent": "Mozilla/5.0 (compatible; indexing-audit/1.0)"}
TIMEOUT = 25
SAMPLE = int(sys.argv[1]) if len(sys.argv) > 1 else 160

NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def fetch(url):
    req = Request(url, headers=UA)
    with urlopen(req, timeout=TIMEOUT) as resp:
        return resp.status, resp.read()


def locs(xml_bytes):
    root = ET.fromstring(xml_bytes)
    return [el.text.strip() for el in root.findall(".//sm:loc", NS) if el.text]


def canon_of(html):
    m = re.search(rb'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', html, re.I)
    if m:
        return m.group(1).decode("utf-8", "replace")
    m = re.search(rb'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical["\']', html, re.I)
    return m.group(1).decode("utf-8", "replace") if m else None


def noindex(html):
    m = re.search(rb'<meta[^>]+name=["\']robots["\'][^>]*content=["\']([^"\']+)', html, re.I)
    return bool(m and b"noindex" in m.group(1).lower())


def hreflangs(html):
    return [m.group(1).decode() for m in re.finditer(
        rb'<link[^>]+rel=["\']alternate["\'][^>]*hreflang=[^>]*href=["\']([^"\']+)', html, re.I)]


def check(url):
    try:
        status, body = fetch(url)
    except Exception as exc:  # noqa: BLE001 - report any transport failure
        return {"url": url, "status": f"ERR:{type(exc).__name__}", "canonical": None,
                "noindex": False, "hreflang": []}
    return {
        "url": url,
        "status": status,
        "canonical": canon_of(body),
        "noindex": noindex(body),
        "hreflang": hreflangs(body) if body.lstrip().startswith(b"<") else [],
    }


def norm(u):
    p = urlparse(u)
    host = p.netloc.lower().replace("www.", "")
    path = p.path or "/"
    return f"{host}{path.rstrip('/') or '/'}"


def main():
    print("1) sitemaps advertised in robots.txt")
    _, robots = fetch(f"{BASE}/robots.txt")
    advertised = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots.decode())
    print("   " + "\n   ".join(advertised))

    print("\n2) sitemap contents")
    monolith = []
    parts = {}
    for url in advertised:
        try:
            _, data = fetch(url)
        except Exception as exc:  # noqa: BLE001
            print(f"   FAILED to fetch {url}: {exc}")
            continue
        try:
            found = locs(data)
        except ET.ParseError as exc:
            print(f"   NOT VALID XML: {url} ({exc})")
            continue
        if "/sitemap-index" in url:
            for sub in found:
                try:
                    _, subdata = fetch(sub)
                    sub_locs = locs(subdata)
                except Exception as exc:  # noqa: BLE001
                    print(f"   FAILED to fetch part {sub}: {exc}")
                    continue
                parts[sub] = sub_locs
                print(f"   {sub}: {len(sub_locs)} urls")
        else:
            monolith = found
            print(f"   {url}: {len(found)} urls")

    part_union = {u for v in parts.values() for u in v}
    mono_set = set(monolith)
    only_parts = part_union - mono_set
    only_mono = mono_set - part_union
    if only_parts:
        print(f"   only in sitemap parts, missing from sitemap.xml: {len(only_parts)}")
        for u in list(only_parts)[:5]:
            print(f"      {u}")
    if only_mono:
        print(f"   only in sitemap.xml, missing from sitemap parts: {len(only_mono)}")
        for u in list(only_mono)[:5]:
            print(f"      {u}")

    all_urls = sorted(mono_set | part_union)
    print(f"   total distinct urls: {len(all_urls)}")

    step = max(1, len(all_urls) // SAMPLE)
    sample = all_urls[::step][:SAMPLE]
    print(f"\n3) sampling {len(sample)} urls (every {step}th)")

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(check, sample))

    status_counts = Counter(str(r["status"]) for r in results)
    print("   status codes: " + json.dumps(dict(status_counts)))

    bad = [r for r in results if r["status"] != 200]
    print(f"   non-200 urls: {len(bad)}")
    for r in bad[:20]:
        print(f"      {r['status']}  {r['url']}")

    missing = [r for r in results if r["status"] == 200 and not r["canonical"]]
    print(f"   pages without a canonical: {len(missing)}")
    for r in missing[:10]:
        print(f"      {r['url']}")

    mismatch = [r for r in results if r["status"] == 200 and r["canonical"]
                and norm(r["canonical"]) != norm(r["url"])]
    print(f"   canonical points elsewhere: {len(mismatch)}")
    for r in mismatch[:15]:
        print(f"      {r['url']}\n         -> {r['canonical']}")

    noidx = [r for r in results if r["noindex"]]
    print(f"   pages marked noindex: {len(noidx)}")
    for r in noidx[:10]:
        print(f"      {r['url']}")

    print("\n4) hreflang alternates on 3 sample pages")
    for r in [x for x in results if x["hreflang"]][:3]:
        targets = r["hreflang"][:10]
        with ThreadPoolExecutor(max_workers=10) as pool:
            alt = list(pool.map(check, targets))
        broken = [a for a in alt if a["status"] != 200]
        print(f"   {r['url']}: {len(targets)} alternates, {len(broken)} not 200")
        for a in broken[:5]:
            print(f"      {a['status']}  {a['url']}")


if __name__ == "__main__":
    main()
