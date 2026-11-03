"""Cache behavior read from time: a working-set sweep with telemetry.

    tcc microbench fp32-vopd --session <id> --mode cache-sweep --label <fresh>

Why (2026-10-25): the user asked for cache-hit rates next to clock and
utilization. On gfx1101 none of RADV's cache-hit counters passes a known-answer
test (MB-007, `explore.counter_check`), so the hierarchy is measured the
classic way instead. kernel_wset.comp chases dependent loads through a
zero-filled probe buffer of 4 KB to 512 MB in VRAM:

* with 8 waves (one per SIMD at most) the time per iteration is the load
  latency of the level holding the working set;
* with 1,920 waves it is that level's throughput for random 16-byte loads.

A level shows as a plateau, and a transition as a step where the working set
outgrows a capacity. Every repetition carries the telemetry of its window,
including the memory controller's activity (UMC %), which rises only when
loads reach DRAM, so it is an independent sign of the misses. The capacities
in LEVELS are AMD's published Navi 32 figures, used only to label bands; the
steps in the measurement are what confirm or contradict them.

Outputs are still checked by the unchanged oracle (the probe adds +0.0).
Exploratory: clocks are not pinned; cycles are time x the sampled clock.
"""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

from core import gputelemetry, provenance, util
from core.session import Session

from . import explore, run
from .run import Fp32VopdError

HERE = Path(__file__).resolve().parent
PROFILE = "stock-wave32"
SIZES_LOG2 = tuple(range(8, 26))          # vec4 elements: 4 KB .. 512 MB
CASES = {"latency": {"count": 256, "iterations": 4096},
         "throughput": {"count": 61440, "iterations": 256}}
BLOCKS, WARMUP, REPETITIONS = 3, 2, 5
# AMD's published Navi 32 capacities (RX 7800 XT): 32 KB vector L0 per CU, 256 KB
# GL1 per shader array, 4 MB L2, 64 MB Infinity Cache (MALL). Labels only.
LEVELS = ((32 << 10, "L0"), (256 << 10, "GL1"), (4 << 20, "L2"), (64 << 20, "MALL"))
LINE_BYTES = 128                          # RDNA3 L2/MALL line; one DRAM fill per miss


def on_chip_hit_fraction(umc_activity: float | None, giga_loads_per_s: float | None) -> float | None:
    """1 - DRAM line fills per load, the fills estimated from UMC activity.

    A load that misses every on-chip level costs one LINE_BYTES fill from DRAM;
    UMC activity x DRAM_PEAK_BYTES_PER_S estimates the bytes filled per second.
    Approximate: the scale is the published peak and background traffic counts.
    """
    if umc_activity is None or not giga_loads_per_s:
        return None
    fills = umc_activity / 100 * explore.DRAM_PEAK_BYTES_PER_S / LINE_BYTES
    return max(0.0, 1.0 - fills / (giga_loads_per_s * 1e9))


def level_for(nbytes: int) -> str:
    """The smallest published level whose capacity holds the working set."""
    return next((name for cap, name in LEVELS if nbytes <= cap), "VRAM")


def wset_spv(session: Session, log2: int) -> Path:
    if log2 not in SIZES_LOG2:
        raise Fp32VopdError(f"working-set log2 must be in {SIZES_LOG2[0]}..{SIZES_LOG2[-1]}")
    source = HERE / "kernel_wset.comp"
    digest = provenance.sha256_file(source)
    directory = run.artifacts_root() / "explore" / "spv" / ("wset-" + digest[:16])
    spv, record = directory / f"w{log2}.spv", directory / f"w{log2}.json"
    if spv.is_file() and record.is_file():
        if json.loads(record.read_text(encoding="utf-8")).get("spv_sha256") != provenance.sha256_file(spv):
            raise Fp32VopdError(f"working-set shader changed on disk: {spv}")
        return spv
    directory.mkdir(parents=True, exist_ok=True)
    for i, argv in enumerate((["glslangValidator", "-V", f"-DWSET_LOG2={log2}", str(source), "-o", str(spv)],
                              ["spirv-val", str(spv)])):
        if provenance.run_recorded(session, f"fp32_vopd_wset_w{log2}_{i}", argv, timeout=120).returncode:
            raise Fp32VopdError(f"building the working-set shader failed at {argv[0]}")
    util.write_json(record, {"source": str(source), "source_sha256": digest, "wset_log2": log2,
                             "spv_sha256": provenance.sha256_file(spv)})
    return spv


