#!/usr/bin/env python3
"""Reproduce the qf01 historical-versus-replay compute multiset check."""

import hashlib
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "control": "control/20261103-080756_control_qf01-repeat-full/isa/control_repeat_full",
    "cyberpunk2077": "cyberpunk2077/20261103-080902_cyberpunk2077_qf01-repeat-archive/isa/cyberpunk_repeat_archive",
    "eldenring": "eldenring/20261103-081021_eldenring_qf01-repeat-full/isa/eldenring_repeat_full",
}

for title, directory in CASES.items():
    historical = ROOT / "data" / "analysis" / "isa_structure" / f"{title}.n1000.csv"
    replay = ROOT / "data" / "sessions" / directory
    paths = [historical, replay / "legacy.csv", replay / "repeat_aware.csv"]
    a, b, c = [pd.read_csv(path).query("stage == 'compute'") for path in paths]
    if len(b) != len(c):
        raise SystemExit(f"{title}: replay row counts differ")
    old_pairs = Counter(zip(a.instructions, a.smem_loads, strict=True))
    replay_pairs = Counter(zip(b.instructions, b.smem_loads, strict=True))
    shared = sum((old_pairs & replay_pairs).values())
    changed = int((b.instructions.to_numpy() != c.instructions.to_numpy()).sum())
    hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
    print(f"{title}: historical={len(a)} replay={len(b)} shared_pairs={shared} changed={changed} "
          f"legacy_median={b.smem_loads_p100.median():.6f} corrected_median={c.smem_loads_p100.median():.6f} "
          f"sha256={','.join(hashes)}")
