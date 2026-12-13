"""CPU tests for quiet-run battery definition and statistical aggregation."""

import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from microbench.mechanisms import (
    clock_twin,
    explore,
    fp32_chain_fault,
    quiet,
    realtime_calibration,
    run,
)


def test_battery_configuration():
    bat = quiet.battery()
    assert int(bat["runs_per_unit"]) >= 10
    assert len(bat["rotation"]) >= 2
    assert float(bat["step_budget_s"]) * len(bat["rotation"]) + 3 * len(bat["rotation"]) <= 84


def test_plan_records_requested_rotation(tmp_path, monkeypatch):
    monkeypatch.setattr(quiet, "root", lambda _label: tmp_path / "new")
    monkeypatch.setattr(quiet, "reference", lambda: {})
    monkeypatch.setattr(quiet, "_identity", lambda: {})
    monkeypatch.setattr(quiet.explore, "definition", lambda: {"cases": {"low": {}}})
    monkeypatch.setattr(quiet, "units", lambda _spec, _bat: [])
    monkeypatch.setattr(quiet.gpuenv, "preflight", lambda: SimpleNamespace(failed=[]))
    monkeypatch.setattr(quiet.run, "build", lambda _session: {})
    monkeypatch.setattr(quiet.run, "variant_spv", lambda *_a, **_k: tmp_path / "shader.spv")
    session = SimpleNamespace(session_id="fixture", record_artifact=lambda *_a, **_k: None)
    result = quiet.plan(session, "new", profile="both6", runs_per_unit=20)
    assert result["battery"]["rotation"] == ["both6", "both6"]
    assert result["battery"]["runs_per_unit"] == 20
    assert "both6" in result["battery"]["claim_level"] and "`max`" not in result["battery"]["claim_level"]


def test_units_filter_and_override():
    spec = explore.definition()
    bat = quiet.battery()
    units = quiet.units(spec, bat)
    ids = {u["id"] for u in units}
    # Blocked for substantive reasons remain excluded
    assert "MB-015b.full" not in ids
    assert "MB-034.full" not in ids
    # Overridden timing-protocol ladders are included
    assert "MB-039.full" in ids
    assert "MB-036.full" in ids
    assert "MB-037.fp16_full" in ids
    assert {"MB-050.full", "MB-050.low", "MB-051.full", "MB-051.low"} <= ids


def test_quiet_env_fails_closed_outside_quiet_run(monkeypatch):
    monkeypatch.delenv("TCC_QUIET_RUN", raising=False)
    monkeypatch.delenv("TCC_QUIET_DEADLINE_S", raising=False)
    with pytest.raises(run.MechanismsError, match="TCC_QUIET_RUN unset"):
        quiet.quiet_env()


def test_extended_twin_plan_requires_static_audit_and_recorded_fault(monkeypatch, tmp_path):
    ladder = explore.definition()['ladders']['MB-039e-s1']
    static = [{'value': v, 'profile': 'stock@64', 'assembly_file': f'asm{v}'} for v in (0, 8)]
    monkeypatch.setattr(run, 'variant_spv', lambda *_: tmp_path / 'fault.spv')
    monkeypatch.setattr(clock_twin, '_assembly', lambda path: path)
    monkeypatch.setattr(clock_twin, 'audit_extended_candidate', lambda *_: {'static_checks_passed': False})
    with pytest.raises(run.MechanismsError, match='static audit'):
        quiet._extended_twin_gate(None, 'test', ladder, static, ['stock@64'])
    monkeypatch.setattr(clock_twin, 'audit_extended_candidate', lambda *_: {'static_checks_passed': True})
    monkeypatch.setattr(run, 'dispatch', lambda *_a, **_k: {})
    with pytest.raises(run.MechanismsError, match='fault escaped'):
        quiet._extended_twin_gate(None, 'test', ladder, static, ['stock@64'])

    def reject(*_a, **_k):
        raise run.MechanismsError('recorded mismatch')

    monkeypatch.setattr(run, 'dispatch', reject)
    monkeypatch.setattr(fp32_chain_fault, 'verify_fault', lambda *_: {'mismatched_invocations': 64})
    result = quiet._extended_twin_gate(None, 'test', ladder, static, ['stock@64'])
    assert result['stock@64']['fault']['mismatched_invocations'] == 64


