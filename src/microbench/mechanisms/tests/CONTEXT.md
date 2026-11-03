# `mechanisms/tests/` — the CPU gate for the mechanism ladders

`test_clock_stamps.py` checks cycle wrap, overhead and frequency arithmetic and
rejects missing stamps, wrong subgroup, reversed realtime and wrap-risk rows.
These fixtures do not exercise a shader, counter or calibrated clock.
Clock-dispatch and unclocked full-subgroup fixtures reject partial workgroups and missing explicit
subgroup size before build; device feature checks remain GPU-side qualification.
`test_clock_shader.py` compiles and validates MB-039 CLOCK=0/1/2/3/4/5/6/7 variants when the
SPIR-V tools are installed, and compares explicit CLOCK=0 with the default;
it does not exercise a device or verify instruction placement.
`test_clock_bracket.py` tests `clock_twin.bracket_audit()` on CPU assembly
fixtures, accepting a valid `CLOCK=6` bracket with SGPR-only loop-counter rename
and rejecting loop VGPR renames, `s_waitcnt`/`REALTIME` inside `(c0, c1)`,
missing post-loop `s_cbranch_execz`, and stores before `c1`.
`test_quiet.py` tests `quiet.battery()` constraints (runs >= 10, budget <= 84s),
unit filtering, closed-fail environment checks outside quiet runs, and descriptive statistics.

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change here updates this file in the same change.

Collected through `pyproject.toml` `testpaths`; a nested test folder that is not
named there never runs. Nothing here touches the GPU.

`test_backend_compare.py` checks per-profile negative controls, identity
changes, signature reporting and unavailable backend-specific statistics with
CPU fixtures. Actual output qualification requires the recorded GPU runs.
It also verifies that unsafe MB-015b barrier-off execution is rejected before
build in both comparison and exploration. MB-044's partial-workgroup and
fault controls are device checks, not CPU proof for other drivers.

The MB-026 CPU check covers both selected alternatives, both lane parities and
an inverted-predicate counterexample; it does not substitute for GPU validation
or test every possible individual select error.

The MB-027 address fixture checks 64 unique in-bounds lane indices and expected
spacing for representative groups and iterations. It is a source-level model,
not evidence about cache transactions or actual hardware memory traffic.

MB-028 fixtures check expected deterministic input values, a constant-address
counterexample, large power-of-two geometry spacing and rejection of invalid
counts. `test_address_fault.py` also requires the mutant to differ at the
address read alone and rejects crashes or correct output as fault evidence.
The separate recorded GPU fault run exercises this specific mutant.

`test_address_observe.py` models the paired address swap over the small
validation geometry, showing its residuals cancel while at least one per-read
value differs, and demonstrates a repeated-value alias. The separate GPU run
compares both checking modes against that fault on the recorded device.

`test_indexed_locality.py` checks indexed-probe boundary values, the XOR fault,
address bounds/period and lane uniqueness for representative inputs, and that
an invalid or unbound pattern fails before dispatch. The GPU fault run exercises
the actual initialization and checks, but does not exhaust every probe address.
It also checks that MB-031 differs from MB-030 only in the volatile qualifier.
`test_backend_compare.py` checks the explicit 256-step validation option and
rejects iteration counts incompatible with a ladder's step.

`test_pointer_dependency.py` models 256 decoded-index steps at both probe sizes,
checks bounds, matches the independent reference sequence and injects a wrong
address. Actual emitted load dependencies require the retained ISA inspection.

`test_permuted_pointer.py` exhausts all selected LCG cycles, checks the stored
successor/tag model, independent path and wrong-address counterexample, and
checks each ladder binds the matching probe size. Device validation covers only
the addresses visited by the recorded short dispatches.

`test_integer_chains.py` compares the affine exponentiation reference against
naive uint32 recurrence, checks the wrong multiplier and verifies that the
failed MB-034 work-loop gate blocks timing before any environment or GPU work.

`test_integer_nonlinear.py` checks the new uint32 oracle against an independent
scalar recurrence, requires all 64 wrong-shift lanes to mismatch, rejects
truncated data and checks mode selection and the timing block. GPU runs also
exercise mode-specific zero-work, partial-write and corrupt-output controls.

`test_fp16_chains.py` models exact binary16 (`np.float16`) serial/independent
sums and the 64-step extra-add fault below `2^11 = 2048`, verifies rejection of
iteration counts that would exceed `max_exact_integer`, tests
`explore.work_loop_audit()` on packed/scalar/repeated/folded/ambiguous loops,
and verifies that `explore()` fails closed when `work_loop_gate` fails even if
the broad signature passes.

`test_fp32_chains.py` models serial/independent exact sums and an extra-add
counterexample, checks the timing block across MB-036..039, checks the
`work_loop_audit` FMA opcode patterns (`v_dual_fmac_f32` and `v_fmac_f32_e32`)
and mutual exclusion of `fp16`/`fma` fault flags, and checks the offline audit's
dual slots and repeated-encoding count. `test_mechanisms.py` rejects malformed
repeat markers and checks equivalent expanded/compressed digests and counts.

`test_select_fault.py` checks that the fault shader differs only in its
predicate and that the expected-error checker refuses a crash, a missing oracle
failure or a correct output. The fault is also exercised in recorded GPU runs.

- Every ladder is well formed: its reference is one of its profiles, every case
  passes the oracle bounds, every case's iteration count is a multiple of the
  kernel's step, and every profile exists.
- Every ladder value compiles with glslang and passes spirv-val, so a ladder
  cannot fail on its tenth value hours into a run.
- Signature and mnemonic counts read opcodes, never comments or labels.
- The code digest uses machine encodings, so operand spelling does not change it.
- The summary reads an effect only outside the A/A twin's floor, calls equal code
  at equal wave a null control (equal digest at a different wave is not), and
  gives ratios to the ladder's first value.
- Timing is refused outside the exploratory entry point.

## Known problems, costs, and things I would flag

- The negative controls and the exact-output checks only run on the GPU, inside
  `explore()`. A CPU test cannot show that the copied runner still rejects a
  corrupted readback.
