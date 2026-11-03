#!/usr/bin/env python3
"""RDNA2 -> RDNA3 labels from ComputerBase GPU and game-benchmark articles.

    python3 scripts/computerbase_uplift_labels.py <article-url> [<article-url> ...] > labels.csv

Why (2026-10-10, docs/findings/uplift-dissection/LEDGER.md UD-001): ComputerBase
publishes every bar chart as HTML with the exact value in a `data-value`
attribute, so nothing is transcribed by hand. Game-benchmark articles cover
titles that GPU reviews skip (Helldivers 2, for example).

For each chart (title, metric group) that lists the Radeon RX 7800 XT and at least
one RDNA2 reference, one row is written with the values of the RX 7800 XT, RX 6800,
RX 6800 XT and RX 6900 XT (blank when absent) and the ratios RX 7800 XT /
reference. The same-configuration pair is RX 7800 XT vs RX 6800 (60 CU each). FPS
groups are "more is better"; groups whose header names frame times are skipped.
"""

from __future__ import annotations

import argparse
import csv
import html
import re
import sys
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (tcc-research/1.0; thesis data collection)"}
RDNA3 = "AMD Radeon RX 7800 XT"
RDNA2 = {"rx6800": "AMD Radeon RX 6800", "rx6800xt": "AMD Radeon RX 6800 XT",
         "rx6900xt": "AMD Radeon RX 6900 XT"}


def text(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))).strip()


def charts(page: str):
    """Yield (chart title, group header, {card: value}) for every chart group."""
    for chart in re.split(r'<div class="chart chart--', page)[1:]:
        title = re.search(r'data-title="([^"]*)"', chart)
        for group in re.split(r'<li class="chart__group">', chart)[1:]:
            header = re.search(r'chart__group-header">(.*?)</div>', group, flags=re.S)
            rows = re.findall(r'chart__item">(.*?)</div>.*?data-value="([-\d.]+)"', group, flags=re.S)
            yield (html.unescape(title.group(1)) if title else "", text(header.group(1)) if header else "",
                   {text(card): float(v) for card, v in rows})


def article(url: str, card: str = RDNA3, refs: dict[str, str] = RDNA2, key: str = "rx7800xt") -> list[dict]:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        page = r.read().decode("utf-8", "replace")
    out = []
    for title, header, values in charts(page):
        if card not in values or not any(c in values for c in refs.values()):
            continue
        if "frametime" in header.lower().replace(" ", "") or "ms" in header.lower().split():
            continue
        row = {"source": url, "chart": title, "metric": header, key: values[card]}
        for k, ref in refs.items():
            b = values.get(ref)
            row[k] = b
            row[f"ratio_over_{k}"] = round(values[card] / b, 4) if b else None
        out.append(row)
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--card", default=RDNA3, help="RDNA3 card label as the chart prints it")
    ap.add_argument("--key", default="rx7800xt", help="CSV column for the RDNA3 card")
    ap.add_argument("--ref", action="append", metavar="KEY=LABEL",
                    help="reference card (repeatable); default: RX 6800 / 6800 XT / 6900 XT")
    a = ap.parse_args(argv)
    refs = dict(r.split("=", 1) for r in a.ref) if a.ref else RDNA2
    out = csv.DictWriter(sys.stdout, fieldnames=["source", "chart", "metric", a.key,
                                                 *[k for r in refs for k in (r, f"ratio_over_{r}")]])
    out.writeheader()
    for url in a.urls:
        out.writerows(article(url, a.card, refs, a.key))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
