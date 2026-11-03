# MB-029 — per-read mismatch observability, frozen design

Question: can a value-mismatch flag detect a swapped-address fault whose
residuals cancel in the existing aggregate check? This is an instrument test,
not a memory performance experiment.

Workload: the MB-028 deterministic input, power-of-two count and stride formula;
64 invocations, 64 iterations, strides 1 and 64 for the fault matrix. Every
read is compared with the expected two values; any mismatch sets a persistent
flag incorporated into the existing exact output. A separate aggregate-residual
mode uses the old summing logic. The deliberately faulty address is `index ^ 1`;
at count 64 each invocation visits all 64 indices once, making that mapping a
permutation. The CPU model predicts aggregate residuals cancel, whereas the
flag catches at least one changed value. The normal and fault versions must
compile separately; compile/validation identity and emitted code are retained.

Run both modes with and without the fault under stock RADV/ACO and RADV LLVM at
actual subgroup sizes 32 and 64. Acceptance: normal outputs pass both exact
oracles in every slot, aggregate fault passes (demonstrating the blind spot),
and flagged fault is an output mismatch in both oracles for all 64 invocations.
Generic errors, different identity within an arm, or an unexpected outcome
fail the corresponding case. Also qualify all seven normal strides through
the existing untimed backend comparison and retain its broad ISA signatures.
The compiled ISA must be inspected before making any mechanism claim.

The two `.zw` values repeat between input elements, so a wrong address with
identical values remains undetectable. Checking adds instructions and changes
the workload; there is no claimed peak bandwidth or transfer count. This design
does not change, requalify or retroactively strengthen MB-028. No timing,
confidence interval or performance claim is planned in this increment.
