# MB-033 — stored permutation pointer chain

Question: can the existing compiler-comparison instrument exercise a stored
pointer chain and an independent-address control over the same deterministic
address sequence? This is untimed correctness and final-code qualification.

The new opt-in `lcg` probe pattern is a power-of-two array of 16-byte elements.
Element i stores next `(1664525 * i + 1013904223) & (N-1)` in x and the tag
`i ^ 0xa5a5a5a5` in y; z/w are initialized deterministically. Arithmetic is
uint32. The multiplier is 1 modulo 4 and the increment is odd, so for power-of-
two N this LCG has a full cycle. It is a reproducible pseudo-random-looking
permutation, not a uniformly randomized shuffle. The runner's existing `zero`
and `index` patterns must remain operational.

For every four-step group, a reference path computes four successor indices.
The dependent arm reads its next address from each element's x field; the
independent arm uses the reference path to construct the same addresses without
waiting for those reads. Both compare x and y against the expected successor and
tag, set a persistent error flag, and perform four identical useful vector
additions. Checker/index arithmetic and the compiler's scheduling/resource
choices are confounders. `index ^ 1` is the deliberate wrong-address fault.

Test 64 KiB, 1 MiB and 16 MiB probes, two modes, RADV/ACO and RADV LLVM, and
actual wave32/64. Use 64 invocations × 256 steps, normal probe-free negative
controls, matching compile/validation identities, exact readbacks and broad
load signatures. Inspect final ISA for the data dependency and count/placement
of loop loads; a broad opcode count alone is insufficient. Fault-test both modes
at 16 MiB under all four profile slots; require both oracles to reject all 64
lanes. After changing the runner, rerun representative old zero and index probe
cases. Failure to match a signature or comparator is a recorded failure, not a
zero. No timing, cache residency, individual latency or bandwidth conclusion.

This extends MB-032's source-audited adaptation of Abdelkhalik et al. §IV-B:
their pointer-chase and NVIDIA-specific clock/cache method is not copied. The
reference arithmetic, short qualification, host-visible probe initialization
and unknown actual traffic limit how any later timing can be interpreted.
