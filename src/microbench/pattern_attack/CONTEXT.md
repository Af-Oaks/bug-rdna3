# `pattern_attack/` — corpus-informed Track A kernels

**Repeat handling (2026-11-01):** the previous digest ignored RADV's
`(then repeated N times)` annotation and could collide for different code.
The owner now expands bounded markers before hashing, counts and wait-distance
analysis; malformed markers fail closed. Old records are preserved and are
not retroactively requalified. See the MB-036 repeat-impact record and the
pattern repeat-handling increment for GPU qualification status.

Shader cache identity includes source, defines, target environment, and the
resolved shader compiler and validator executable hashes; prior cache files
remain untouched. Validation refuses SPIR-V or final machine code that differs
from its own qualification report. Executable hashes do not cover linked
libraries or all environment influences; this remains a provenance limitation.
Qualification now records driver ICD/library hashes, profile hash, effective
compiler settings and device/driver identifiers; validation and exploratory
timing reject changes. Reports without these fields need fresh qualification.
Session-specific shader-cache paths are excluded from the comparison.

`--mode compare-backends --manifest <manifest> --profiles
stock@32,stock-llvm@32 --label <fresh>` creates separately qualified and
validated arms from the same generated sources. It checks SPIR-V and device
identity across arms and compiler identity within each arm. Signature failures
are retained; only qualified cases are output-validated. The loop-pointer
analyzer does not parse LLVM's labels, so LLVM rotated-loop cases fail closed
with an unavailable-analysis reason. This path is untimed.

Question: can saved final-ISA patterns from Elden Ring, SOTTR and Cyberpunk guide
synthetic attacks on RDNA3/ACO, with exact outputs and observed emitted-code
signatures? This folder owns its generator, shader sources, C++ Vulkan runner,
Python oracle and gates; it imports no sibling microbenchmark.

`spec.py` freezes the 2026-10-10 saved samples and A1.1 census with source hashes.
`generate.py` writes a fresh manifest (56 cases since 2026-10-26): scalar load count,
VMEM-load-to-next-wait spacing, register state count and dependent wait chain,
plus a register ladder. `runner.cpp`, `run.py` and `oracle.py` check every
readback against independent exact integer closed forms; `qualify.py` checks
final-ISA code digest, actual subgroup size, enforced `min_signature`, waits,
loads and register capacity; `validate.py` repeats execution and the zero-work,
partial-write and corrupt-output controls. `command.py` provides the
`tcc microbench pattern-attack` route. Artifacts are under
`data/analysis/pattern_attack`, `data/microbench/pattern_attack` and
`data/sessions`; none are written under `src/`.

MB-021 records 32/32 compile and exact-output validation in both wave32 and
wave64 on 2026-10-26. The inputs, runner, SPIR-V, ICD and driver are hashed.
There is **no qualified timing result**. The register ladder exposes allowed
capacity steps but does not measure achieved occupancy or cost.

## Known limits

- `load_use_distance_mean` in the saved CSV means VMEM load to the next `vmcnt`
  wait. It is neither measured data use nor latency.
- The saved CSVs do not identify their source corpus hash, and Cyberpunk's
  corpus was refreshed after those samples. The samples are static shader
  occurrences, not dynamic hot-draw weights.
- Elden Ring's fragment census median is 48 VGPRs; SOTTR's is 72. Source
  register counts can round to the same emitted allocation, so use the
  observed ladder and actual wave size.
- The runner's probe is zero-filled and iterations stay below 2^31; changing
  either invalidates the exact-output argument. Timing requires E7 preflight,
  pinned-clock proof and A/A before any speed or improvement claim.

## Exploratory timing (2026-10-26)

`explore.py` (`tcc microbench <folder> --mode explore --qualifications profile=report,...
--cases ...`) times qualified manifest cases under the user's 2026-10-24 direction (no root clock
grant):
- E1/E5/E7/E8 preflight, the device lease, rotated blocks with the reference profile's A/A twin,
  and gpu_metrics telemetry joined to every repetition window;
- a case is refused unless this folder's qualification report for the same manifest and profile
  (and subgroup size) marks it qualified;
- each timed executable must have the qualified final-ISA digest;
- both oracles check every timed readback.
- rows are rewritten to `rows.partial.csv` after every block and removed when the run finishes,
  so a shutdown keeps the completed blocks (evidence only, never a summary; 2026-10-27).

The runner accepts `time` again for this path only; `run.dispatch` refuses it outside
`exploratory_timing()`. Every number is exploratory (gate 4 unmet).

**Known problem:** the block bootstrap here is a small owned copy (percentile, fixed seed), not
fp32_vopd's frozen estimator. Do not mix its intervals with confirmatory results.

## Constant-work register ladder and the occupancy-step cliff (2026-10-26)

- `register_ilp` (generator mode): `ILP_UPDATES` = 480 register updates per loop pass, spread over
  L live registers. A remainder goes to the first registers, so every L does the same work.
  - `ILP_LADDER` and `ILP_BRACKET` give the values.
  - The older `registers` mode grew its work with L, so its times measured that work, not
    capacity.
- Finding (INCREMENTS MB-021): when the live values sit just under a wave32 allocation step (144,
  168, 192 VGPRs), ACO's register budget leaves no slack. Temporaries are recycled, post-RA
  scheduling is blocked, and latency-exposed time doubles.
- Compiler remedy under test: profile `stock-wave32-slack` selects
  `build/install_aco_slack`, built by `scripts/build_mesa_aco_variant.sh slack` from
  `scripts/aco-patches/slack/`. That script exports the pinned Mesa and never touches `lib/mesa`.
- Measured (`mb021-slack`): 1.86–1.88x at low occupancy and 3–7% at full occupancy on the
  squeezed kernels; untouched kernels compile identically.

## Descriptor reload in loops: rotated loops and the licm variant (2026-10-26)

- Weakness (A3): `nir_opt_licm` hoists only from blocks that dominate the loop exit. A `for`
  loop's body never does, so the probe descriptor `s_load_b128` runs on every pass, with an
  `lgkmcnt(0)` wait before the data loads that use it.
- `qualify.loop_pointer_loads` counts `s_load*` (not `s_buffer_load`) between a label and a later
  branch back to it; it is reported for every case.
- Source remedy: generator modes `scalar_rotated` and `wait_chain_rotated`. They keep the same
  body in a `do … while`, which is equivalent because the runner's iterations start at 1. Their
  gate fails if a descriptor load is still in the loop. The manifest has 56 cases; the 44 older
  sources are byte-identical.
- Compiler remedy: profiles `stock-licm` and `stock-wave32-licm` select
  `build/install_aco_licm`, built from `scripts/aco-patches/licm/`. The patch hoists
  `ACCESS_CAN_SPECULATE` loads (with their invariant address ALU) from blocks that do not
  dominate the exit, and flags RADV's uniform descriptor loads speculatable.
- Timed (`a3-descriptor-r2`, INCREMENTS): hoisting the descriptor saves only 0–3%. Rotating
  the loop saves 4–6% at low occupancy, because ACO schedules per block and the top-tested
  loop's test sits in its own block. Compiler counterpart: profiles `stock-rotate` and
  `stock-wave32-rotate` (`scripts/aco-patches/rotate/`, NIR rotates loops whose header has at
  most 16 instructions), qualified as `a3x-*` and timed as `a3-rotate`.