def test_step_captures_calibration_before_flush(tmp_path, monkeypatch):
    root = tmp_path / 'battery'
    root.mkdir()
    (root / 'plan.json').write_text('{}')
    unit = {'id': 'U', 'status': 'ok', 'ladder': 'L', 'case': 'C', 'values': [1],
            'realtime_calibration': {'spv': str(tmp_path / 'shader'), 'spv_sha256': 'spv', 'code_sha256': 'code'}}
    plan = {'units': [unit], 'battery': {'step_budget_s': 36, 'telemetry_interval_s': 0.01}}
    env = {'TCC_QUIET_RUN': 'run1', 'TCC_QUIET_RUN_DIR': '', 'TCC_QUIET_STEP': '0',
           'TCC_CLOCK_PROFILE': 'max', 'TCC_QUIET_DEADLINE_S': '60'}
    order = []
    monkeypatch.setattr(quiet, 'quiet_env', lambda: env)
    monkeypatch.setattr(quiet, 'root', lambda _: root)
    monkeypatch.setattr(quiet, 'load_plan', lambda _: plan)
    monkeypatch.setattr(quiet.explore, 'definition', lambda: {'ladders': {'L': {}}, 'cases': {'C': {}}})
    monkeypatch.setattr(run, 'build', lambda _: None)
    monkeypatch.setattr(run, 'exploratory_timing', nullcontext)
    monkeypatch.setattr(quiet, '_spvs', lambda *_: {})
    monkeypatch.setattr(quiet, 'twin_ladder', lambda lad, _: lad)
    monkeypatch.setattr(quiet, 'twin_case', lambda case, _: case)
    monkeypatch.setattr(realtime_calibration, 'capture', lambda *_a, **_kw: order.append('calibration') or {'id': 1})
    monkeypatch.setattr(quiet, 'flush_caches', lambda *_: order.append('flush') or {'bytes_read': 1})
    monkeypatch.setattr(quiet, '_measure', lambda *_a: order.append('measure') or [])
    monkeypatch.setattr(quiet, '_write_evidence', lambda *_: None)
    monkeypatch.setattr(quiet, '_attach_telemetry', lambda rows, _: rows)

    class Sampler:
        def __init__(self, *_a, **_kw):
            self.samples = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    monkeypatch.setattr(quiet.gputelemetry, 'Sampler', Sampler)
    session = SimpleNamespace(record_artifact=lambda *_a, **_kw: None)
    quiet._step(session, 'batch', 'U')
    saved = json.loads((root / 'U/run1/step00.json').read_text())
    assert order == ['calibration', 'flush', 'measure']
    assert saved['realtime_calibration'] == {'id': 1}


def test_describe_statistics():
    vals = [10.0, 11.0, 12.0, 13.0, 14.0]
    st = quiet._describe(vals)
    assert st["n"] == 5
    assert st["median"] == 12.0
    assert st["mean"] == 12.0
    assert st["min"] == 10.0
    assert st["max"] == 14.0


def test_report_aa_is_per_value_and_resamples_independent_runs(tmp_path, monkeypatch):
    unit = {"id": "U", "ladder": "M", "case": "C", "status": "ok", "values": [1, 2],
            "slots": ["ref", "other"], "reference": "ref",
            "code_sha256": {f"{v}|{slot}": slot for v in (1, 2) for slot in ("ref", "other")},
            "subgroup_size": {f"{v}|{slot}": 32 for v in (1, 2) for slot in ("ref", "other")}}
    refused = {"id": "R", "status": "refused", "reason": "work gate failed"}
    plan = {"battery": {"rotation": ["max", "max"], "runs_per_unit": 10, "margin": [0.98, 1.02],
                         "claim_level": "test"}, "units": [unit, refused]}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    good = {}
    for i in range(10):
        zero = {(v, slot): 100.0 for v in (1, 2) for slot in ("ref", "other")}
        one = {(1, "ref"): 101.0, (1, "other"): 100.0,
               (2, "ref"): 110.0, (2, "other"): 100.0}
        good[str(i)] = {"blocks": {0: zero, 1: one}, "clock": []}
    monkeypatch.setattr(quiet, "root", lambda _label: tmp_path)
    monkeypatch.setattr(quiet, "collect", lambda *_a, **_k: (good, []))
    result = quiet.report("x", out_name="audit")
    assert result["units"][1] == {"unit": "R", "status": "refused", "reason": "work gate failed",
                                  "valid_runs": 0, "required_runs": 10, "invalid_runs": [], "clock": {}}
    aa = {row["value"]: row["aa_within_run"] for row in result["rows"] if row["slot"] == "ref"}
    assert aa[1]["runs"] == aa[2]["runs"] == 10
    assert aa[1]["median"] == pytest.approx(1.01)
    assert aa[2]["median"] == pytest.approx(1.10)
    with pytest.raises(run.MechanismsError, match="refusing to overwrite"):
        quiet.report("x", out_name="audit")


