"""CPU regressions for the whole-run telemetry ledger (report.py)."""

import pytest

from microbench.fp32_vopd import explore, report


def test_requested_lines_count_input_output_and_probe_loads():
    assert report.requested_lines("fp32_vopd_explore", 61440, 4096, 2) == 61440 / 4 * 2
    assert report.requested_lines("fp32_vopd_cache_sweep", 256, 4096, 1) == 256 / 4 + 256 * 4096
    assert report.requested_lines("fp32_vopd_explore", 256, 4096, 1, probe_loads=2) == 256 / 4 + 2 * 256 * 4096


def _row(umc, window_ns=100_000_000, lines=1e9):
    return {"host_window_ns": window_ns, "gpu_ns_whole": window_ns * 0.99, "effective_mhz": 2000.0,
            "gfx_activity_mean": 50.0, "umc_activity_mean": umc, "power_mean_w": 40.0,
            "requested_lines": lines}


def test_ledger_subtracts_the_idle_baseline_and_defines_hits_only_in_vram():
    rows = [_row(10.0), _row(2.0)]
    t = report.ledger(rows, baseline_umc=2.0, vram=True)
    dram = 0.08 * explore.DRAM_PEAK_BYTES_PER_S * 0.1          # only the first window is above baseline
    assert t["dram_bytes"] == pytest.approx(dram)
    assert t["engine_active_cycles"] == pytest.approx(2 * 2000e6 * 0.5 * 0.1)
    assert t["on_chip_hit"] == pytest.approx(1 - dram / 128 / 2e9)
    assert report.ledger(rows, 2.0, vram=False)["on_chip_hit"] is None


def test_idle_baseline_is_the_median_umc_while_graphics_is_idle(tmp_path):
    p = tmp_path / "t.csv"
    p.write_text("host_ns,gfx_activity,umc_activity\n1,0,1.0\n2,0,3.0\n3,90,50.0\n4,0,2.0\n")
    assert report.idle_umc(p) == 2.0


def test_traffic_below_the_umc_resolution_is_not_turned_into_a_hit_share():
    t = report.ledger([_row(0.1), _row(0.1)], baseline_umc=0.0, vram=True)
    assert t["on_chip_hit"] is None and not t["umc_resolved"]
    floor = 0.01 * explore.DRAM_PEAK_BYTES_PER_S * 0.2 / 128
    assert t["on_chip_hit_at_least"] == pytest.approx(1 - floor / 2e9)
