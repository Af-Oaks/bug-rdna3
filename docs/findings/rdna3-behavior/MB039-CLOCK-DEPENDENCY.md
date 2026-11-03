# MB-039 clock dependency pilot

Freeze before the next device run: for CLOCK=1, write the ordinary output,
then execute the ending counter reads and elected-lane stamp write only when
both result components are nonnegative. The existing exact integer oracle
produces positive finite values for valid inputs, so every active lane should
pass; a missing elected-lane stamp is a failure. The condition adds control
and comparison work, and divergent or malformed outputs may suppress stamps.
CLOCK=2 remains the existing adjacent-read overhead candidate. The original
CLOCK=0 compiled module must remain byte-identical.

Inspect ACO and LLVM reported assembly for a result-derived comparison and
execution-mask/branch dependency before the ending cycle read, as well as the
four-FMA work loop and read placement. The start read previously preceded the
input wait and multiplier setup; this pilot does not assume that defect is
fixed. Exact outputs and stamps are necessary but do not establish bracket
equivalence, raw GPU execution identity, calibrated frequency or timing.
