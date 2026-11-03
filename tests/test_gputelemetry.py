"""gpu_metrics v1.3 decoding and telemetry windows, on synthetic tables."""

import struct

import pytest

from core import gputelemetry as g


def _table(**over):
    values = dict.fromkeys(g._V13_FIELDS, 0)
    values.update(over)
    body = g._V13.pack(*[values[name] for name in g._V13_FIELDS])
    return struct.pack("<HBB", g._V13.size, 1, 3) + body[4:]


def test_v13_layout_is_the_kernel_struct_size():
    assert g._V13.size == 120
    assert len(g._V13_FIELDS) == len(g._V13_CODES)


def test_decode_reads_fields_and_marks_unset_ones():
    d = g.decode(_table(current_gfxclk=2400, average_gfx_activity=97,
                        temperature_hotspot=80, gfx_activity_acc=0xFFFFFFFF))
    assert d["current_gfxclk"] == 2400
    assert d["average_gfx_activity"] == 97
    assert d["temperature_hotspot"] == 80
    assert d["gfx_activity_acc"] is None


def test_other_table_versions_are_refused_not_misread():
    raw = bytearray(_table())
    raw[3] = 4
    with pytest.raises(g.TelemetryError, match=r"v1\.4"):
        g.decode(bytes(raw))


def _s(t, mhz, act=50):
    return g.Sample(host_ns=t, gfxclk_mhz=mhz, gfxclk_avg_mhz=mhz, uclk_mhz=1000,
                    gfx_activity=act, umc_activity=5, power_w=100, edge_c=50, hotspot_c=60,
                    throttle_status=0, indep_throttle_status=0)


def test_window_integrates_a_ramping_clock_by_time_held():
    # 1000 MHz carried in from before the window for 2 ms, then 2000 MHz for 8 ms.
    samples = [_s(0, 1000), _s(12_000_000, 2000)]
    w = g.window(samples, 10_000_000, 20_000_000)
    assert w["n"] == 1
    assert w["cycles_est"] == pytest.approx(1000e-3 * 2e6 + 2000e-3 * 8e6)
    assert w["effective_mhz"] == pytest.approx(1800)
    assert w["gfxclk_min_mhz"] == 1000 and w["gfxclk_max_mhz"] == 2000


def test_window_without_any_sample_is_not_reported_as_measured():
    assert g.window([_s(50, 1000)], 10, 20) == {"n": 0, "duration_ns": 10}
    with pytest.raises(g.TelemetryError):
        g.window([], 20, 20)


def test_steady_clock_ignores_the_ramp_in_the_first_half():
    samples = [_s(0, 30), _s(2_000_000, 30), _s(60_000_000, 2500), _s(80_000_000, 2500)]
    w = g.window(samples, 1_000_000, 100_000_000)
    assert w["steady_mhz"] == 2500
    assert w["effective_mhz"] < 2500


def test_busy_clock_ignores_deep_sleep_and_ramp_readings():
    samples = [_s(1_000_000, 20, act=5), _s(7_000_000, 1800, act=40), _s(13_000_000, 2268, act=100),
               _s(19_000_000, 2266, act=100)]
    w = g.window(samples, 0, 25_000_000)
    assert w["busy_mhz"] == 2267 and w["busy_samples"] == 2
    assert g.window([_s(1_000_000, 20, act=5)], 0, 2_000_000)["busy_mhz"] is None


def test_sampler_child_records_through_the_file(tmp_path):
    table = tmp_path / "gpu_metrics"
    table.write_bytes(_table(current_gfxclk=1234, average_gfx_activity=7))
    import time
    with g.Sampler(tmp_path / "t.csv", path=table, interval_s=0.001) as s:
        time.sleep(0.1)
    assert len(s.samples) > 5
    assert {x.gfxclk_mhz for x in s.samples} == {1234}
    with pytest.raises(g.TelemetryError, match="overwrite"):
        g.Sampler(tmp_path / "t.csv", path=table).__enter__()


def test_new_reading_is_keyed_on_the_refresh_counter():
    a = g.Sample(**{**g.asdict(_s(0, 2000)), "system_clock_counter": 7})
    assert g.is_new_reading(a, None)
    assert not g.is_new_reading(a, 7)
    assert g.is_new_reading(a, 6)
    assert g.is_new_reading(_s(0, 2000), 0)          # no counter: never deduplicated


def test_records_without_the_counter_column_still_parse(tmp_path):
    rec = tmp_path / "old.csv"
    rec.write_text("host_ns,gfxclk_mhz\n1,2268,2268,1218,99,0,70,50,60,0,0\n")
    sampler = g.Sampler(rec, path=tmp_path / "unused")
    assert sampler.samples[0].gfxclk_mhz == 2268 and sampler.samples[0].system_clock_counter == 0


def test_on_change_keeps_one_row_per_table_refresh(tmp_path):
    import time
    table = tmp_path / "gpu_metrics"
    table.write_bytes(_table(current_gfxclk=2268, system_clock_counter=100))
    with g.Sampler(tmp_path / "t.csv", path=table, interval_s=0.001, on_change=True) as s:
        time.sleep(0.08)                                    # ~80 polls of one refresh
        table.write_bytes(_table(current_gfxclk=30, system_clock_counter=200))
        time.sleep(0.08)
    assert [(x.system_clock_counter, x.gfxclk_mhz) for x in s.samples] == [(100, 2268), (200, 30)]


def test_session_ledger_sums_cycles_dram_and_energy_and_splits_busy_time():
    ms = 1_000_000
    samples = [_s(0, 2000, act=0), _s(500 * ms, 2000, act=100), _s(1500 * ms, 1000, act=100),
               _s(2000 * ms, 1000, act=0)]
    samples = [g.Sample(**{**g.asdict(x), "umc_activity": u, "power_w": p})
               for x, u, p in zip(samples, (2, 52, 12, 2), (10, 100, 50, 10), strict=True)]
    led = g.session_ledger(samples)
    assert led["idle_umc_baseline"] == 2
    w = led["whole"]
    assert w["held_s"] == pytest.approx(2.0)
    assert w["engine_active_cycles"] == pytest.approx(2000e6 * 1.0 + 1000e6 * 0.5)
    assert w["dram_bytes"] == pytest.approx(0.5 * g.DRAM_PEAK_BYTES_PER_S * 1.0 + 0.1 * g.DRAM_PEAK_BYTES_PER_S * 0.5)
    assert w["energy_j"] == pytest.approx(10 * 0.5 + 100 * 1.0 + 50 * 0.5)
    assert led["busy"]["held_s"] == pytest.approx(1.5)
    assert [s["second"] for s in led["per_second"]] == [0, 1]
