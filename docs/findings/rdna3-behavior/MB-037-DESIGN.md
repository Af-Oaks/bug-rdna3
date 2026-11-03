# MB-037 — exact FP16 chains and enforced work-loop qualification

Question: do four source-level `f16vec2` additions compile to observable serial
versus independent 16-bit floating-point chains with an enforced work-loop ISA
gate while preserving the exact output contract? This increment is untimed
qualification, not a latency or throughput measurement.

Every four steps add the input's two positive integral increments (`z <= 3`,
`w <= 5`) four times in IEEE-754 binary16 (`GL_EXT_shader_explicit_arithmetic_types_float16`)
from initial integer coordinates (`x0 <= 251`, `y0 <= 253`). Serial mode adds
all four to one `precise f16vec2` accumulator; independent mode adds once to
each of four accumulators and reduces them outside the loop before converting
back to `vec4` float32 output. With `max_exact_integer = 2048` (`2^11`), every
intermediate and final sum at 64 and 256 iterations (`<= 1533`, or `<= 653`
under the 64-step extra-add fault) is an exact integer in binary16 and agrees
bit-for-bit with the existing C++ and Python closed-form oracles.

Enforce `work_loop_gate` in `explore.py` before validation or timing and record
it in `backend_compare.py`: extract the backward-branch loop block from final
assembly, expand RADV repeat markers, split VOPD `::` halves, and require the
expected loop operation counts (weighting packed `v_pk_add_f16` as two scalar
FP16 additions and scalar `v_add_f16` as one, requiring eight per loop body in
MB-037, eight scalar FP32 adds in MB-036, four mul/shift/xor in MB-035, and
four multiplies in MB-034 where serial mode fails).

Qualify 64 invocations × 256 iterations under `stock-wave32@32`,
`stock-wave32-novopd@32`, `stock-llvm@32`, `stock@64` and `stock-llvm@64`, plus
`--mode fp16-chain-fault` at 64 × 64. Entry/exit conversions, the independent
reduction, packed versus scalar lowering and register use remain confounders.
Adapts Abdelkhalik et al. (arXiv:2208.11174, §IV-A/V-A) and the AMD RDNA3 ISA
guide; timing remains blocked pending clock-control gates and a timing protocol.
