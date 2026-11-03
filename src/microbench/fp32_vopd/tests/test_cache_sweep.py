"""CPU regressions for the working-set sweep: labels, steps and guards (no GPU)."""

import pytest

from microbench.fp32_vopd import cache_sweep as cs
from microbench.fp32_vopd import run


def test_bands_follow_the_published_capacities():
    assert cs.level_for(4 << 10) == "L0"
    assert cs.level_for(32 << 10) == "L0"
    assert cs.level_for(64 << 10) == "GL1"
    assert cs.level_for(4 << 20) == "L2"
    assert cs.level_for(8 << 20) == "MALL"
    assert cs.level_for(128 << 20) == "VRAM"


def test_summary_reports_the_step_from_the_previous_size_per_case():
    rows = [{"case": "latency", "wset_log2": lg, "ns_per_iteration": ns, "cycles_per_iteration": cyc,
             "giga_loads_per_s": 1.0, "steady_mhz": 2500.0, "gfx_activity_mean": 99.0,
             "umc_activity_mean": umc, "power_mean_w": 30.0}
            for lg, ns, cyc, umc in ((8, 40, 100, 0.0), (9, 40, 100, 0.0), (10, 80, 200, 5.0))]
    out = cs.summarize(rows)
    assert [r["step_vs_previous"] for r in out] == [None, 1.0, 2.0]
    assert out[2]["umc_activity"] == 5.0 and out[0]["published_level"] == "L0"


def test_sizes_off_the_sweep_and_the_probe_outside_explore_are_refused():
    with pytest.raises(run.Fp32VopdError, match="working-set log2"):
        cs.wset_spv(None, 30)
    with pytest.raises(run.Fp32VopdError, match="exploratory-only"):
        run.dispatch(None, "stock-wave32", "x", 65, 7, probe_bytes=4096)


def test_on_chip_hit_fraction_from_umc_matches_the_c1_vram_plateau():
    # c1, throughput case at 128 MB: 6.86 G loads/s at 64.9% UMC -> about half the
    # loads fill from DRAM, as a 64 MB last-level cache predicts for 128 MB.
    hit = cs.on_chip_hit_fraction(64.9, 6.86)
    assert hit == pytest.approx(0.54, abs=0.02)
    assert cs.on_chip_hit_fraction(0.0, 250.0) == 1.0
    assert cs.on_chip_hit_fraction(None, 1.0) is None