@pytest.mark.parametrize("fault", ["clock", "plan", "block", "missing", "duplicate", "code", "subgroup", "nan",
                                   "bool-rep", "malformed-steps", "flush-missing", "flush-short", "flush-bool",
                                   "calibration-missing"])
def test_collect_rejects_corrupt_valid_runs(tmp_path, monkeypatch, fault):
    root = tmp_path / "battery"
    run_dir = root / "U" / "run1"
    run_dir.mkdir(parents=True)
    unit = {"id": "U", "values": [1], "slots": ["ref"], "repetitions": 2,
            "batch": {"1|ref": 3}, "code_sha256": {"1|ref": "code"}, "subgroup_size": {"1|ref": 32}}
    if fault == 'calibration-missing':
        unit['realtime_calibration'] = {'spv_sha256': 'frozen'}

        def verify(data, *_args):
            if data is None:
                raise quiet.clock_stamps.ClockStampError('missing calibration')

        monkeypatch.setattr(realtime_calibration, 'verify_capture', verify)
    plan_path = root / "plan.json"
    plan_path.write_text(json.dumps({"battery": {"rotation": ["max", "max"], "flush_bytes": 1024}, "units": [unit]}))
    plan_sha = quiet.provenance.sha256_file(plan_path)
    result_dir = tmp_path / "gpu_quiet" / "runs" / "run1"
    result_dir.mkdir(parents=True)
    result = {"run_id": "run1", "valid": True, "steps": [
        {"index": i, "profile": "max", "clock": "ok", "exit_code": 0} for i in range(2)]}
    record_path = result_dir / "result.json"
    record_path.write_text(json.dumps(result))
    for block in range(2):
        rows = [{"block": block, "value": 1, "slot": "ref", "rep": rep, "batch": 3,
                 "code_sha256": "code", "subgroup_size": 32, "gpu_ns_per_dispatch": 10.0} for rep in range(2)]
        step = {"label": "batch", "unit": "U", "block": block, "plan_sha256": plan_sha,
                "quiet": {"TCC_QUIET_RUN": "run1", "TCC_QUIET_STEP": str(block), "TCC_CLOCK_PROFILE": "max"},
                "cache_flush": {"bytes_read": 2048}, "rows": rows}
        if fault == 'calibration-missing':
            step['realtime_calibration'] = {'present': True}
        (run_dir / f"step{block:02d}.json").write_text(json.dumps(step))
    monkeypatch.setattr(quiet, "root", lambda _label: root)
    monkeypatch.setattr(quiet.paths, "data_dir", lambda: tmp_path)
    assert len(quiet.collect("batch", unit, 2)[0]) == 1
    step_path = run_dir / "step01.json"
    step = json.loads(step_path.read_text())
    if fault == "clock":
        result["steps"][1]["clock"] = "mismatch"
        record_path.write_text(json.dumps(result))
    elif fault == "malformed-steps":
        result["steps"] = [None, None]
        record_path.write_text(json.dumps(result))
    elif fault == "plan":
        step["plan_sha256"] = "wrong"
    elif fault == "block":
        step["block"] = 0
    elif fault == "missing":
        step["rows"].pop()
    elif fault == "duplicate":
        step["rows"].append(step["rows"][0])
    elif fault == "code":
        step["rows"][0]["code_sha256"] = "wrong"
    elif fault == "subgroup":
        step["rows"][0]["subgroup_size"] = 64
    elif fault == "bool-rep":
        step["rows"][0]["rep"] = False
    elif fault == "flush-missing":
        del step["cache_flush"]
    elif fault == "flush-short":
        step["cache_flush"]["bytes_read"] = 1024
    elif fault == "flush-bool":
        step["cache_flush"]["bytes_read"] = True
    elif fault == 'calibration-missing':
        del step['realtime_calibration']
    else:
        step["rows"][0]["gpu_ns_per_dispatch"] = float("nan")
    step_path.write_text(json.dumps(step))
    good, bad = quiet.collect("batch", unit, 2)
    assert not good and len(bad) == 1 and bad[0]["run_id"] == "run1"


