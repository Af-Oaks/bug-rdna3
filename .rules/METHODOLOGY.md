# Research validity

Use with WORKFLOW and METRICS. Study results apply to the recorded workload, device,
compiler and inputs. A completed report is not proof that its measurements passed.

## Five gates — stable names and order

| Gate | Required evidence |
|---|---|
| 1 Identity/input | Exact inputs, source/dirty revision, executable/SPIR-V/ICD hashes, full profile including ACO_DEBUG, actual device/driver and command/session |
| 2 Effect/null | Applicable non-vacuous profile effect; independent A/A executions with distinct paths and retained samples |
| 3 Coverage/joins | Requested objects, eligible inputs, emitted executables, parser identities, unique joined keys, failures and missing counters |
| 4 Correct execution/timing | Checkable outputs, invalid-output negative control, valid synchronization/timestamps, clock control and run isolation |
| 5 Interpretation/replication | Effect/interval with declared unit and budget; alternative explanations and replication appropriate to the claim |

Use PASS/FAIL/NOT RUN/N/A per claim. A static replay does not establish runtime
correctness; mark gate 4 N/A for static-only claims. Never use `--skip-bite`,
`--skip-null` or `--allow-unaudited` to pass a currently failing gate. A scoped
reanalysis does not retroactively turn a failed full-population comparison green.

## Identity and instruments

Record the version actually used, not today's filename or hash. Source, compiled
shader, replayed pipeline and executed pipeline must have a documented relationship.
A metadata/device-default subgroup size is not the executable's actual wave size.
A profile environment request is not proof of effect. Preserve exact key strings,
including leading zeros and hexadecimal values that resemble scientific notation.
Equal row counts and an A/A null can both survive the same corrupt key on each side.

Every thesis-bound subprocess uses `run_recorded()`; every Vulkan profile uses
`profile_env()`. Explicit profiles must not inherit undeclared driver switches.
A recorded run stores full effective driver controls, particularly `ACO_DEBUG`.
Never overwrite raw outputs/logs, including when both contrast slots use one profile.

## Static characterization

Use the frozen merged corpus; isolate and bypass compile caches for M1. Preserve
pipeline identity plus full executable name, not generated shader Hash. Report
coverage from the requested input through each boundary; emitted/paired coverage
alone is not corpus completeness. The 95% join floor is provisional, not proof
that missingness is unbiased. Do not invent disjoint partitions from log counts.

Separate known executable units from mixed archive records. Count final machine
instructions, including memory, LDS and export families. Preserve unknown opcodes
and parse failures rather than dropping them from the denominator. Name aggregate
sum/sum versus mean per-unit ratios. Convenience/top-N and unaudited “random” sets
are descriptive samples, not unbiased production populations.
Instruction inventories bind FOZ/compiler/selection and emitted-ISA hashes; skip verified
jobs, retain ordered evidence, and clean only marked scratch after durable publication.

Unsupported backend counters are missing, not zero-cost work. Within-snapshot
stratified comparisons may describe that stratum after identities/counter semantics
are validated; they do not establish a whole-game or backend performance ranking.

## Timing prerequisites

Clock profiles, in-kernel counting and desktop isolation follow [GPU_CLOCKS](GPU_CLOCKS.md):
microbenchmark timing runs inside the user-run `scripts/gpu_quiet_run.py`, whose reference
profile is `max` (top DPM level, no boost; `profile_standard` left the battery 2026-11-02). The older controller `src/core/gpuclock.py` (`tcc bench
canary`, `tcc gpu clock`) still owns the shared lease and its `profile_peak` pin. Under a quiet
run (`TCC_QUIET_RUN` set) the script owns the clock and nothing else may pin; a timing
owner that cannot yet record the quiet-run evidence is not confirmatory. Do not pin by
hand. Readback before/after a process is not continuous under-load telemetry.
If pinning/controller access is unavailable, record gate 4 as unmet and finish
independent work. Balanced order alone does not waive the clock requirement.

