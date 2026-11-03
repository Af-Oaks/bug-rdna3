#!/usr/bin/env python3
"""Reproduce MB-051 loop gates and whole-listing scalar-load densities."""

import hashlib
from pathlib import Path

from analysis.isa_structure import features
from microbench.mechanisms.explore import definition, work_loop_audit, work_loop_gate_for_value

ROOT = Path(__file__).resolve().parents[1]
ladder = definition()["ladders"]["MB-051"]
for value in ladder["values"]:
    for profile in ladder["profiles"]:
        path = (ROOT / "data" / "microbench" / "mechanisms" / "runs" /
                f"mb051_static01_static_v{value}_{profile}" / "result.json.ir2.txt")
        raw = path.read_bytes()
        assembly = raw.decode("utf-8").rstrip("\x00")
        gate = work_loop_audit(assembly, work_loop_gate_for_value("MB-051", ladder, value))
        if not gate["passed"]:
            raise SystemExit(f"{path}: gate failed: {gate}")
        info = features(assembly.splitlines())
        density = 100 * info["smem_loads"] / info["instructions"]
        print(f"{value} {profile}: loop={gate['loop_label']} {gate['counts']}; "
              f"whole={info['smem_loads']}/{info['instructions']} ({density:.3f}/100); "
              f"sha256={hashlib.sha256(raw).hexdigest()}")
