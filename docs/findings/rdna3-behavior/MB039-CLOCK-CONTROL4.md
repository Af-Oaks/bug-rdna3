# MB-039 dependent completion-control pilot

Freeze before execution: after the work loop, CLOCK=4 first checks all active
accumulator components and reads the starting clocks only when they pass. The
second comparison threshold is derived from the first cycle read's low bit,
selecting either 0.5 or its next representable float. The positive integer
oracle domain exceeds both thresholds. The second set of component comparisons
therefore depends on the clock read, while the first read is control-dependent
on the completed results. End clocks follow the second check. Record any
suppressed stamp as failure.

This is a deliberately different instruction sequence from CLOCK=1: it adds
prechecks, a clock-derived threshold and potentially different register or
branch behavior. It is a feasibility probe, not an equivalent empty control or
an authorized overhead subtraction. Compile and validate all ACO/LLVM wave
slots without timing; inspect actual ordering and dependencies, and preserve
the original CLOCK=0 SPIR-V. The strict unchanged-loop gate remains unchanged.