HW_HITS = ("L0 cache hit ratio", "L1 cache hit ratio", "L2 cache hit ratio")


def summarize(rows: list[dict], hw: dict[tuple[str, int], dict] | None = None) -> list[dict]:
    """Per case and working set: medians, the step from the previous size, and the band label.

    `hw` holds one hardware counter pass per (case, log2): the L0/L1/L2 hit ratios,
    which pass their within-dispatch known-answer check (explore._CACHE_CHECKS).
    """
    out = []
    for case in CASES:
        previous = None
        for log2 in SIZES_LOG2:
            mine = [r for r in rows if r["case"] == case and r["wset_log2"] == log2]
            if not mine:
                continue
            def med(key: str, rs: list[dict] = mine) -> float | None:
                vals = [r[key] for r in rs if r.get(key) is not None]
                return statistics.median(vals) if vals else None
            ns, cyc = med("ns_per_iteration"), med("cycles_per_iteration")
            nbytes = 16 << log2
            row = {"case": case, "wset_bytes": nbytes, "published_level": level_for(nbytes),
                   "ns_per_iteration": ns, "cycles_per_iteration": cyc,
                   "giga_loads_per_s": med("giga_loads_per_s"), "steady_mhz": med("steady_mhz"),
                   "gfx_activity": med("gfx_activity_mean"), "umc_activity": med("umc_activity_mean"),
                   "power_w": med("power_mean_w"),
                   "on_chip_hit_fraction": on_chip_hit_fraction(med("umc_activity_mean"),
                                                                med("giga_loads_per_s")),
                   "capacity_model_hit": min(1.0, (64 << 20) / nbytes),
                   **{f"hw {k}": (hw or {}).get((case, log2), {}).get(k) for k in HW_HITS},
                   "step_vs_previous": (cyc / previous) if cyc and previous else None}
            out.append(row)
            previous = cyc
    return out


def _timed(session: Session, label: str, case: str, log2: int, block: int, batch: int,
           spv: Path, sampler: gputelemetry.Sampler) -> list[dict]:
    c = CASES[case]
    data = run.dispatch(session, PROFILE, f"{label}_b{block}_{case}_w{log2}", c["count"], c["iterations"],
                        mode="time", warmup=WARMUP, repetitions=REPETITIONS, batch=batch, spv=spv,
                        memory="vram", probe_bytes=16 << log2)
    rows = []
    for r, (ns, (start, end)) in enumerate(zip(data["reps_ns"], data["reps_host_ns"], strict=True)):
        tel = gputelemetry.window(sampler.samples, int(start), int(end))
        per_dispatch = float(ns) / batch
        steady = tel.get("steady_mhz")
        rows.append({"block": block, "case": case, "wset_log2": log2, "wset_bytes": 16 << log2,
                     "rep": r, "batch": batch, "gpu_ns_per_dispatch": per_dispatch,
                     "ns_per_iteration": per_dispatch / c["iterations"],
                     "cycles_per_iteration": per_dispatch / c["iterations"] * steady * 1e-3 if steady else None,
                     "giga_loads_per_s": c["count"] * c["iterations"] / per_dispatch,
                     "host_window_ns": int(end) - int(start), "telemetry_samples": tel["n"],
                     **{k: tel.get(k) for k in ("steady_mhz", "effective_mhz", "clock_cv", "gfx_activity_mean",
                                                "umc_activity_mean", "uclk_mean_mhz", "power_mean_w",
                                                "hotspot_max_c", "throttle_bits")}})
    return rows


