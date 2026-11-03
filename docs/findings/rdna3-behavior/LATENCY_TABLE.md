# RDNA3 (gfx1101) per-instruction dependent-issue latency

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
| Conversion | `v_cvt_f32_u32` / `v_cvt_u32_f32` (per instruction, derived) | **4.99** (pair 9.97) | **5.49** (pair 10.98) | not stated |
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
