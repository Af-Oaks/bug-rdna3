#!/usr/bin/env python3
"""Audit the recorded MB-050 static listings; does not qualify timing."""

import hashlib
from pathlib import Path

from analysis.isa_structure import features
from microbench.mechanisms.explore import expand_repetitions, work_loop_audit

ROOT = Path(__file__).resolve().parents[1]

for value in (1, 2, 4, 8):
    for profile in ("stock", "stock-wave32"):
        path = (ROOT / "data" / "microbench" / "mechanisms" / "runs" /
                f"mb050_static01_static_v{value}_{profile}" / "result.json.ir2.txt")
        raw = path.read_bytes()
        assembly = raw.decode("utf-8").rstrip("\x00")
        gate = {"operations": {
            "adds": {"count": 64 + 2 * value, "opcodes": {r"^v_(?:dual_)?add_f32(?:_e\d+)?$": 1}},
            "probe_loads": {"count": value, "opcodes": {r"^s_buffer_load_b64$": 1}},
        }}
        loop = work_loop_audit(assembly, gate)
        if not loop["passed"]:
            raise SystemExit(f"{path}: loop audit failed: {loop}")
        # Reproduce the pre-fix corpus parser, which ignored repeat markers.
        features_unexpanded = features([line for line in assembly.splitlines()
                                        if not line.strip().startswith("(then repeated")])
        features_expanded = features(expand_repetitions(assembly).splitlines())
        print(f"{value} {profile}: loop={loop['loop_label']} {loop['counts']}; "
              f"whole raw={features_unexpanded['smem_loads']}/{features_unexpanded['instructions']} "
              f"expanded={features_expanded['smem_loads']}/{features_expanded['instructions']}; "
              f"sha256={hashlib.sha256(raw).hexdigest()}")
