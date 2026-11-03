# MB-038 — exact FP32 FMA serial and independent chains

Question: do four source-level `vec2` fused multiply-adds compile to observable
serial versus independent FP32 FMA (`v_fmac_f32` / `v_fma_f32` /
`v_dual_fmac_f32`) chains under an enforced work-loop ISA gate while preserving
the exact integer output contract? This increment is untimed qualification, not
a latency or throughput measurement.

Every four steps compute `acc = fma(input_value.zw, one, acc)` four times, where
`one = vec2(uintBitsToFloat(0x3f800000u + (pc.iterations >> 31)))` equals `1.0`
at runtime (`pc.iterations < 2^31`) but stays opaque to compile-time constant
folding so the multiply-add cannot collapse to `v_add_f32`. Serial mode updates
one `precise vec2` accumulator four times; independent mode updates four
`precise vec2` accumulators once each and reduces them with three `vec2`
additions after the loop. Because `precise` enforces `NoContraction`, neither
backend may split `fma` into separate multiply/add instructions or reassociate
the loop chain, and all intermediate and final values remain exact integers
below `2^24` that agree bit-for-bit with the C++ and Python closed-form oracles.

Enforce `work_loop_gate` requiring eight scalar FP32 FMA operations
(`^v_(?:dual_)?(?:fma|fmac|fmaak|fmamk)_f32(?:_e\d+)?$`, weight 1) inside the
backward-branch work loop. Qualify 64 invocations × 256 iterations under
`stock-wave32@32`, `stock-wave32-novopd@32`, `stock-llvm@32`, `stock@64` and
`stock-llvm@64`, plus `--mode fma-chain-fault` at 64 × 64 (which adds a fifth
`vec2` FMA so `work_loop_gate` sees 10 != 8 and both oracles reject all 64
lanes). Outside-loop reduction additions, VOPD `v_dual_fmac_f32` pairing, 2- vs
3-operand encodings and VGPR demand remain confounders. Adapts Abdelkhalik et
al. (arXiv:2208.11174, §IV-A/V-A) and the AMD RDNA3 ISA guide; timing remains
blocked pending clock-control gates and a timing protocol.
