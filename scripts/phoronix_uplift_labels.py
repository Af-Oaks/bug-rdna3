#!/usr/bin/env python3
"""Same-CU RDNA2 -> RDNA3 labels from Phoronix Linux (Mesa/RADV) GPU articles.

    python3 scripts/phoronix_uplift_labels.py <article-slug> [<article-slug> ...] > labels.csv

Why (2026-10-10, docs/findings/uplift-dissection/LEDGER.md UD-001): Phoronix
benchmarks GPUs on Linux with Mesa/RADV -- the driver stack this project studies --
and publishes every chart as an SVG with the values as text. Phoronix and
OpenBenchmarking.org refuse automated requests, so pages and charts are read from
the Internet Archive; every row keeps the archive URL it came from.

For each archived page of the article, every chart is parsed and, when it lists
the RX 7800 XT and at least one RDNA2 reference, one row is written: test, setting
line, units, the values of the RX 7800 XT, RX 6800, RX 6800 XT and RX 6900 XT
(blank when absent), the ratios RX 7800 XT / reference and the source URL. The
same-configuration pair is RX 7800 XT vs RX 6800 (60 CU, 96 ROPs, 240 TMUs each;
64 vs 128 MB Infinity Cache); the RX 6800 XT has 72 CUs. Charts are "more is
better" or "fewer is better"; ratios are oriented so that > 1 always means the
RX 7800 XT is faster.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "tcc-research/1.0 (thesis data collection; contact via repository)"}
RDNA3 = "RX 7800 XT"
RDNA2 = {"rx6800": "RX 6800", "rx6800xt": "RX 6800 XT", "rx6900xt": "RX 6900 XT"}


def get(url: str) -> bytes:
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except Exception:                      # transient archive errors; back off and retry
            time.sleep(3 * (attempt + 1))
    return b""


def snapshot(url: str) -> str | None:
    q = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="")
    for attempt in range(3):                   # the availability API sometimes answers empty
        try:
            c = json.loads(get(q) or b"{}").get("archived_snapshots", {}).get("closest")
        except ValueError:
            c = None
        if c and c.get("available"):
            return c["url"]
        time.sleep(2 * (attempt + 1))
    return None


def chart_rows(svg_text: str, card: str = RDNA3, refs: dict[str, str] = RDNA2,
               key: str = "rx7800xt") -> dict | None:
    texts = [re.sub(r"<[^>]+>", "", html.unescape(x)).strip()
             for x in re.findall(r"<text[^>]*>(.*?)</text>", svg_text, flags=re.S)]
    texts = [x for x in texts if x]
    if card not in texts or not any(c in texts for c in refs.values()) or len(texts) < 6:
        return None
    units, test, setting = texts[1], texts[2], texts[3]
    first_value = next(i for i, x in enumerate(texts) if re.fullmatch(r"[\d.]+", x) and i > 3)
    labels = texts[4:first_value]
    # Axis ticks come first, then "SE +/-" lines, then one value per label in label order.
    values = [x for x in texts[first_value:] if re.fullmatch(r"\d+(\.\d+)?", x)]
    values = values[-len(labels):] if len(values) >= len(labels) else []
    if not values:
        return None
    by_card = dict(zip(labels, values, strict=False))
    if card not in by_card:
        return None
    a = float(by_card[card])
    more_is_better = "more is better" in units.lower()
    row = {"test": test, "setting": setting, "units": units, key: a}
    for k, ref in refs.items():
        b = float(by_card[ref]) if ref in by_card else None
        row[k] = b
        row[f"ratio_over_{k}"] = round(a / b if more_is_better else b / a, 4) if b else None
    return row


def page_snapshots(slug: str) -> dict[int, str]:
    """Archived 200-status snapshot of every page of the article, from one CDX listing."""
    q = ("http://web.archive.org/cdx/search/cdx?url=phoronix.com/review/" + slug
         + "*&output=json&fl=timestamp,original&filter=statuscode:200&collapse=urlkey")
    try:
        listing = json.loads(get(q) or b"[]")[1:]
    except ValueError:
        listing = []
    pages = {}
    for ts, original in listing:
        m = re.fullmatch(r"https?://(?:www\.)?phoronix\.com/review/" + re.escape(slug) + r"(?:/(\d+))?/?", original)
        if m:
            pages.setdefault(int(m.group(1) or 1), f"http://web.archive.org/web/{ts}/{original}")
    return pages


def article(slug: str, card: str = RDNA3, refs: dict[str, str] = RDNA2, key: str = "rx7800xt") -> list[dict]:
    rows = []
    listed = page_snapshots(slug)
    for page in range(1, 13):
        url = f"https://www.phoronix.com/review/{slug}" + (f"/{page}" if page > 1 else "")
        snap = listed.get(page) or snapshot(url)
        if not snap:
            continue
        page_html = get(snap).decode("utf-8", "replace")
        charts = re.findall(r'src="([^"]+\.svgz?)"', page_html)
        # Older articles (2022) embed OpenBenchmarking charts through a script that writes
        # an SVG <object> pointing at the same embed.php with p=2.
        for emb in re.findall(r'src="([^"]*openbenchmarking\.org/embed\.php[^"]*)"', page_html):
            js = get(("https:" + emb) if emb.startswith("//") else urllib.parse.urljoin(snap, emb)).decode("utf-8", "replace")
            charts += re.findall(r'data="([^"]*embed\.php[^"]*p=2)"', js)
        for src in charts:
            src = html.unescape(src)
            chart_url = ("https:" + src) if src.startswith("//") else urllib.parse.urljoin(snap, src)
            raw = get(chart_url)
            try:
                text = gzip.decompress(raw).decode("utf-8", "replace")
            except OSError:
                text = raw.decode("utf-8", "replace")
            row = chart_rows(text, card, refs, key)
            if row:
                rows.append({"article": slug, "page": page, **row, "source": chart_url})
    return rows


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("slugs", nargs="+")
    ap.add_argument("--card", default=RDNA3, help="RDNA3 card label as the chart prints it")
    ap.add_argument("--key", default="rx7800xt", help="CSV column for the RDNA3 card")
    ap.add_argument("--ref", action="append", metavar="KEY=LABEL",
                    help="reference card (repeatable); default: RX 6800 / 6800 XT / 6900 XT")
    a = ap.parse_args(argv)
    refs = dict(r.split("=", 1) for r in a.ref) if a.ref else RDNA2
    out = csv.DictWriter(sys.stdout, fieldnames=["article", "page", "test", "setting", "units", a.key,
                                                 *[k for r in refs for k in (r, f"ratio_over_{r}")],
                                                 "source"])
    out.writeheader()
    for slug in a.slugs:
        for row in article(slug, a.card, refs, a.key):
            out.writerow(row)
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
