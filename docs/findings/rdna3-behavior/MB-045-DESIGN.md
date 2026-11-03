# MB-045 — synchronized cross-lane LDS address control

Freeze before GPU execution: each of 64 invocations writes its distinct,
nonzero local index plus one to `slots[lid * STRIDE]`, then a workgroup barrier
precedes the read of the next lane's slot. A second barrier prevents a later
write racing the current read. Every invocation, including inactive tail
lanes, participates. The expected neighbor value is computed independently
from the lane index; its difference from the read is added to each output
component. The existing two host oracles therefore expect the ordinary exact
sum when the cross-lane read is correct. A wrong-neighbor fault reads the next
but one lane while retaining the original expected value. This must fail both
oracles on every active invocation; a crash or merely different code is not a
successful fault detection.

Use four steps per pass and stride 1, 2, 4, 8, 16, 32, 64, with maximum index
4032 inside the 4096-element array. Compare stock ACO wave32/wave64, ACO
wave32 with scheduling disabled, and RADV LLVM wave32/wave64. Before timing,
require four `ds_store_b32` and four `ds_load_b32` per loop pass, exact output,
and the wrong-address fault at stride 1 with a 65-invocation partial tail.
Compile and validate code identity; catch zero-work, partial-write, and
corrupt-output controls. The count gate is specified before the pilot and
does not by itself prove data dependence, physical bank mapping or a matched
barrier-cost comparison. Source address arithmetic, LDS allocation and
compiler lowering can differ across strides. No timing is authorized by this
untimed qualification.
