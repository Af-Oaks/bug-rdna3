"""CPU regressions for the exploratory, telemetry-recorded timing path.

Nothing here touches the GPU: the guards fire before any subprocess, and the
summary is fed synthetic rows.
"""

import pytest

from microbench.fp32_vopd import explore, run


def test_definition_cases_are_inside_the_oracle_bounds():
    spec = explore.definition()
    assert spec["reference"] in spec["profiles"]
    assert spec["cases"]
    assert spec["claim_level"].startswith("exploratory")


def test_batch_counters_and_driver_override_are_exploratory_only():
    for kwargs in ({"batch": 2}, {"mode": "counters"}, {"icd": "x.json"}, {"spv": "u8.spv"},
                   {"memory": "vram"}):
        with pytest.raises(run.Fp32VopdError, match="exploratory-only"):
            run.dispatch(None, "stock-wave32", "x", 65, 7, **kwargs)


def test_unpinned_time_is_refused_outside_both_entry_points():
    with pytest.raises(run.Fp32VopdError, match="exploratory telemetry entry point"):
        run.dispatch(None, "stock-wave32", "x", 65, 7, mode="time")


def test_every_block_holds_every_profile_and_the_twin_in_rotated_order():
    spec = {"profiles": ["a", "b", "c"], "reference": "b"}
    seen = [explore.slots(spec, k) for k in range(4)]
    assert all(sorted(s) == ["a", "b", "b#twin", "c"] for s in seen)
    assert len({s[0] for s in seen}) == 4


def test_code_digest_ignores_comments_and_spacing_but_not_instructions():
    a = "main:\n  v_add_f32 v0, v1, v2 ; 0x1234\n  s_endpgm\n"
    b = "main:\nv_add_f32   v0, v1, v2   // other offset\ns_endpgm"
    c = "main:\n  v_add_f32 v0, v1, v3\n  s_endpgm\n"
    assert explore.code_digest(a) == explore.code_digest(b)
    assert explore.code_digest(a) != explore.code_digest(c)


def _rows(slot, profile, per_block):
    return [{"block": b, "case": "k", "slot": slot, "profile": profile, "rep": 0,
             "gpu_ns_per_dispatch": ns, "cycles_est_per_dispatch": ns * 2.0,
             "cycles_steady_per_dispatch": ns * 2.0, "effective_mhz": 2000.0,
             "steady_mhz": 2000.0, "power_mean_w": 200.0, "gfx_activity_mean": 90.0}
            for b, ns in enumerate(per_block)]


def _static(code, vopd=0, wave=32):
    return {"code_sha256": code, "subgroup_size": wave, "VOPD": vopd, "VGPRs": 8,
            "Subgroups per SIMD": 16, "Latency": 10}


def test_summary_separates_effect_null_control_and_noise_floor():
    spec = {"reference": "ref", "profiles": ["ref", "same", "fast"], "cases": {"k": {}}}
    noise = [1000, 1002, 999, 1001, 1000, 998, 1001, 1000]
    rows = (_rows("ref", "ref", noise) + _rows("ref#twin", "ref", [n + 1 for n in noise])
            + _rows("same", "same", noise[::-1]) + _rows("fast", "fast", [n * 0.9 for n in noise]))
    static = {"ref": _static("A", 1), "same": _static("A", 1), "fast": _static("B")}
    out = {s["slot"]: s for s in explore.summarize(rows, static, [], spec)}
    assert out["ref"]["reading"] == "reference"
    assert out["ref#twin"]["reading"] == "A/A noise floor"
    assert out["same"]["reading"].startswith("null control")
    assert out["fast"]["reading"] == "faster than reference"
    assert out["fast"]["ratio_time"] == pytest.approx(0.9, abs=0.01)


def test_a_change_inside_the_twin_spread_is_not_reported_as_an_effect():
    spec = {"reference": "ref", "profiles": ["ref", "other"], "cases": {"k": {}}}
    ref = [1000, 1040, 960, 1030, 970, 1050, 950, 1000]
    rows = (_rows("ref", "ref", ref) + _rows("ref#twin", "ref", ref[::-1])
            + _rows("other", "other", [n * 0.99 for n in ref[::-1]]))
    static = {"ref": _static("A"), "other": _static("B")}
    out = {s["slot"]: s for s in explore.summarize(rows, static, [], spec)}
    assert out["other"]["reading"] == "not separated from noise"


def test_same_instruction_text_at_another_wave_size_is_not_a_null_control():
    spec = {"reference": "ref", "profiles": ["ref", "w64"], "cases": {"k": {}}}
    noise = [1000, 1002, 999, 1001, 1000, 998, 1001, 1000]
    rows = (_rows("ref", "ref", noise) + _rows("ref#twin", "ref", noise[::-1])
            + _rows("w64", "w64", [n * 0.75 for n in noise]))
    static = {"ref": _static("A"), "w64": _static("A", wave=64)}
    out = {s["slot"]: s for s in explore.summarize(rows, static, [], spec)}
    assert out["w64"]["code_identical_to_reference"] is False
    assert out["w64"]["reading"] == "faster than reference"


# Readings of 2026-10-25 on gfx1101 (perf RADV 0001+0002): kernel_wset.comp,
# 61440 x 256, buffers in VRAM; hit ratios in percent.
_WSET = {8: (99.84, 7.15, 34.00), 12: (43.96, 99.70, 39.43), 16: (2.23, 22.82, 99.80),
         20: (0.07, 1.35, 22.94)}


