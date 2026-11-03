# MB-039 per-chain end-read pilot

Freeze before GPU execution: place the CLOCK=1 end reads before the independent
chain reduction, conditional on every accumulator component being nonnegative.
The active exact-oracle input domain makes these components positive after the
loop. A failed condition suppresses the stamp and must fail the runner. Write
the normal reduced output and elected-lane stamps afterward. The condition
consumes all chain results and adds comparison/mask work inside the interval;
it is not a cycle-free completion fence. CLOCK=2 and original CLOCK=0 are
unchanged. Inspect compiler listings for all chain results feeding control before
the end read, and for the reduction after it. An observed code layout alone is
not proof of uploaded LLVM bytes, unchanged loop behavior or timing validity.
