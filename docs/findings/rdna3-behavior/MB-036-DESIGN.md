# MB-036 — exact FP32 serial and independent addition chains

Question: do four source-level vec2 additions compile to observable serial
versus independent FP32 chains while maintaining the existing exact output?
This is untimed qualification, not a latency or throughput measurement.

Every four steps add the input's two positive integral increments four times.
Serial mode adds all four to the input's initial xy value. Independent mode
adds once to each of four accumulators, one initialized from xy and three from
zero, then reduces them outside the loop. The oracle bounds ensure all sums
remain integers below 2^24, so the existing host closed form is exact. Both
perform eight scalar FP32 additions per four steps in source; independent mode
also needs six scalar reduction additions and more live values. The compiler
may fuse, split, pair or eliminate instructions, so inspect each final loop and
report register pressure, VOPD and loop/reduction differences.

Use 64 invocations × 256 iterations under `stock-wave32@32`,
`stock-wave32-novopd@32`, `stock-llvm@32`, `stock@64` and `stock-llvm@64`.
Retain actual code and profile identity, exact outputs and zero-work,
partial-write and corruption controls. A fault adds one extra increment per
loop group and must fail both oracles for all lanes in each mode/profile slot.
An eligible VOPD intervention needs a nonzero baseline and zero disabled
pairs at the same actual wave size; a vacuous or missing counter is not an
effect. Final loop opcode counts and dependency shape need separate checks;
no speed or architectural claim follows from static differences.

This adapts the dependent/independent instruction contrast audited in MB-034
from Abdelkhalik et al. §IV-A/V-A. It uses Vulkan/GLSL and host validation,
not their PTX, device clock or cycle estimates. Timing remains blocked pending
an enforced final-code gate and the repository clock/environment protocol.
