"""Join tooling T3: MB-062/MB-063 analysis on synthetic quiet-run rows of known cycles (no GPU)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("analyze_throughput", ROOT / "scripts/analyze_throughput.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

MHZ = 2000.0


def write_unit(root: Path, label: str, unit: str, rows_by_run: dict[str, list[dict]]) -> None:
    for run, rows in rows_by_run.items():
        d = root / label / unit / run
        d.mkdir(parents=True)
        (d / "step00.json").write_text(json.dumps({"rows": rows}))


def ns_for(cycles: float) -> float:
    return cycles * 1000.0 / MHZ


def test_throughput_lat_and_full(tmp_path):
    lad = {"variable": "CHAINS", "values": [1, 2, 4], "fixed": {"OP": 0, "DEPTH": 16}, "profiles": ["stock", "stock-wave32"],
           "cases": ["lat", "full"], "work_loop_gate": {"operations": {"chain": {"count_by_value": {"1": 16, "2": 32, "4": 64}}}}}
    lat = {"count": 64, "iterations": 100}
    # lat: workgroup cycles per instruction 5, 2.5, 1.25 (latency 5, issue-bound at 4 chains)
    want = {1: 5.0, 2: 2.5, 4: 1.25}
    rows = {f"r{i}": [{"slot": s, "value": v, "busy_mhz": MHZ,
                       "gpu_ns_per_dispatch": ns_for(want[v] * lad["work_loop_gate"]["operations"]["chain"]["count_by_value"][str(v)] * 100)}
                      for s in lad["profiles"] for v in lad["values"]] for i in range(10)}
    write_unit(tmp_path, "L", "MB-062-x.lat", rows)
    r = at.analyse_unit(tmp_path / "L" / "MB-062-x.lat", lad, "lat", lat)
    for slot in lad["profiles"]:
        assert {v: round(s["cycles"], 9) for v, s in r[slot]["series"].items()} == want
        # per pass: 80, 80, 80 cycles -> marginal (80 - 80) / (2 x 16) = 0: issue-bound beyond 1 chain here
        assert r[slot]["ch1_cycles_incl_overhead"] == 5.0 and r[slot]["issue_cycles"] == 0.0
    # full: SIMD cycles per wave-instruction = cycles x SIMDS / (waves x G x it); waves = count / wave
    full = {"count": 61440, "iterations": 10}
    rows = {f"r{i}": [{"slot": s, "value": v, "busy_mhz": MHZ,
                       "gpu_ns_per_dispatch": ns_for(1.0 * (61440 / at.wave_size(s)) * 16 * v * 10 / at.SIMDS)}
                      for s in lad["profiles"] for v in lad["values"]] for i in range(10)}
    write_unit(tmp_path, "L", "MB-062-x.full", rows)
    r = at.analyse_unit(tmp_path / "L" / "MB-062-x.full", lad, "full", full)
    assert all(abs(s["cycles"] - 1.0) < 1e-9 for e in r.values() for s in e["series"].values())


def test_hiding_curve_and_lds_occupancy(tmp_path):
    lad = {"variable": "LDS_BYTES", "values": [32768, 8192, 0], "fixed": {"OP": 3, "DEPTH": 16}, "profiles": ["stock"],
           "cases": ["hide"], "work_loop_gate": {"operations": {"chain": {"count_by_value": {"32768": 16, "8192": 16, "0": 16}}}}}
    case = {"count": 61440, "iterations": 64}
    per_step = {32768: 88.0, 8192: 22.0, 0: 11.0}
    waves = 61440 / 64
    rows = {f"r{i}": [{"slot": "stock", "value": v, "steady_mhz": MHZ,
                       "gpu_ns_per_dispatch": ns_for(per_step[v] * waves * 16 * 64 / at.SIMDS)}
                      for v in lad["values"]] for i in range(10)}
    write_unit(tmp_path, "H", "MB-063-x.hide", rows)
    r = at.analyse_unit(tmp_path / "H" / "MB-063-x.hide", lad, "hide", case)["stock"]["series"]
    assert abs(r[32768]["cycles"] - 88.0) < 1e-9 and abs(r[0]["cycles"] - 11.0) < 1e-9
    assert r[32768]["waves_per_simd_lds"] == 1.0 and r[8192]["waves_per_simd_lds"] == 4.0
    assert r[0]["waves_per_simd_lds"] is None
    assert abs(r[8192]["hidden"] - 0.75) < 1e-12 and r[32768]["hidden"] == 0.0


def test_lds_occupancy_formula():
    assert at.lds_waves_per_simd(32768, 64) == 1.0      # 4 workgroups per WGP, 4 SIMDs
    assert at.lds_waves_per_simd(32768, 32) == 2.0      # two wave32 per workgroup
    assert at.lds_waves_per_simd(2048, 64) == 16.0      # 64 workgroups: capped at 16
    assert at.lds_waves_per_simd(0, 64) is None
