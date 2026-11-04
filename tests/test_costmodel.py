"""Join tooling T2: static cost model (parsing, roles, scheduling, known answers)."""

import glob
import json
import os
import statistics
from pathlib import Path

import pytest

from analysis import costmodel

ROOT = Path(__file__).resolve().parents[1]
AUDITS = ROOT / "data/microbench/mechanisms/quiet/audits"
RUNS = ROOT / "data/microbench/mechanisms/runs"
OPS = costmodel.load_ops()


def loop(lines, wave=64, level="L0"):
    body = ["BB1:", *lines, "\ts_add_u32 s0, s0, 1", "\ts_cmp_ge_u32 s0, s4", "\ts_cbranch_scc0 BB1"]
    rep = costmodel.analyse(body, wave=wave, level=level, ops=OPS)
    assert len(rep["loops"]) == 1
    return rep


def test_registers_and_roles():
    assert costmodel.registers("v[4:7], s[2:3], vcc_lo, exec_hi, v9") == ["v4", "v5", "v6", "v7", "s2", "s3", "vcc", "exec", "v9"]
    ins = costmodel.parse_instr("\tv_cmp_ne_u32_e32 vcc_lo, v1, v2 ; 7c9a0501", OPS)
    assert ins.defs == ["vcc"] and ins.uses == ["v1", "v2"]
    ins = costmodel.parse_instr("\tv_cndmask_b32_e32 v3, v4, v5, vcc_lo", OPS)
    assert "vcc" in ins.uses and ins.defs == ["v3"]
    ins = costmodel.parse_instr("\tbuffer_store_b32 v1, v2, s[8:11], 0 offen", OPS)
    assert ins.defs == [] and "v1" in ins.uses
    ins = costmodel.parse_instr("\ts_cselect_b32 s1, s2, s3", OPS)
    assert "scc" in ins.uses and ins.defs[0] == "s1"
    ins = costmodel.parse_instr("\tv_dual_add_f32 v1, v2, v3 :: v_dual_mul_f32 v4, v5, v6", OPS)
    assert ins.defs == ["v1"] and ins.pair[0].defs == ["v4"]


def per_extra(lines_a, lines_b, n_extra, **kw):
    """Cycles per added instruction: loop control cancels in the difference of two loop sizes."""
    a = loop(lines_a, **kw)["loops"][0]["cycles_per_iteration"]
    b = loop(lines_b, **kw)["loops"][0]["cycles_per_iteration"]
    return (b - a) / n_extra


def test_dependent_chain_costs_its_latency():
    add = "\tv_add_f32_e32 v1, s0, v1"
    assert per_extra([add] * 16, [add] * 32, 16) == pytest.approx(OPS["ops"][-1]["latency"]["w64"], rel=1e-6)
    assert loop([add] * 16)["loops"][0]["bound"] == "latency"


def test_independent_chains_are_issue_bound():
    lines = [f"\tv_add_f32_e32 v{1 + i % 8}, s0, v{1 + i % 8}" for i in range(128)]
    assert per_extra(lines[:64], lines, 64) == pytest.approx(1.0, abs=0.01)   # one issue cycle each


def test_vopd_pair_is_one_issue_slot():
    pair = "\tv_dual_add_f32 v1, s0, v1 :: v_dual_add_f32 v2, s0, v2"
    assert per_extra([pair] * 8, [pair] * 16, 8) == pytest.approx(4.99, rel=0.01)   # both chains in one slot
    spread = [f"\tv_dual_add_f32 v{1 + 2 * i}, s0, v{1 + 2 * i} :: v_dual_add_f32 v{2 + 2 * i}, s0, v{2 + 2 * i}" for i in range(8)]
    assert per_extra(spread, spread * 2, 8) == pytest.approx(1.0, abs=0.01)


def test_waitcnt_waits_for_the_load_level():
    lines = ["\tbuffer_load_b32 v1, v1, s[8:11], 0 offen", "\ts_waitcnt vmcnt(0)", "\tv_add_f32_e32 v1, s0, v1"]
    l0 = per_extra(lines, lines * 2, 1, level="L0")
    l2 = per_extra(lines, lines * 2, 1, level="L2")
    assert l0 == pytest.approx(OPS["vmem_levels"]["L0"]["w64"] + 4.99, abs=0.01)
    assert l2 == pytest.approx(OPS["vmem_levels"]["L2"]["w64"] + 4.99, abs=0.01)


