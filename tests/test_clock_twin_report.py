"""Quiet-battery clocked-twin aggregation (clock_twin.summarize_slot, _span_ticks), CPU only."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from microbench.mechanisms import clock_stamps, clock_twin

REALTIME_HZ = 100e6
TARGET_HZ = 2275e6


def rows(*waves):
    """waves: (cycles, realtime_start, realtime_ticks)"""
    out = b""
    for cycles, r0, dr in waves:
        r1 = r0 + dr
        out += clock_stamps.ROW.pack(100, (100 + cycles) & clock_stamps.CYCLE_MASK, r0 & 0xFFFFFFFF, r0 >> 32,
                                     r1 & 0xFFFFFFFF, r1 >> 32, 64, 0)
    return out


def measured(raw, dispatch_ns):
    return clock_twin.analyze_calibrated(raw, 64, TARGET_HZ, [40], REALTIME_HZ,
                                         [REALTIME_HZ, REALTIME_HZ], dispatch_ns, quantum_ticks=1)


def test_span_ticks_takes_earliest_start_and_latest_end():
    raw = rows((1000, 5000, 300), (1000, 4000, 200), (1000, 4500, 900))
    assert clock_twin._span_ticks(raw) == 5400 - 4000


def test_slot_passes_when_clock_ratio_bracket_and_span_hold():
    # 45,500 cycles in 2,000 ticks (20 us) = 2,275 MHz exactly
    raw = rows((45500, 1_000_000, 2000), (45540, 1_000_010, 2000))
    m = [measured(raw, 21_000.0)]
    ratio = {"median": 1.001, "ci": [0.998, 1.004], "runs": 10, "verdict": "equivalent"}
    s = clock_twin.summarize_slot(m, [40, 40, 41], passes=1024, target_hz=TARGET_HZ, ratio=ratio,
                                  margin=[0.98, 1.02], bracket_passed=True, valid_runs=10, required_runs=10,
                                  realtime_calibrated=True, empty_same_dispatch=True)
    assert s["passed"] and s["waves_clock_verified"] == 2
    assert s["empty_overhead_cycles"] == 40
    assert s["cycles_per_pass"] == ((45500 - 40) + (45540 - 40)) / 2 / 1024


def test_slot_fails_on_slow_wave_ratio_or_bracket():
    ok_raw = rows((45500, 0, 2000))
    slow_raw = rows((40000, 0, 2000))                      # 2,000 MHz: 12% below target
    ratio = {"verdict": "equivalent"}
    args = {"passes": 1024, "target_hz": TARGET_HZ, "margin": [0.98, 1.02], "valid_runs": 10,
            "required_runs": 10, "realtime_calibrated": True, "empty_same_dispatch": True}
    assert not clock_twin.summarize_slot([measured(slow_raw, 21_000.0)], [40], ratio=ratio, bracket_passed=True, **args)["passed"]
    assert not clock_twin.summarize_slot([measured(ok_raw, 21_000.0)], [40], ratio={"verdict": "inconclusive"},
                                         bracket_passed=True, **args)["passed"]
    assert not clock_twin.summarize_slot([measured(ok_raw, 21_000.0)], [40], ratio=ratio, bracket_passed=False, **args)["passed"]
    # a stamp span longer than the timed dispatch means the realtime clock is not the timestamp clock
    assert not clock_twin.summarize_slot([measured(ok_raw, 15_000.0)], [40], ratio=ratio, bracket_passed=True, **args)["passed"]
    assert not clock_twin.summarize_slot([measured(ok_raw, 21_000.0)], [40], ratio=ratio, bracket_passed=True,
                                         **{**args, "valid_runs": 9})["passed"]


def test_slot_fails_without_independent_realtime_calibration_or_empty_twin():
    raw = rows((45500, 0, 2000))
    args = {"passes": 1024, "target_hz": TARGET_HZ, "margin": [0.98, 1.02], "valid_runs": 10,
            "required_runs": 10, "ratio": {"verdict": "equivalent"}, "bracket_passed": True}
    assumed = clock_twin.summarize_slot([measured(raw, 21_000.0)], [40], **args)
    assert not assumed["passed"]
    assert assumed["waves_clock_within_assumed_band"] == 1 and assumed["waves_clock_verified"] == 0
    assert assumed["realtime_frequency_source"] == "unverified_timestamp_period_assumption"
    assert not clock_twin.summarize_slot([measured(raw, 21_000.0)], [], realtime_calibrated=True, **args)["passed"]
    missing_resolution = measured(raw, 21_000.0)
    missing_resolution.pop('realtime_resolution_bound_ticks')
    rejected = clock_twin.summarize_slot([missing_resolution], [40], realtime_calibrated=True,
                                         empty_same_dispatch=True, **args)
    assert not rejected['passed'] and rejected['waves_clock_verified'] == 0
    assert not rejected['counter_resolution_evidence']


def test_interval_checks_both_bounds_and_requires_same_dispatch_overhead():
    raw = rows((45500, 0, 2000))
    wide = clock_twin.analyze_calibrated(raw, 64, TARGET_HZ, [40], REALTIME_HZ, [97e6, 103e6], 21_000.0, quantum_ticks=1)
    assert not wide['all_clocks_verified']
    narrow = measured(raw, 21_000.0)
    result = clock_twin.summarize_slot([narrow], [40], passes=1024, target_hz=TARGET_HZ,
                                       ratio={'verdict': 'equivalent'}, margin=[0.98, 1.02],
                                       bracket_passed=True, valid_runs=10, required_runs=10,
                                       realtime_calibrated=True)
    assert result['waves_clock_verified'] == 1 and not result['passed']
    assert not result['empty_overhead_same_dispatch']
    with pytest.raises(clock_stamps.ClockStampError, match='interval'):
        clock_twin.analyze_calibrated(raw, 64, TARGET_HZ, [40], REALTIME_HZ, [101e6, 99e6], 21_000.0, quantum_ticks=1)


def test_empty_stamp_parser_rejects_poison_and_wrong_wave():
    with pytest.raises(clock_stamps.ClockStampError, match='poison'):
        clock_twin._row_cycles(bytes([255]) * 32, 64)
    with pytest.raises(clock_stamps.ClockStampError, match='subgroup'):
        clock_twin._row_cycles(rows((45500, 0, 2000)), 32)


def test_calibrated_report_uses_measured_frequency_and_conservative_wrap(tmp_path):
    raw = rows((45500, 0, 1000))
    (tmp_path / 'result.json.stamps.1.bin').write_bytes(raw)
    row = {'run_directory': str(tmp_path), 'rep': 0, 'subgroup_size': 64, 'gpu_ns_per_dispatch': 21000}
    fit = {'fit': {'frequency_hz': 50e6, 'ci95_hz': [49.95e6, 50.05e6], 'resolution_bound_ticks': 1}}
    result = clock_twin._analyze_row(row, 1, TARGET_HZ, [40], fit)
    assert result['all_clocks_verified'] and result['waves'][0]['effective_hz'] == pytest.approx(TARGET_HZ)
    assert result['span_bounds_ns'][0] < 20_000 < result['span_bounds_ns'][1]
    with pytest.raises(clock_stamps.ClockStampError, match='wrap guard'):
        clock_twin.analyze_calibrated(rows((500, 0, 18000)), 64, TARGET_HZ, [40], 100e6,
                                      [80e6, 100e6], 200_000, quantum_ticks=1)


def test_twin_report_will_not_replace_existing_reports(tmp_path, monkeypatch):
    monkeypatch.setattr(clock_twin.quiet, 'root', lambda _: tmp_path)
    (tmp_path / 'chosen').mkdir()
    with pytest.raises(clock_twin.run.MechanismsError, match='overwrite'):
        clock_twin.twin_report('label', out_name='chosen')


def test_same_dispatch_empty_has_independent_realtime_wrap_guard():
    marker = clock_stamps.SAME_DISPATCH_MARKER
    words = [100, 45600, 1000, 0, 3000, 0, 64, 0,
             600, 640, 3000, 0, 3010, 0, 64, marker]
    raw = clock_stamps.EXTENDED_ROW.pack(*words)
    result = clock_twin.analyze_same_dispatch(raw, 64, TARGET_HZ, REALTIME_HZ,
                                             [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=1)
    assert result['empty_cycles_raw'] == [40] and result['empty_realtime_ticks'] == [10]
    assert result['waves'][0]['cycles_corrected'] == 45500 - 40
    words[12] = 30_000
    with pytest.raises(clock_stamps.ClockStampError, match='empty-region wrap guard'):
        clock_twin.analyze_same_dispatch(clock_stamps.EXTENDED_ROW.pack(*words), 64, TARGET_HZ,
                                        REALTIME_HZ, [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=1)
    words[10], words[12] = 2999, 3010
    with pytest.raises(clock_stamps.ClockStampError, match='precedes work end'):
        clock_twin.analyze_same_dispatch(clock_stamps.EXTENDED_ROW.pack(*words), 64, TARGET_HZ,
                                        REALTIME_HZ, [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=1)


def test_same_dispatch_overhead_is_not_pooled_between_dispatches():
    marker = clock_stamps.SAME_DISPATCH_MARKER
    samples = []
    for overhead in (10, 100):
        raw = clock_stamps.EXTENDED_ROW.pack(100, 45600, 1000, 0, 3000, 0, 64, 0,
                                             600, 600 + overhead, 3000, 0, 3010, 0, 64, marker)
        samples.append(clock_twin.analyze_same_dispatch(raw, 64, TARGET_HZ, REALTIME_HZ,
                                                       [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=1))
    assert [sample['waves'][0]['cycles_corrected'] for sample in samples] == [45490, 45400]


def test_subtick_empty_is_bounded_using_calibration_not_an_exact_zero():
    words = [100, 45600, 1000, 0, 3000, 0, 64, 0,
             600, 608, 3000, 0, 3000, 0, 64, clock_stamps.SAME_DISPATCH_MARKER]
    raw = clock_stamps.EXTENDED_ROW.pack(*words)
    with pytest.raises(clock_stamps.ClockStampError, match='resolution bound required'):
        clock_twin.analyze_same_dispatch(raw, 64, TARGET_HZ, REALTIME_HZ,
                                        [REALTIME_HZ, REALTIME_HZ], 21_000)
    result = clock_twin.analyze_same_dispatch(raw, 64, TARGET_HZ, REALTIME_HZ,
                                             [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=1)
    assert result['empty_subtick_rows'] == 1
    assert result['empty_realtime_ticks'] == [0]
    assert result['empty_realtime_tick_bounds'] == [[0, 1]]
    assert result['empty_cycles_raw'] == [8]
    coarse = clock_twin.analyze_same_dispatch(raw, 64, TARGET_HZ, REALTIME_HZ,
                                             [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=2)
    assert coarse['empty_realtime_tick_bounds'] == [[0, 2]]
    # An implausible cycle count cannot hide in an equal-tick interval.
    words[9] = 700
    with pytest.raises(clock_stamps.ClockStampError, match='calibrated tick bound'):
        clock_twin.analyze_same_dispatch(clock_stamps.EXTENDED_ROW.pack(*words), 64, TARGET_HZ,
                                        REALTIME_HZ, [REALTIME_HZ, REALTIME_HZ], 21_000, quantum_ticks=1)


def test_extended_evidence_requires_unchanged_session_artifacts(tmp_path, monkeypatch):
    root = tmp_path / 'battery'
    root.mkdir()
    unit = {'id': 'U', 'warmup': 1, 'slots': ['stock@64'],
            'bracket': {'stock@64': {'fault': {'mismatched_invocations': 64}}}}
    plan = {'session': 's1', 'identity': {'frozen': True}, 'battery': {'rotation': ['max', 'max']}}
    (root / 'plan.json').write_text(json.dumps(plan))
    fault = tmp_path / 'fault'
    fault.mkdir()
    for name in ('record.json', 'result.json', 'result.json.output.bin'):
        (fault / name).write_bytes(b'fault')
    dispatch = tmp_path / 'dispatch'
    dispatch.mkdir()
    for name in ('record.json', 'result.json', 'result.json.ir2.txt', 'result.json.input.bin',
                 'result.json.output.bin', 'result.json.stamps.1.bin'):
        (dispatch / name).write_bytes(b'data')
    stepdir = root / 'U/run1'
    stepdir.mkdir(parents=True)
    for block in range(2):
        step = {'realtime_calibration': {'observations': [[{'evidence_sha256': {
            str(dispatch / 'record.json'): 'ignored_here'}}]]},
                'rows': [{'value': 8, 'run_directory': str(dispatch), 'rep': 0}]}
        (stepdir / f'step{block:02d}.json').write_text(json.dumps(step))
    paths = [p for p in tmp_path.rglob('*') if p.is_file()]
    artifacts = [{'path': str(p.resolve()), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in paths]
    monkeypatch.setattr(clock_twin.quiet, 'root', lambda _: root)
    monkeypatch.setattr(clock_twin.quiet, '_identity', lambda: {'frozen': True})
    monkeypatch.setattr(clock_twin.Session, 'load', lambda _: SimpleNamespace(artifacts=artifacts))
    monkeypatch.setattr(clock_twin.run, 'run_directory', lambda _: fault)
    monkeypatch.setattr(clock_twin.fp32_chain_fault, 'verify_fault',
                        lambda *_: {'mismatched_invocations': 64})
    clock_twin.verify_extended_evidence('label', unit, {'run1': {}})
    (dispatch / 'result.json.stamps.1.bin').write_bytes(b'changed')
    with pytest.raises(clock_stamps.ClockStampError, match='changed session artifact'):
        clock_twin.verify_extended_evidence('label', unit, {'run1': {}})


def test_extended_report_requires_same_dispatch_artifact_gate(tmp_path, monkeypatch):
    root = tmp_path / 'battery'
    root.mkdir()
    unit = {'id': 'MB-039e-s1.twin_low', 'ladder': 'MB-039e-s1', 'case': 'twin_low',
            'status': 'ok', 'values': [0, 8], 'slots': ['stock@64'], 'reference_sclk_mhz': 2275,
            'warmup': 1, 'iterations': 4096, 'same_dispatch_clock': True}
    plan = {'units': [unit], 'battery': {'rotation': ['max', 'max'], 'runs_per_unit': 10,
                                        'margin': [0.98, 1.02]}}
    (root / 'plan.json').write_text(json.dumps(plan))
    good = {}
    for n in range(10):
        run_id = f'run{n}'
        good[run_id] = {}
        directory = root / unit['id'] / run_id
        directory.mkdir(parents=True)
        rows_data = [{'slot': 'stock@64', 'value': v, 'rep': 0, 'subgroup_size': 64,
                      'run_directory': 'base' if v == 0 else 'twin', 'gpu_ns_per_dispatch': 21000}
                     for v in (0, 8)]
        for block in range(2):
            (directory / f'step{block:02d}.json').write_text(json.dumps({'rows': rows_data}))
    spec = clock_twin.explore.definition()
    # The real case is 60 wave64s; keep every synthetic stamp row present.
    row = clock_stamps.EXTENDED_ROW.pack(100, 45600, 1000, 0, 3000, 0, 64, 0,
                                         600, 640, 3000, 0, 3010, 0, 64, clock_stamps.SAME_DISPATCH_MARKER)
    fixture = Path(__file__).resolve().parents[1] / 'docs/findings/rdna3-behavior/fixtures/navi31-shim-clock8-extended-20261109'
    monkeypatch.setattr(clock_twin.quiet, 'root', lambda _: root)
    monkeypatch.setattr(clock_twin.quiet, 'collect', lambda *_: (good, []))
    monkeypatch.setattr(clock_twin.quiet, 'report', lambda *_a, **_kw: {'rows': [{
        'unit': unit['id'], 'value': 8, 'slot': 'stock@64', 'ratio_vs_first_value': {'verdict': 'equivalent'}}]})
    monkeypatch.setattr(clock_twin, '_calibration_for_unit', lambda *_: ({'fit': {
        'frequency_hz': REALTIME_HZ, 'ci95_hz': [REALTIME_HZ, REALTIME_HZ], 'resolution_bound_ticks': 1}}, None))
    monkeypatch.setattr(clock_twin, 'verify_extended_evidence', lambda *_: None)
    monkeypatch.setattr(clock_twin, '_stamps', lambda *_: row * (spec['cases']['twin_low']['count'] // 64))
    def assembly_with_ordered_starts(name):
        text = (fixture / f'clock{0 if name == "base" else 8}.isa.txt').read_text()
        if name == 'base':
            return text
        # Synthetic report fixture: complete REALTIME before work/empty starts.
        lines, reads = [], 0
        for line in text.splitlines():
            lines.append(line)
            if 's_sendmsg_rtn_b64' in line:
                if reads in (0, 2):
                    lines.append('\ts_waitcnt lgkmcnt(0)')
                reads += 1
        return '\n'.join(lines)

    monkeypatch.setattr(clock_twin, '_assembly', assembly_with_ordered_starts)
    result = clock_twin.twin_report('label', out_name='accepted_fixture')
    assert result['qualified'] and result['units'][0]['slots']['stock@64']['empty_overhead_same_dispatch']

    def reject(*_args):
        raise clock_stamps.ClockStampError('changed artifact')

    monkeypatch.setattr(clock_twin, 'verify_extended_evidence', reject)
    rejected = clock_twin.twin_report('label', out_name='rejected_fixture')
    assert not rejected['qualified'] and 'changed artifact' in rejected['units'][0]['evidence_error']


def test_loop_stride_reads_the_measured_loop_increment():
    from microbench.mechanisms import explore
    lads = explore.definition()["ladders"]
    assert clock_twin.loop_stride(lads["MB-062-fadd"], 16) == 1          # i++
    assert clock_twin.loop_stride(lads["MB-047a"], 2) == 16              # i += 16u
    assert clock_twin.loop_stride(lads["MB-044"], 1) == 4                # i += 4u
    assert clock_twin.loop_stride(lads["MB-049"], 64) == 64              # i += uint(LIVE), the variable
    assert clock_twin.loop_stride(lads["MB-064-vgpr2in"], 64) == 1       # ladder step 64 is not the stride


def test_counted_fit_helpers_recover_slope_and_interval():
    slope, icpt, resid = clock_twin._fit([16, 32, 64], [42 + 5 * 16, 42 + 5 * 32, 42 + 5 * 64])
    assert abs(slope - 5) < 1e-12 and abs(icpt - 42) < 1e-9 and resid < 1e-9
    med, lo, hi = clock_twin._boot([4.98, 4.99, 5.0, 5.0, 5.01])
    assert lo <= med <= hi and med == 5.0


def test_longer_bracket_diagnostic_respects_wrap_budget():
    # A 10% fixed overhead needs 5x more work to reach 2%, but 105k cycles
    # can grow only ~2.5x under the frozen 2^18-cycle dispatch budget.
    result = clock_twin.extension_diagnostic(105_000, 1.10, 1.02)
    assert abs(result['required_work_factor'] - 5.0) < 1e-12
    assert result['max_work_factor_under_dispatch_budget'] < 2.5
    assert not result['possible_under_assumption']
    assert result['status'] == 'unverified_hypothesis'