def test_battery_drops_profile_standard():
    bat = quiet.battery()
    assert "standard" not in bat["rotation"] and set(bat["rotation"]) <= {"max", "max-od", "sclk6", "mclk6", "both6"}


def test_preroll_counts_cover_the_target_time_and_default_to_none():
    per = {"1|stock": 100_000.0, "1|stock-wave32": 40_000_000.0}
    assert quiet.preroll_counts(per, {}) == {"1|stock": 0, "1|stock-wave32": 0}
    assert quiet.preroll_counts(per, {"preroll_ns": 5e6}) == {"1|stock": 50, "1|stock-wave32": 1}
    assert quiet.preroll_counts({"k": 1.0}, {"preroll_ns": 5e6}) == {"k": 4096}


def test_preroll_is_refused_outside_timing(tmp_path):
    with pytest.raises(run.MechanismsError, match="preroll"):
        run.dispatch(None, "stock", "x", tmp_path / "x.spv", 64, 4, mode="validate", preroll=2)


def test_size_for_reference_scales_boost_rehearsal_to_reference_clock():
    bat = {"target_rep_ns": 100e6, "repetitions": 5, "warmup": 1, "min_load_s": 4.0}
    # quiet_battery01 MB-039.full v0 stock: 104.8 us at ~2566 MHz boost; reference 2213 MHz
    rows = [{"value": 0, "slot": "stock", "gpu_ns_per_dispatch": 104800.0, "steady_mhz": 2566.0}] * 3
    sized = quiet.size_for_reference(rows, bat, 2213.0)
    per = sized["per_dispatch_ns"]["0|stock"]
    assert per == pytest.approx(104800.0 * 2566.0 / 2213.0)
    assert sized["batch"]["0|stock"] == round(100e6 / per)
    assert sized["est_timed_s"] >= 4.0          # warmup included, as in the original sizing
    no_clock = quiet.size_for_reference([{**rows[0], "steady_mhz": None}], bat, 2213.0)
    assert no_clock["clock_scale"]["0|stock"] == 1.0


def test_reference_must_be_measured_under_max(tmp_path, monkeypatch):
    monkeypatch.setattr(quiet.paths, "data_dir", lambda: tmp_path)
    with pytest.raises(run.MechanismsError, match="calibrate first"):
        quiet.reference()
    (tmp_path / "gpu_quiet").mkdir()
    (tmp_path / "gpu_quiet" / "reference.json").write_text('{"level": "profile_standard", "sclk_mhz": 1534}')
    with pytest.raises(run.MechanismsError, match="recalibrate"):
        quiet.reference()
    (tmp_path / "gpu_quiet" / "reference.json").write_text('{"profile": "max", "sclk_mhz": 2267}')
    with pytest.raises(run.MechanismsError, match="recalibrate"):   # hwmon-derived (quiet_battery02)
        quiet.reference()
    (tmp_path / "gpu_quiet" / "reference.json").write_text('{"profile": "max", "signal": "in-window", "sclk_mhz": 2267}')
    assert quiet.reference()["sclk_mhz"] == 2267 and quiet.reference_ok()


def test_clock_evidence_keeps_only_in_window_samples():
    from core.gputelemetry import Sample
    def smp(t, f):
        return Sample(host_ns=t, gfxclk_mhz=f, gfxclk_avg_mhz=f, uclk_mhz=1218, gfx_activity=0, umc_activity=0,
                      power_w=0, edge_c=0, hotspot_c=0, throttle_status=0, indep_throttle_status=0)
    samples = [smp(5, 0), smp(10, 2267), smp(15, 2266), smp(20, 1500), smp(30, 2268), smp(40, 40)]
    ev = quiet.clock_evidence([(28, 35), (9, 16)], samples)
    assert ev["sclk_mhz"] == [2267, 2266, 2268] and ev["mclk_mhz"] == [1218] * 3 and ev["windows"] == 2


