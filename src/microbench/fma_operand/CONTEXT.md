# MB-065: FMA operand-source discriminator

This isolated candidate compares otherwise matched FMA chains whose two external
sources are respectively two scalar registers, one scalar and one vector, or
two vector registers. It owns its shader, Vulkan runner, integer closed-form
oracle, CFG and reported-ISA audit. It deliberately imports no sibling benchmark.
The CLI provides `tcc microbench fma-operand --session ID --mode build` for
source- and compiler-addressed compilation and a CPU runner self-test, and
`--mode compile --label NAME` for recorded target-device pipeline compilation
and static ISA matching. Compile never dispatches work. `--mode validate
--label NAME --compile-record PATH` dispatches an untimed exact-output case;
`--fault` selects the extra-FMA negative control; `--control` selects zero-work,
partial-write or corrupt-output, each with independently verified failure bytes. It requires current compile
evidence, validates its own emitted ISA and checks input/output with both oracles.
`--mode compare-loops --label NAME --plain-isa PATH --clocked-isa PATH` retains a
whole-loop structural comparison with listing and audit hashes. It checks all
loop blocks, branches and consistent register mapping; matched structure leaves
incoming-value and runtime equivalence unproven. `--mode calibration-fit
--label NAME --calibration-records PATH` runs the owner-local recorded-pair
REALTIME frequency and GCD counter-resolution bound analysis (`calibration.py`)
over ten or more 3-level (`WORK_LEVELS = (128, 256, 512)`) timed dispatch blocks
without importing sibling benchmark helpers or claiming quiet-run validity.

The ISA audit requires the selected source classes and 16 FMA instructions per
independent chain in one mandatory work block; it is not evidence of GPU output
correctness, clock stability, execution frequency, or measured latency. Shader
variants have been checked as SPIR-V, and simulated Navi31 ACO listings for
8 chains, wave32 and CLOCK=0 have passed the static audit. The simulator did
not execute these shaders and is not the target Navi32. CLOCK=8 has the proposed
64-byte same-dispatch pair of separate work/empty cycle and REALTIME brackets,
and compile/validation records now include a conservative clock-path diagnostic.
Successful validation separately decodes each retained 64-byte row. Simulated Navi31 eight-chain wave32 MB-065 output exposed an input-load wait
inside the scalar/scalar and scalar/vector cycle brackets. An input-dependent
pre-clock guard moves the wait before the clock in all three retained simulated
cases, which now pass the conservative path diagnostic and source-class gate.
Paired guarded CLOCK=0/8 simulated builds now match all 133 loop instructions,
control edges and physical vector registers for each of the three eight-chain
wave32 patterns. Scalar mappings differ in patterns 0/1; incoming register
meanings and runtime bindings remain unproven. Real emitted fault listings also
pass the extra-FMA ISA gate. The revised actual Navi32 matrix now passes all 30 configurations: 3 operand
patterns × 1/2/4/8/16 chains × wave32/wave64, each at 64 lanes × 64 iterations.
Both plain and clocked outputs, exact failure patterns for all three output
controls, the clocked extra-FMA fault, ordered clock paths and structural loop
comparison pass. An independent saved-record audit checks all 330 compile/
validation records, 135 positive clock-stamp rows and common current identities.
[JSON](../../../docs/findings/rdna3-behavior/mb065-target-ordered-matrix-20261109.json)
and [CSV](../../../docs/findings/rdna3-behavior/mb065-target-ordered-matrix-20261109.csv)
retain the denominators and per-case evidence. Earlier failed/partial matrices
remain unchanged in the findings log.

Raw equal empty endpoints remain unresolved quantized data. No REALTIME frequency
or resolution has been calibrated in this owner, no quiet timing runs exist,
and no latency-table rows were added. Scalar live-in values remain outside the
static structural proof. The explicit scope is untimed correctness at the stated
geometry; other timed configurations need their own validation.

Next implement this owner's quiet-run/calibration path and freeze its timing
configuration, preserving benchmark isolation. Use only the shared core services
for recording, profiles and device/clock ownership. The installed quiet helper
still differs from the repository; the user must refresh it before quiet timing.


## Known problems, costs, and things I would flag

The compile and validation paths have CPU tests and the 30 bounded target
configurations described above.
This candidate is incomplete and cannot produce qualified GPU timings. Static
matching is deliberately conservative and cannot prove runtime behavior. The
runner is a local copy and must be independently reviewed and qualified; fixes
to another benchmark do not automatically apply. The clocked injected-FMA shader is rejected on all 30 target configurations.
Timing, calibrated clocks and broader input/geometry coverage remain open.
