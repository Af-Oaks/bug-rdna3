# MB-039 explicit-exit loop bracket (`CLOCK=6`) and loop-spanning completion control (`CLOCK=7`)

Freeze before GPU execution:
1. `CLOCK=6` (explicit-exit measured bracket) places `r0 = clockRealtime2x32EXT()`
   and `c0 = clock2x32ARB()` before the 64-iteration FMA loop (immediately after
   the input-readiness early return `if (any(lessThanEqual(input_value, vec4(0.0))) || one.x < 1.0) return;`),
   and after the loop evaluates `valid = all(greaterThanEqual(a, vec2(0.0)))`
   (and `b, c, d` when `SERIAL == 0`), executes `if (!valid) return;`, and then
   reads `c1 = clock2x32ARB()` and `r1 = clockRealtime2x32EXT()` before the
   independent-chain reduction and output/stamp stores.
2. `CLOCK=7` (explicit-exit post-loop completion control with loop-spanning
   realtime) keeps `CLOCK=5`'s post-loop `if (!prevalid) return;`, `c0 = clock2x32ARB()`,
   clock-derived `threshold` (`0.5` or next float from `c0.x & 1u`),
   `if (!valid) return;`, `c1 = clock2x32ARB()`, and `r1 = clockRealtime2x32EXT()`,
   but places `r0 = clockRealtime2x32EXT()` before the 64-iteration FMA loop
   (matching `CLOCK=2` and `CLOCK=6`) so `r1 - r0` spans the full loop rather
   than a single post-loop check (`< 1` four-tick realtime quantum) and no
   `MSG_RTN_GET_REALTIME` instruction appears inside `[c0, c1]`.
3. `CLOCK=0..5` must retain byte-identical SPIR-V across `SERIAL=0,1` and `FAULT=0,1`.
4. Reported-listing criteria for `CLOCK=6` and `CLOCK=7` across
   `stock-wave32@32`, `stock@64`, `stock-llvm@32`, and `stock-llvm@64`:
   - exactly two `s_getreg_b32 ... HW_REG_SHADER_CYCLES` and two
     `s_sendmsg_rtn_b64 ... MSG_RTN_GET_REALTIME` instructions, with no
     realtime read between `c0` and `c1`;
   - an explicit `s_cbranch_execz` immediately before `c0` and before `c1`;
   - in `CLOCK=6`, the backward-branch loop block between `c0` and `c1` retains
     eight scalar `v_fma_f32` instructions, and in `CLOCK=7`, both `c0` and `c1`
     remain after the backward-branch loop block;
   - untimed `validate` passes exact outputs and stamp checks on all 32
     `SERIAL=0,1` × `CLOCK=1,2,6,7` × 4 profile cases, and `clock-twin-fault`
     (`FAULT=1`) is rejected by both output oracles on all 32 cases.
   No timing, overhead-equivalence, or uploaded-LLVM-byte claim follows from
   this untimed qualification.
