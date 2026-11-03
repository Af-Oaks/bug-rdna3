#!/usr/bin/env python3
"""Describe sampled compute SMEM density for the qf01 title contrast."""

import csv
import hashlib
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLES = ("cyberpunk2077", "control", "metro-ee", "eldenring", "sottr", "guardians-galaxy")

for title in TITLES:
    path = ROOT / "data" / "analysis" / "isa_structure" / f"{title}.n1000.csv"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with path.open(newline="", encoding="utf-8") as stream:
        values = [float(row["smem_loads_p100"]) for row in csv.DictReader(stream) if row["stage"] == "compute"]
    print(f"{title}: compute n={len(values)}, median SMEM loads/100={statistics.median(values):.3f}, "
          f"sha256={digest}")
