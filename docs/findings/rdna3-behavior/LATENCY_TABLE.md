# RDNA3 (gfx1101) per-instruction dependent-issue latency

Part 1 (MB-060, 17 families) is below as first measured; **part 2 (MB-061, 2026-11-03)**
extends it to 96 more rows and re-measures part 1's derived rows with measured helpers and
second constructions; it corrects one part 1 reading (the wave64 conversion).

**2026-11-03 · measured (clock-held exploratory).** RX 7800 XT (gfx1101), pinned Mesa
`6e3d8057` (RADV/ACO), clock profile `max` (top DPM level; 2,304 MHz held in every cell),
desktop detached (quiet run), 10 valid independent runs per unit. Source data:
`qf01_lat01`–`qf01_lat04`; table JSON
`data/microbench/mechanisms/quiet/audits/latency_table_20261103.json`; analysis
`scripts/analyze_latency_table.py`; kernel `src/microbench/mechanisms/kernel_latency.comp`
(ladders `MB-060-*`).

## What "latency" means here

**Dependent-issue latency:** the cycles between a VALU/SALU/memory instruction and the
earliest moment a dependent instruction can proceed, **as ACO compiles it** (its
`s_delay_alu` hints and hazard waits included). One 64-invocation workgroup runs one
dependent chain of DEPTH = 16/32/64 identity operations per loop pass (one wave64, or two
wave32 waves with nothing else to hide the dependency). Time per pass is fitted against
the number of chain instructions the frozen work-loop gate counted in the emitted loop;
the slope is ns per dependent instruction, times the held clock it is cycles. Loop control
and per-pass bookkeeping fall into the intercept. Every fit is linear within 0.4% (max
residual over the three DEPTHs); the 95% intervals are whole-run bootstrap intervals.
This is not throughput (issue rate with independent work), which earlier ladders measured
(MB-007/MB-009, VOPD and wave64 dual rate).

## Table

