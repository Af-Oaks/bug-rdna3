# MB-040 — same-work TransUse placement and unfactored `exp2` consumer chains

Question: in an RDNA3 transcendental (`v_exp_f32`) loop where every step's output
accumulation directly consumes `t0 = exp2(x)` without `nir_opt_algebraic`
shared-multiplicand factoring, and total loop work is held constant at eight
`v_exp_f32` instructions and 48 scalar FP32 FMAs per pass, how many
`s_waitcnt_depctr` (`va_vdst`) hazard waits do ACO, ACO `nosched`, ACO
`forcedeps` and RADV-LLVM emit when the 32 independent filler FMAs are grouped
after the eighth `exp2` step (`ORDER=0`) versus interleaved between each
`t0 = exp2(x)` and its consumer `sum = fma(sum, vec2(t0), input_value.zw)`
(`ORDER=1`)? Untimed qualification only.

Inspection of retained `MB-024` NIR (`suite-full-mb-024_p0_v4_compile/result.json.ir0.txt`)
showed that `sum = fma(input_value.zw, vec2(t0), sum)` was factored by
`nir_opt_algebraic` into a pairwise sum of `t0` across all eight steps plus a
single final `vec2` FMA (`%86, %87`), leaving pairs of `fexp2` instructions
adjacent in NIR (`%40/%42`, `%53/%55`, `%67/%69`, `%80/%82`) and varying total
FMA work across `GAP = 0..6`.

Define `MB-040` (`src/microbench/mechanisms/kernel_transuse_samework.comp`) with
constant loop work across `ORDER = 0` and `ORDER = 1`:
- `x = t0 * zero` (`0.0` at runtime) and `t0 = exp2(x)` (`1.0` at runtime).
- `sum = fma(sum, vec2(t0), input_value.zw)` places `sum` in the multiplicand
  slot so `nir_opt_algebraic` cannot factor `sum` across steps while preserving
  the exact integer closed form `(x0 + n*z, y0 + n*w, z, w)`.
- Four independent filler chains `u0..u3` each execute eight `u = fma(u, one, x)`
  updates per loop pass (`32` filler FMAs + `16` `sum` FMAs = `48` scalar FMAs).
- `ORDER = 0` runs all eight `x = t0 * zero; t0 = exp2(x); sum = fma(...)` steps
  first, then runs eight rounds of `u0..u3` reading the eighth step's `x` (which
  depends on the seventh `exp2`, preventing hoisting into earlier `TransUse`
  gaps).
- `ORDER = 1` places one round of `u0..u3` (reading the current step's `x`)
  between `t0 = exp2(x)` and `sum = fma(sum, vec2(t0), input_value.zw)` in each
  of the eight steps.
- `work_loop_gate` requires `fp32_exp = 8` (`^v_exp_f32`) and `fp32_fma = 48`
  (`^v_fmac?_f32`: `1`, `^v_dual_fmac?_f32`: `2`) inside the backward-branch
  work loop.
- `-DFAULT=1` (`transuse-fault`) appends a ninth `exp2 + sum` step per pass
  (`fp32_exp = 9`, `fp32_fma = 50`), which must fail `work_loop_gate` and be
  rejected on all 64 lanes by both C++ and Python oracles.

Qualify untimed across `stock-wave32@32`, `stock-wave32-nosched@32`,
`stock-wave32-forcedeps@32`, `stock@64`, `stock-llvm@32` and `stock-llvm@64`.
Timing remains blocked pending E3/E4 clock grants.