def test_battery_runs_every_eligible_unit_with_full_ladders():
    """User decision 2026-11-02 (after quiet_core01_max): no consolidated subset; every eligible
    (ladder, case) with every value and slot. An explicit `units` list still validates."""
    spec, bat = explore.definition(), quiet.battery()
    assert "units" not in bat
    units = quiet.units(spec, bat)
    ids = [u["id"] for u in units]
    plain = [i for i in ids if not i.endswith(quiet.TWIN_SUFFIX)]
    twins = [i for i in ids if i.endswith(quiet.TWIN_SUFFIX)]
    # 98 + MB-061 (88 + 8 re-runs), MB-062 (10 x 2 cases), MB-063 (5), MB-064 (5); MB-039t-s0/s1 (2 x 2
    # cases, 2026-11-05); MB-044/044b/044c/045/046/047a/047b after their audits (10, 2026-11-05)
    assert len(ids) == len(set(ids))
    # Two new MB-039e same-dispatch candidates each have the twin_low case.
    assert len(plain) == 98 + 96 + 25 + 5 + 4 + 10 + 2
    assert {'MB-039e-s0.twin_low', 'MB-039e-s1.twin_low'} <= set(plain)
    # clocked twins: one per twin-capable low-occupancy (ladder, case), count <= TWIN_MAX_COUNT
    assert len(twins) == 164
    assert {"MB-044.low_twin", "MB-047a.low_twin", "MB-047b.low_twin", "MB-060-fadd.lat_twin"} <= set(twins)
    assert not any(i.startswith("MB-047.") for i in ids)                 # base MB-047 stays blocked
    assert {"MB-061-dadd.lat", "MB-061-bperm64.lat_mem", "MB-061-chase_ic.lat_ic", "MB-061-vatom.lat_mem"} <= set(ids)
    assert {"MB-039.low", "MB-013a.full", "MB-020.full", "MB-033-medium.low"} <= set(ids)
    # corpus-derived ladders (2026-11-02): scalar-load density, its control, live accumulators
    assert {"MB-048.full", "MB-048.low", "MB-048b.full", "MB-048c.full", "MB-049.full", "MB-049.low"} <= set(ids)
    # VOPD-off control for MB-049.low's wave32 lead (qf01_b03_retry02, 2026-11-03)
    assert {"MB-049v.full", "MB-049v.low", "MB-037u.fp16_full", "MB-037u.fp16_low",
            "MB-036u.full", "MB-036u.low", "MB-052.stride_full", "MB-052.stride_low"} <= set(ids)
    assert not any(i.startswith(("MB-034", "MB-038", "MB-015b")) for i in ids)
    assert all("values" not in u and "slots" not in u for u in units)   # the plan takes the ladder's
    broken = {**bat, "units": [{"unit": "MB-039.full", "values": [0, 1], "slots": ["stock"]}]}
    with pytest.raises(run.MechanismsError, match="reference slot"):
        quiet.units(spec, broken)
    with pytest.raises(run.MechanismsError, match="blocked"):
        quiet.units(spec, {**bat, "units": [{"unit": "MB-034.full"}]})


def test_flush_caches_streams_twice_the_buffer_and_can_be_disabled(monkeypatch):
    calls = []
    monkeypatch.setattr(run, "variant_spv", lambda s, k, d, e: (k, d))
    monkeypatch.setattr(run, "dispatch", lambda *a, **kw: calls.append((a, kw)) or {})
    assert quiet.flush_caches(None, {"flush_bytes": 0}, "t") is None and not calls
    with pytest.raises(run.MechanismsError, match="power of two"):
        quiet.flush_caches(None, {"flush_bytes": 3 << 20}, "t")
    r = quiet.flush_caches(None, {"flush_bytes": 1 << 28}, "t")
    (args, kw), = calls
    assert args[3] == ("kernel_flush.comp", {"FLUSH_LOG2": 24}) and args[4] == 65536 and args[5] == 512
    assert kw == {"mode": "validate", "probe_bytes": 1 << 28} and r["bytes_read"] == 2 << 28
