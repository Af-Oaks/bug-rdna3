# MB-047 — branch versus select with observable lane predicate

Freeze before the untimed pilot. Reuse MB-014's 16-step multiplicand-dependent
FMA body and opaque unit multipliers, but compare a two-arm source branch with
a source selection of the multiplier followed by one body. The same logical
lane predicate is uniform, alternating, or split at local lane 32. For the
validated count/iteration bounds the multipliers are exactly one and each
active invocation executes 16 FMAs per pass in either source mode. The two
arms use `pc.iterations` and `pc.count` separately as opaque multiplier inputs,
so source equality is conditional on the recorded bounds and final code can
legitimately differ.

Make the predicate observable: a separate marker counts true decisions; an
independently calculated lane-based expected count is subtracted from it and
the residual is added to output. An injected inverted decision must produce
an output mismatch for every active lane under both modes, including a
65-invocation tail. The output oracle remains the independent existing exact
two-chain oracle. Check zero-work, partial-write, and corrupt-output controls.
Use stock ACO wave32/wave64, ACO wave32 with scheduling disabled, and RADV
LLVM wave32/wave64. Pilot all mode/predicate pairs at 64 iterations; record
actual branch/select lowering, FMA slots and resources before defining a
pilot-informed work gate. A source branch may be if-converted or merged; do
not assert a divergence comparison unless final code and control flow support
it. Different code size, register use, operand selection and marker work are
confounders. No timing is authorized by the pilot.

Method basis: van Stigt et al., §§4.1–4.3 and 6.1, vary concurrency to isolate
features, but their CUDA instructions and counters are not transferred here.
MB-014 is the repository's own starting point; no external code is copied.

## Pilot-informed structural census

After the initial 30 cases, full-shader signature counts are 64 FMAs for the
branch mode and 32 for the select mode. The five alternating-predicate samples
place these in two blocks of 32 versus one block of 32. Freeze a retrospective
loop-region census for all cases: locate the single backward branch, count
each FMA-bearing basic block within the textual loop region, require [32,32]
for branch and [32] for select, and record execution-mask branches. The gate
is pilot-informed and must not be presented as held-out confirmation. It is a
structural check, not a proof that all control-flow paths or masks have the
intended semantics; the ordinary single-block work gate is inapplicable here.
