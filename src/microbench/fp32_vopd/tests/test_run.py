"""CPU regressions for the fp32_vopd gates: frozen definition, slots and refusals.

Nothing here touches the GPU. Every test either exercises a pure function or
stops the orchestration at a guard that fires before any subprocess starts.
"""

import json

import pytest

from microbench.fp32_vopd import analyze, oracle, run


def test_experiment_definition_agrees_with_the_oracle():
    spec = run.experiment()
    assert spec["specimen"] == "fp32_vopd"
    assert spec["bounds"]["local_size"] == oracle.LOCAL_SIZE
    assert spec["bounds"]["work_budget_max"] == oracle.WORK_BUDGET_MAX
    assert spec["timing"]["margin"] == [0.98, 1.02]


def test_drifting_bounds_stop_every_command(monkeypatch):
    monkeypatch.setattr(oracle, "COUNT_MAX", 4096)
    with pytest.raises(run.Fp32VopdError, match="disagrees"):
        run.experiment()


def test_frozen_cases_resolve():
    assert run.case("smoke") == (65, 7)
    assert run.case("primary") == (4096, 100)


def test_reserved_replication_case_is_refused():
    with pytest.raises(run.Fp32VopdError, match="reserved"):
        run.case("replication")


def test_unknown_case_is_refused():
    with pytest.raises(run.Fp32VopdError, match="unknown case"):
        run.case("whatever")


def test_arms_are_the_wave32_pair():
    assert run.arms() == ("stock-wave32", "stock-wave32-novopd")


def test_build_directory_changes_with_the_sources(monkeypatch):
    first = run.build_directory()
    monkeypatch.setattr(run, "source_identity", lambda: {"src": "different"})
    assert run.build_directory() != first
    assert run.build_directory().parent == first.parent


def test_run_labels_reject_path_separators():
    for bad in ("../escape", "a/b", "with space", ""):
        with pytest.raises(run.Fp32VopdError, match="simple names"):
            run.run_directory(bad)