Clock control is necessary and not sufficient. Before confirmatory timing the
environment owner `src/core/gpuenv.py` (`tcc gpu env`) must pass every gate:
target device, `auto` baseline, write grant, grant persistence across reboot, free
lease, no avoidable process holding a `/dev/dri` node, idle utilization, thermal
headroom. A pin does not partition the device, so a competing GPU client
invalidates a run that pinned correctly. Prove the pin *holds* across a sampled
dwell, not once at pin time. A timing entry point must run this preflight itself
and refuse on failure; record the accepted report with the run. Its thresholds and
its desktop-baseline process list are documented judgments -- change them
deliberately and record why, never to obtain a passing run. The one-time
permission grant is the user's explicit action (`scripts/install_gpuclock_grant.sh`);
no agent, plan or skill applies it.
An alternative protocol needs explicit approval before new data; it cannot validate
an old deviation retroactively.

Verify outputs with a declared absolute/relative tolerance and reject NaN/Inf,
invalid resources and partial writes. A tolerance pass is not bit-exact equality.
Use an independent oracle, wrong-output/zero-work negative controls, complete
Vulkan result checks and shader-to-host visibility. The final readback of a repeated
run does not validate every dispatch separately. Positive durations must exceed
instrument resolution and overhead; check timestamp support and valid-bit handling.

## Timing estimates and decisions

For each new microbenchmark and clocked twin, distinguish an individually measured
mnemonic/form from a family estimate or proxy. Record emitted opcode, operand and
wave conditions, source ladder and qualification; family rules never prove an
unmeasured mnemonic. Pair/composite and context-dependent measurements stay
labelled as such. Failed twin gates do not establish confirmatory latency.

Freeze the workload, launch geometry, useful work, primary contrast and sample
budget before confirmatory data. Current study: B/C is the VOPD-pass intervention;
B/A is the total wave-policy intervention. Later passes/resource changes may
mediate either; neither identifies a hardware port penalty by itself.

Recommend 20 balanced paired blocks after a separate pilot, with AB/BA order and
all valid untrimmed samples. A different budget must be justified before confirmatory
measurement. Stop for predefined correctness/device/drift faults, never when the
sign becomes favorable. Keep exploratory selection separate from evaluation.

Report median within-block treatment/control time ratio and a 95% bootstrap interval
resampling whole blocks; state seed/resamples and actual sample count. A proposed
practical margin is [0.98,1.02], frozen before data: entirely inside is equivalence,
entirely below is practical improvement, entirely above is practical regression;
otherwise inconclusive. A narrow interval cannot repair a failed validity gate.

Two work budgets check sensitivity but do not prove an intrinsic mechanism or
steady-state scaling. Replication across budgets of one kernel is not held-out
workload replication. Multiple hypotheses require a declared family and appropriate
multiplicity treatment. Never bootstrap shader rows as independent games.

## Interpretation and game timing

For game-capture replay comparisons, retain pipeline/executable identity and final
ISA order; examine dependency chains, waits and control flow against the static
corpus and microbenchmarks. State unmatched coverage and scene/frame scope.
Static opcode counts and command-weighted counts are not dynamic instruction
execution counts; record those separately from measured hardware counters.

Count is not cost; model is not timestamp; capacity is not achieved occupancy;
pipeline creation is not draw-time use; synthetic inputs are not scene inputs.
A null or regression applies to tested conditions and does not prove optimal code,
a silicon cause or a universal compiler limitation. Explain a mechanism only with
additional targeted evidence, not with a plausible narrative appended to a ratio.

M2 uses fixed scene/settings/version and warm steady-state caches. Retain raw frames;
>200 ms filtering may remove real stutters. The current 1% low is 1000/p99(frame time),
not the mean slowest 1%. Separate sessions/runs and verify wrapper/driver consumption.