def sweep(session: Session, label: str, sizes: list[int] | None = None) -> dict:
    sizes = list(sizes or SIZES_LOG2)
    out_dir = run.artifacts_root() / "explore" / label
    if out_dir.exists():
        raise Fp32VopdError(f"refusing to reuse {out_dir}")
    spec = explore.definition()
    environment = explore._environment(spec)
    out_dir.mkdir(parents=True)
    spvs = {log2: wset_spv(session, log2) for log2 in sizes}
    rows: list[dict] = []
    batches: dict[str, int] = {}
    hw: dict[tuple[str, int], dict] = {}
    icd = explore.perf_icd()
    with run.exploratory_timing(), gputelemetry.Sampler(out_dir / "telemetry.csv") as sampler:
        for case, c in CASES.items():
            for log2 in sizes:
                # One probe per size: a repetition should last about 100 ms.
                probe = run.dispatch(session, PROFILE, f"{label}_sizing_{case}_w{log2}", c["count"],
                                     c["iterations"], mode="time", warmup=WARMUP, repetitions=2, batch=1,
                                     spv=spvs[log2], memory="vram", probe_bytes=16 << log2)
                per = statistics.median(probe["reps_ns"])
                batches[f"{case}_w{log2}"] = max(1, min(4096, round(explore.TARGET_REP_NS / per)))
                if icd:
                    data = run.dispatch(session, PROFILE, f"{label}_counters_{case}_w{log2}", c["count"],
                                        c["iterations"], mode="counters", warmup=1, repetitions=1,
                                        spv=spvs[log2], memory="vram", probe_bytes=16 << log2, icd=icd)
                    hw[(case, log2)] = {x["name"]: x["value"] for x in data["counters"]}
        for block in range(BLOCKS):
            # Rotate the size order per block so clock drift cannot follow size.
            order = sizes[block % len(sizes):] + sizes[:block % len(sizes)]
            for case in CASES:
                for log2 in order:
                    rows.extend(_timed(session, label, case, log2, block, batches[f"{case}_w{log2}"],
                                       spvs[log2], sampler))
    summary = summarize(rows, hw)
    for name, table in (("reps.csv", rows), ("summary.csv", summary)):
        with (out_dir / name).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
    result = {"kind": "fp32_vopd_cache_sweep", "label": label, "profile": PROFILE,
              "claim_level": spec["claim_level"], "cases": CASES, "sizes_log2": sizes,
              "batches": batches, "levels_published": [[cap, name] for cap, name in LEVELS],
              "environment": environment, "source_identity": run.source_identity(),
              "shader_sha256": provenance.sha256_file(HERE / "kernel_wset.comp"),
              # Batches differ per size, so each row carries its whole batch here.
              "totals": explore.totals([{**r, "case": "all", "cycles_est_per_dispatch": None,
                                         "gpu_ns_per_dispatch": r["gpu_ns_per_dispatch"] * r["batch"]}
                                        for r in rows], {"all": 1}),
              "telemetry": {"samples": len(sampler.samples), "errors": sampler.errors[:20]},
              "summary": summary, "out_dir": str(out_dir)}
    util.write_json(out_dir / "sweep.json", result)
    for f in sorted(out_dir.iterdir()):
        session.record_artifact(f, kind="fp32_vopd_cache_sweep", producer="microbench.fp32_vopd.cache_sweep")
    return result


def format_summary(result: dict) -> str:
    lines = [result["claim_level"],
             f"{'case':10} {'working set':>12} {'band':>5} {'ns/iter':>8} {'cycles':>7} {'step':>5} "
             f"{'Gload/s':>8} {'MHz':>5} {'act%':>4} {'UMC%':>5} {'hit%':>5} {'W':>4} "
             f"{'hwL0%':>6} {'hwL1%':>6} {'hwL2%':>6}"]
    for s in result["summary"]:
        size = s["wset_bytes"]
        human = f"{size >> 20} MB" if size >= 1 << 20 else f"{size >> 10} KB"
        step = f"{s['step_vs_previous']:.2f}" if s["step_vs_previous"] else "-"
        lines.append(f"{s['case']:10} {human:>12} {s['published_level']:>5} {s['ns_per_iteration']:>8.1f} "
                     f"{s['cycles_per_iteration'] or 0:>7.0f} {step:>5} {s['giga_loads_per_s']:>8.2f} "
                     f"{s['steady_mhz'] or 0:>5.0f} {s['gfx_activity'] or 0:>4.0f} "
                     f"{s['umc_activity'] or 0:>5.1f} "
                     f"{100 * s['on_chip_hit_fraction'] if s['on_chip_hit_fraction'] is not None else 0:>5.1f} "
                     f"{s['power_w'] or 0:>4.0f} "
                     + " ".join(f"{s['hw ' + k]:>6.1f}" if s.get("hw " + k) is not None else f"{'-':>6}"
                                for k in HW_HITS))
    lines.append(f"artifacts: {result['out_dir']}")
    return "\n".join(lines)
