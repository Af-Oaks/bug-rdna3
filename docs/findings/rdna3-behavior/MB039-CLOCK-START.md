# MB-039 input-dependent start pilot

Before the first cycle read, in both clock variants, require all four loaded
input components to be positive and the multiplier to be at least one; return
without output or stamps otherwise. The supported exact-oracle inputs satisfy
this condition. This source-level control should force input consumption before
the read; it adds checks and changes behavior for inputs outside this workload.
Inspect emitted code rather than assume the compiler retains the dependency or
prepares every loop operand. Compare outputs and stamp rows across stock ACO
and LLVM wave32/wave64 without timing. Recheck CLOCK=0 SPIR-V identity.
The condition, branch and any loop preheader between reads remain overhead;
even a successful pilot does not establish identical measured work or timing.
