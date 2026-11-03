# MB-034 — integer dependency versus independent chains

Question: do four equal-count source-level uint32 affine updates compile as a
single dependency chain versus four independent chains, while retaining a
checkable result? This increment is untimed qualification, not a latency or
throughput measurement.

For every four work steps, both arms execute four updates of
`f(x) = 1664525*x + 1013904223` modulo 2^32. Serial mode applies all four to
one state; independent mode applies one each to four distinct initial states.
Both perform four identical useful vector additions. An independent affine
exponentiation-by-squaring calculation checks the final state(s) and folds a
persistent mismatch into the existing exact output. Reference work differs
between modes and is a timing confounder. The expected result is derived from
the original multiplier, while a fault arm changes the multiplier only in the
work loop; both oracles must reject that fault, not a generic crash.

Qualify both modes under RADV/ACO and RADV LLVM at wave32 and wave64 with 64
invocations × 256 iterations; retain SPIR-V, executable identities, resources,
opcode counts, negative controls and exact readbacks. Inspect the final loop
for actual instruction count, operand dependencies and opcode lowering;
optimizing away, merging, or changing source operations is a failed mechanism
gate, not a zero-cost result. Test the fault arm in all eight mode/profile
combinations. No cycles/op, instruction-latency, throughput or cross-backend
performance comparison follows from untimed qualification.

The design adapts the dependent/independent contrast in Abdelkhalik et al.,
[*Demystifying the Nvidia Ampere Architecture through Microbenchmarking and
Instruction-level Analysis*](https://arxiv.org/html/2208.11174), §IV-A and
§V-A. Their PTX, SASS tracing, device clocks and cycle claims are not copied;
Vulkan dispatch timestamps are not individual instruction measurements.
