# MB-041 — matched TransUse spacing candidate

Question: can the existing synthetic TransUse loop retain enough independent
vector instructions after every `exp2` to form a qualified no-wait control,
while keeping the same output and loop operation counts as a close-use case?

Freeze before qualification: adapt the MB-040 shader in the same independent
`mechanisms` owner. Each eight-step pass computes eight transcendental results,
16 output FMAs, and 64 filler FMAs (80 scalar FMA slots). Both source orderings
use the same input, output oracle, arithmetic and iteration geometry; one places
all filler after the consumers, the other inserts eight filler FMAs before each
consumer. The filler remains masked from the final output at the permitted
iteration range and is synthetic overhead. An extra ninth output step is the
wrong-work negative control. Six previously used ACO/LLVM wave/profile slots
form the intended untimed matrix. No timing is authorized by this design.

Acceptance requires actual wave and source/SPIR-V/driver identity, eight exp
and 80 scalar FMA slots in the work loop, both exact oracles, and negative
controls. Independently inspect each exp destination through its first vector
read in final ISA. A candidate no-wait case needs at least six intervening
vector instructions and no dependency wait on **all eight** paths. A close-use
control needs fewer than six and an intervening dependency wait on all eight.
The source ordering alone never passes this gate: compiler scheduling, VOPD
packing, register reuse, and unrelated waits can defeat the requested contrast.
An unmaterialized case is recorded as such. A control meeting these static
criteria still requires matched runtime work, clock qualification and paired
timing before a cost or remedy claim.
