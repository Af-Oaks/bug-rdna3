# MB-042 — close-use control with a post-consumer dependency

MB-041 produced an all-long no-wait LLVM case but its grouped case still had
one long final interval. Test whether a dependency from grouped filler to the
last output accumulator yields an all-close comparison on that same backend.

Freeze before execution: copy the MB-041 source in the independent mechanisms
owner. Each loop keeps eight exp, 16 output FMAs and 64 filler FMAs. For
`ORDER=0`, compute `marker = sum.x * zero` after the eighth output step and
feed this marker to all filler FMAs. For `ORDER=1`, keep MB-041's interleaved
filler using `x`, then compute the same marker after the eighth output step.
Include the marker in the existing masked final expression so both orders do
the same additional source operation. At the permitted iterations `zero=0`,
so `x` and marker are zero and filler and useful output values match between
orders. The marker introduces a deliberate dataflow difference; register use,
scheduling, and extra instructions remain potential timing confounders.

Qualify both orders under the six MB-041 profile/wave slots with exact output
and a ninth-step negative fault. Require eight exp and 80 scalar FMA slots in
each work loop and inspect each exp result's first vector read in final ISA.
All-close means each of eight paths has fewer than six intervening vector
instructions and at least one dependency wait; all-long means each path has
at least six and no dependency wait. These are static candidate criteria, not
proof of causation or an AMD specification. If both conditions occur for one
profile, a matched static candidate exists, subject to the marker/dataflow
confounder. Performance remains unmeasured until all timing gates pass.
