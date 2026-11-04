#!/usr/bin/env python3
"""Generate src/analysis/costmodel_ops.json from the measured latency tables (join tooling T2).

The cost model (src/analysis/costmodel.py) needs, per opcode, a result latency (wave32 and
wave64), an issue cost, a unit and operand roles. Latencies come from the MB-060/MB-061 table
JSONs (data/microbench/mechanisms/quiet/audits/, local data); this script resolves each rule's
`source` row once and freezes the numbers, with the row name, into the tracked JSON, so the
model does not read local data and every number stays traceable. Rules are ordered: the first
regex that matches a mnemonic wins; `catch_all` rules mark defaults counted as "unknown" in
coverage reports. Re-run after a latency table changes; tests/test_costmodel.py checks the
frozen values against the tables when they are present.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDITS = ROOT / "data/microbench/mechanisms/quiet/audits"
OUT = ROOT / "src/analysis/costmodel_ops.json"


def tables() -> tuple[dict, dict]:
    t60 = json.loads((AUDITS / "latency_table_20261103.json").read_text())["families"]
    t61 = json.loads((AUDITS / "latency_table_ext_20261103.json").read_text())["rows"]
    return t60, t61


def row(t60: dict, t61: dict, name: str) -> dict[str, float]:
    """Cycles per instruction (w32, w64) of a measured row: MB-060-<fam> or MB-061-<fam>."""
    if name.startswith("MB-060-"):
        fam = t60[name[7:]]
        return {"w32": fam["stock-wave32"]["cycles_per_chain_instr"], "w64": fam["stock"]["cycles_per_chain_instr"]}
    r = t61[name]
    out = {}
    for w in ("w32", "w64"):
        cell = r.get(w) or {}
        # Seven-depth re-runs (-d7): the long-chain slope (small-DEPTH loop overhead excluded).
        v = cell.get("tail_step_cycles") if name.endswith("-d7") else None
        if v is None:
            v = cell.get("instr_cycles")
        out[w] = v
    for w, o in (("w32", "w64"), ("w64", "w32")):
        if out[w] is None:       # single-slot ladders (MB-061-bperm is wave32 only): the other size, a proxy
            out[w] = out[o]
    return out


def build() -> dict:
    t60, t61 = tables()
    R = lambda n: row(t60, t61, n)
    fadd = R("MB-060-fadd")
    # VALU -> SGPR/VCC result: cmp->cndmask pair minus the 5-cycle cndmask (MB-061-fcnd: 6.00 / 7.01).
    pair = R("MB-061-fcnd")
    to_sgpr = {w: pair[w] - fadd[w] for w in ("w32", "w64")}
    s_pair = R("MB-061-scsel")                     # s_cmp -> SCC -> s_cselect: 3.99
    salu = R("MB-060-sadd")
    l2 = R("MB-061-vglc1")
    rules = [
        # (regex, unit, latency source / value, note)
        (r"^s_(waitcnt|delay_alu|nop|clause|set_inst_prefetch_distance|code_end|endpgm|branch|cbranch|barrier|sendmsg|setprio|sleep|inst_prefetch|dcache|icache|trap|wait_idle|ttracedata)",
         "control", None, "control flow and waits: modelled explicitly, no result"),
        (r"^v_dual_", "valu", "MB-060-fadd", "VOPD half: VALU latency (split on '::')"),
        (r"^v_(exp|log|rcp|rsq|sqrt|sin|cos)(_iflag)?_f(16|32)", "trans", "MB-060-sqrt", "transcendental incl. ACO's TransUse depctr wait (22 / 27)"),
        (r"^v_(rcp|rsq|sqrt)_f64", "trans64", None, "FP64 transcendental: not measured; taken as FP64 add (MB-061-dadd) - proxy"),
        (r"^v_\w+_f64", "valu64", "MB-061-dadd", "FP64 VALU: 38 / 64"),
        (r"^v_(floor|ceil|trunc|rndne|fract)_f(16|32)", "valu", "MB-061-floor", "rounding: wave64 +1"),
        (r"^v_(maxmin|minmax|med3)_", "valu", "MB-061-fmed3", "3-operand min/max: wave64 +1"),
        (r"^v_fma_mix(lo|hi)_f16", "valu", "MB-061-cvtf16f32", "f32->f16 as ACO's wave64 emits it: wave64 +1"),
        (r"^v_fma_mix_f32", "valu", "MB-061-cvtf32f16", "f16->f32 as ACO's wave64 emits it: 5 / 5"),
        (r"^v_mul_lo_u32", "valu", "MB-060-imul", "32-bit multiply: 8 / 8"),
        (r"^v_mul_hi_(u|i)32|^v_mad_(u|i)64_(u|i)32", "valu", "MB-061-imulhi", "high multiply 8 / 11 (mad64 by proxy)"),
        (r"^v_cmpx?_", "valu_sdst", "to_sgpr", "compare: VCC/SGPR result 1 / 2 cycles after issue (cmp->cndmask pair - cndmask)"),
        (r"^v_(add|sub|subrev)_co(_ci)?_u32|^v_(add|sub|subrev)c_", "valu_carry", "MB-060-fadd", "carry ops: VGPR 5, carry out like a compare"),
        (r"^v_(readfirstlane|readlane)_b32", "valu_to_salu", "MB-061-v2s", "VGPR->SGPR lane read: 6 / 7"),
        (r"^v_writelane_b32", "valu", "MB-060-fadd", "SGPR->lane write: VALU"),
        (r"^v_(permlane|permlanex)\w*|\w+_dpp$", "valu", "MB-061-dpp-d7", "cross-lane move: 6 (long-chain slope)"),
        (r"^v_mov_b32_dpp|^v_\w+_dpp", "valu", "MB-061-dpp-d7", "DPP: 6"),
        (r"^ds_(bpermute|permute|swizzle)", "lds", "MB-061-bperm", "LDS crossbar permute: 36 (swizzle by proxy)"),
        (r"^ds_(store|write)", "lds_store", None, "LDS store: no result"),
        (r"^ds_\w+_rtn_|^ds_(cmpst|wrxchg|cmpstore)", "lds", "MB-061-ldsatom", "LDS atomic with return: 46 / 49"),
        (r"^ds_(add|sub|inc|dec|min|max|and|or|xor|rsub)_", "lds_store", None, "LDS atomic without return: no result"),
        (r"^ds_(load|read)|^ds_bvh|^lds_param_load|^lds_direct_load", "lds", "MB-061-lds", "LDS load: 44 / 46 (param/direct loads by proxy)"),
        (r"^ds_", "lds", "MB-061-lds", "other LDS: proxy LDS load"),
        (r"^s_(buffer_)?load_|^s_(scratch|atc)_load", "smem", "MB-061-smem", "scalar load, scalar-cache hit: 38"),
        (r"^(buffer|global|flat|scratch|tbuffer)_atomic", "vmem_atomic", "MB-061-vatom", "VMEM atomic (with glc: result): L2 279 / 296"),
        (r"^(buffer|global|flat|scratch|tbuffer)_(store|write)", "vmem_store", None, "VMEM store: no result"),
        (r"^(buffer|global|flat|scratch|tbuffer)_load", "vmem", "level", "VMEM load: latency of the chosen cache level"),
        (r"^image_(sample|gather|load|bvh|msaa_load|get_resinfo|get_lod)", "vmem", "level", "image fetch: VMEM level latency (texture filtering not measured: proxy)"),
        (r"^image_(store|atomic)", "vmem_store", None, "image store/atomic: no result"),
        (r"^exp\b|^export", "export", None, "export: no result"),
        # Explicit families (each tied to the measured row of its class; the catch-alls below then
        # mark only unrecognised opcodes as unknown).
        (r"^v_(add|sub|subrev|mul|mul_legacy|fma|fmac|fmaak|fmamk|mac|mad|min|max|ldexp|fma_legacy|dot2\w*)_(f32|f16|dx9_zero_f32)", "valu", "MB-060-fadd", "FP32/FP16 arithmetic: 5 (MB-060 fadd/fmul/ffma, MB-061 fsub/fmin/fmax/ldexp/hmul/hfma)"),
        (r"^v_pk_", "valu", "MB-061-pkadd", "packed 16-bit: 5 (MB-061 pk_add/mul/fma f16, pk_add_u16)"),
        (r"^v_(add|sub|subrev)_nc_(u|i)(32|16)|^v_(add|sub|subrev)_(u|i)16|^v_add3_u32|^v_xad_u32|^v_(lshl_add|add_lshl|lshl_or|and_or|or3|xor3|xnor|not|and|or|xor|bfrev|bfe|bfi|bfm|alignbit|alignbyte|lshlrev|lshrrev|ashrrev|lshl|lshr|ashr|min|max|med3|min3|max3|sad|msad|perm|cvt_pk|cvt_pknorm|cvt_off|bcnt|mbcnt|ctz|clz|cls|ffbh|ffbl|mul_u32_u24|mul_i32_i24|mul_hi_u32_u24|mul_hi_i32_i24|mad_u32_u24|mad_i32_i24|mad_u32_u16|mad_u16|mad_i16|mul_lo_u16|cubeid|cubesc|cubetc|cubema|frexp|ldexp|sat_pk|pack_b32|swap|swaprel)\w*", "valu", "MB-061-isub", "integer / bit / 24-bit / pack ops: 5 (MB-061 isub, iand, ior, shifts, bfe/bfi/bfrev, bcnt, ctz, mul_u24, u16)"),
        (r"^v_cvt_\w+", "valu", "MB-061-cvtf32u", "conversion: 5 (MB-061 single conversions)"),
        (r"^v_(mov|movrel\w*|cndmask|accvgpr\w*)_", "valu", "MB-060-fadd", "moves and selects: 5 (v_cndmask measured inside MB-061-fcnd; v_mov is a proxy, ACO removes chains of moves)"),
        (r"^v_interp_|^v_(pipeflush|nop)", "valu", "MB-060-fadd", "interpolation / misc VALU: proxy 5 (graphics only, not measurable in compute)"),
        (r"^s_(mov|movk|cmov|cmovk|movrel|movreld|add|addc|addk|sub|subb|mulk|and|or|xor|andn2|orn2|andn1|orn1|nand|nor|xnor|not|lshl|lshr|ashr|bfe|bfm|min|max|abs|absdiff|cselect|bcnt|ff0|ff1|flbit|ctz|clz|cls|brev|sext|pack|getpc|setpc|swappc|wqm|quadmask|bitset|bitreplicate|lshl\d_add|\w+_saveexec|bitcmp|getreg|setreg|setvskip|version|round_mode|denorm_mode)\w*", "salu", "MB-060-sadd", "SALU families: 2 (MB-060 sadd; MB-061 sxor, sand, smin, sshl, sbcnt, sff1)"),
        (r"^s_mul_", "salu", "MB-061-smul", "SALU multiply: 3"),
        (r"^s_cmp", "salu_scc", "s_cmp", "SALU compare: SCC after s_cmp->s_cselect pair - SALU"),
        (r"^s_", "salu", "MB-060-sadd", "SALU: 2 (with ACO's SALU_CYCLE hints)"),
        (r"^v_", "valu", "MB-060-fadd", "VALU default: 5"),
    ]
    # Carry out read as data (v_add_co_ci): 64-bit add step minus one issue cycle (MB-061-i64add 6.00 / 7.02).
    i64 = t61["MB-061-i64add"]
    carry = {"w32": i64["w32"]["step_cycles"] - 1.0, "w64": i64["w64"]["step_cycles"] - 1.0}
    # s_waitcnt_depctr va_vcc (ACO emits it in wave64 between a VALU VCC write and its reader):
    # VCC write completion = findMSB(uint) step - clz - cndmask - add (MB-061-ffbh, 3 x 5-cycle VALU).
    ffbh = t61["MB-061-ffbh"]
    va_vcc = {"w32": carry["w32"], "w64": ffbh["w64"]["step_cycles"] - 3 * fadd["w64"]}
    # LDS pipe occupancy per operation (the next LDS op starts no earlier than start + busy):
    # - a store: in MB-061-ldsrt the store issues as soon as its data is back and the load ~3 VALU
    #   later, so the load waits for the store's occupancy: busy = ldsrt step - LDS load latency;
    # - a wave64 ds_bpermute: in MB-061-bperm64 the second bpermute waits for the first (the
    #   v_permlane64 runs in parallel): busy = step - ds_bpermute latency - v_cndmask.
    ldsrt = t61["MB-061-ldsrt"]
    lds_load = R("MB-061-lds")
    store_busy = {w: ldsrt[w]["step_cycles"] - lds_load[w] for w in ("w32", "w64")}
    bperm = R("MB-061-bperm")["w32"]
    bperm64_busy = t61["MB-061-bperm64"]["w64"]["step_cycles"] - bperm - fadd["w64"]
    lds_busy = {"default": {"w32": 1.0, "w64": 1.0}, "store": store_busy,
                "bpermute": {"w32": 1.0, "w64": bperm64_busy}}
    smoke = json.loads((AUDITS / "throughput_smoke_20261104.json").read_text())["units"]["MB-063-vmem.hide"]
    vmem_floor = {"w32": smoke["stock-wave32"]["series"]["0"]["cycles"], "w64": smoke["stock"]["series"]["0"]["cycles"]}
    levels = {"L0": R("MB-061-vmem"), "L0_1line": R("MB-061-chase_l0"), "GL1": R("MB-061-chase_gl1"),
              "L2": l2, "IC": R("MB-061-chase_ic"),
              "VRAM": {"w32": 800.0, "w64": 800.0}}
    ops = []
    for rx, unit, src, note in rules:
        if src is None:
            lat = None
        elif src == "to_sgpr":
            lat = to_sgpr
        elif src == "s_cmp":
            lat = {w: s_pair[w] - salu[w] for w in ("w32", "w64")}
        elif src == "level":
            lat = "level"
        else:
            lat = R(src)
        if unit == "trans64":
            lat = R("MB-061-dadd")
        ops.append({"match": rx, "unit": unit, "latency": lat, "source": src, "note": note,
                    "catch_all": rx in (r"^s_", r"^v_", r"^ds_")})
    return {"generated_by": "scripts/build_costmodel_ops.py",
            "tables": ["data/microbench/mechanisms/quiet/audits/latency_table_20261103.json",
                       "data/microbench/mechanisms/quiet/audits/latency_table_ext_20261103.json"],
            "valu_to_sgpr": to_sgpr,
            "valu_to_sgpr_note": "VCC/SGPR mask from a compare, read by v_cndmask / branches: cmp->cndmask pair - cndmask (MB-061-fcnd)",
            "carry_latency": carry,
            "carry_note": "carry out read as data by v_add_co_ci / subb: MB-061-i64add step - 1 issue cycle",
            "depctr_va_vcc": va_vcc,
            "depctr_note": "s_waitcnt_depctr with va_vcc = 0 waits until the last VALU VCC write completes (start + this); va_vdst/va_sdst waits are covered by result latencies",
            "lds_busy": lds_busy,
            "lds_busy_note": "LDS pipe occupancy before the next LDS op may start: store = MB-061-ldsrt step - LDS load latency; wave64 bpermute = MB-061-bperm64 step - bpermute - cndmask; others 1 (MB-062-lds measures loads)",
            "branch_taken": {"cycles": 38.0, "source": "fit 2026-11-04: per-pass intercepts of the MB-060/061/064 `lat` ladders (40 of 182 ladder-slots, seeded sample): model minus measured median ~0 at 37.7, mean abs 3.6 cycles", "note": "a taken loop back-edge delays the next pass's first issue (fetch redirect); long latencies in flight overlap it"},
            "vmem_wave_floor": vmem_floor,
            "vmem_wave_floor_note": "per-wave cycles per dependent L0 load at full occupancy (MB-063-vmem smoke, join_t3_smoke01): the hiding curve's floor; exposed() never goes below it",
            "known_gaps": ["wave64 u32->f32->u32 conversion pair: 16 measured vs 15 from the single conversions (MB-061-cvtu/cvtumul): a composition effect the per-opcode model does not express"],
            "vmem_levels": levels,
            "vmem_level_note": "VRAM 800 is MB-008's unpinned per-iteration figure (incl. ~6 ALU ops): an upper proxy, not measured as load-to-use",
            "issue": {"default": 1, "note": "one issue cycle per instruction (VOPD pair = one); MB-062 measures the real issue interval"},
            "ops": ops}


def main() -> int:
    data = build()
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(data['ops'])} rules)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
