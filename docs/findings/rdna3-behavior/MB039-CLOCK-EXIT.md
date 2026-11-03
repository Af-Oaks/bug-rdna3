# MB-039 explicit-exit clock control

Freeze before execution: CLOCK=5 copies CLOCK=4's precheck and clock-dependent
threshold, but returns immediately when the precheck or threshold check fails,
then performs the corresponding scalar clock read. The valid positive-integer
workload retains the same output. The intended reported-code criterion is an
accumulator-dependent mask and an explicit EXEC-zero branch before each read;
an EXEC update alone is insufficient because EXEC does not predicate scalar
instructions. Inspect the generated listings and record absent branches as
failed; no timing, uploaded-code or overhead-equivalence conclusion follows.
CLOCK=0 and earlier clock modes must retain their source behavior.
