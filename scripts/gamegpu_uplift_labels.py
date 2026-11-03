#!/usr/bin/env python3
"""RDNA2 -> RDNA3 labels from GameGPU per-game GPU tests.

    python3 scripts/gamegpu_uplift_labels.py <article-url> [<article-url> ...] > labels.csv

Why (2026-10-10, docs/findings/uplift-dissection/LEDGER.md UD-001): GameGPU tests
niche and new titles that the large outlets skip, with 30-60 cards per game. The
article page draws its charts from the site's own JSON endpoint
(`index.php?option=com_ajax&plugin=hardwarecharts`, the request the page's
script makes); this reads the same data, so values are exact, not transcribed.

For each article and quality preset, one row per resolution where the native
(no upscaler suffix) Radeon RX 7800 XT and at least one native RDNA2 reference
(RX 6800, RX 6800 XT, RX 6900 XT) were tested: average and minimum FPS of each
card and the ratios RX 7800 XT / reference (average FPS; the site's "maxFps"
field is the average). Requests are spaced by one second.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0"}
ENDPOINT = "https://gamegpu.com/index.php?option=com_ajax&plugin=hardwarecharts&group=content&format=json"
RDNA3 = "Radeon RX 7800 XT 16 GB"
RDNA2 = {"rx6800": "Radeon RX 6800 16 GB", "rx6800xt": "Radeon RX 6800 XT 16 GB",
         "rx6900xt": "Radeon RX 6900 XT 16 GB"}


def fetch(url: str, data: dict | None = None) -> bytes:
    """GET (or POST form `data`) through curl: the site refuses Python's urllib client."""
    cmd = ["curl", "-sfL", "--max-time", "60", "-A", UA["User-Agent"], url]
    if data:
        cmd[1:1] = ["-X", "POST", "--data", urllib.parse.urlencode(data)]
    time.sleep(1.0)
    return subprocess.run(cmd, capture_output=True, check=True).stdout


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip()


def cached(raw_dir: Path | None, name: str, get) -> bytes:
    """Fetch through an on-disk cache: a re-run for another card pair makes no requests."""
    if raw_dir is None:
        return get()
    f = raw_dir / name
    if f.is_file():
        return f.read_bytes()
    data = get()
    f.write_bytes(data)
    return data


def article(url: str, card: str = RDNA3, refs: dict[str, str] = RDNA2, key: str = "rx7800xt",
            raw_dir: Path | None = None) -> list[dict]:
    slug = re.sub(r"[^A-Za-z0-9_.-]", "_", url.rstrip("/").rsplit("/", 1)[-1])
    page = cached(raw_dir, f"{slug}.html", lambda: fetch(url)).decode("utf-8", "replace")
    game = re.search(r"articleGameId\s*=\s*(\d+)", page)
    if not game:
        return []
    title = re.search(r'hwch-title_gpu"><strong>(.*?)</strong>', page)
    qualities = dict(re.findall(r"setActiveQuality\((\d+), 'gpu'\);updateGpuData\(undefined,\d+\);\">"
                                r"(?:<strong>)?([^<]*)", page))
    if not qualities:
        default = re.search(r"selectedQualityIdGpuTest\s*=\s*(\d+)", page)
        qualities = {default.group(1): ""} if default else {}
    rows = []
    for qid, qname in qualities.items():
        form = {"object": "gputest", "type": 1, "cpuid": 2, "gpuid": 2, "gameid": game.group(1), "qualityid": qid}
        data = json.loads(cached(raw_dir, f"{slug}.q{qid}.json", lambda f=form: fetch(ENDPOINT, f)) or b"{}")
        names = {g["id"]: norm(g["name"]) for g in data.get("gpuList", [])}
        res = {r["id"]: r["name"] for r in data.get("resList", [])}
        by = {}
        for t in data.get("testList", []):
            by.setdefault(t["resId"], {})[names.get(t["gpuId"], "")] = (t["maxFps"], t["minFps"])
        for rid, cards in by.items():
            if card not in cards or not any(c in cards for c in refs.values()):
                continue
            avg, mn = cards[card]
            row = {"source": url, "game": title.group(1) if title else "", "quality": qname,
                   "resolution": res.get(rid, rid), f"{key}_avg": avg, f"{key}_min": mn}
            for k, ref in refs.items():
                b = cards.get(ref)
                row[f"{k}_avg"] = b[0] if b else None
                row[f"ratio_over_{k}"] = round(avg / b[0], 4) if b and b[0] else None
            rows.append(row)
    return rows


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--card", default=RDNA3, help="RDNA3 card name as GameGPU lists it (native, no upscaler)")
    ap.add_argument("--key", default="rx7800xt", help="CSV column prefix for the RDNA3 card")
    ap.add_argument("--ref", action="append", metavar="KEY=NAME", help="reference card (repeatable)")
    ap.add_argument("--raw-dir", type=Path, help="cache of the raw page/JSON responses")
    a = ap.parse_args(argv)
    refs = dict(r.split("=", 1) for r in a.ref) if a.ref else RDNA2
    if a.raw_dir:
        a.raw_dir.mkdir(parents=True, exist_ok=True)
    out = csv.DictWriter(sys.stdout, fieldnames=["source", "game", "quality", "resolution", f"{a.key}_avg",
                                                 f"{a.key}_min",
                                                 *[k for r in refs for k in (f"{r}_avg", f"ratio_over_{r}")]])
    out.writeheader()
    for url in a.urls:
        try:
            out.writerows(article(url, a.card, refs, a.key, a.raw_dir))
        except (subprocess.CalledProcessError, ValueError) as e:   # one bad article must not end the sweep
            print(f"skipped {url}: {e}", file=sys.stderr)
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
