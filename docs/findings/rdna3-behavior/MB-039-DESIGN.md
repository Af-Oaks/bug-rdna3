# MB-039 — multiplicand-accumulated FP32 FMA chains

Question: does placing the accumulator in the multiplicand slot of `fma(acc,
one, step)` preserve all eight scalar FP32 FMA operations across both serial and
independent chains under `work_loop_gate` and reject the 10-FMA fault arm across
ACO and LLVM? This increment is untimed qualification, not a latency or
throughput measurement.

In MB-038, addend-accumulated `acc = fma(input_value.zw, one, acc)` compiled to
eight scalar `v_fmac_f32` / four `v_dual_fmac_f32` operations in independent
mode (`SERIAL = 0`), but collapsed to two scalar FMAs plus `v_mul_f32_e64 v1,
s0, 4.0` in serial mode (`SERIAL = 1`) and eight FMAs in the `SERIAL = 0, FAULT
= 1` arm. Inspection of the SPIR-V and NIR (`result.json.ir0.txt`) showed that
`glslangValidator` does not emit `OpDecorate ... NoContraction` on
`OpExtInst ... Fma` even when the target variable is declared `precise`, so
`lib/mesa/src/compiler/nir/nir_opt_algebraic.py` line 240
(`(('~ffma', a, b, ('ffma(is_used_once)', a, c, d)), ('ffma', a, ('fadd', b, c), d))`)
factors sequential `ffma` calls whose shared accumulator sits in the addend
slot.

MB-039 (`kernel_fma_multiplicand.comp`) instead computes
`acc = fma(acc, one, input_value.zw)`, where `one =
vec2(uintBitsToFloat(0x3f800000u + (pc.iterations >> 31)))` equals `1.0` at
runtime. Because each step interleaves multiplication by runtime-opaque `one`
and addition of `input_value.zw`, neither `nir_opt_algebraic` nor LLVM can
factor sequential updates on the same accumulator, while every runtime step still
computes `acc * 1.0 + step = acc + step` on exact integers below `2^24`. Because
`input_value.zw` is loop-invariant and cannot be overwritten in place as the
addend destination of 2-operand `v_fmac_f32`, this formulation is expected to
emit 3-operand VOP3 `v_fma_f32` (`VOPD = 0` inside the work loop).

Qualify 64 invocations × 256 iterations under `stock-wave32@32`,
`stock-wave32-novopd@32`, `stock-llvm@32`, `stock@64` and `stock-llvm@64`, plus
`--mode fma-chain-fault` at 64 × 64, requiring `10/10` normal cases to pass
`work_loop_gate` (`8` scalar `v_fma_f32` ops) and `10/10` fault cases to fail
`work_loop_gate` (`10 != 8`) and both output oracles. Outside-loop reduction
additions, VOP3 encoding and register pressure remain confounders; timing stays
blocked pending clock-control gates and a timing protocol.
