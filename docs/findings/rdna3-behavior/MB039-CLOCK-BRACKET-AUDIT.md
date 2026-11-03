# MB-039 owner-local bracket audit and clocked-twin qualification design (2026-11-02)

## Question

Can `src/microbench/mechanisms/clock_twin.py` enforce an owner-local reported-ISA
`bracket_audit` between the same-session unclocked full-subgroup baseline
(`CLOCK=0`, `GUARD=1`) and the explicit-exit measured twin (`CLOCK=6`) across
all eight `stock-wave32@32`, `stock@64`, `stock-llvm@32`, and `stock-llvm@64` ×
`SERIAL=0, 1` cases, while rejecting malformed brackets in CPU fixtures?

## Frozen contract (`clock_twin.bracket_audit`)

Given `baseline_assembly` (`CLOCK=0`, `GUARD=1`), `twin_assembly` (`CLOCK=6`),
`gate` (`MB-039-full-baseline` `work_loop_gate`), and `serial` (`0` or `1`),
`bracket_audit` expands repeat markers and requires:

1. **Work-loop gate:** both `baseline_assembly` and `twin_assembly` pass
   `explore.work_loop_audit(asm, gate)` (`8` scalar `v_fma_f32` in the single
   backward-branch loop block).
2. **Loop equivalence to `CLOCK=0`:** the backward-branch loop block in
   `twin_assembly` has the exact same instruction count, opcode sequence, and
   consistent 1-to-1 physical register mapping as `baseline_assembly`, with
   **zero VGPR renames** (`vgpr_renames == {}`, allowing only SGPR loop-counter
   / multiplier renames caused by `r0` and `c0` remaining live across the loop).
3. **Counter & realtime ordering:** `twin_assembly` has exactly two
   `s_getreg_b32 ... HW_REG_SHADER_CYCLES` (`c0`, `c1`) and two
   `s_sendmsg_rtn_b64 ... REALTIME` (`r0`, `r1`) with line order
   `r0 < c0 < loop_start <= loop_end < c1 < r1`, and zero `s_sendmsg_rtn` or
   `s_waitcnt` instructions inside `(c0, c1)`.
4. **No hoisted/sunk work and explicit-exit completion:** all 8 `v_fma_f32`
   instructions in `twin_assembly` lie inside `[loop_start, loop_end]`; an
   explicit `s_cbranch_execz` occurs before `c0` and another occurs between
   `loop_end` and `c1` after `2` (`SERIAL=1`) or `8` (`SERIAL=0`) `v_cmp_*_f32`
   instructions; and all reduction `add_f32` (`SERIAL=0`) and output/stamp
   `buffer_store_*` instructions occur after `c1`.

## Planned verification

1. CPU unit tests (`src/microbench/mechanisms/tests/test_clock_bracket.py`)
   exercising a passing listing and rejecting failures of each rule above.
2. Recorded untimed GPU run (`--mode clock-twin-pilot --label mb039qualify01`)
   across `stock-wave32@32,stock@64,stock-llvm@32,stock-llvm@64` that compiles
   and validates `CLOCK=0` (`GUARD=1`, `full_subgroups=True`) alongside
   `CLOCK=1, 2, 6, 7` and enforces `bracket_audit` on all eight `CLOCK=6` pairs.