def _readings(write_8=10321900.0, waves=0, wset=None):
    base = {"Waves": waves, "VRAM read size": 0, "VRAM write size": 0, "L0 cache hit ratio": 0,
            "L1 cache hit ratio": 0.10, "L2 cache hit ratio": 33.53}
    values = {"lin_a": {**base, "GPU active cycles": 114472}, "lin_b": {**base, "GPU active cycles": 445736},
              "lin_c": {**base, "GPU active cycles": 1770000},
              "warm_1": {**base, "GPU active cycles": 280552},
              "warm_8": {**base, "GPU active cycles": 2498390, "VRAM write size": write_8}}
    for log2, (l0, l1, l2) in (wset or _WSET).items():
        values[f"wset_{log2}"] = {"L0 cache hit ratio": l0, "L1 cache hit ratio": l1, "L2 cache hit ratio": l2}
    return values


def test_counter_verdicts_reproduce_the_gfx1101_readings_of_2026_10_25():
    v = explore.counter_verdicts(_readings())
    assert v["GPU active cycles"]["valid"] and v["GPU active cycles"]["use"] == "relative work only"
    assert v["VRAM write size"]["evidence"]["unit_factor"] == pytest.approx(1.5, rel=1e-3)
    for name in ("L0 cache hit ratio", "L1 cache hit ratio", "L2 cache hit ratio"):
        assert v[name]["valid"], name
    for name in ("Waves", "VRAM read size"):
        assert not v[name]["valid"], name


def test_a_cache_ratio_that_does_not_follow_capacity_fails_and_exact_waves_pass():
    flat = dict.fromkeys(_WSET, (33.0, 33.0, 33.0))       # a counter that ignores the working set
    v = explore.counter_verdicts(_readings(waves=120, wset=flat))
    assert not v["L2 cache hit ratio"]["valid"] and not v["L0 cache hit ratio"]["valid"]
    assert v["Waves"]["valid"]


def test_totals_sum_whole_batches_and_weight_by_window():
    rows = [{"case": "k", "gpu_ns_per_dispatch": 1e6, "host_window_ns": 100_000_000,
             "cycles_est_per_dispatch": 2e6, "effective_mhz": 2000.0, "gfx_activity_mean": 90.0,
             "power_mean_w": 40.0, "hotspot_max_c": 55},
            {"case": "k", "gpu_ns_per_dispatch": 1e6, "host_window_ns": 300_000_000,
             "cycles_est_per_dispatch": 2e6, "effective_mhz": 1000.0, "gfx_activity_mean": 50.0,
             "power_mean_w": 20.0, "hotspot_max_c": 60}]
    rows[0]["umc_activity_mean"], rows[1]["umc_activity_mean"] = 50.0, 0.0
    t = explore.totals(rows, {"k": 100})
    assert t["engine_active_cycles"] == pytest.approx(2000e6 * 0.9 * 0.1 + 1000e6 * 0.5 * 0.3)
    assert t["dram_bytes_est"] == pytest.approx(0.5 * explore.DRAM_PEAK_BYTES_PER_S * 0.1)
    assert t["gpu_time_s"] == pytest.approx(0.2)
    assert t["energy_j"] == pytest.approx(40 * 0.1 + 20 * 0.3)
    assert t["mean_clock_mhz"] == pytest.approx(1250)
    assert t["max_hotspot_c"] == 60


def test_unroll_must_be_on_the_ladder_and_divide_every_case():
    with pytest.raises(run.Fp32VopdError, match="unroll must be one of"):
        explore.unroll_spv(None, 3)
    with pytest.raises(run.Fp32VopdError, match="do not divide"):
        explore.explore(None, "never", unroll=3)


def test_the_opcode_ladder_names_its_ops_and_does_not_stack_on_an_unroll():
    with pytest.raises(run.Fp32VopdError, match="mix must be one of"):
        explore.mix_spv(None, 9)
    with pytest.raises(run.Fp32VopdError, match="cannot be combined"):
        explore.explore(None, "never", unroll=4, mix=1)


def test_the_memory_bearing_mix_needs_a_working_set_in_vram_and_the_others_refuse_one():
    with pytest.raises(run.Fp32VopdError, match="needs --wset"):
        explore.mix_spv(None, 6)
    with pytest.raises(run.Fp32VopdError, match="takes no --wset"):
        explore.mix_spv(None, 5, 20)
    with pytest.raises(run.Fp32VopdError, match="pass --memory vram"):
        explore.explore(None, "never", mix=6, wset_log2=20)


def test_the_digest_follows_machine_code_not_the_disassembler_spelling():
    stock = "v_cvt_u32_u16_e32 v11, v10 ; 7e161d0a\ns_endpgm ; bfb00000\n"
    perf = "v_cvt_u32_u16_e32 v11, v10.l ; 7e161d0a\ns_endpgm ; bfb00000\n"
    other = "v_cvt_u32_u16_e32 v11, v10 ; 7e161d0b\ns_endpgm ; bfb00000\n"
    assert explore.code_digest(stock) == explore.code_digest(perf)
    assert explore.code_digest(stock) != explore.code_digest(other)
