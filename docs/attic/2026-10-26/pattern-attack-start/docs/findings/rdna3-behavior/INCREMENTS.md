# Behavioral-model increment log

## BK-000 — kickoff and reporting integration

**2026-09-08 · DONE (recorded, documentation only).** User requested a kickoff to compare AMD expectations with observations and incrementally relate findings to compiler adaptations. No scientific execution increment is open; BK-001 is queued.

**Output:** [kickoff plan](../../plans/RDNA3_BEHAVIOR_KICKOFF.md), [model revision 0](MODEL.md), and the Expected/Observed/compiler contract in [REPORTING](../../../.rules/REPORTING.md). Model cards BH-001–003 separate documentary/source evidence from NOT RUN hardware tests. The current A2-02 canary prerequisite remains required; no new GPU campaign or compiler patch was executed.

**Sources checked:** AMD R01 §7.6; pinned clean Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, ACO pass order and pair-bank compatibility; official RADV documentation for context. Existing R01/R04 entries carry the verification scope. `tcc bench canary --help` confirms command presence only.

| Validity gate | Verdict for this documentation increment |
|---|---|
| 1 Identity/input | PASS for consulted source identity; runtime/build identity NOT RUN |
| 2 Effect/null | NOT RUN; no new intervention or A/A measurement |
| 3 Coverage/joins | N/A; no sampled-population or joined-data claim |
| 4 Correct execution/timing | NOT RUN; existing instrument qualification still required |
| 5 Interpretation/replication | Source-versus-measurement boundary recorded; runtime replication NOT RUN |

**Permitted conclusion:** a bounded plan and source-backed initial model are available. No AMD discrepancy, measured optimization, Valve authorship or reconstructed physical wiring has been established.

**Preservation:** pre-edit documents are preserved in the dated `docs/attic/2026-09-08/behavior-kickoff/` manifest. This is history navigation, not scientific evidence. Verification results are recorded in [checks.json](checks.json).

**Next:** BK-001 freezes BH-001's explicit conditions, expected outputs and possible counterexample. BK-002 then resumes the existing canary qualification; new mechanism routes remain gated.

## BK-001 — claim freeze

2026-09-08 · DONE (recorded). [Frozen claim and independent integer oracle](BK-001-CLAIM.md) written before implementation or GPU execution. Two bounded addition recurrences; exact representability, all-output checks and deliberate failure controls declared. No timing/parallelism claim is inferred from kernel ratios. Next: BK-002.

## BK-002 — instrument qualification

**2026-09-08 · DONE (recorded). Output correctness and compiler-effect control PASS; clock control (timing) FAIL, gate unmet.** Question: does the existing canary execute the BK-001 specimen correctly on gfx1101, detect deliberate failures, and change only the intended pass between `stock-wave32` (B) and `stock-wave32-novopd` (C)? No duration was recorded.