def test_missing_build_is_reported_not_guessed(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    with pytest.raises(run.Fp32VopdError, match="no fp32_vopd build"):
        run.binary_path()


def test_build_refuses_to_replace_an_existing_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    run.build_directory().mkdir(parents=True)
    with pytest.raises(run.Fp32VopdError, match="already exists"):
        run.build(None)


def test_changed_build_artifact_is_detected(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    directory = run.build_directory()
    directory.mkdir(parents=True)
    (directory / run.RUNNER_BINARY).write_bytes(b"binary")
    (directory / run.KERNEL_SPV).write_bytes(b"spv")
    (directory / "build.json").write_text(json.dumps({
        "sources": run.source_identity(),
        "artifacts": {run.RUNNER_BINARY: "0" * 64, run.KERNEL_SPV: "0" * 64},
    }))
    with pytest.raises(run.Fp32VopdError, match="changed on disk"):
        run.binary_path()


def test_stale_source_identity_invalidates_a_build(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    directory = run.build_directory()
    directory.mkdir(parents=True)
    (directory / "build.json").write_text(json.dumps({"sources": {"stale": "x"},
                                                      "artifacts": {}}))
    with pytest.raises(run.Fp32VopdError, match="source identity changed"):
        run.binary_path()


def test_dispatch_refuses_an_existing_run_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    run.run_directory("taken").mkdir(parents=True)
    with pytest.raises(run.Fp32VopdError, match="existing run directory"):
        run.dispatch(None, "stock-wave32", "taken", 65, 7)


def test_dispatch_refuses_out_of_range_cases(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    with pytest.raises(oracle.Fp32VopdOracleError):
        run.dispatch(None, "stock-wave32", "big", 65536, 4097)


def test_dispatch_refuses_a_negative_control_outside_validate(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    with pytest.raises(run.Fp32VopdError, match="negative controls"):
        run.dispatch(None, "stock-wave32", "bad", 65, 7, mode="compile", control="zero-work")


def test_timing_mode_refuses_without_the_clock_entry_point(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    with pytest.raises(run.Fp32VopdError, match="controlled-clock"):
        run.dispatch(None, "stock-wave32", "timed", 65, 7, mode="time")


def test_unknown_mode_and_control_are_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path)
    with pytest.raises(run.Fp32VopdError, match="unknown mode"):
        run.dispatch(None, "stock-wave32", "m", 65, 7, mode="benchmark")
    with pytest.raises(run.Fp32VopdError, match="unknown control"):
        run.dispatch(None, "stock-wave32", "c", 65, 7, control="scramble")


def test_result_identity_mismatch_is_caught():
    good = {"specimen": "fp32_vopd", "mode": "validate", "control": "normal", "count": 65,
            "iterations": 7, "warmup": 1, "repetitions": 2, "local_size": 64,
            "workgroups": 2, "useful_additions": 910}
    run._check_result_identity(good, "validate", "normal", 65, 7, 1, 2)
    for key, wrong in (("count", 64), ("workgroups", 1), ("useful_additions", 1),
                       ("specimen", "other"), ("iterations", 8)):
        with pytest.raises(run.Fp32VopdError, match="does not match"):
            run._check_result_identity({**good, key: wrong}, "validate", "normal", 65, 7, 1, 2)


def _fake_run(value, reps):
    return {"reps_ns": [value] * reps, "timestamp_period_ns": 1.0, "timestamp_valid_bits": 64,
            "useful_additions": 910}


def test_paired_blocks_keep_four_distinct_slots_in_an_aa_null(monkeypatch):
    labels = []

    def fake_dispatch(session, profile, label, count, iterations, mode="validate",
                      control="normal", warmup=1, repetitions=2):
        labels.append(label)
        return _fake_run(120 if "_x_" in label else 100, repetitions)

    monkeypatch.setattr(run, "dispatch", fake_dispatch)
    result = run.paired_blocks(None, "stock", "stock", "aa", 2, 65, 7, 1, 2)
    assert result["ratios"] == [1.2, 1.2]
    assert len(set(labels)) == 4
    assert result["block_records"][0]["order"] == ["x", "y"]
    assert result["block_records"][1]["order"] == ["y", "x"]


def test_paired_blocks_preserve_pair_direction_under_order_alternation(monkeypatch):
    seen = []

    def fake_dispatch(session, profile, label, count, iterations, mode="validate",
                      control="normal", warmup=1, repetitions=2):
        seen.append(profile)
        return _fake_run(80 if profile == "B" else 100, repetitions)

    monkeypatch.setattr(run, "dispatch", fake_dispatch)
    result = run.paired_blocks(None, "B", "C", "bc", 2, 65, 7, 1, 2)
    assert seen == ["B", "C", "C", "B"]
    assert result["ratios"] == [0.8, 0.8]


def test_paired_blocks_retain_untrimmed_samples(monkeypatch):
    monkeypatch.setattr(run, "dispatch", lambda *a, **k: _fake_run(100, k["repetitions"]))
    result = run.paired_blocks(None, "B", "C", "keep", 2, 65, 7, 1, 3)
    assert result["block_records"][0]["untrimmed_samples"]["x"] == [100, 100, 100]


@pytest.mark.parametrize("samples", [[100], [100, 0], [100, -1], [100, float("nan")],
                                     [100, float("inf")]])
def test_incomplete_or_invalid_timings_are_refused(monkeypatch, samples):
    monkeypatch.setattr(run, "dispatch",
                        lambda *a, **k: {"reps_ns": samples, "timestamp_period_ns": 1.0})
    with pytest.raises(run.Fp32VopdError, match="invalid or incomplete"):
        run.paired_blocks(None, "B", "C", "bad", 2, 65, 7, 1, 2)


def test_odd_block_counts_cannot_be_order_balanced(monkeypatch):
    monkeypatch.setattr(run, "dispatch", lambda *a, **k: _fake_run(100, k["repetitions"]))
    for blocks in (0, 1, 3, 21):
        with pytest.raises(run.Fp32VopdError, match="even number"):
            run.paired_blocks(None, "B", "C", "odd", blocks, 65, 7, 1, 2)


def test_timing_requires_a_qualification():
    with pytest.raises(run.Fp32VopdError, match="requires a recorded qualification"):
        run._verify_qualification(None, "stock-wave32", "stock-wave32-novopd")


def _qualification(tmp_path, **overrides):
    payload = {"kind": "fp32_vopd_qualification", "correctness_passed": True,
               "effect_passed": True, "source_identity": run.source_identity(),
               "orchestration": run.orchestration_identity(),
               "profiles": ["stock-wave32", "stock-wave32-novopd"],
               "case": {"count": 4096, "iterations": 100}, "records": []}
    payload.update(overrides)
    path = tmp_path / "qualification.json"
    path.write_text(json.dumps(payload))
    return path


def test_failed_qualification_cannot_authorize_timing(tmp_path):
    path = _qualification(tmp_path, effect_passed=False)
    with pytest.raises(run.Fp32VopdError, match="did not pass"):
        run._verify_qualification(path, "stock-wave32", "stock-wave32-novopd")


def test_qualification_from_other_sources_is_refused(tmp_path):
    path = _qualification(tmp_path, source_identity={"runner.cpp": "0" * 64})
    with pytest.raises(run.Fp32VopdError, match="different build sources"):
        run._verify_qualification(path, "stock-wave32", "stock-wave32-novopd")


def test_qualification_from_other_orchestration_is_refused(tmp_path):
    path = _qualification(tmp_path, orchestration={"run.py": "0" * 64})
    with pytest.raises(run.Fp32VopdError, match="different orchestration"):
        run._verify_qualification(path, "stock-wave32", "stock-wave32-novopd")


def test_unqualified_arm_is_refused(tmp_path):
    path = _qualification(tmp_path, profiles=["stock-wave32"])
    with pytest.raises(run.Fp32VopdError, match="was not qualified"):
        run._verify_qualification(path, "stock-wave32", "stock-wave32-novopd")


def test_a_foreign_json_is_not_accepted_as_a_qualification(tmp_path):
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"kind": "canary_qualification", "correctness_passed": True}))
    with pytest.raises(run.Fp32VopdError, match="not an fp32_vopd qualification"):
        run._verify_qualification(path, "stock-wave32", "stock-wave32-novopd")


def test_calibration_gate_matches_the_frozen_timing_configuration():
    """The A/A that licenses a B/C must have used the same case and sample budget."""
    timing = run.experiment()["timing"]
    stats = analyze.paired_block_stats([1.0] * timing["calibration_min_blocks"],
                                       tuple(timing["margin"]))
    assert analyze.calibration_passed(stats, tuple(timing["margin"]),
                                      timing["calibration_min_blocks"])


def _fake_report(passed=True):
    """A real core.gpuenv.Report, so the timing path is tested against the real shape."""
    gates = [run.gpuenv.Gate("E1", "target device", True, "card1 reports 0x747e")]
    if not passed:
        gates.append(run.gpuenv.Gate("E6", "exclusive GPU access", False,
                                     "1 avoidable client: steam", {}, "close steam"))
    return run.gpuenv.Report(card="card1", device_id="0x747e", gates=gates)


class _RecordingSession:
    def __init__(self):
        self.steps = []

    def record_step(self, name, argv, returncode, **extra):
        self.steps.append((name, returncode))


def test_timed_blocks_only_run_inside_a_verified_pin(monkeypatch):
    """The pilot and the contrast must both open the clock owner, not just the contrast.

    An earlier revision let `pilot` request timed dispatches without entering
    `gpuclock.pinned`, which `dispatch` correctly refused -- so the pilot could
    never run at all. This pins the invariant from both sides: the flag is set
    only while the pin is held, and it is cleared even when a block fails.
    """
    import contextlib

    seen = []

    @contextlib.contextmanager
    def fake_pinned(session):
        seen.append("pinned")
        yield {"card": "card1", "pinned": {"level": "high"}}
        seen.append("restored")

    def fake_dispatch(session, profile, label, count, iterations, mode="validate",
                      control="normal", warmup=1, repetitions=2):
        assert mode == "time"
        assert run._TIMING_ACTIVE, "a timed dispatch escaped the clock owner"
        return _fake_run(100, repetitions)

    monkeypatch.setattr(run.gpuenv, "preflight", lambda: _fake_report(True))
    monkeypatch.setattr(run.gpuclock, "pinned", fake_pinned)
    monkeypatch.setattr(run, "dispatch", fake_dispatch)
    session = _RecordingSession()
    paired, clocks, environment = run._pinned_paired_blocks(session, "B", "B", "aa", 2,
                                                            65, 7, 1, 2)
    assert seen == ["pinned", "restored"]
    assert clocks["card"] == "card1"
    assert paired["ratios"] == [1.0, 1.0]
    assert environment["passed"] is True
    assert ("gpuenv_preflight", 0) in session.steps
    assert not run._TIMING_ACTIVE


def test_timing_flag_is_cleared_when_a_block_fails(monkeypatch):
    import contextlib

    @contextlib.contextmanager
    def fake_pinned(session):
        yield {}

    def broken_dispatch(*a, **k):
        raise run.Fp32VopdError("device fell over")

    monkeypatch.setattr(run.gpuenv, "preflight", lambda: _fake_report(True))
    monkeypatch.setattr(run.gpuclock, "pinned", fake_pinned)
    monkeypatch.setattr(run, "dispatch", broken_dispatch)
    with pytest.raises(run.Fp32VopdError, match="fell over"):
        run._pinned_paired_blocks(_RecordingSession(), "B", "C", "bad", 2, 65, 7, 1, 2)
    assert not run._TIMING_ACTIVE


def test_an_unfit_machine_stops_timing_before_the_clock_is_touched(monkeypatch):
    """A failing environment preflight must refuse, and must not pin on the way out."""
    pinned_called = []

    def fake_pinned(session):
        pinned_called.append(True)
        raise AssertionError("pinned must not be reached when the preflight fails")

    monkeypatch.setattr(run.gpuenv, "preflight", lambda: _fake_report(False))
    monkeypatch.setattr(run.gpuclock, "pinned", fake_pinned)
    monkeypatch.setattr(run, "dispatch", lambda *a, **k: _fake_run(100, 2))
    session = _RecordingSession()
    with pytest.raises(run.Fp32VopdError, match="not fit to time on"):
        run._pinned_paired_blocks(session, "B", "C", "unfit", 2, 65, 7, 1, 2)
    assert not pinned_called
    assert ("gpuenv_preflight", 1) in session.steps
    assert not run._TIMING_ACTIVE


def test_the_preflight_requirement_cannot_be_switched_off(monkeypatch):
    """`environment_preflight: false` is refused rather than honoured.

    A frozen definition that could disable its own environment gate would let a
    one-character edit produce a run that looks qualified. The key exists so the
    requirement is explicit in the record, not so it can be turned off.
    """
    spec = run.experiment()
    spec["timing"]["environment_preflight"] = False
    monkeypatch.setattr(run, "experiment", lambda: spec)
    with pytest.raises(run.Fp32VopdError, match="disables the environment preflight"):
        run._pinned_paired_blocks(_RecordingSession(), "B", "C", "off", 2, 65, 7, 1, 2)
