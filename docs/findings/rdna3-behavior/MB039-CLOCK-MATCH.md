# MB-039 guarded baseline for the clock twin

Freeze before the GPU comparison: make the positive-input/multiplier guard
available in a new `GUARD=1,CLOCK=0` arm, with the same guard in both clocked
arms. Keep the original default (`GUARD=0,CLOCK=0`) unchanged. This is a new,
restricted logical workload, not a retroactive repair of the old MB-039 twin.
The guard should place input waiting outside both measured loops. Compare
SERIAL=0/1 across ACO and LLVM wave32/wave64 using identical Vulkan 1.2 target,
input and output, and require eight FMA slots and identical reported work-loop
words for the strict candidate gate. Retain failures and do not infer unchanged
runtime bytes from LLVM's reported assembly. A matched loop alone cannot prove
the counters bracket the complete result dependency or qualify timing.