def test_lds_store_occupancy_delays_the_next_lds_op():
    lines = ["\tds_store_b32 v2, v3", "\tds_load_b32 v3, v4", "\ts_waitcnt lgkmcnt(0)"]
    cpi = loop(lines, wave=32)["loops"][0]["cycles_per_iteration"]
    assert cpi >= OPS["lds_busy"]["store"]["w32"] + 44


def test_exposed_latency():
    assert costmodel.exposed(91.0, 3.0, 1) == 91.0
    assert costmodel.exposed(91.0, 3.0, 4) == pytest.approx(22.75)
    assert costmodel.exposed(91.0, 30.0, 8) == 30.0
    # MB-063 smoke shape: latency / W down to the measured VMEM floor
    floor = OPS["vmem_wave_floor"]["w64"]
    assert costmodel.exposed(91.0, 3.0, 2, floor) == pytest.approx(45.5)
    assert costmodel.exposed(91.0, 3.0, 16, floor) == pytest.approx(floor)
    with pytest.raises(costmodel.CostModelError):
        costmodel.exposed(1, 1, 0)


@pytest.mark.skipif(not (AUDITS / "latency_table_ext_20261103.json").is_file(), reason="latency tables are local data")
def test_frozen_latencies_match_the_tables():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bco", ROOT / "scripts/build_costmodel_ops.py")
    bco = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bco)
    fresh = bco.build()
    frozen = json.loads((ROOT / "src/analysis/costmodel_ops.json").read_text())
    assert fresh["ops"] == frozen["ops"] and fresh["vmem_levels"] == frozen["vmem_levels"]


# Composition effects the per-opcode model does not express (costmodel_ops.json "known_gaps"):
# the wave64 u32->f32->u32 conversion pair costs 16 cycles measured vs 15 from its parts.
KNOWN_GAPS = {("MB-060-cvtu", 64), ("MB-061-cvtu", 64), ("MB-061-cvtumul", 64)}


@pytest.mark.skipif(not (AUDITS / "latency_table_ext_20261103.json").is_file() or not RUNS.is_dir(),
                    reason="latency tables and static audits are local data")
def test_known_answers_mb060_mb061():
    """Model steady-state cycles per DEPTH step, from each ladder's static ISA, vs the measured step."""
    ladders = json.loads((ROOT / "src/microbench/mechanisms/ladders.json").read_text())["ladders"]
    t60 = json.loads((AUDITS / "latency_table_20261103.json").read_text())["families"]
    t61 = json.loads((AUDITS / "latency_table_ext_20261103.json").read_text())["rows"]

    def measured(mb, wave):
        if mb.startswith("MB-060-"):
            return t60[mb[7:]]["stock-wave32" if wave == 32 else "stock"]["per_step_cycles"]
        if mb in ("MB-061-dpp", "MB-061-permx16"):     # three-DEPTH fits are biased: the -d7 slope
            mb += "-d7"
        r = t61.get(mb, {}).get("w32" if wave == 32 else "w64")
        if not r:
            return None
        return r["tail_step_cycles"] if mb.endswith("-d7") and r.get("tail_step_cycles") else r["step_cycles"]

    checked, off = 0, []
    for mb, lad in ladders.items():
        if not mb.startswith(("MB-060-", "MB-061-")) or "work_loop_gate" not in lad:
            continue
        if any(k in mb for k in ("chase", "vglc", "vatom")):     # level-dependent memory rows
            continue
        for slot in lad["profiles"]:
            wave = 32 if "32" in slot else 64
            xs, ys = [], []
            for v in lad["values"]:
                found = glob.glob(str(RUNS / f"*_{mb}_2026110*_static_v{v}_{slot.replace('@', '-w')}"))
                if not found:
                    break
                body = (Path(max(found, key=os.path.getmtime)) / "result.json.ir2.txt").read_text(errors="replace").splitlines()
                loops = costmodel.analyse(body, wave=wave, ops=OPS)["loops"]
                if len(loops) != 1:
                    break
                xs.append(v)
                ys.append(loops[0]["cycles_per_iteration"])
            m = measured(mb, wave)
            if len(xs) != len(lad["values"]) or m is None:
                continue
            mx, my = statistics.fmean(xs), statistics.fmean(ys)
            slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
            checked += 1
            if abs(slope / m - 1) > 0.05 and (mb, wave) not in KNOWN_GAPS:
                off.append((mb, slot, round(slope, 2), round(m, 2)))
    assert checked >= 190, checked
    assert not off, off