| Class | Instruction | wave32 cycles [95% CI] | wave64 cycles [95% CI] | What AMD documents (RDNA3 ISA guide) |
|---|---|---|---|---|
| FP32 VALU | `v_add_f32` | **4.99** [4.98, 4.99] | **4.99** [4.98, 4.99] | No cycle figure. `S_DELAY_ALU` encodes "dependent on VALU 1–4 back" (§5.7, Table 19), i.e. a dependency closer than 5 instructions may stall: consistent with 5 cycles |
| FP32 VALU | `v_mul_f32` | 4.99 [4.98, 4.99] | 4.99 [4.98, 4.99] | as above |
| FP32 VALU | `v_fma_f32` | 4.99 [4.98, 4.99] | 4.99 [4.98, 4.99] | as above |
| FP16 VALU | `v_add_f16` | 4.99 [4.98, 4.99] | 5.00 [5.00, 5.00] | as above |
| INT32 VALU | `v_add3_u32` (ACO fuses two dependent adds) | 4.99 [4.99, 4.99] | 4.99 [4.99, 5.00] | as above |
| INT32 VALU | `v_xor3_b32` | 4.99 [4.98, 4.99] | 4.98 [4.98, 4.99] | as above |
| INT32 VALU | `v_lshlrev_b32` | 4.99 [4.98, 4.99] | 4.99 [4.98, 4.99] | as above |
| INT32 VALU | `v_mul_lo_u32` | **8.01** [8.00, 8.02] | **8.01** [8.00, 8.01] | not stated |
| Conversion | `v_cvt_f32_u32` / `v_cvt_u32_f32` (per instruction, derived) | **4.99** (pair 9.97) | **5.49** (pair 10.98); *part 2: single conversions are 5.00, the +1 belongs to the pair* | not stated |
| Transcendental | `v_sqrt_f32` (+ ACO `s_waitcnt_depctr`) | **22.03** [22.00, 22.04] | **26.98** [26.97, 27.01] | `S_DELAY_ALU` codes 5–7 "dependent on previous trans. VALU"; wave64 takes "1 or 2 passes" (§5.7) |
| Transcendental | `v_rsq_f32` (+ depctr) | 22.01 [22.00, 22.03] | 26.99 [26.98, 27.00] | as above |
| Transcendental | `v_exp_f32` (+ depctr, derived: step − `v_mul_f32`) | 22.02 | 26.99 | as above |
| Transcendental | `v_log_f32` (+ depctr, derived: step − `v_add_f32`) | 22.00 | 27.01 | as above |
| SALU | `s_add_u32` (with ACO's `SALU_CYCLE_1` hint) | **2.02** [2.02, 2.02] | **2.02** [2.01, 2.02] | "SALU ops typically complete in a single cycle" (§5.7, codes 9–11) |
| Scalar memory | `s_buffer_load_b32`, scalar-cache hit (derived: step − SALU) | **≈38.0** (step 39.97) | ≈38.0 (step 40.00) | none |
| LDS | `ds_load_b32`, no bank conflict (derived: step − 2 VALU) | **≈44.2** (step 54.19) | ≈46.2 (step 56.21) | "as little as one cycle (wave32) or 2 cycles (wave64)" to issue, up to 64 with conflicts (§12.5): an issue cost, not a load-to-use latency |
| Vector memory | `buffer_load_b32`, L0 hit (derived: step − 1 VALU) | **≈85.9** (step 90.87) | ≈90.9 (step 95.89) | none |
| Clock read | `s_getreg SHADER_CYCLES` | — | — | "typical latency of around 8 cycles" (§3.4.10; not measured here) |

Derived rows subtract helper instructions measured in their own rows: transcendental
steps carry one `v_mul_f32`/`v_add_f32` (5 cycles); the conversion step carries one
`v_add_f32`; the LDS step carries `v_and_b32` + `v_lshlrev_b32` (both taken as 5); the
scalar step carries `s_lshl_b32` (taken as the SALU 2); the vector step carries
`v_add_lshl_u32` (taken as the 5-cycle `v_add3_u32`). Their uncertainty is the sum of the
rows involved (all intervals ≤ 0.05 cycles), plus the assumption that the helper has the
latency of its class.

## Readings

1. **Every simple VALU operation, FP32, FP16 and INT32, has a 5-cycle dependent latency,
   identical in wave32 and wave64.** Only the integer multiply (8) and, in wave64, the
   conversions (+0.5 each) differ. AMD's `S_DELAY_ALU` encoding (VALU 1–4 back) is the
   compiler-facing form of the same fact. An earlier unpinned estimate (MB-007: one
   dependent FP32 step about every 5.1 cycles) agrees.
2. **Transcendentals cost 22 cycles in wave32 and 27 in wave64** as ACO emits them, each
   followed by `s_waitcnt_depctr` (the TransUse hazard wait; see MB-016/MB-024). The +5 in
   wave64 is the second 32-lane pass that MB-009 inferred from throughput ("RDNA3 issues
   `v_exp_f32` to 32 lanes per pass, so wave64 pays it twice").
3. **A dependent SALU step costs 2 cycles** with ACO's `SALU_CYCLE_1` hint between the
   adds; AMD's "a single cycle" is the completion of one op, and the hint adds the wait.
4. **Memory, cache-hit cases:** scalar cache ≈38, LDS ≈44–46, vector L0 ≈86–91 cycles to
   use. Larger working sets are slower; MB-008 measured the per-iteration cost of a random
   dependent load at each level (L0 194–199, GL1 269–284, L2 381–421, Infinity Cache
   635–640, VRAM 800–850 cycles per iteration including its ~6 dependent ALU operations;
   unpinned clocks), which keeps the order and step sizes but is not an isolated
   load-to-use latency.

## Limits

- One device (gfx1101), one driver/compiler revision, `max` clock profile (2,304 MHz held;
  the firmware lowers the clock 1–2.5% under heavy ALU load at higher occupancy, not here).
- Latency as compiled by ACO: the hints and hazard waits ACO inserts are part of each
  number (deliberately: that is what real code pays). LLVM or a different hazard policy
  could give different transcendental numbers.
- Memory rows are hits on a zero-filled probe (every load in a chain reads the same
  address); per-level load-to-use latencies need a pointer-chase pattern the runner does
  not provide yet. LDS reads are conflict-free (one broadcast address).
- Some families could not be measured as written and are absent: `v_add_nc_u32` alone
  (ACO fuses dependent adds into `v_add3_u32`), a lone `v_xor_b32` (fused to `v_xor3_b32`),
  f32↔f16 and f32↔i32 conversions (NIR folds the round trips; `float(int(c))` became one
  `v_trunc_f32`).
- Two wave32 waves share the workgroup; with a 2-cycle SALU latency their interleaving
  could in principle hide part of a dependency, but wave32 and wave64 agree to 0.01 cycle.
- Clock-held exploratory: 10 valid quiet runs per unit, integrity- and per-cell-clock-
  audited, CV ≤ 0.09%, A/A within [0.9985, 1.0018]; no in-shader cycle counter
  (clocked twin) qualified, so cycles come from time × the held clock.

---

# Part 2 — MB-061 extension (2026-11-03)

**Measured (clock-held exploratory).** Same device, driver, profile and method as part 1;
kernel `src/microbench/mechanisms/kernel_latency_ext.comp` (part 1's kernel stays frozen),
ladders `MB-061-*` (96: 88 families + 8 seven-depth re-runs), quiet batches
`qf01_lat05`–`qf01_lat13`: **960/960 unit-runs valid**, integrity audits pass in every
batch, per-cell clock audit flags 0 cells (2,304 MHz held). Analysis
`scripts/analyze_latency_ext.py`; table JSON
`data/microbench/mechanisms/quiet/audits/latency_table_ext_20261103.json`.

**Method additions.** Every ladder's work-loop gate was frozen from a static audit of the
emitted loop (session `20261103-173831_microbench_mb061-latency-static`), which also gave
the exact per-step composition. Where a step needs helper instructions, the ladder freezes
them (`latency_helpers`), and the instruction is `(step − helpers) / target_per_step`
using **measured** helper rows (part 1 or part 2), not assumed ones. Uncertain rows got
second constructions (`cross_check`) and seven DEPTHs (8–128), with a long-chain slope
(DEPTH ≥ 32 only) where the small-DEPTH points carry loop overhead. Values are cycles,
wave32 / wave64, medians of 10 runs; 95% whole-run bootstrap intervals are in the JSON and
are ≤ ±0.05 cycle for every ALU row.

## Table (part 2)

| Class | Instruction (as ACO emits it) | wave32 | wave64 | How measured |
|---|---|---|---|---|
| FP32 | `v_sub_f32` (`v_subrev_f32`) | 4.98 | 4.98 | direct |
| FP32 | `v_min_f32`, `v_max_f32` | 5.02 | 5.02 | step − `v_mul_f32` |
| FP32 | `v_maxmin_f32` (clamp) | 5.02 | **6.02** | step − `v_mul_f32` |
| FP32 | `v_ldexp_f32` | 4.99 | 4.99 | direct |
| FP32 | `v_floor/ceil/trunc/rndne/fract_f32` | 5.02 | **6.01–6.03** | step − `v_add_f32` |
| FP32 | `v_cmp_neq_f32` → VCC → `v_cndmask_b32` (pair) | 6.00 | 7.01 | direct (pair) |
| Transcendental | `v_rcp_f32` (+ depctr) | 22.02 | 27.00 | direct |
| Transcendental | `v_sin_f32`, `v_cos_f32` (+ depctr) | 22.02–22.03 | 27.02 | step − 1 / 2 `v_mul_f32` |
| Transcendental | `v_exp_f32` (+ depctr) | 21.99 / 22.00 | 26.98 / 26.99 | two helpers (mul, sub): agree to 0.01 |
| Transcendental | `v_log_f32` (+ depctr) | 21.99 / 21.99 | 26.98 / 26.99 | two helpers (add, mul): agree to 0.01 |
| FP16 | `v_mul_f16`, `v_fma_f16` | 4.99 | 4.98–5.00 | direct |
| FP16 | `v_max_f16` | 5.02 | 5.02 | step − `v_mul_f16` |
| FP16 | `v_sqrt_f16`, `v_rcp_f16` (+ depctr) | 22.02–22.03 | 27.00 | direct |
| FP16 | `v_exp_f16`, `v_log_f16` (+ depctr) | 22.00 | 26.99 | step − `v_add_f16` / `v_mul_f16` |
| Packed FP16 | `v_pk_add_f16`, `v_pk_mul_f16`, `v_pk_fma_f16` | 4.98–4.99 | 5.00 | direct |
| FP64 | `v_add_f64`, `v_mul_f64`, `v_fma_f64` | **38.0** | **63.9** | direct |
| INT32 | `v_and_b32` | 5.01 | 5.01 | direct (two per step) |
| INT32 | `v_or3_b32` (ACO fuses two ors) | 4.99 | 4.99 | direct |
| INT32 | `v_sub_nc_u32` (`v_subrev_nc_u32`, unfused) | 5.00 | 4.99 | direct |
| INT32 | `v_lshrrev_b32`, `v_ashrrev_i32` | 5.00 | 4.98 | direct |
| INT32 | `v_min_u32`, `v_max_u32` | 5.02–5.03 | 5.01–5.02 | step − `v_lshlrev_b32` |
| INT32 | `v_cmp_ne_i32` → VCC → `v_cndmask_b32` (pair) | 6.00 | 7.01 | direct (pair) |
| INT32 | `v_add_lshl_u32` | 5.01 | 5.01 | direct |
| INT32 | `v_mul_hi_u32` | **8.00** | **11.04** | step − `v_add_nc_u32` (taken as `v_sub_nc_u32`) |
| INT32 | `v_mul_u32_u24` / `v_mad_u32_u16` (ACO alternates) | 4.98 | 4.98 | direct |
| INT32 | `v_bfe_u32`, `v_bfi_b32`, `v_bfrev_b32`, `v_bcnt_u32_b32` | 4.97–4.99 | 4.98–5.00 | direct |
| INT32 | `v_ctz_i32_b32` (findLSB) | 5.00 | 5.02 | step − `v_add_nc_u32` |
| INT32 | findMSB(uint) step: `v_clz_i32_u32` + `v_sub_co_u32` + `v_cndmask` + `v_add` | 20.04 | 34.00 | direct (as compiled) |
| INT64 | 64-bit add step: `v_add_co_u32` + `v_add_co_ci_u32` | 6.00 | 7.02 | direct (carry via VCC) |
| INT16 | `v_add_nc_u16`, `v_pk_add_u16` | 4.98–4.99 | 4.98 | direct |
| Conversion | `v_cvt_f32_u32`, `v_cvt_u32_f32`, `v_cvt_f32_i32`, `v_cvt_i32_f32` | 4.98–5.00 | 4.98–5.00 | direct (single, fixed point 0) |
| Conversion | f32→f16: `v_cvt_f16_f32` (wave32) / `v_fma_mixlo_f16` (wave64) | 5.02 | 6.02 | step − zero-extend (taken as `v_add_nc_u16`) |
| Conversion | f16→f32: `v_cvt_f32_f16` (wave32) / `v_fma_mix_f32` (wave64) | 4.98 | 5.00 | direct |
| Conversion | u32→f32→u32 pair | 10.00 / 10.02 | 11.00 / 11.01 | two helpers (mul, add): agree to 0.02 |
| SALU | `s_mul_i32` | **3.00** | 3.00 | direct |
| SALU | `s_xor_b32`, `s_and_b32`, `s_min_u32`, `s_lshl_b32`, `s_bcnt1_i32_b32`, `s_ctz_i32_b32` | 1.98–2.02 | 1.98–2.02 | direct or step − `s_lshl`/`s_add` |
| SALU | `s_cmp_lg_i32` → SCC → `s_cselect_b32` (pair) | 3.99 | 3.99 | direct (pair) |
| SALU | 64-bit add step: `s_add_u32` + `s_addc_u32` | 3.00 | 3.00 | direct |
| VGPR→SGPR | `v_readfirstlane_b32`, `v_readlane_b32` | 6.00 | 7.02 | step − `v_add_nc_u32` (SGPR operand) |
| Cross-lane | `v_mov_b32` DPP quad_perm | **6.0** | 6.0 | long-chain slope (7 DEPTHs; 3-DEPTH fit 5.7) |
| Cross-lane | `v_permlanex16_b32` | ≈5.95 | ≈5.97 | long-chain slope (3-DEPTH fit 5.5) |
| Cross-lane | `ds_bpermute_b32` (wave32 subgroupShuffle) | 36.1–36.2 | — | direct, 3 and 7 DEPTHs |
| Cross-lane | wave64 subgroupShuffle step (2 `ds_bpermute` + `v_permlane64` + `v_cndmask`) | — | 85.4 | direct (as compiled) |
| LDS | `ds_load_b32` | **44.05–44.20** | **46.06–46.21** | three constructions (broadcast/lane-distinct, measured helpers) |
| LDS | `ds_add_rtn_u32` (lane-distinct) | 46.2 | 49.3 | step − add/and/shift |
| LDS | `ds_store_b32` then `ds_load_b32`, same address | 52.2 | 56.2 | step − add/and/shift |
| Scalar memory | `s_buffer_load_b32`, scalar-cache hit | **37.96** | 37.97 | step − measured `s_lshl_b32` |
| Scalar memory | `s_buffer_load_b32`, 2 MiB pointer chase | ≈193–205 | ≈192–204 | 3 and 7 DEPTHs, tail slope (not linear: line sharing) |
| Vector memory | `buffer_load_b32` L0 hit, one line | 82.8 | 84.8 | LCG chase, 8 KiB |
| Vector memory | `buffer_load_b32` L0 hit, 64 lanes over 8 lines | **86.0** | **91.1** | step − measured `v_add_lshl_u32` |
| Vector memory | GL1 hit (chase 128 KiB) | ≈129 | ≈131 | LCG chase |
| Vector memory | L2 hit | **≈231–244** | ≈231–254 | chase 2 MiB (tail 232–234), `glc` one address (239 / 231), `glc` 8 lines (244 / 254) |
| Vector memory | Infinity Cache hit (chase, 16–32 MiB visited of 128 MiB) | ≈369 | ≈386 | LCG chase (fit 0.7%) |
| Vector memory | `buffer_atomic_add_u32 glc` returning (L2 atomic) | 279 | 296 | step − measured `v_add_lshl_u32` |

## Readings (part 2)

1. **Every simple 32-bit and 16-bit VALU op is 5 cycles in both wave sizes.** Bitfield,
   bit count, shifts, min/max, logic, 16-bit, packed FP16, 24-bit multiplies, ldexp and the
   single conversions all fall within 4.97–5.03.
2. **A wave64 surcharge of +1 exists for a specific set:** the rounding ops
   (floor/ceil/trunc/rndne/fract), `v_maxmin_f32`, f32→f16 (`v_fma_mixlo_f16`), every
   VCC-mediated pair (cmp→cndmask, 64-bit carry), `v_readlane`/`v_readfirstlane`, and the
   conversion pair. `v_mul_hi_u32` pays +3 (8 → 11) while `v_mul_lo_u32` does not (8 / 8).
   Transcendentals pay +5 (second 32-lane pass) and FP64 pays +26 (38 → 64).
3. **Transcendentals are uniform**: rcp, sqrt, rsq, exp, log, sin and cos, FP32 and FP16,
   all 22 cycles (wave32) / 27 (wave64) with ACO's TransUse wait. Two constructions agree
   to 0.01 cycle for exp and log.
4. **FP64 is 38 / 64 cycles**, about 7.6× / 12.8× a FP32 op: gfx1101 has no full-rate FP64.
5. **SALU**: 2 cycles per dependent op (with ACO's `SALU_CYCLE_1` hints), `s_mul_i32` 3,
   a compare-select pair through SCC 4.
6. **Cross-lane**: DPP and permlane moves cost 6 (one more than a plain VALU op: the DPP
   read), a lane read to SGPR 6 / 7, `ds_bpermute` 36 (LDS hardware without the memory).
7. **Memory ladder (vector, one address, cycles to use)**: L0 ≈83, GL1 ≈129, L2 ≈235,
   Infinity Cache ≈370–386; LDS 44; scalar cache 38. Each lane spreading over 8 lines adds
   3–6 cycles at L0. An L2 atomic with return costs ≈279–296. MB-008's unpinned
   per-iteration figures (with ~6 ALU ops) keep the same order.

## Corrections and confirmations of part 1

- **Conversions in wave64**: part 1 derived 5.49 per conversion from the u32→f32→u32 pair.
  Single conversions are **5.00** in wave64 too; the pair costs 11 (vs 10 in wave32), so the
  extra cycle belongs to the dependent pair, not to each conversion.
- **LDS load** (part 1 ≈44.2 / 46.2 with assumed helpers): confirmed at 44.05–44.20 /
  46.06–46.21 by three constructions with measured helpers (`v_and_b32` 5.01, `v_lshlrev`
  4.99, `v_sub_nc_u32` 5.00).
- **Scalar load** (part 1 ≈38.0 with `s_lshl` assumed 2.02): `s_lshl_b32` measured 2.00
  (3 and 7 DEPTHs) → 37.96.
- **Vector L0 load** (part 1 ≈85.9 / 90.9 with the helper assumed 5): `v_add_lshl_u32`
  measured 5.01 → 86.01 / 91.07; a one-line chase gives 82.8 / 84.8.
- **exp/log** (part 1 derived from one helper each): second helpers agree to 0.01 cycle.

## Not measurable as constructed (static audits, 2026-11-03)

- `exp2(log2(t))` pairs: NIR folds `exp2(log2(t))` and `log2(exp2(a))`, also with an add or
  an integer xor between (no pair row; exp and log are measured separately twice each).
- A lone `v_add_nc_u32` / `v_xor_b32` chain (ACO fuses to `v_add3_u32` / `v_xor3_b32`);
  the unfused `v_sub_nc_u32` (5.00) and `v_and_b32` (5.01) stand for the class.
- f32↔f16 round trips (NIR folds them); single conversions with a free bit cast are used.
- Instructions with no compute-shader path in this runner: image sampling and texture
  filtering, interpolation, exports, `s_getreg` clock reads (AMD: about 8 cycles).

## Limits (part 2)

As part 1, plus: helper subtraction assumes the helper keeps its own latency on the step's
critical path; where a helper was not measurable in isolation it is proxied by a row of the
same class (lone `v_add_nc_u32` by `v_sub_nc_u32`; the 16-bit zero-extend by
`v_add_nc_u16`), named in the table. Pointer chases on the LCG probe share lines between
visited elements, so the L2 and scalar chases are not linear in DEPTH (fit 2.4–5.0%); the
table gives the range across constructions there instead of one number. The Infinity Cache
row depends on the visited footprint staying between L2 (4 MiB) and the 64 MiB cache.

---

# Addendum — operand kind, interleaving and loop overhead (MB-064, 2026-11-04)

The table's chains use an SGPR or constant second operand. MB-064 (quiet smoke `join_t2_mb064`,
10/10 valid runs per unit, `max`) times a dependent `v_add_f32` chain with an SGPR or a VGPR operand,
one chain or two interleaved: **4.99 cycles per step in every case** (wave32 and wave64); MB-036u's
exact loop (two chains, operands loaded from the input buffer) costs 5.24. Operand kind and
interleaving therefore do not change the 5-cycle VALU latency.

Every latency fit's intercept is the per-pass loop overhead: 34–41 cycles for short-latency chains
(10 for FP64, whose 64-cycle latency overlaps it). A static model that overlaps loop control with
the chain predicts ~0; a taken back-edge that delays the next pass's first issue by ~38 cycles
(fitted, `src/analysis/costmodel_ops.json` `branch_taken`) reproduces them. It is a loop-structure
cost, not an instruction latency, and it dominates loops shorter than ~40 cycles of work.