**Frozen inputs/code.** Session `data/sessions/canary/20260908-181115_canary_bk002-qualification/` (closed, 33 recorded steps). Source-addressed build `build/canary/0656ae8ced48fe82c4aa/`: `canary_runner.cpp` `3e96ea59…707fe`, `canary_fp32.comp` `e4420c70…b08`, binary `e1ef042c…8a34`, SPIR-V `b1ae2623…c33c5c` (glslangValidator, `spirv-val`, `--self-test` recorded). A first build attempt in `6ac4cffd3a4f90d456d7/` failed under `-Werror` and is retained as steps `canary_build_0–2`. Device `AMD Radeon RX 7800 XT (RADV NAVI32)`, vendor `0x1002` device `0x747e`; ICD `build/install/share/vulkan/icd.d/radeon_icd.x86_64.json` and its library hashed per record; driver reports `Mesa 26.1.0-devel (git-6e3d805735)`, matching the clean pinned Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`. Recorded child environment: `RADV_PERFTEST=cswave32,pswave32,gewave32`, `RADV_DEBUG=nocache`, session `MESA_SHADER_CACHE_DIR`; C adds `ACO_DEBUG=nosched-vopd`. Orchestration hashes (`canary.py`, `cli.py`, `config.py`, `provenance.py`, `gpuclock.py`, `gpuguard.py`, all profile TOMLs) are embedded in each record.

**Commands and artifacts.**

```
tcc bench canary --session 20260908-181115_canary_bk002-qualification --arms stock-wave32,stock-wave32-novopd --contrast bk002-final --mode qualify
python docs/findings/rdna3-behavior/audit_bk002.py <bk002-final_summary.json> BK-002-AUDIT.json   # via run_recorded, step bk002_independent_raw_audit
```

`bench/canary/bk002-final_summary.json` (sha256 `70da8edb…240d`) holds 10 records: per profile `normal` (65 invocations × 7 iterations), `zero-work`, `partial-write`, `corrupt-output`, and `budget` (4096 × 100). Every record retains the raw JSON, `.input.bin`, `.output.bin`, NIR/ACO-IR/assembly dumps, the `.record.json` with sensors before/after and dmesg reset scan, and stdout/stderr logs. An earlier `bk002-qualification` run with the same build but pre-final orchestration is retained and superseded. [BK-002-AUDIT.json](BK-002-AUDIT.json) recomputes the integer oracle from the retained bytes and hashes 10 raw artifacts plus dumps ([audit_bk002.py](audit_bk002.py), sha256 `4f84f1b5…730e`).

| Result | Value (denominator) |
|---|---|
| Process calls / dispatches / readbacks checked | 10 / 16 / 18; timed dispatches 0 |
| Normal and budget runs, both profiles | `mismatched_invocations` `[0,0,0]` on all 3 readbacks each (warmup + 2 repetitions); bit-exact on 4 output components |
| Negative controls, both profiles | zero-work 65/65 wrong, partial-write 1/65, corrupt-output 1/65; runner exit 3; all rejected by the oracle |
| Actual wave size (pipeline executable properties) | 32 in all 10 records |
| Compiler effect | B `VOPD 1`, `Instructions 21`, `VALU 4`; C `VOPD 0`, `Instructions 22`, `VALU 5`; VGPRs 24, SGPRs 108, spills 0, code size 116 bytes, 16 subgroups/SIMD identical |
| Timestamp support (recorded, unused) | 64 valid bits, period 10 ns |
| Clock control | step `gpuclock_pin` rc 1: `Permission denied` on `power_dpm_force_performance_level`; level `auto`, `writable=false` |

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: sources, binary, SPIR-V, ICD + library, orchestration, full child environment including `ACO_DEBUG`, device ids, driver string, session steps |
| 2 Effect/null | PASS for the compiler intervention (VOPD 1 → 0 at wave 32 held constant); A/A timing null NOT RUN |
| 3 Coverage/joins | N/A: one authored specimen; 10/10 process calls retained, none lost |
| 4 Correct execution/timing | PASS for correctness: checked `VkResult`s, device by vendor/device id, 5 s bounded fence, host-coherent readback behind explicit barriers, NaN-poisoned output before every dispatch, per-dispatch exact check, three failing controls detected. **FAIL (unmet)** for clock control: pin refused for this user; no timing was attempted |
| 5 Interpretation/replication | Semantic result replicated across two work budgets, two profiles and two qualification runs of the same build; timing interpretation NOT RUN |

**Permitted conclusion.** The instrument is qualified for exact output validation and for the B/C compiler-effect control; it is **not** qualified for timing. BH-001's output semantics are supported within the tested scope (legal wave32 paired FP32 additions, exactly representable inputs, 65 and 4096 invocations, 7 and 100 iterations). No AMD discrepancy, no performance result and no parallelism inference. The recorded unmet gate is an external permission blocker, not a measured null.

**Next.** BK-003 uses the same session's compile-only records. BK-004 timing stays blocked until the user applies the grant printed by `tcc gpu clock setup --print`, `tcc gpu clock check --session <id>` records a pin/verify/restore, and a separate pilot plus a ≥20-block A/A calibration pass.

## BK-003 — one matched compiled case

**2026-09-08 · DONE (recorded). Pairing verified in B, removal verified in C, no other final-code difference on this specimen.** Question: does the compiler form the intended legal pair for two independent FP32 accumulation chains, remove it under `nosched-vopd` while preserving the useful work, and which downstream differences mediate the B/C contrast?

**Frozen inputs/code.** Same session, build, device, driver and environment as BK-002. Compile-only records `bench/canary/bk003-compile_summary.json` (`--mode compile`, no dispatch; records `canary_bk003-compile_0` = B, `_1` = C) plus the 10 BK-002 dumps. Pinned Mesa clean; the inspected functions are `schedule_vopd` placement in [`aco_interface.cpp`](../../../lib/mesa/src/amd/compiler/aco_interface.cpp) (after `lower_to_hw_instr`/`lower_branches`, before `schedule_ilp`), `get_vopd_info`/`are_src_banks_compatible`/`is_vopd_compatible` in [`aco_scheduler_ilp.cpp`](../../../lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp), and the flag table `nosched-vopd → DEBUG_NO_SCHED_VOPD` in `aco_ir.cpp`.

**Specimen trace (documented constraint → compiler check → emitted code).**

| Layer | Evidence |
|---|---|
| Source | `precise vec2 sum = xy; loop n: sum += zw` — two independent chains, both stored and checked |
| Pass input (retained “ACO IR”, dumped after spilling, before RA and before `schedule_vopd`) | identical text for B and C: BB4 holds `(precise) v_add_f32 %20,%44` and `(precise) v_add_f32 %21,%45`, then `s_add_u32` |
| Legality (R01 §7.6; ACO mask `{0x3,0x3,0x1}`, opposite destination parity) | emitted pair `v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6`: dst v5 odd / v4 even; src0 banks 1 vs 0; src1 banks 3 vs 2; disjoint, no operand swap needed (recomputed in `BK-002-AUDIT.json` `emitted_pair_legality`) |
| Final ISA B (`6e6275db…bb60`) | loop body BB4: `s_waitcnt vmcnt(0)`, one VOPD, `s_add_u32`; 21 instructions |
| Final ISA C (`914a7f0a…e8b7`) | same body with `v_add_f32_e32 v4, v4, v6` and `v_add_f32_e32 v5, v5, v7`; 22 instructions |
| Downstream passes | `s_delay_alu instid0(VALU_DEP_1)` / `instid0(SALU_CYCLE_1)`, waitcnts, clauses, register allocation and code size (116 bytes: one 8-byte VOPD versus two 4-byte VOP2) identical; only ACO's static `Latency` estimate differs (556 vs 562) |
| Determinism | each profile's assembly hash is identical across its five compilations in this session (two qualification runs at two budgets, one compile-only) |

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS (as BK-002) |
| 2 Effect/null | PASS: the only eligible pair forms in B and is absent in C; useful FP32 work unchanged (2 additions per invocation per iteration) |
| 3 Coverage/joins | N/A: one specimen; not a corpus opportunity bound |
| 4 Correct execution/timing | N/A for this static claim; outputs of both variants were already exact in BK-002 |
| 5 Interpretation/replication | PASS within scope: B/C is an isolated encoding change on this specimen, so a later timing ratio is a pass effect without downstream mediation here. Replication on a held-out case NOT RUN |

**Classification.** The emitted pair satisfies a hardware-required restriction; the B/C difference is a driver debug-flag policy toggle of one scheduling pass, not a heuristic miss or a correctness workaround. No adaptation history was traced because no discrepancy or unused opportunity appeared; Valve attribution remains unresolved and unclaimed.

**Limits and prediction for BK-004.** The loop body issues 3 (B) or 4 (C) instructions per iteration, including a scalar counter, compare, branch, delay hint and a `s_waitcnt vmcnt(0)` that is satisfied after the first iteration; the pair removes one VALU issue from that body. The current model therefore predicts a B/C kernel-time ratio below 1 but far from 0.5, bounded by scalar loop overhead, and a pilot must show the instrument resolves that difference before the confirmatory budget is frozen. Kernel timing cannot separate internal parallel from serial execution of the pair.

**Next.** BK-004 remains blocked on gate 4 (see BK-002). The held-out case for BK-005 stays the reserved `count=127, n=13` input plus one distinct dependency structure to be chosen before inspection.

## MB-001 — `fp32_vopd` independent instrument: implemented, CPU-tested and output-qualified

**2026-09-09 · DONE (recorded). CPU/build stage PASS; untimed GPU qualification PASS; timing NOT RUN, gate 4 still unmet.** Question: can the [MN-001 design](../mental-notes-2026-09-09/FINDINGS.md) be built as a self-contained microbenchmark that passes its own correctness and emitted-code gates without reusing the BK-001/BK-002 canary's logic? No duration was recorded.

**What was built.** `src/microbench/fp32_vopd/` per the MN-001 layout: `kernel.comp`, `runner.cpp`, `oracle.py`, `analyze.py`, `run.py`, `experiment.json`, `CONTEXT.md` and `tests/`. The runner is an independent copy of `shaderlab/harness/canary_runner.cpp`; nothing in the folder imports `benchmark.canary`, and the historical canary is untouched. Routed as `tcc microbench fp32-vopd` (build / compile / validate / qualify / pilot / calibrate / time); the router dispatches into the folder only. `pyproject.toml` names the nested tests in `testpaths` and the packages in `[tool.setuptools]`, because the folder alone is not discovered.

**One deviation from the proposed layout, recorded.** Artifacts live under `data/microbench/fp32_vopd/` rather than `artifacts/<run-id>/` inside the source folder: `scripts/lint_repo.py`'s `context-md` rule requires every directory under `src/` holding `.py` or `.json` to carry a `CONTEXT.md`, so a program cannot create per-run directories there. Isolation is preserved (this root is written by nothing else; each run gets its own immutable directory).

**Frozen inputs/code.** Session `data/sessions/microbench/20260909-112825_microbench_fp32-vopd-build/`. Source-addressed build `data/microbench/fp32_vopd/build/1f96babd48b95a1fd804/`: `runner.cpp` `325d3f2f…`, `kernel.comp` `8e0edace…`, `volk.c` `f2f942f9…`, `volk.h` `a559b9a7…`; binary `tcc-fp32-vopd` `59c09e1a…`, `kernel.spv` `b1ae2623…c33c5c`. Built with `g++ 13.3.0 -O2 -std=c++17 -Wall -Wextra -Werror`, shader through `glslangValidator 11:15.1.0` then `spirv-val`, then the runner's own `--self-test`, all five steps recorded. Device `AMD Radeon RX 7800 XT (RADV NAVI32)`, vendor `0x1002` device `0x747e`; ICD `build/install/share/vulkan/icd.d/radeon_icd.x86_64.json` and `libvulkan_radeon.so` hashed per record; driver `Mesa 26.1.0-devel (git-6e3d805735)`.

**The SPIR-V hash is identical to BK-002's** (`b1ae2623…c33c5c`). The copied shader differs only in comments, so the independent copy is byte-identical after compilation — the specimen was preserved exactly, which is what makes MB-001 comparable to BK-002 rather than merely similar.

**Commands.**

```
tcc session new --game microbench --scene fp32-vopd-build
tcc microbench fp32-vopd --session <id> --mode build
tcc microbench fp32-vopd --session <id> --mode validate --label smoke_b_0 --case smoke --arm stock-wave32
tcc microbench fp32-vopd --session <id> --mode qualify  --label qual1
```

`summaries/qual1.json` (sha256 `b9086fe2…`) holds 10 records: per arm `normal`, `zero-work`, `partial-write`, `corrupt-output` at the `smoke` case (65 invocations × 7 iterations) and `primary` (4096 × 100). Each run directory retains `result.json`, `.input.bin`, `.output.bin`, NIR / ACO-IR / assembly dumps, and a `record.json` with sensors before/after and the dmesg reset scan. `summaries/qual0.json` is an earlier, superseded qualification of the same build under pre-final orchestration; it is retained and is correctly refused by the timing gate.

| Result | Value (denominator) |
|---|---|
| Process calls / dispatches / readbacks checked | 10 / 10 / 18; timed dispatches 0 |
| Normal and primary runs, both arms | `mismatched_invocations` `[0,0,0]` on all 3 readbacks each (1 warmup + 2 repetitions); bit-exact on 4 output components |
| Independent Python oracle on the same `.output.bin` bytes | agreed with the C++ oracle on all 10 records; a disagreement is a hard failure, not a warning |
| Negative controls, both arms | zero-work 65/65 wrong, partial-write 1/65, corrupt-output 1/65; runner exit 3; each rejected by **both** oracles |
| Actual wave size (pipeline executable properties) | 32 in all 10 records |
| Emitted pair, B (`stock-wave32`) | 1 dual-issue pair, `v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6`; destinations odd/even, src0 banks 1/0, src1 banks 3/2 — the BK-002 pair reproduced by an independent parser |
| Emitted pair, C (`stock-wave32-novopd`) | 0 dual-issue pairs; replaced by 2 × `v_add_f32`. RADV's own `VOPD` statistic agrees with the parser in both arms (1 and 0) |
| Other final-code differences | `Instructions` 21 → 22, `VALU` 4 → 5, `Latency` 556 → 562; VGPRs 24, SGPRs 108, spills 0, code size 116 bytes identical |
| Timestamp support (recorded, unused) | 64 valid bits, period 10 ns |
| CPU regressions | 90 in `src/microbench/fp32_vopd/tests/`, 153 repository-wide; `ruff` and `scripts/lint_repo.py` clean |

**Timing gates, each demonstrated to refuse.** `--mode pilot` stops at `gpuclock.pinned` with `Permission denied` on `power_dpm_force_performance_level` (level `auto`, `writable=false`). `--mode time` without a calibration is refused before the device is touched. A qualification taken under different orchestration hashes is refused. Fewer than 20 blocks is refused. No timing artifact exists.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: build sources, binary, SPIR-V, ICD + library, orchestration and every profile TOML, device ids, driver string, recorded child environment, session steps |
| 2 Effect/null | PASS for the compiler intervention (1 → 0 dual pairs at wave 32 held constant, checked in emitted assembly and in RADV's statistic); A/A timing null NOT RUN |
| 3 Coverage/joins | N/A: one authored specimen; 10/10 process calls retained, none lost |
| 4 Correct execution/timing | PASS for correctness: checked `VkResult`s, device by vendor/device id, 5 s bounded fence, host-coherent readback behind explicit barriers, NaN-poisoned output before every dispatch, per-dispatch exact check under two independent oracles, three failing controls detected per arm. **FAIL (unmet)** for clock control: the pin is refused for this user, so no timing was attempted |
| 5 Interpretation/replication | Semantic result replicated across two work budgets, two arms and two qualification runs of the same build, and it reproduces BK-002's emitted pair through independently written code. Timing interpretation NOT RUN |

**Permitted conclusion.** A second, independent instrument for the BK-001 specimen exists and is qualified for exact output validation and for the B/C compiler-effect control. It is **not** qualified for timing. Nothing here measures duration, throughput, latency, an operand-bank penalty or any game's performance, and the 21 → 22 instruction difference is a static count, not a cost.

**Next.** Timing stays blocked until the user applies the grant printed by `tcc gpu clock setup --print`. Then, in order: `tcc gpu clock check --session <id>`, `--mode pilot` for resolution and overhead, a ≥20-block `--mode calibrate` A/A inside `[0.98, 1.02]`, and only then `--mode time`. The reserved `(127, 13)` replication case stays refused by `run.py` until its designated step. `fp32_dependency` and the later mechanism folders remain proposals in MN-001, not open work.

## MB-002 — clock control as an enforced environment gate, not a permission check

**2026-09-09 · DONE (recorded, CPU-tested). The machinery exists and is bound to the timing path; gate 4 itself is still unmet, and the one root step remains the user's.** Question: what does "guaranteed clock control" require beyond the write permission, and can all of it be made executable rather than remembered?

**The answer that motivated this.** `tcc gpu clock status` reported only `writable=False`, which framed gate 4 as a single permission problem. Reading the machine showed it is not: at the moment of writing, **13 processes held a `/dev/dri` node open** — Xwayland, mutter, gsd-xsettings, xdg-desktop-portal, steam, two steamwebhelpers, librewolf, an RDD process, Discord, VS Code, insync, and a Proton `explorer.exe`. Pinning `profile_peak` does not partition the device; those clients compete for the same shader engines and the same power budget. A run that pinned correctly and measured alongside a browser is still not a controlled measurement. Separately, the grant as previously printed applies to a sysfs file that is **recreated at boot**, so without a udev rule a campaign works today and silently cannot pin tomorrow — a worse failure than not having it.

**What was built.**

- `src/core/gpuenv.py` — new owner of "is this machine fit to time on right now". `preflight()` is read-only and returns eight gates as data, each carrying its own remedy: **E1** target device, **E2** `auto` baseline (a device found pinned means some earlier restore path failed), **E3** write grant with owner/mode/group evidence, **E4** grant persistence via the udev rule, **E5** free device lease, **E6** no avoidable process on a `/dev/dri` node, **E7** sampled idle utilization, **E8** thermal headroom below `temp1_crit`. Process discovery reads `/proc/<pid>/fd` directly rather than shelling out, so a preflight needs no session. `prove_control()` is the only writer and goes through `gpuclock.pinned`, adding the property a one-shot verify cannot establish: it holds the pin for a sampled **dwell** and fails if a single sample leaves the peak sclk state.
- `scripts/install_gpuclock_grant.sh` — the one root step, as a reviewable script with `--dry-run` and `--revoke`. It resolves the card by vendor id (never assumes `card1`), applies `chgrp video` + `chmod g+w`, installs the udev rule so the grant survives reboot, reloads udev, and verifies. It documents what the permission does and does not allow: writing this file selects an existing DPM level, and does not raise a voltage, lift a power limit, overclock, or disable a thermal or power protection. **`tcc` never invokes it.**
- `tcc gpu env [--check | --prove --session <id>]`, exiting 1 when the machine is unfit so it can gate a script.
- Enforcement: `microbench/fp32_vopd`'s timing entry point runs the preflight itself and refuses on failure, recording the accepted report inside the run artifact. `experiment.json` declares `environment_preflight: true`, and setting it false is **refused** rather than honoured — a frozen definition that could switch off its own environment gate would let a one-character edit produce a run that looks qualified. There is no override flag.
- `.rules/METHODOLOGY.md` gains the requirement; the `bench-deterministic` skill points at the commands and at the grant script, and states explicitly that it is not authorization to run it.

**Measured on this machine, 2026-09-09.** `tcc gpu env --check` → `NOT READY`, exit 1: E1 PASS (card1 0x747e), E2 PASS (`auto`), **E3 FAIL** (mode 644 root:root, not group-writable), **E4 FAIL** (no udev rule), E5 PASS (lease free), **E6 FAIL** (8 avoidable clients: Discord, RDD Process, code, insync, librewolf, steam, steamwebhelper; 5 desktop baseline), E7 PASS (median 6.0% of 10.0%), E8 PASS (43.0C, 57.0C below critical). `tcc gpu env --prove` refuses before touching the clock. `--mode calibrate` on `fp32_vopd` now refuses naming E3, E4 and E6 rather than only the permission.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: 25 CPU regressions against fake sysfs and `/proc` trees; `gpuenv.py` added to `fp32_vopd`'s orchestration identity, which correctly invalidated `qual1` and forced re-qualification as `qual2` (10 records, effect and correctness PASS) |
| 2 Effect/null | PASS in the sense that matters here: each gate is proven able to fail, including a pin that is accepted and then wanders off peak during the dwell |
| 3 Coverage/joins | N/A |
| 4 Correct execution/timing | **Not established.** `prove_control` has never run against a real pin, because E3 is unmet. No duration was recorded anywhere in this increment |
| 5 Interpretation/replication | Thresholds (`BUSY_PERCENT_MAX`, `TEMP_MARGIN_C`, the dwell factor) and `DESKTOP_BASELINE` are documented judgments, chosen to be obviously safe rather than derived; they are recorded as such in `src/core/CONTEXT.md` and may be changed deliberately, never to obtain a passing run |

**Permitted conclusion.** The requirements for clock control are now executable and enforced at the timing entry point, and the machine's current unfitness is reported with specific remedies instead of one boolean. This is instrumentation, not a measurement: nothing here establishes that a pin holds on this device, and no timing claim follows from it.

**Next.** Two user actions, in this order, neither of which an agent may take: review and run `sudo bash scripts/install_gpuclock_grant.sh`, then close the avoidable GPU clients. Then `tcc gpu env --check` should report READY, `tcc gpu env --prove --session <id>` records the first real pin-hold proof, and the `fp32_vopd` pilot → A/A → B/C sequence becomes reachable. `benchmark/canary.py` was deliberately left untouched: changing its orchestration would invalidate the recorded BK-002 qualification, so the canary route still checks only the permission.

## MB-003 — Track A rearrangement: result-use rule, ablation profiles, model revision 2

**2026-10-05/06 · DONE (recorded). Static/documentary increment; no new timing.** At the user's direction: (1) audit and replace the rule that tied a result's reportability to git state; (2) build compile-time ablation profiles for the methodology; (3) add the remaining mechanisms to the behavioral model; (4) rearrange the research into Track A (compiler study, clock-free, active) and Track B (timing, parked). Pre-rewrite documents are preserved in `docs/attic/2026-10-06/track-a-rework/` with a preservation manifest.

**1. Result-use rule — audit and replacement.** The old rule was encoded in 8 places: `registry.is_committed()`, the runner's gate 1 (stamped `exploratory` with a "per R8 … may not be reported as confirmatory" warning), `RunManifest.definition_committed`/`exploratory`, the CLI (`*` mark, `--exploratory` flag), `.rules/WORKFLOW.md` step 2, the `run-experiment` skill, `src/experiment/CONTEXT.md`, and the E2.2 notes. "R8" pointed into an archived document. The audit found the rule **too strict** (valid data withheld purely for git state) and **too weak** (one boolean about one file at one moment; which definition and profiles produced a result was never recorded, so edited profiles passed as "committed").

Replacement, adopted at the user's direction ("everything can be a result; we cross-check before using it, by positive or negative feedback"):
- `registry.definition_identity()` records the sha256 of the definition and every arm profile, the repository HEAD, and which of those files were uncommitted — as provenance, not a verdict. `SCHEMA_VERSION` 1 → 2.
- `src/experiment/review.py`: cross-checks appended to `review.jsonl` beside each run; derived status `rejected` (any failed bite/null/join/sweep gate, or a standing negative), `accepted` (≥1 positive, nothing rejecting), otherwise `recorded`. Gate failures cannot be overridden by feedback; a negative is withdrawn only by a later entry naming it with a note. CLI `tcc experiment review` and `tcc experiment status`.
- Old manifests are untouched; their old fields are ignored by the status derivation.
- Prior rule text (`.rules/` is untracked, so quoted here): WORKFLOW step 2 read "Uncommitted or changed designs remain exploratory. Obtain any required commit authorization; do not alter an old manifest to claim preregistration." The skill read "Freeze scope/profile/input/metric/budget before results; uncommitted designs remain exploratory. Commit only when authorized."

**2. Ablation profiles**, all built on B (`stock-wave32`) so wave size is fixed and VOPD exists. Each `[bite]` floor (0.25) was fixed before measurement and proves engagement, not effect size. `tcc profile audit` on Sol Cesto:

| Profile | Adds to B | Reference | Metric | Observed | Session |
|---|---|---|---|---|---|
| `stock-wave32-noilp` | `nosched-ilp` | B | `inverse_throughput` differs | 46.83% | `20261005-230103_solcesto_profile-audit` |
| `stock-wave32-presched-only` | `nosched-ilp,nosched-vopd` | B | `inverse_throughput` differs | 80.00% | `20261005-230104_solcesto_profile-audit` |
| `stock-wave32-nosched` | `nosched` | presched-only | `latency` differs | 98.78% | `20261006-090547_solcesto_profile-audit` |
| `stock-wave32-forcewait` | `force-waitcnt` | B | `latency` differs | 100.00% | `20261005-230105_solcesto_profile-audit` |

The `presched-only`/`nosched` pair differs only in `schedule_program` (`aco_interface.cpp:126`), isolating the pre-RA scheduler, which no single ACO flag does.

**A provenance bug found and fixed on the way.** The first `nosched` audit and the `forcewait` audit were created in the same second and received the same session id; `Session.create` did not check for an existing directory, so the second `session.json` overwrote the first and the `nosched` audit's step records were lost (its logs survived in `20261005-230105`). Fixed with an atomic directory claim plus a collision suffix (`tests/test_session_ids.py`), and the `nosched` audit re-run into its own session, reproducing 98.78% exactly. Earlier sessions are not repaired retroactively.

**3. Behavioral model revision 2.** BH-004 registers/occupancy, BH-005 delay hints, BH-006 memory access, each with verified AMD ISA passages (§2.1 p.9, §3.3.2.1 p.17, §5.7 p.44, §4.1.1 p.35 of R01) and its compile-time intervention. All three are documentary entries: **no population measurement yet**.

**4. Rearrangement.** `docs/currentResearch.md` now has two tracks; `docs/ARM1_CORPUS.md` is reframed from a timing feeder into the standalone compiler study; the kickoff marks BK-004/005 as Track B. Draft experiment definitions [A1.2](../../../config/experiments/A1.2.toml) (A/B/C over solcesto, mechabellum, remnant2, sottr) and [A1.3](../../../config/experiments/A1.3.toml) (the ablation ladder) are written **for the user's evaluation and have not been run**.

**Inputs protected.** armoredcore6, marvelrivals, onimusha and sottr were STALE (unsaved live data). They were collected and `--deep` verified, and three of the corpora were rebuilt: armoredcore6 3,197 → 8,828 graphics (8,640 run_recorded), 139 compute, 12 raytracing; onimusha 875 compute; sottr 81,430 graphics. Archive: 22 titles, 31.47 GB, all current. `fp32_vopd` was re-qualified as `qual3` (correctness and effect PASS), because the new profile files change its orchestration identity.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: definition and profile hashes now recorded per run; corpus inputs deep-verified |
| 2 Effect/null | PASS for each new profile's engagement on Sol Cesto; no experiment sweep run |
| 3 Coverage/joins | N/A: no sweep |
| 4 Correct execution/timing | N/A for this static increment; Track B unchanged and blocked |
| 5 Interpretation | Profiles and model entries describe compile-time effects only; nothing here is a runtime claim |

CPU suite 201 passed; `ruff` and `scripts/lint_repo.py` clean. **Next:** the user evaluates the result-use definition and the A1.2/A1.3 drafts and decides on building the remaining 13 corpora (≈30 GB) for A1.1; then run A1.3's Sol Cesto pilot and A1.2.

## MB-004 — replay coverage fixed; A1.3 recorded and accepted

**2026-10-06 · DONE (recorded). Tooling fault found and fixed; first Track A sweep recorded.** Question: why did every Sol Cesto replay yield 410 executables from a corpus of 1,820 graphics pipelines, and can coverage be restored without changing what the compiler emits?

**Diagnosis, each step tested rather than assumed.**
1. `corpus.json` was not lying: `fossilize-list --size` finds 1,820 graphics entries, 1,680 with a payload (140 are hash-only whitelist entries).
2. The replay log showed the cascade: 21 descriptor set layouts rejected as "not supported" → 56 pipeline layouts → 1,567 graphics pipelines never replayed, all as warnings.
3. First hypothesis, **application mixing** (the replayer builds one device from the first recorded application, and 21 of 22 corpora hold several): **falsified**. A single-application part replayed under its own record still played back only 106 of its 747 pipelines.
4. Exporting a rejected layout (`fossilize-convert-db` to JSON) showed `flags: 16` = `VK_DESCRIPTOR_SET_LAYOUT_CREATE_DESCRIPTOR_BUFFER_BIT_EXT`. Fossilize intersects the replay device's features with the application's recorded features (so pipeline keys match the game's), and these records carry no descriptor-buffer features, so `VK_EXT_descriptor_buffer` was disabled although RADV advertises it. Fossilize already ships the same workaround for robustness2 ("not captured on earlier databases").
5. RADV's shader and pipeline compilation code does not read the descriptor-buffer feature (source check at the pinned Mesa), so promoting it should not alter compile keys.

**Fix.** `scripts/fossilize-patches/0001-promote-descriptor-buffer.patch` (21 lines in `cli/device.cpp`, sha256 `2694ba9a…`) promotes the feature only when the recording lacks the struct. `scripts/build_fossilize_tcc.sh` builds it from the clean upstream commit `0968a978…` into `build/install/bin/fossilize-replay-tcc` (sha256 `bfc2fc40…`, record in `build/fossilize-tcc/BUILD.json`). The stock replayer is untouched. `shader_extractor/foz.py` now uses the patched tool for every stats replay, and every experiment manifest records the replayer's path, hash and build record.

| Sol Cesto full corpus | Stock replayer | Patched replayer |
|---|---|---|
| Graphics pipelines played back | 211 | **1,655** (of 1,680 with payload) |
| Compute pipelines played back | 4 | 7 (of 9) |
| Stats rows (executables) | 410 | **2,619** |
| The 410 shared executables | — | **identical** on all 13 compiled metrics compared |

**Splitting by application was tested and rejected**: the union of per-application parts recovered 0 extra pipelines and lost 865, because pipelines without an application link belong to no part.

**A1.3 recorded** (`data/results/A1.3/20261006-140837`, 2 min 18 s at 15 threads): all five bite checks pass on the full population (pairing 100%, ILP 41.9%, presched-only 83.2%, pre-RA scheduler 96.4%, forced waits 98.8%); null check passes on 2,619 rows; join 2,619/2,619. **Status ACCEPTED** after one positive cross-check: its `stock-wave32` arm reproduces E2.2 exactly on the 408 shared executables (0 of 2,856 values differ); 2 of E2.2's 410 executables are absent from A1.3 and not yet examined.

**Consequence for earlier results.** P1, E2.2, E2.6 and the profile audits on Sol Cesto saw 410 of 2,619 replayable executables (15.7%). Their numbers stand for that subset; they do not describe the title. Other titles' earlier replays inherited the same loss to an unknown, title-dependent degree. Closed records are not rewritten; this note is the correction.

A1.2 (five titles × A/B/C) and then A1.1 (22-title default-policy census) were started detached at 15 threads; logs in `data/results/run-logs/`. Replay threads were set to 15 on the user's instruction (one thread left to the desktop). CPU suite 205 passed; `ruff` and lint clean.

## MB-005 — A1.2 re-run: wave policy and VOPD across five titles (static)

**2026-10-25 · DONE (recorded, ACCEPTED).** Run `data/results/A1.2/20261025-023843`, 15 replay threads, about 2.5 h. It replaces the rejected 2026-10-06 run, whose replay coverage ranged from 0.2% to 100% per title. Every pipeline was recompiled under A = stock, B = `stock-wave32` and C = `stock-wave32-novopd`. Nothing executed on the GPU.

Runner gates:
- Bite checks pass: B changes the subgroup size on 99.9% of stages; C has VOPD at zero on 100%.
- The null check passes.
- Device-eligible coverage is 96.8–100% (raw 96.1–100%).
- The join rate is 100% on every title.

Readout:
- Computed offline by `data/analysis/a1_2_readout/20261025-023843/readout.py`.
- Input hashes and command are in `PROVENANCE.json`.
- Recorded as positive review #1, so the run's status is ACCEPTED.
- The `provenance` column (run_recorded or steam_precache) is the pipeline's origin in the corpus, not a separate source of stats, so both are included.

| Title (API) | Stages | A wave64 | A→B 64→32 | 64→64 | B VOPD presence (wave32 stages) | D/V | 2D/(V+D) | C VOPD > 0 where B > 0 |
|---|---|---|---|---|---|---|---|---|
| solcesto (mixed) | 2,635 | 100.0% | 2,632 | 3 | 87.2% | 0.156 | 0.270 | 0 |
| mechabellum (dxvk) | 72,357 | 100.0% | 72,335 | 12 | 98.4% | 0.322 | 0.487 | 0 |
| remnant2 (vkd3d) | 76,237 | 97.9% | 74,109 | 510 | 96.6% | 0.323 | 0.489 | 0 |
| sottr (vulkan) | 159,325 | 100.0% | 159,311 | 0 | 97.8% | 0.267 | 0.421 | 0 |
| 007firstlight (vkd3d) | 231,840 | 99.9% | 231,302 | 316 | 97.5% | 0.295 | 0.455 | 0 |

There are no unexpected transitions: every stage that is wave32 under A stays wave32 under B.

| Title | B/A VGPRs (64→32 stages) | Physical waves/SIMD A → B | Lane capacity B/A | B/A ACO inverse throughput | B/A ACO latency | B/C ACO inverse throughput | B/C latency | B/C instructions |
|---|---|---|---|---|---|---|---|---|
| solcesto | 1.254 | 15.86 → 16.00 | 0.504 | 1.511 | 0.987 | 0.903 | 1.011 | 0.946 |
| mechabellum | 1.334 | 15.47 → 15.92 | 0.515 | 1.317 | 0.998 | 0.779 | 1.030 | 0.874 |
| remnant2 | 1.309 | 12.48 → 15.41 | 0.617 | 1.211 | 0.949 | 0.791 | 1.013 | 0.866 |
| sottr | 1.345 | 13.42 → 15.84 | 0.590 | 1.156 | 0.972 | 0.933 | 1.008 | 0.892 |
| 007firstlight | 1.430 | 13.46 → 15.86 | 0.589 | 1.126 | 0.972 | 0.798 | 1.018 | 0.875 |

Ratios are sums over joined stages. Physical waves = `max_waves/(subgroup_size/32)`; lane capacity = physical waves × subgroup size (`.rules/METRICS.md`).

Other observations:
- Spills and scratch are zero in every arm and title.
- B and C have identical VGPRs on every stage. Removing pairing changes code, not register allocation.

**Model update.**
- **The default policy suppresses VOPD in all five titles.** A emits wave64 for 97.9–100% of stages, so VOPD is structurally absent: only 2–244 A-stages carry it, and those are the native wave32 ones.
- **Forcing wave32 exposes pairing nearly everywhere.** Pairs form on 87–98% of wave32 stages and encode 16–32% of VALU instructions.
- **No falsifier fires.** A is not mostly wave32. B forms pairs. The wave64 gap between the vkd3d titles and native Vulkan (sottr) is at most 2.1 points, not ten.
- **What B costs, in ACO's own static model:**
  - VGPRs rise 25–43%, because wave32 allocates registers at a different granularity.
  - Physical waves per SIMD rise (more, smaller waves), but lane capacity falls to 50–62% of A.
  - ACO's per-wave inverse-throughput estimate rises 13–51%.
- **What VOPD buys, within wave32 (B against C):**
  - 5–13% fewer instructions.
  - 7–22% lower inverse throughput.
  - 1–3% higher latency.
- **These are compile-time model numbers, not timing.** ACO's per-wave figures are not lane-normalized across wave sizes, so B/A is not a speed prediction. The open question for Track B is whether the B/C saving survives on hardware, and whether B/A's lost lane capacity costs more than pairing gains. That depends on occupancy, which is exactly the regime the microbenchmark sweep varies.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: definition, profile and replayer hashes in the manifest; corpora deep-verified (AC6 rebuilt 2026-10-24, not an A1.2 title) |
| 2 Effect/null | PASS: bite checks on B and C; null check |
| 3 Coverage/joins | PASS: ≥96.8% device-eligible, 100% join |
| 4 Correct execution/timing | N/A: static |
| 5 Interpretation | Static compiler effects on the five titles only; not runtime and not game performance |

**Next:** use the B/C and B/A static deltas to choose microbenchmark specimens, and read them against the exploratory timing (MB-006).

## MB-006 — first telemetry-recorded timing matrix (exploratory, run x1)

**2026-10-25 · DONE (recorded, exploratory).** `tcc microbench fp32-vopd --mode explore --label x1`, artifacts in `data/microbench/fp32_vopd/explore/x1/`. The run covered 10 compiler profiles plus an A/A twin of the reference (`stock-wave32`), 4 occupancy cases, 8 rotated blocks and 5 timed repetitions: 1,760 timed repetitions of about 100 ms each. Every repetition was read against the sysfs clock/activity/power table: 235,896 samples, 0 read errors. Clocks were **not pinned**; this is the path that replaces the root grant for exploration (`docs/plans/TIMING_TELEMETRY_PLAN.md`).

Gates:
- E1, E5, E7 and E8 pass.
- E3/E4 (the grant) are not required on this path.
- E6 is recorded, not enforced: 7 avoidable GPU clients were open (browser, Steam, ibus, insync).

Counter pass:
- It segfaulted inside RADV (`radv_emit_select`), so x1 has no counters.
- Cause: GFX11's SQ and SQ_WGP blocks declare SPM modules but no `select1` table, which the pinned RADV never meets on GFX10.3.
- Fixed by `scripts/mesa-perf-patches/0002-radv-perf-select1-null-guard.patch`.
- The build script also listed patch 0002 in `BUILD.json` without having compiled it in. It now re-exports whenever the patch set changes.
- With the fix (library `c3483ecc…`), a manual pass at w120 completes in 2 passes. GRBM active cycles (132,440) and the GL1/GL2 hit ratios read non-zero. Every SQ counter (waves, instructions, VALU/SALU busy), the TCP L0 hit ratio and GCEA VRAM bytes read **0**.
- So the wave check (expected 120) fails and the pass is unusable. Not pursued further: GFX11 programs SQG differently from GFX10.3, no register documentation is pinned here, and the selects would have to be guessed.
- The telemetry path carries the result. The counter supplement stays gated on `waves_exact`.

**Noise floor and null controls.**
- The A/A twin's 95% interval lies within [0.9986, 1.0017] at w8/w120, [0.9956, 1.0085] at w480 and [0.9988, 1.0033] at w1920.
- `noilp` compiles byte-identical to the reference and stays within 1 ± 0.5%.
- The three wave32 profiles that compile identically (novopd, nosched, presched-only) agree within 0.1% at w8/w120.

Correction found by this run: the instruction digest does not encode wave size. Wave64 `stock` and `stock-wave32-novopd` print the same instruction lines, so null-control identity is now digest + subgroup size. x1's readings are unaffected, because no wave64 profile shares the reference digest.

Time ratio against `stock-wave32` (median of block ratios, 95% interval); the cycle ratio (ns × steady clock) is in parentheses:

| Profile | w8 (8 waves) | w120 | w480 | w1920 (16 waves/SIMD) |
|---|---|---|---|---|
| wave32 without VOPD | 1.044 [1.043, 1.045] | 1.040 | 1.025 [1.015, 1.035] | 1.003 (not separated) |
| wave64 default (`stock`) | 1.043 | 1.039 | 1.027 | **0.749** [0.748, 0.753] (0.666) |
| LLVM, wave64 | 1.299 | 1.273 | 1.203 | 0.920 (0.884) |
| `force-waitcnt` | **0.957** [0.957, 0.959] | 0.961 | 0.974 | 0.998 (not separated) |

Cycles per loop iteration (steady clock × time / iterations):

| Profile | w8 | w120 | w1920, SIMD-cycles per wave32-equivalent iteration |
|---|---|---|---|
| wave32 + VOPD (reference) | 23.15 | 25.48 | 5.64 |
| wave32 without VOPD | 24.15 | 26.50 | 5.66 |
| `force-waitcnt` | 22.15 | 24.48 | 5.60 |
| wave64 default | 24.15 | 26.50 | **3.75** |
| LLVM, wave64 | 30.16 | 32.46 | 4.98 |

The loop body (stock wave32) is 6 instructions, of which one is VALU: `s_waitcnt vmcnt(0)`, `v_dual_add_f32 :: v_dual_add_f32`, `s_add_u32`, `s_delay_alu`, `s_cmp_ge_u32`, `s_cbranch_scc0`.

**Model update.**
1. **At low occupancy, each instruction in the loop costs exactly one cycle.** One wave per SIMD runs the iteration as a serial chain of about 23 cycles.
   - VOPD removes one instruction (−1.00 cycle).
   - Without it, two `v_add_f32` cost one cycle more.
   - `force-waitcnt` is −1.00 cycle because it places the `vmcnt` wait right after the pre-loop load. Stock ACO leaves it inside the loop body, where it issues on every iteration although only the first one needs it.
   - LLVM's loop costs +7 cycles.
2. **At full occupancy, VOPD changes nothing (5.64 vs 5.66 cycles), so the VALU is not the bottleneck.** Wave64 needs 3.75 cycles per wave32-equivalent iteration, 33% fewer, because one scalar loop-control stream serves 64 lanes instead of 32. This is the hardware side of the static A1.2 trade-off: B halves lane capacity (MB-005), and on scalar-bound code that costs more than pairing gains.
3. **The specimen measures loop overhead, not FP32 throughput.** Its VOPD effect (−4% at low occupancy, 0 at full) is a one-issue-slot saving. A doubled FP32 rate can only show on a body with many independent FP32 operations per iteration, so the next specimen is an unroll/ILP-width ladder.
4. **The clock is workload-dependent and must be divided out.**
   - Steady clock: 2.59 GHz at w8, falling to 1.83 GHz (wave32) and 1.63 GHz (wave64) at w1920, at about 39 W and 56 °C, with throttle bits at their idle values. This is the firmware's DPM choice, not a power or thermal limit.
   - At w1920, wave64's time ratio is 0.749 but its cycle ratio is 0.666.
   - Clock variation inside a window (`clock_cv`) is about 0.33 at w480/w1920, so cycle numbers there are approximate. Time and cycle ratios agree in direction everywhere.
5. **Lead for Track A.** Count corpus loops whose body starts with a `vmcnt`/`lgkmcnt` wait whose only outstanding operations were issued before the loop. In this specimen that pattern costs one cycle per iteration at low occupancy.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: build, ICD and definition hashes; static ISA per profile |
| 2 Effect/null | PASS: A/A twin and byte-identical null controls inside the noise floor |
| 3 Coverage/joins | PASS: every slot in every block (1,760 / 1,760 repetitions) |
| 4 Correct execution/timing | PARTIAL: every dispatch oracle-validated; clocks unpinned (telemetry-read), E6 clients open; no counters |
| 5 Interpretation | Exploratory leads for one trivial specimen on one GPU; not frozen-rule verdicts, not game effects |

**Correction (2026-10-25, MB-007).** x1 ran with the runner's buffers in system RAM, reached over PCIe. With the buffers in VRAM:
- Low-occupancy cycles are unchanged, to the cycle.
- Full-occupancy cycles fall by up to 2.1×, and the firmware's clock choices change.

The w1920 rows above (VOPD "not separated", wave64 −33%) therefore include PCIe traffic and are superseded by MB-007. The low-occupancy findings stand.

**Next:**
- The unroll/ILP-width specimen.
- Then a register-pressure specimen, where B's VGPR growth (MB-005) bites occupancy.

## MB-007 — unroll ladder, counter known-answer check, buffer placement (exploratory)

**2026-10-25 · DONE (recorded, exploratory).** This answers MB-006's "the specimen measures loop overhead". `kernel_unroll.comp` writes the same additions out U = 4, 16 and 32 times per loop iteration, so the outputs and oracle are unchanged.

Runs, all in `data/microbench/fp32_vopd/explore/`:
- `x2-u4`, `x2-u16`, `x2-u32`: buffers in system RAM, as x1.
- `x3-u1-vram`, `x3-u32-vram`: buffers in VRAM.

Every run used 5 profiles, the A/A twin, 4 cases, 8 blocks and 960 timed repetitions. Batches were re-sized per case to about 100 ms by one probe. The A/A twin's interval stays within ±1.3% in every case, and within ±0.3% in most.

**Counters: known-answer check, run once per explore run** (`counter_check`, buffers in VRAM, perf RADV with patches 0001 and 0002):

| Counter | Known answer | gfx1101 reading | Verdict |
|---|---|---|---|
| GPU active cycles | linear in iterations | slopes 26.96 / 26.94 per iteration; 6–17% above timestamp × sysfs clock | valid as **relative work only** |
| VRAM write bytes | write-backs of the 983 KB output | exactly **1.5000 ×** the bytes, in 3 configurations | valid after ÷1.5 |
| VRAM read bytes | at least the input once | 0 | fails |
| L0/L1/L2 hit ratio | rises ≥10 points when the same 983 KB input is re-read 7 more times (L2-resident) | L2 33.5 → 33.4, L1 0.10 → 0.10 | **fails** |
| SQ (waves, instructions, VALU/SALU busy) | exact wave count | 0 | fails |

**No cache-hit counter on this GPU/driver stack passes a known-answer test.** The verdicts are recorded in every run's `explore.json`, and a failing counter is not reported. Cache behavior will need either the SPM/RGP path (Mesa's `ac_spm.c` has GFX11 tables) or a timing-based working-set sweep.

**Buffer placement.** The qualified runner allocates memory type 2: heap 0, system RAM. At w1920, U=32, the same code needs 3.02 SIMD-cycles per addition step in system RAM and 1.41 in VRAM. At w8 the two placements agree to 0.01 cycle. `--memory vram` is now an explore option.

SIMD-cycles per wave32-equivalent addition step (one add on each chain), steady clock in brackets. VRAM rows at U=1 and U=32; system-RAM rows otherwise:

| Case | U | wave32+VOPD | wave32, no VOPD | wave64 (default) | LLVM wave64 |
|---|---|---|---|---|---|
| w8 (≤1 wave/SIMD) | 1 | 23.15 | 24.15 | 12.08 | 15.09 |
| w8 | 32 | 6.13 [2589] | 6.19 | 3.09 | 3.19 |
| w480 (4 waves/SIMD) | 4 (RAM) | 3.17 | 4.03 | 3.23 | 6.80 |
| w480 | 32 | **1.77** [1780] | **3.13** [2099] | 1.75 | 1.83 |
| w1920 (16 waves/SIMD) | 1 | 5.58 [1918] | 4.88 [1844] | 2.06 [1420] | 3.36 |
| w1920 | 32 | **1.41** [1740] | **2.65** [2107] | 1.40 | 1.44 |

At w8 a wave64 wave carries 64 lanes, so per lane it does twice the work per step.

Time ratio, cycle ratio and energy per dispatch against wave32+VOPD, U=32, VRAM:

| Case | No VOPD: time | cycles | energy | wave64: time | energy |
|---|---|---|---|---|---|
| w8 | 1.010 | 1.010 | 1.02 | 1.010 | 0.98 |
| w480 | 1.498 | **1.772** | 1.70 | 0.988 | 0.92 |
| w1920 | 1.547 | **1.880** | 1.58 | 0.995 | 0.97 |

**Model update.**
1. **When the VALU is the bottleneck, VOPD nearly doubles throughput.** At U=32 with ≥4 waves/SIMD, the cycle saving is 1.77–1.88×, close to ACO's static inverse-throughput ratio of 1.99 (774/389). The static B/C model in A1.2 (MB-005) therefore points in the right direction and is about the right size *for VALU-bound code*.
2. **Time understates the gain, because the firmware clocks the slower code higher.** The no-VOPD code ran at 2.10 GHz against 1.74–1.78 GHz with VOPD, so the time ratio is only 1.50–1.55×. Energy per dispatch is 1.58–1.70×. Without the telemetry this would read as a 1.5× effect.
3. **The default wave64 loses nothing here.** It matches wave32+VOPD within 1% in cycles, and uses 3–8% less energy, wherever the VALU dominates. RDNA3 issues these FP32 additions to 64 lanes per cycle in wave64 without VOPD. So A1.2's "the default policy suppresses VOPD" is true of the encoding, but on this code it costs **no FP32 throughput**. Whether forcing wave32 helps or hurts depends on the other channels:
   - wave64 is far ahead on loop/scalar overhead (U=1, w1920: 2.06 vs 5.58);
   - wave32 has more VGPRs and less lane capacity (MB-005);
   - neither wins in latency-bound code.
4. **Latency-bound code (one wave per SIMD) gains about 1% from VOPD.** The chain advances one dependent step about every 5.1 cycles (slope from U=16 to U=32). The two independent adds fit inside that wait whether paired or not.
5. **LLVM's 1.55–2.14× penalty at U=4 is a code-generation artifact.** Its loop carries two `v_mov` copies of the loop-carried values, plus an in-loop `s_waitcnt` and a dependency stall, all on the dependent chain. From U=16 on, LLVM is within 1–5% of ACO.
6. **`force-waitcnt`'s advantage was only the in-loop wait.** It shrinks as U amortizes that wait: −4.3% (U=1), −2.0% (U=4), −0.9% (U=16). At U=32 it is +1% *slower*, with the same code size; code alignment is a candidate, not tested.
7. **Open:** at U=1, w1920 in VRAM, wave32 without VOPD is 9% faster than with it (4.88 vs 5.58 cycles), and wave64's clock falls to 1.42 GHz. This is the loop-control-bound regime; not yet explained.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: shader per U recorded with source and SPIR-V hashes; runner rebuilt (`dd92bce0…`), self-test PASS |
| 2 Effect/null | PASS: A/A twin in every case; VOPD count per U matches the body (4/16/32) |
| 3 Coverage/joins | PASS: 960 / 960 repetitions per run |
| 4 Correct execution/timing | PARTIAL: every dispatch oracle-exact; clocks unpinned and read by telemetry; host-memory runs confounded at high occupancy |
| 5 Interpretation | One synthetic specimen (two dependent FP32 chains) on one GPU; leads for the pinned path and for reading A1.2, not game effects |

**Next:**
- Redo x1's full matrix in VRAM.
- Then a register-pressure specimen, where wave32's VGPR growth (MB-005) reduces occupancy.
- Then a working-set sweep in VRAM, to read cache behavior from timing, since the cache counters fail.

## MB-008 — cache hierarchy read from time; static regime census of A1.2

**2026-10-25 · DONE (recorded, exploratory).** The user asked for cache-hit rates next to clock and utilization. MB-007 showed that no cache-hit counter passes a known-answer test on gfx1101, so the hierarchy is measured from time.

**Method.** `tcc microbench fp32-vopd --mode cache-sweep --label c1` (`cache_sweep.py`, `kernel_wset.comp`; artifacts in `data/microbench/fp32_vopd/explore/c1/`):
- Each iteration loads one vec4 at a pseudo-random element of a zero-filled probe buffer in VRAM, 4 KB to 512 MB.
- The next address adds the loaded bits (always 0), so loads are serialized.
- The loaded +0.0 keeps the unchanged oracle exact; every dispatch passed.
- Two cases: 8 waves (latency per level) and 1,920 waves (throughput); 3 rotated blocks × 5 repetitions per size; batches sized to about 100 ms.
- Profile `stock-wave32`.

| Working set | Latency case: cycles/iteration | Step | Throughput case: G loads/s | Memory-controller (UMC) activity | Power (W, throughput case) | Level |
|---|---|---|---|---|---|---|
| 4–32 KB | 194–199 | — | 229–259 | 0% (latency case) | 48–51 | L0 |
| 64–256 KB | 269–284 | **×1.35 at 64 KB** | 32–48 | 0% | 26–29 | GL1 |
| 512 KB–4 MB | 381–421 | **×1.34 at 512 KB** | 16–30 | 0% | 24–27 | L2 |
| 8–64 MB | 635–640 | **×1.51 at 8 MB** | 13–15 | 0% (latency), ~1% (throughput) | 65–80 | Infinity Cache (MALL) |
| 128–512 MB | 800–850 | **×1.25 at 128 MB** | 4.5–6.9 | **7–14% (latency), 65–74% (throughput)** | 101–107 | VRAM |

Cycles are time × the steady sampled clock: 2.59 GHz in the latency case, 1.5–2.0 GHz in the throughput case.

**Reading.**
1. **The four steps fall exactly at 32→64 KB, 256→512 KB, 4→8 MB and 64→128 MB.** Those are the capacities commonly published for Navi 32 (32 KB L0 per CU, 256 KB GL1 per shader array, 4 MB L2, 64 MB Infinity Cache). The capacities are cited, not source-audited here; the steps are measured.
2. **The memory-controller activity in `gpu_metrics` is a validated DRAM-traffic signal.** It stays at 0–1.6% while the working set fits in the 64 MB Infinity Cache, and jumps to 7–74% as soon as it does not. That makes it a per-second, root-free *miss-to-DRAM* indicator for any run, which no hardware counter here provides. In every fp32 timing run (x1–x3) it is at most 0.1%: that specimen never reaches DRAM.
3. **Each level costs a fixed latency step and a throughput cliff.** Under random 16-byte loads, leaving L0 cuts throughput about 5×, and reaching VRAM cuts it about 50× against L0. The Infinity Cache costs about 1.6× L2's latency at about the same throughput, but more than twice the power.
4. **Limit.** These are per-iteration costs of a loop with about six dependent integer/VALU operations around each load, not isolated load-to-use latencies. They are comparable between levels, not to vendor latency figures.

**Static regime census (A1.2 run `20261025-023843`).** Script: `data/analysis/a1_2_readout/20261025-023843/regime.py`; output `regime.jsonl`. A stage under the default arm counts as VALU-dense when ACO's VALU share is ≥ 0.5 and its memory share ≤ 0.1. That is the regime where MB-007 found pairing and wave policy to matter.

| Title | Stages | VALU-dense | Median VALU share | Median memory share | ACO B/C inverse throughput, dense / other |
|---|---|---|---|---|---|
| solcesto | 2,635 | 38.6% | 0.47 | 0.077 | 0.90 / 0.91 |
| mechabellum | 72,357 | 54.7% | 0.57 | 0.091 | 0.77 / 0.81 |
| remnant2 | 76,237 | 47.4% | 0.62 | 0.095 | 0.80 / 0.77 |
| sottr | 159,325 | 69.5% | 0.63 | 0.083 | 0.92 / 0.97 |
| 007firstlight | 231,876 | 83.7% | 0.64 | 0.070 | 0.80 / 0.88 |

**Model update (MODEL.md revision 3).**
- **BH-006 is measured** for the hierarchy (capacities and level steps) and gains a validated root-free DRAM-traffic signal (UMC %).
- **The census turns the project's game question into a weighted one.** Between 39% and 84% of stages look VALU-dense. Only there can forcing wave32 or pairing move throughput, and MB-007 says wave64 already matches wave32+VOPD on FP32 adds.
- **The open question is therefore opcode coverage.** Does wave64's dual rate also hold for the opcode mix of those dense stages (FMA, integer, conversion, transcendental)? It is static and unweighted: a stage is not a share of frame time.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: shader and SPIR-V hashes per size, runner `--self-test`, A1.2 input hash in PROVENANCE |
| 2 Effect/null | PASS: monotone plateaus with steps at the predicted capacities; UMC turns on only beyond the last cache |
| 3 Coverage/joins | PASS: 18 sizes × 2 cases × 3 blocks × 5 repetitions, all oracle-exact |
| 4 Correct execution/timing | PARTIAL: unpinned clocks (1.5–2.6 GHz, read per window) |
| 5 Interpretation | Hierarchy of one board under one access pattern; census is static and unweighted |

**Next:**
- A mixed-opcode ladder (FMA, integer, `v_exp`/`v_rcp`, conversions) under wave32+VOPD vs wave64. This decides whether the dense stages' VALU work can use wave64's dual rate.
- Then weight the census by something closer to runtime.

## MB-009 — opcode ladder: where wave64 and wave32+VOPD differ; cache-hit rate from telemetry

**2026-10-25 · DONE (recorded, exploratory).** This answers MB-008's open question: does wave64's dual rate hold beyond FP32 adds?

`kernel_mix.comp` runs 32 dependent steps per iteration through one instruction family each. Every variant reduces exactly to `sum += zw`, so the oracle is unchanged and every dispatch passed. Runs `x4-mix1..4`: buffers in VRAM, `stock` (wave64) / `stock-wave32` / `stock-wave32-novopd` plus A/A twin, cases w8/w480/w1920, 6 blocks. The twin stays within ±0.6% everywhere.

Two compiler traps were found and defeated before any timing:
- NIR folds `fma(a, b, fma(a, c, d))` into `fma(a, b+c, d)` even under `precise`, and knows `float(bool)` is 0 or 1. It had collapsed 32 FMAs into one.
- `exp2` of a loop invariant was hoisted out of the loop.

The operands are now built from bits the compiler cannot know, and the FMA steps share no operand. The static VOPD/VALU counts confirm the bodies (`static.csv`).

SIMD-cycles per wave32-equivalent step, and ratios against wave32+VOPD. At w8 the cycle ratio for wave64 counts its 64 lanes; the time ratio is in parentheses.

| Family | VOPD formed | Case | wave32+VOPD | no VOPD / VOPD | wave64 / VOPD | Energy: no VOPD, wave64 |
|---|---|---|---|---|---|---|
| add (MB-007, U=32) | 32 | w480 · w1920 | 1.77 · 1.41 | 1.77 · 1.88 | 0.99 · 0.99 | 1.70, 0.92 · 1.58, 0.97 |
| FMA | 32 | w480 · w1920 | 1.99 · 2.02 | 1.60 · 1.30 | **0.94 · 0.82** | 1.43, 0.88 · 1.17, 0.83 |
| mul + add | 33 | w480 · w1920 | 2.29 · 2.89 | 1.39 · **0.91** | 1.05 · **0.76** | 1.29, 0.98 · 0.93, 0.81 |
| int add + and | 0 (both are VOPD Y-slot-only ops) | w480 · w1920 | 7.78 · 6.91 | 1.00 · 1.00 (null control) | **0.82 · 0.74** | 1.00, 0.87 · 0.99, 0.81 |
| mul + `exp2` (transcendental) | 96 (the mul/FMA; `v_exp` cannot pair) | w8 · w480 · w1920 | 43.2 · 14.6 · 12.4 | 1.00 · 1.05 · 1.12 | **(time 1.21) · 1.15 · 1.06** | 1.00, 1.18 · 1.02, 1.01 · 1.07, 0.99 |

ACO's static inverse-throughput model rates no-VOPD at 1.97–1.99× VOPD and wave64 equal to VOPD, for every family. The hardware gives 0.91–1.88× for no-VOPD, and wave64 at 0.74–1.15× VOPD.

**Cache-hit rate from telemetry.** `cache_sweep.on_chip_hit_fraction` estimates the on-chip hit rate as 1 − (UMC% × 624 GB/s ÷ 128 B) ÷ loads/s. Recomputed offline on c1 (`c1/summary_hit.csv`):

| Working set | Hit %, latency case | Hit %, throughput case | Capacity model (64 MB / W) |
|---|---|---|---|
| ≤ 64 MB | 100.0 | 99.5–99.9 | 100 |
| 128 MB | 56.3 | 53.8 | 50 |
| 256 MB | 28.6 | 30.9 | 25 |
| 512 MB | 15.3 | 20.3 | 12.5 |

Two regimes with 8× different load rates give the same hit rate, within a few points of the capacity model. Every explore run's totals now also integrate:
- engine-active cycles (clock × graphics activity × time);
- estimated DRAM bytes.

The idle UMC baseline (about 0.3–1.7%, display and background) is included in those bytes, so a hit rate is only meaningful where loads are counted, as in the sweep.

**Model update.**
1. **On this GPU the default wave64 is the better throughput mode for every non-transcendental family tested.** It equals wave32+VOPD on adds and beats it by 6–26% in cycles on FMA, mul+add and integer at ≥4 waves/SIMD, using 1–19% less energy. VOPD only partly substitutes for what wave64 gets without pairing.
2. **Transcendentals reverse it.** With `v_exp_f32` on the chain, wave32 wins: wave64 is 21% slower in time when latency-bound, and 6–15% slower in cycles under load. RDNA3 issues `v_exp_f32` to 32 lanes per pass, so wave64 pays it twice.
3. **VOPD's own gain depends on the family.** It is 1.77–1.88× for adds and 1.30–1.60× for FMA. For mul+add it is 1.39× at 4 waves/SIMD but **0.91×** at full occupancy (pairing *slower*; not explained). Integer ops cannot pair at all. ACO's static model overstates the gain in every family but adds.
4. **For the corpus this sharpens the census.** The deciding variable is not a stage's VOPD count but its **transcendental share inside VALU-dense code**:
   - where it is near zero, forcing wave32 (B) can only lose throughput against the default;
   - where it is high, B can win.

   That is countable statically from the A1.2 rows once the ISA opcode classes are extracted, and is the next Track A step.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: shader per OP with source and SPIR-V hashes; folded first builds rejected by static counts before timing |
| 2 Effect/null | PASS: A/A twin; the integer variant is a byte-identical null control (1.004, inside noise) |
| 3 Coverage/joins | PASS: 360 / 360 repetitions per run |
| 4 Correct execution/timing | PARTIAL: oracle-exact; clocks unpinned and read by telemetry |
| 5 Interpretation | Dependent two-chain specimens, one board; directions, not game effects |

**Next:**
- Extract the opcode class (FMA / mul / add / integer / transcendental / memory) per stage from the A1.2 ISA, and give each title its transcendental share of VALU-dense code.
- Then pick real high- and low-share pipelines and replay them under A and B.

## MB-010 — cache counters validated (correcting MB-007/008), whole-run ledger, transcendental census

**2026-10-25 · DONE (recorded, exploratory).**

**Correction to MB-007 and MB-008: the L0/L1/L2 hit-ratio counters are valid.**
- MB-007's known-answer test re-read a warm input across serialized dispatches. The new whole-run ledger shows that every dispatch in those batches re-fetches its buffers from DRAM: 151 GB DRAM against 142 GB requested in x3-u32-vram. The barrier between dispatches writes back and invalidates the caches (as the VRAM-write probe's 7 write-backs per 8 dispatches already implied), so the test could never pass.
- Tested inside a single dispatch with `kernel_wset.comp` (61,440 × 256, VRAM, perf RADV), the counters follow capacity / working set at every level.
- `counter_verdicts` now uses this design, and `x5-u32-vram` reports L0, L1 and L2 as valid. VRAM read bytes and the SQ counters still fail.
- The sentences "no cache-hit counter … passes" in MB-007/008 are withdrawn.

Hardware hit ratios per working set from cache sweep `c2`, throughput case, against the capacity model:

| Working set | L0 | L1 | L2 | UMC-derived on-chip | Model |
|---|---|---|---|---|---|
| 4–32 KB | **99.8** | 7–42 | 34–37 | 99.9 | L0 holds it |
| 64 KB | 44.1 | **99.7** | 39.5 | 99.9 | L0 32/64 = 50 |
| 1 MB | 2.3 | 23.0 | **99.8** | 99.9 | L1 256K/1M = 25 |
| 8 MB | 0.1 | 2.7 | 46.7 | 99.6 | L2 4/8 = 50; MALL holds it |
| 64 MB | 0.0 | 0.4 | 5.6 | 99.5 | L2 6.25; MALL holds it |
| 128 MB | 0.0 | 0.2 | 2.6 | **53.8** | MALL 64/128 = 50 |
| 512 MB | 0.0 | 0.0 | 0.6 | 20.1 | MALL 12.5 |

Every level now has a measured hit rate. L0, L1 and L2 come from hardware counters. The Infinity Cache comes from the counters plus UMC: at 128 MB it serves (53.8 − 2.6) / (100 − 2.6) = 52.6% of L2 misses. In the latency case (8 waves) L0 reads −1, non-finite, at some sizes; the throughput case is the reference.

**Whole-run ledger** (`--mode report`, `report.py`). It is read from the artifacts of any recorded run:
- engine-active cycles: Σ clock × graphics activity × window;
- DRAM bytes: UMC above the run's own idle baseline, × 624 GB/s;
- requested bytes: exact for every specimen;
- on-chip hit share (VRAM placement only);
- energy.

| Run | Window | Engine-active cycles | Mean clock / activity | DRAM ≈ / requested | On-chip | Energy |
|---|---|---|---|---|---|---|
| c2 (sweep) | 33.7 s | 57.5 G | 1866 MHz / 89.7% | 2,339 GB / 137,869 GB | **98.3%** | 1,857 J |
| x3-u32-vram | 86.1 s | 140.3 G | 1768 MHz / 91.1% | 918 / 852 GB | 0% (re-fetched every dispatch) | 3,543 J |
| x4-mix1…4 | 32.4–40.9 s | 55–73 G | 1841–1906 MHz / 91–93% | 81–347 GB, ≈ requested | 0% | 1,402–1,853 J |
| x1 (system RAM) | 149.2 s | 313.9 G | 2226 MHz / 93.8% | n/a (PCIe) | n/a | 7,026 J |

The idle UMC baseline was 0.0% in every run (426,308 idle samples in x3-u32-vram).

**Transcendental census of real game code** (`data/analysis/isa_structure/trans_census.py`, output `trans_census.csv`). It reads the existing per-shader ISA class tables: a seeded 1,000-pipeline sample per title, default profile, 2026-10-10.
- The VALU-dense fractions agree with the full-population ACO census of MB-008 within 3.4 points: 007 0.845 vs 0.837, sottr 0.680 vs 0.695, mechabellum 0.542 vs 0.547, remnant2 0.478 vs 0.474, solcesto 0.352 vs 0.386.
- **Inside VALU-dense code, transcendentals are 3.0–7.7% of VALU instructions in all 22 titles.** FP32 is 64–84% and integer/compare/convert/move 10–31%.
- Dense shaders with ≥ 20% transcendental: 0–5.5% in 21 titles; **slaythespire2 is the exception at 19.7%** (65% of its dense shaders are ≥ 10%).

**Model update (MODEL.md revision 3).**
- BH-006 now has measured per-level hit rates and validated counters.
- BH-004's corpus prediction is set by MB-009. Dense game code is dominated by the classes where the default wave64 matches or beats forced wave32+VOPD (FP32 and integer), and transcendentals are a small share. So **forcing wave32 should not raise throughput in the VALU-dense code of 21 of 22 titles; slaythespire2 is the candidate exception.**
- That is a falsifiable prediction for the pinned path, and for replaying real pipelines.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: shader hashes; census inputs are the recorded 2026-10-10 tables |
| 2 Effect/null | PASS: counters track capacity at three levels; ledger reproduces the sweep's plateaus |
| 3 Coverage/joins | PASS: 18 sizes × 2 cases with a counter pass each; 22/22 titles in the census |
| 4 Correct execution/timing | PARTIAL: unpinned clocks; on-chip share needs VRAM placement |
| 5 Interpretation | Census is static and unweighted by execution; the prediction is untested on real pipelines |

**Next:**
- Replay chosen real dense pipelines (low-transcendental sottr, high-transcendental slaythespire2) under A and B with timing and these counters.
- The pinned clock grant, when given, turns the direction into a verdict.

## MB-011 — Armored Core VI end to end: static mutations, its own mix timed, model calibrated

**2026-10-25 · DONE (recorded; static runs ACCEPTED, timing exploratory).** This puts the AC6 corpus collected on 2026-10-24 (9,028 graphics pipelines) through every step of the plan.

**1. Static replay under compiler mutations** (`tcc experiment run A1.2|A1.3 --games armoredcore6`):
- Runs `A1.2/20261025-083128` and `A1.3/20261025-083301`.
- Coverage 8,681/8,688 = 99.9% eligible in every arm; join 17,491/17,491.
- All bite and null checks pass.
- Both runs are ACCEPTED (review #1 each).
- Readouts: `data/analysis/a1_2_readout/ac6-20261025-083128/`.

| AC6, 17,491 stages | Value |
|---|---|
| A (default) wave64 | 99.6% (17,414 stages; 77 native wave32) |
| B pairs on | 96.3% of wave32 stages; D/V 0.299; 2D/(V+D) 0.461; C VOPD zero wherever B > 0 |
| B/A, 64→32 stages | VGPRs ×1.362; physical waves 15.2 → 16.0 (lane capacity ×0.52); ACO inverse throughput **×1.353**; latency ×0.981; no spills |
| B/C | ACO inverse throughput ×0.833; instructions ×0.894; VALU ×0.770 |
| VALU-dense stages (ACO stats) | 25.5% (ISA sample: 26.4%) |

ACO's model per A1.3 ablation, against B:

| Ablation | Instructions | Latency | Inverse throughput | VGPRs | VOPD |
|---|---|---|---|---|---|
| no VOPD | 1.119 | 0.974 | 1.201 | 1.000 | 0 |
| no ILP scheduling | 1.035 | 1.055 | 1.007 | 1.000 | 1.000 |
| pre-RA scheduler only | 1.210 | 1.082 | 1.208 | 1.000 | 0 |
| no scheduler | 1.224 | 1.621 | 1.405 | 0.960 | 0 |
| `force-waitcnt` | 1.048 | **2.411** | **1.814** | 1.000 | 1.000 |

**2. AC6's own instruction mix, timed** (`kernel_mix.comp` OP 5, run `x6-ac6`). The kernel is built to the class mix of AC6's 536 VALU-dense sampled shaders (416 of them fragment): FP32 77% + moves 8%, transcendental 7.7%, integer/compare/convert 7.1%. The kernel holds 83% FP32, 8.3% `v_exp_f32` and 8.3% integer, and is oracle-exact. It ran under 7 profiles plus the A/A twin, buffers in VRAM, 6 blocks; the twin stays within ±1%.

| Against forced wave32 (B) | w8, time | w480, cycles | w1920, cycles | ACO model |
|---|---|---|---|---|
| **wave64 (A, default)** | 1.062 | **0.644** | **0.624** | inverse throughput 0.639 |
| wave32 without VOPD (C) | **0.836** | 0.992 | 1.034 | inverse throughput 1.093; latency 0.964 |
| no ILP scheduling | 2.146 | 1.292 | 1.117 | latency 1.665 |
| no scheduler | 2.124 | 1.331 | 1.173 | latency 1.710 |
| pre-RA scheduler only | 2.117 | 1.333 | 1.168 | latency 1.700 |
| `force-waitcnt` | n.s. | n.s. | n.s. | latency 1.018 |

Whole run (`--mode report --label x6-ac6`): 98.2 s, 186.7 G engine-active cycles, 2,004 MHz mean, 94.1% graphics activity, 5,005 J. The UMC was 0.07% above an idle baseline of 0, below the new 1% resolution guard, so no on-chip share is claimed. This compute-bound kernel moves about 1 GB/s.

**Model update.**
1. **On AC6's mix, the default wave64 is 36–38% cheaper in cycles than forced wave32 under load** (27–28% in time). It is 6% slower only when latency-bound (8 waves), where the transcendental's double pass in wave64 shows.
2. **ACO's static inverse-throughput model is calibrated by this run:** it predicted wave64/wave32 = 0.639, and the measurement was 0.624–0.644. On AC6's full population the same model gives B/A = 1.353 for the 64→32 stages. Read through this calibration, that predicts **forcing wave32 costs AC6's throughput-bound dense code about 26%, and VOPD's static saving (B/C 0.833) recovers only part of it.** This is still a model prediction for the real shaders, now with a measured anchor.
3. **VOPD is the smallest lever here:** −16% to +3%. Pairing hurts the latency-bound case (C is 16% faster at w8; ACO's latency model leans the same way, 0.964). The scheduler matters more than pairing: removing ILP scheduling costs 12–29% under load and 2.1× when latency-bound. ACO's latency model ranks those ablations correctly.
4. **`force-waitcnt` has no effect on code without memory traffic in its loop.** Its static ×2.41 latency on AC6 is a memory-latency effect that this kernel cannot exercise; a memory-bearing AC6-profile kernel would be needed.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: AC6 corpus deep-verified 2026-10-24; definition and profile hashes in both manifests; shader hash per OP |
| 2 Effect/null | PASS: bite and null checks; A/A twin; wave32 no-VOPD and wave64 share an instruction digest but not a wave size (not a null control, as intended) |
| 3 Coverage/joins | PASS: 99.9% / 100%; 720 / 720 timed repetitions |
| 4 Correct execution/timing | PARTIAL: oracle-exact; unpinned clocks |
| 5 Interpretation | Static: AC6's whole population. Timing: a synthetic kernel matching AC6's dense class mix, not AC6's shaders or frames |

**Next:**
- A memory-bearing AC6-profile kernel (texture/buffer loads at AC6's 11.7% memory share), so `force-waitcnt` and the cache counters have traffic to act on.
- Then the pinned clock path for the A-vs-B direction.

## MB-012 — AC6 with memory traffic: cache hits summed over the benchmark, and the regime flip

**2026-10-25 · DONE (recorded, exploratory).** `kernel_mix.comp` OP 6 is AC6's dense VALU mix (OP 5) plus its memory share. Each step issues two scattered loads from a VRAM probe buffer, and the decoy chains consume them.
- Static, wave64: 18 VMEM of 331 instructions (5.4%); 16 `v_exp` of 238 VALU (6.7%); oracle-exact.
- Runs `x9-ac6mem-w16|w20|w24`: working sets 1 MB (L2), 16 MB (Infinity Cache), 256 MB (VRAM); 5 profiles + A/A twin; w480 and w1920; 6 blocks; counter pass per profile and case.
- All 30 counter compiles are identical to the timed code (encoding digest + wave size).

**Incident and fixes, before these runs.**
- The first attempt (`x8-…`) sized its batch by reusing explore.json's batch (350). One heavy dispatch is 81–83 ms, so a submission ran about 29 s.
- Two gfx ring timeouts followed (06:06:53, 06:07:21), each recovered by a ring reset.
- The reset guard missed both (`dmesg_restrict`); it now falls back to the journal.
- Sizing now probes one dispatch and refuses any shader whose single dispatch exceeds 1 s.
- The code digest now hashes machine encodings: the perf build's newer disassembler spells the same 16-bit operand `v10.l`, which had marked every counter pass "different code".
- No ring timeout occurred during x9.

**Whole-benchmark ledger** (`--mode report`; on-chip = requests not served from DRAM, from UMC above the idle baseline):

| Working set | Window | Engine-active cycles | Mean clock / activity | Mean UMC | DRAM bytes | On-chip share | Energy |
|---|---|---|---|---|---|---|---|
| 1 MB | 29.2 s | 33.7 G | 1333 MHz / 86.7% | 0.01% | 1.1 GB | **≥ 99.8%** (below UMC resolution) | 768 J |
| 16 MB | 29.6 s | 36.1 G | 1396 MHz / 87.4% | 0.01% | 1.2 GB | **≥ 99.6%** | 2,056 J |
| 256 MB | 28.8 s | 35.0 G | 1387 MHz / 87.5% | 64.8% | 11,645 GB | **49.8%** (wave64 58.2%, wave32 profiles 47.3–49.5%) | 2,908 J |

Hardware hit ratios (counter pass, wave32+VOPD / wave64):

| Working set | L0 | L1 | L2 |
|---|---|---|---|
| 1 MB | 1.2–1.6% / 2.8% | 27–36% / 35–37% | **99.99%** / 99.99% |
| 16 MB | 0.02–0.03% / 0.26% | 1.9–3.5% / 2.8–2.9% | **24–26%** / 24% (model 4/16 = 25%) |
| 256 MB | 0% / 0.02% | 0.5–2.2% / 0.23% | 3.9–6.0% / **9.3–16%** |

Time and cycle ratios against forced wave32 (B):

| Profile | 1 MB: w480 · w1920 | 16 MB: w480 · w1920 | 256 MB: w480 · w1920 |
|---|---|---|---|
| **wave64 (default)** | **0.927 · 0.904** (cycles 0.893 · 0.874) | 1.020 (n.s.) · 1.035 | **0.893 · 0.849** (cycles 0.827 · 0.758) |
| no VOPD | n.s. · n.s. | n.s. · n.s. | n.s. · n.s. |
| `force-waitcnt` | **1.109 · 1.032** | **0.905 · 0.896** | 0.903 · n.s. |
| no scheduler | 1.095 · 1.031 | **0.951 · 0.887** | n.s. · n.s. |

The A/A twin stays within ±1% at 1 and 16 MB, and ±6% at 256 MB (DRAM-bound noise).

**Model update.**
1. **The cache-hit figure the user asked for now exists for AC6's profile, summed over every benchmark.**
   - L2-resident: ≥ 99.8% on-chip.
   - Infinity-Cache-resident: ≥ 99.6% on-chip, with L2 at 25% (the 64 MB cache serves the rest).
   - DRAM-bound: 50% on-chip and 11.6 TB fetched, about 65% of the memory controller's peak for the whole run.
2. **Under AC6's mix the default wave64 wins when bound by VALU, L2 or DRAM:** −7 to −15% in time, up to −24% in cycles. When DRAM-bound, part of that is fetching **about 20% less from DRAM** (1.61 vs 2.00 TB; L2 hit 9–16% vs 4–6%), a cache mechanism VOPD cannot offer. In the Infinity-Cache-latency regime wave64 is 2–4% *slower*.
3. **Compiler effects flip sign with the memory level.** `force-waitcnt` and the unscheduled build cost 3–11% when loads hit L2, but *save* 5–11% when they come from the Infinity Cache. A static or ACO-model ranking of scheduling passes (A1.3: forcewait latency ×2.41) cannot be read as a time ranking without knowing which level serves the shader's loads. That is now measurable, per level, with the validated counters and the ledger.
4. **VOPD does not move any memory-bearing case** (all n.s.).

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: OP 6 hash per working set; counter compiles encoding-identical to timed code (30/30) |
| 2 Effect/null | PASS: A/A twin; L2 hit follows capacity (25% at 16 MB) |
| 3 Coverage/joins | PASS: 360 / 360 repetitions per run |
| 4 Correct execution/timing | PARTIAL: oracle-exact; unpinned; incident documented, guard and sizing fixed before the reported runs |
| 5 Interpretation | Synthetic kernel with AC6's dense class and memory mix; scattered buffer loads stand in for texture fetches; not AC6 frames |

**Next:**
- Executing AC6's actual pipelines needs a resource-binding harness, and is the user's call because of GPU-hang risk.
- The pinned clock grant is the other open step.

## Replay-first Phase 0–1 — tools, and what AC6's replayed frames run (2026-10-25)

**DONE (recorded).** User decision 2026-10-25: scene replays are the final target, microbenchmarks
cover what they cannot vary, and the corpus becomes insight ([plan](../../plans/REPLAY_MICROBENCH_GOAL.md)).

**Tools built:**
- `tcc capture replay-batch`: resumable, stops on a GPU reset, `--detach`, `--tag`.
- The frame-window ledger (gfxrecon measurement file).
- A headless swapchain for replays: a blanked display had throttled one replay to 1 fps.
- The RGP reader (`analysis/rgp.py`): code objects with PAL metadata, PSO names, per-submission
  GPU timestamps, derived counters.
- The streaming frame scan (`analysis/gfxr_frames.py`, submit-time attribution).
- The position join, accepted only on full agreement; driver meta pipelines are named by perf-build
  patch 0005.
- `tcc capture inventory` and `inventory-compare`.
- `provenance.stream_recorded` for tools whose stdout is the data.

**Feasibility, settled first:** per-draw GPU time needs the SQTT token stream decoded, and no GFX11
decoder exists in Mesa or on this machine. Timing is therefore per frame (RGP per-submission busy
time); pipelines are weighted by command count, never by time.

**Result:** [replay-scenes/FINDINGS.md](../replay-scenes/FINDINGS.md).
- All 36 captures joined.
- About 95% of commands are at VGPR-only capacity 16. LDS is under 1% of instructions, barriers
  and atomics about 0.
- Forced wave32 removes about 11% of instructions (VOPD) at equal VALU work, yet same-frame GPU busy
  rises **9–16%** (A/A 0–3%), in all three scenes.

| Validity gate | Verdict |
|---|---|
| 1 Identity/input | PASS: recordings, replay build and patches, perf-ICD hash recorded per replay |
| 2 Effect/null | PASS: stock A/A per scene; wave32 changed the wave of 99% of commands |
| 3 Coverage/joins | PASS: 36/36 captures joined by full agreement |
| 4 Correct execution/timing | PARTIAL: screenshots near bit-exact on scenes 2–3; unpinned; other GPU clients active (E6/E7), so the frame-window ledger is not used |
| 5 Interpretation | Frame-level only; cause of the wave32 cost not yet identified (Phase 2) |

## MB-013 — occupancy ladders: what occupancy buys at fixed code (exploratory)

**2026-10-25 · DONE (a, b); c queued.**
- Kernel `mechanisms/kernel_occupancy.comp`. Occupancy is set by LDS per 64-invocation workgroup
  (0, 8, 16, 32, 64 KB → 16, 8, 4, 2, 1 wave32-equivalent waves per SIMD, RADV's figure), with
  identical code for every non-zero step.
- Two construction faults were caught before timing:
  - the oracle rejected an uninitialized LDS read;
  - RADV's statistics showed NIR shrinking 32/64 KB arrays to 16 KB.
- The `full` case launches 8 wave64s / 16 wave32s per SIMD in total, so the top of the ladder is
  effectively 8.

| Chain | Time vs no LDS cap (wave32 · wave64) | Reading |
|---|---|---|
| a: per-lane random DRAM loads | 0.98–1.01 at every step | **Bandwidth-bound at any occupancy**: 32.2 GB of 128 B lines in 52 ms = 619 GB/s of 624. Occupancy buys nothing |
| b: dependent FP32 FMA | 1.00 at 8 and 4 waves; **1.36 · 1.32 at 2; 2.04 · 2.02 at 1** | About 4 waves per SIMD hide FMA dependency latency; wave size makes no difference |

**For the replays:** AC6's commands sit at capacity 16, so a register-allocation change would cost
nothing on VALU-latency code until capacity falls below 4. MB-013c (per-workgroup coalesced DRAM
chain) tests memory latency.

## MB-014 — branch divergence, wave32 vs wave64 (exploratory, run t1 flagged)

**2026-10-25 · run t1 recorded; corrected run t2 queued.** In t1, side B was mul+add (2 instructions)
against side A's FMA, so the lane-32 split mixes wave size with unequal side costs. t2 makes both
sides one FMA.

| t1 | `full` (8–16 waves/SIMD) | `low` |
|---|---|---|
| Uniform, wave64/wave32 | **0.917** | 1.110 |
| Divergent patterns, wave64/wave32 | 0.99–1.03 | 1.065–1.079 |
| Cost of divergence vs uniform | wave32 ×1.13–1.20, wave64 ×1.26–1.29 | ×1.59–1.69 |

## MB-015 — LDS bank conflicts and barriers (exploratory)

**2026-10-25 · DONE.**

| Stride (words between lanes) | 1 | 2 | 4 | 8 | 16 | 32 | 64 |
|---|---|---|---|---|---|---|---|
| wave32, vs stride 1 | 1 | 1.02 | 1.08 | 1.28 | 2.38 | 4.61 | 4.60 |
| wave64, vs stride 1 | 1 | 1.03 | 1.11 | 1.44 | 2.63 | 5.13 | 5.09 |
| wave64 / wave32 | **0.887** | 0.895 | 0.916 | 1.00 | 1.00 | 1.00 | 1.00 |

**Barriers (MB-015b, stride 1).** One barrier per step costs wave32 **+18% (full) / +23% (low)**, but
wave64 only **+1.6% / +0.8%**. A 64-invocation workgroup is one wave64, so the barrier has nothing to
wait for; in wave32 it is two waves. With barriers, wave64 is 11–13% faster; without them, 3.5–6%
slower. The mechanism is present in AC6's frames: 2.4–9.2% of commands run pipelines with barriers.

## MB-016 — transcendental dependency and hazard waits (exploratory)

**2026-10-25 · DONE.** `stock-wave32-forcedeps` (new profile, ACO_DEBUG=force-waitdeps) puts
`s_waitcnt_depctr 0x0000` before every instruction.

| Mode | `low`: wave64 · forcedeps vs wave32 | `full`: wave64 · forcedeps |
|---|---|---|
| 0: one dependent exp2 chain | **1.165 · 1.59** | 1.02 (n.s.) · 1.11 |
| 1: four interleaved chains | 1.133 · **2.92** | 0.97 (n.s.) · 1.20 |
| 2: exp2 consumed at once | 1.138 · 1.92 | 0.98 (n.s.) · 1.07 |

- Four chains halve the time of one (0.49–0.50), so ILP hides the transcendental latency.
- ACO's minimal hazard handling is worth 1.6–2.9× where latency is exposed, and 7–20% at full
  occupancy.
- The dependent transcendental costs wave64 13–17% more at low occupancy, matching MB-009's
  transcendental reversal.

## MB-017 — load grouping before one wait (s_clause) at L2 (exploratory)

**2026-10-25 · DONE.**
- Each step issues 1–16 independent loads from a 1 MB VRAM probe.
- Stock ACO forms one `s_clause` for ≥2 loads; `force-waitcnt` and the unscheduled build form none
  (static).

| Loads per step | 1 | 2 | 4 | 8 | 16 |
|---|---|---|---|---|---|
| `low`: time vs 1 load (stock-wave32) | 1 | 1.35 | 2.57 | 4.91 | 9.59 |
| `low`: `force-waitcnt` / stock | 1.06 (n.s.) | **1.34** | **1.27** | **1.29** | **1.31** |
| `low`: no scheduler / stock | 1.00 | 1.00 | **1.16** | **1.24** | **1.32** |
| `full`: time vs 1 load | 1 | 1.97 | 3.79 | 6.95 | 14.5 |
| `full`: either ablation | n.s. | n.s. | n.s. | n.s. | n.s. |

- With few waves, grouped loads overlap: 16 loads cost 9.6×, not 16×. Waiting after each load
  (+27–34%) or not scheduling them together (+16–32%) takes that back.
- With many waves the loop is throughput-bound and wait placement is invisible, which fits MB-012's
  finding that compiler rankings depend on the regime.

## MB-018 — instruction-cache overflow (exploratory)

**2026-10-25 · DONE.** One loop body of 64–8,192 steps on four independent FMA chains (548 B to 37 KB of
code). **VOPD saves no code bytes**: 8,192 steps are 9,271 instructions / 37,124 B in wave64 and
5,168 instructions / 37,140 B in wave32+VOPD (one 8-byte dual replaces two 4-byte instructions).

| Body (code size) | 64 (0.5 KB) | 256 (1.4 KB) | 1,024 (4.9 KB) | 4,096 (18.7 KB) | 8,192 (37 KB) |
|---|---|---|---|---|---|
| `low`: time vs body 64 (wave32) | 1 | 0.78 | 0.71 | 0.70 | **1.58** |
| `low`: wave64 / wave32 | 1.14 | 1.15 | 1.17 | 1.17 | 1.02 |
| `full_ic`: time vs body 64 (wave32) | 1 | 0.95 | 0.95 | 0.94 | 1.03 |
| `full_ic`: wave64 / wave32 | 0.99 | **0.97** | **0.97** | **0.96** | **0.93** |
| VOPD off / on (wave32), both cases | 1.00–1.06 | | | | |

- Past the 32 KB L0 instruction cache, a body streamed by few waves costs **2.3× the 18.7 KB body**.
  With many waves the fetched lines are shared and the cost disappears (+3%).
- At low occupancy wave64 runs four independent FMA chains 14–17% slower; at full occupancy it is
  3–7% faster (the MB-009 pattern).

## Correction 2026-10-26 — MB-013b and MB-014: NIR folded the FMA chains

Reading MB-014 run t3's final assembly showed each side's 16 steps
`sum = fma(zw, one, sum)` emitted as **one** `v_mul` (16·1.0) plus **one** `v_fmac`, and the
branch turned into a `v_cndmask` select: 34 instructions, divergence cost about 0. NIR factors a
shared multiplicand even under `precise`, which `fp32_vopd`'s kernel_mix comment had already
recorded.
- **MB-014 t1 and t3 are invalid.** t1's side B (mul+add) was not folded the same way, so its sides
  were unequal as well.
- **MB-013b t1 timed a 1-FMA dependent chain per 8-step iteration plus loop control**, not 8 FMAs.
  Its static data says so (2 FMA lines). The plateau-then-rise shape stands as a statement about
  short dependent loops. The per-step numbers and "4 waves hide FMA latency" are withdrawn until
  t2.
- **Fixed.** Both kernels now chain `fma(sum, one, zw)`; the running sum is the multiplicand and
  cannot be factored. Ladders can declare `min_signature`: explore refuses a value/profile whose
  final code keeps fewer signature instructions (MB-014: 32 FMAs per iteration, MB-013b: 8).
  Corrected runs `t4-mb-014` and `t2-mb-013b` are queued.
- **Unaffected:**
  - MB-016: the multiplier changes every step;
  - MB-018: 9,271 instructions for 8,192 steps, so it was not folded;
  - MB-013a/c, MB-015, MB-017 and MB-019: the chain runs through loaded or reduced values.

## MB-014 (corrected, run t4) — branch divergence, wave32 vs wave64 (exploratory)

**2026-10-26 · DONE.**
- Both sides are 16 unfoldable steps `fma(sum, one, zw)`. The final code has 64 FMA instructions
  per iteration, 4 branches and no VOPD, identical for both wave sizes. The `min_signature` gate
  passed.

| Pattern | `low`: wave32 vs uniform · wave64 vs uniform · wave64/wave32 | `full`, cycles: wave32 vs uniform · wave64 vs uniform · wave64/wave32 time |
|---|---|---|
| 0 uniform | 1 · 1 · 1.00 | 1 · 1 · 0.79 (wave32 slot at 2,124 MHz; in cycles ≈ 0.94) |
| 1 alternate lanes | 1.23 · 1.23 · 1.00 | **1.78 · 1.35 · 0.62** |
| 2 split at lane 32 | **1.00 · 1.23 · 1.23** | 1.04 · 1.28 · 1.01 |
| 3 one lane in 4 | 1.25 · 1.25 · 1.00 | 1.83 · 1.36 · 0.61 |
| 4 one lane per workgroup | 1.23 · 1.23 · 1.00 | 1.78 · 1.32 · 0.62 |

**Reading.**
- With few waves (`low`), divergence costs the expected +23–25% (both sides run), the same for
  both wave sizes. The lane-32 split shows the wave-size mechanism exactly: coherent for wave32,
  +23% for wave64.
- With many waves (`full`), wave32 pays far more for the same divergence: ×1.8 against ×1.35 in
  cycles, so wave64 is about 38% faster on every divergent pattern.
- Not yet shown: a likely cause is per-wave scalar work around the branch (exec-mask save/restore,
  branches), paid once per wave, with twice as many waves in wave32. This is the per-wave
  fixed-cost family left open by AC6's frame penalty (replay-scenes, Phase 3).

## MB-013b (corrected, run t2) — dependent FP32 chain against occupancy (exploratory)

**2026-10-26 · DONE.** 8 unfoldable dependent FMAs per iteration (16 FMA instructions, vec2). The
`min_signature` gate passed. Waves are wave32-equivalent per SIMD, set by the LDS cap.

| Waves | ≥8 (no cap) | 8 | 4 | 2 | 1 |
|---|---|---|---|---|---|
| wave32, vs no cap | 1 | 0.97 | 1.10 | 1.73 | 3.12 |
| wave64, vs no cap | 1 | 1.03 | 1.28 | 2.04 | 3.88 |
| wave64 / wave32 (time) | **0.795** | **0.838** | 0.933 | n.s. | n.s. |

- A real dependent FMA chain needs **about 8 resident waves** to hide its latency; at 4 it is
  already 10–28% slower, and at one wave 3–4×. This replaces the withdrawn t1 reading (4 waves).
- At high occupancy wave64 is 16–21% faster on this chain, which agrees with MB-009's FMA result.

## MB-017b — forced waits against resident waves (exploratory)

**2026-10-26 · DONE.** Four independent L2 loads per step, occupancy capped by LDS, `force-waitcnt`
against stock-wave32:

| Waves per SIMD | 16 | 8 | 4 | 2 | **1** |
|---|---|---|---|---|---|
| forced waits / stock | 1.03 (n.s.) | 0.995 (n.s.) | 0.99 (n.s.) | 0.98 (n.s.) | **1.317** |

Forced waits cost nothing while a second wave can run during the wait, and +32% at one wave.
AC6's replayed frames pay +19–34% for the same switch (replay-scenes, Phase 3), so they behave as
if about **one wave per SIMD** is resident at a time, while their registers allow 16. This is an
inference from matching costs, not a measured occupancy; SQTT would measure it.

## MB-013c — coalesced DRAM latency against occupancy (exploratory)

**2026-10-26 · DONE.**
- Each 64-invocation workgroup reads one contiguous 1 KB block per step from a 256 MB VRAM probe,
  so the lines in flight scale with resident waves (MB-013a's per-lane chain was bandwidth-bound
  at any occupancy).

| Waves per SIMD | ≥8 | 8 | 4 | 2 | 1 |
|---|---|---|---|---|---|
| wave32, vs no cap | 1 | 1.03 | 1.09 | 1.54 | 2.90 |
| wave64, vs no cap | 1 | 1.00 | 1.11 | 1.63 | 2.92 |

- DRAM latency is hidden at about 8 resident waves; at 2 it costs 1.5–1.6×, at 1 about 2.9×.
  Wave size does not matter (all wave64/wave32 ratios n.s.).
- With MB-013b (FMA chain, also about 8 waves) and MB-017b (forced waits cost only at 1 wave),
  this sets the scale for the frames' apparent effective occupancy of about one wave per SIMD.

## MB-019 — subgroup operations, wave32 vs wave64 (exploratory)

**2026-10-26 · DONE.**
- RADV keeps a compute shader that uses subgroup operations at its advertised size (64) even under
  `cswave32`, so the runner now requests the size per pipeline (`--subgroup-size`; slots
  `stock@64`, `stock@32`).

| Operation | wave64 / wave32, per 64 invocations | Static (wave64 · wave32 instructions) |
|---|---|---|
| `subgroupAdd` | **0.888** | 124 · 104 |
| `subgroupInclusiveAdd` | **0.919** | 134 · 109 (wave64 has 4 `s_waitcnt_depctr`) |
| `subgroupShuffleXor` | **0.921** | 56 · 50 |
| `subgroupBroadcastFirst` | **0.837** | 62 · 53 |
| `subgroupMax` | 0.899 (n.s.) | 124 · 104 |

- wave64 needs more instructions per reduction but covers 64 lanes with one sequence; two wave32
  waves run it twice, at twice the VGPRs (96 vs 48). wave64 wins by 8–16%.
- AC6's frames contain almost no subgroup reductions (one compute pipeline, 0.1% of commands), so
  this stays machine behaviour for now.

## MB-020 — GLSL qualifiers and store cache policy (exploratory, null by construction)

**2026-10-26 · DONE.** No qualifier, `coherent` and `volatile` on the sink buffer compile to
**byte-identical code** (same digest, 36 instructions), so ACO emits the same store cache-policy
bits and the three times agree (0.999–1.001). Varying the bits needs another path, such as
nontemporal stores or a driver option, not the GLSL qualifiers. Scattered 16-byte stores over
256 MB take about 52 ms per 251 M stores in every case.
