#!/usr/bin/env python3
"""Tool validation for replay counters (join tooling T4; docs/plans/JOIN_TOOLING_PLAN.md).

Exploratory GPU runs (clock `auto`, perf Mesa ICD); each check writes
`data/counters_validation/<UTC>_<check>.json`.

  micro      the mechanisms runner under VK_LAYER_TCC_drawtime in counter mode, every one-pass group,
             on three kernels of known behaviour (960 workgroups): MB-013a's random line per lane over
             a 256 MiB probe (DRAM-bound), MB-061-vmem's 1 KiB working set (L0-resident) and an FP32
             chain (no memory). Pass: DRAM kernel L0 hit < 50% and VRAM reads > 10x the L0 kernel's;
             L0 kernel L0 hit > 90%; FP32 chain VRAM reads within 10% of its input (61,440 x 16 B). Writes the counter
             inventory (names, units, groups, which counters ever read non-zero).
  spm        RGP SPM alignment on one capture: attributed + unattributed sums equal the capture
             totals for every additive series (exact partition).
  replay     two counter-mode replays (groups 0 and 1, same frames) join on identical row keys, and
             the draw-scope pair gives a per-pipeline counter table.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from analysis import replay_counters, rgp  # noqa: E402
from launcher import drawlayer  # noqa: E402

OUT = REPO / "data" / "counters_validation"


def save(check: str, result: dict) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = OUT / f"{stamp}_{check}.json"
    n = 1
    while path.exists():
        n += 1
        path = OUT / f"{stamp}_{check}_{n}.json"
    path.write_text(json.dumps({"check": check, **result}, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"{check}: {'PASS' if result.get('passed', True) else 'FAIL'} -> {path}")
    return path


def perf_icd() -> str:
    found = sorted((REPO / "build/install_perf/share/vulkan/icd.d").glob("radeon_icd.*.json"))
    if not found:
        raise SystemExit("needs the perf Mesa build (scripts/build_mesa_perf.sh)")
    return str(found[0])


def runner() -> Path:
    found = sorted((REPO / "data/microbench/mechanisms/build").glob("*/tcc-mechanisms"))
    if not found:
        raise SystemExit("needs a mechanisms runner build")
    return found[-1]


def spv(pattern: str) -> Path:
    found = sorted((REPO / "data/microbench/mechanisms/spv").glob(pattern), key=os.path.getmtime)
    if not found:
        raise SystemExit(f"no SPIR-V {pattern} (build it with the ladder's static audit)")
    return found[-1]


def run_counted(kernel: Path, group: int, out: Path, args: list[str]) -> dict:
    env = {**os.environ, "VK_ICD_FILENAMES": perf_icd(), **drawlayer.env(out / "layer", "overlap", counters=group)}
    argv = [str(runner()), "--spv", str(kernel), "--out", str(out / "res.json"), "--mode", "time", "--warmup", "1",
            "--repetitions", "2", *args]
    r = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise SystemExit(f"runner failed ({kernel.name}, group {group}): {r.stderr[-1500:]}")
    g = replay_counters.load_group(out / "layer")
    last = g["rows"][max(g["rows"])]                    # the last timed repetition
    return {"meta": g["meta"], "names": g["names"], "values": last["values"], "rows": len(g["rows"])}


def check_micro(_args) -> bool:
    kernels = {
        "dram_random": (spv("kernel_occupancy-*/bound1_lds_bytes0_wset_log224.spv"),
                        ["--count", "61440", "--iterations", "64", "--memory", "vram", "--probe-bytes", str(16 << 24)]),
        "l0_resident": (spv("kernel_latency_ext-*/depth16_op85.spv"),
                        ["--count", "61440", "--iterations", "64", "--memory", "vram", "--probe-bytes", str(16 << 10)]),
        "fp32_chain": (spv("kernel_latency-*/depth64_op0.spv"), ["--count", "61440", "--iterations", "64"]),
    }
    values: dict[str, dict] = {}
    inventory = None
    with tempfile.TemporaryDirectory() as tmp:
        for name, (kernel, args) in kernels.items():
            first = run_counted(kernel, 0, Path(tmp) / f"{name}_g0", args)
            inventory = inventory or first["meta"]
            merged = dict(first["values"])
            for g in range(1, len(first["meta"]["groups"])):
                merged.update(run_counted(kernel, g, Path(tmp) / f"{name}_g{g}", args)["values"])
            values[name] = merged
            print(f"  {name}: L0 hit {merged.get('L0 cache hit ratio')}, L2 hit {merged.get('L2 cache hit ratio')}, "
                  f"VRAM read {merged.get('VRAM read size')}, GPU active {merged.get('GPU active cycles')}")
    d, l0, fp = values["dram_random"], values["l0_resident"], values["fp32_chain"]
    checks = {
        "dram_l0_hit_below_50": (d.get("L0 cache hit ratio") or 0) < 50,
        "dram_vram_read_10x_l0": (d.get("VRAM read size") or 0) > 10 * max(1, l0.get("VRAM read size") or 0),
        "l0_resident_l0_hit_above_90": (l0.get("L0 cache hit ratio") or 0) > 90,
        # the FP32 chain reads only its input: 61,440 x 16 B (10% slack)
        "fp32_vram_read_is_input_only": (fp.get("VRAM read size") or 0) <= 1.1 * 61440 * 16,
    }
    names = {c["name"]: c for c in inventory["counters"]}
    functional = {n: any((v.get(n) or 0) != 0 for v in values.values()) for n in names}
    passed = all(checks.values())
    save("micro", {"passed": passed, "checks": checks, "values": values,
                   "inventory": {"counters": inventory["counters"], "groups": inventory["groups"],
                                 "functional": functional,
                                 "note": "SQ counters (waves, instructions, VALU/SALU busy) read 0 on gfx1101: RADV programs "
                                         "SQ with GFX10 selects (radv_perfcounter.c); GFX11 counts in SQ_WGP"}})
    print(f"  functional: {[n for n, ok in functional.items() if ok]}")
    return passed


def check_spm(args) -> bool:
    data = rgp.read(Path(args.rgp))
    s = replay_counters.spm_by_submission(data)
    exact = all(abs(s["attributed_sums"][n] + s["unattributed_sums"].get(n, 0.0) - s["totals"][n])
                <= 1e-9 * max(1.0, abs(s["totals"][n])) for n in s["totals"])
    share = {n: (s["attributed_sums"][n] / s["totals"][n] if s["totals"][n] else None) for n in s["additive"]}
    save("spm", {"passed": exact and len(s["executions"]) > 0, "rgp": args.rgp, "executions": len(s["executions"]),
                 "samples": s["samples"], "unattributed_samples": s["unattributed_samples"],
                 "attributed_share_of_additive": share,
                 "criteria": "attributed + unattributed = capture total for every series; at least one execution"})
    print(f"  {len(s['executions'])} executions, {s['samples']} samples ({s['unattributed_samples']} outside executions); "
          f"attributed share of additive series: {share}")
    return exact


def check_replay(args) -> bool:
    base = Path(args.session_root) / "captures" / "replay"
    cb = [replay_counters.load_group(base / x / "drawtime") for x in args.cb.split(",")]
    joined_cb = replay_counters.join_groups(cb)
    draw = [replay_counters.load_group(base / x / "drawtime") for x in args.draw.split(",")]
    joined_draw = replay_counters.join_groups(draw)
    pipes = {}
    for line in open(base / args.draw.split(",")[0] / "drawtime" / "pipelines.jsonl", encoding="utf-8"):
        r = json.loads(line)
        pipes[r["id"]] = r
    table = replay_counters.per_pipeline(joined_draw, pipes)
    ok_rows = sum(1 for r in joined_draw["rows"].values() if r["ok"]) / max(1, len(joined_draw["rows"]))
    out = base / args.draw.split(",")[0] / "drawtime" / "counters_pipelines.json"
    out.write_text(json.dumps(table, indent=1) + "\n", encoding="utf-8")
    passed = len(joined_cb["rows"]) > 0 and len(table) > 0 and ok_rows >= 0.9
    save("replay", {"passed": passed, "cb_labels": args.cb, "draw_labels": args.draw,
                    "cb_rows_joined": len(joined_cb["rows"]), "draw_rows_joined": len(joined_draw["rows"]),
                    "draw_rows_ok": ok_rows, "pipelines": len(table), "table": str(out), "top": table[:10],
                    "criteria": "both group pairs join on identical keys (deterministic replay); >= 90% of draw rows read; "
                                "a per-pipeline table"})
    print(f"  cb rows {len(joined_cb['rows'])}, draw rows {len(joined_draw['rows'])} ({ok_rows:.0%} ok), "
          f"{len(table)} pipelines -> {out}")
    return passed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="check", required=True)
    sub.add_parser("micro").set_defaults(func=check_micro)
    p = sub.add_parser("spm")
    p.add_argument("--rgp", required=True)
    p.set_defaults(func=check_spm)
    p = sub.add_parser("replay")
    p.add_argument("--session-root", required=True)
    p.add_argument("--cb", required=True, help="comma-separated labels: command-buffer scope, one per group")
    p.add_argument("--draw", required=True, help="comma-separated labels: draw scope, one per group")
    p.set_defaults(func=check_replay)
    args = ap.parse_args()
    return 0 if args.func(args) else 1


if __name__ == "__main__":
    sys.exit(main())
