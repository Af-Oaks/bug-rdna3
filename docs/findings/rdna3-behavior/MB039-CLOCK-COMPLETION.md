# MB-039 completion-check overhead control

Freeze before GPU execution: add `CLOCK=3`, keeping the same work and
result-validity checks as CLOCK=1 but placing the starting clock reads after
the FMA loop, immediately before those checks. This proposes a supplemental
control for the checks and counter-read overhead; CLOCK=2 remains the adjacent
read control. The compiler may move independent reads or computations, so
inspect reported assembly and do not claim a valid overhead control unless the
loop completes before the first read and the same relevant checks lie between
the two reads. Register allocation, scheduling and the FMA completion wait can
differ. Run only untimed ACO/LLVM wave32/wave64 validation with exact outputs
and stamp checks; preserve default unclocked SPIR-V. No measured subtraction or
clock-frequency claim follows from this pilot.
