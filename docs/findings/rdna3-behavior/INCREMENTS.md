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

## MB-021 — corpus-pattern generator and register-capacity ladder (static only)

**2026-10-26 · DONE (recorded); cost and improvement NOT RUN.** Question: can the three named
titles' saved final-ISA patterns produce independently owned, exact-output synthetic kernels
whose emitted code exposes a VGPR capacity staircase in both wave sizes? This is Track A only.

**Frozen inputs/owner.** `microbench.pattern_attack` owns its C++ Vulkan runner, Python oracle,
generator and final-ISA gate; it imports no sibling microbenchmark. Pattern spec
`data/analysis/pattern_attack/20261026-104715_microbench_pattern-attack-spec.json` SHA256
`9a3ee1f39153f33ef19520fe3748f8d7831bfe3192ce2240b5e88e10bb695ee3` hashes the saved
1,000-pipeline samples and A1.1 census. Generated 32-case manifest
`data/microbench/pattern_attack/generated/20261026-105815_microbench_pattern-attack-frozen-v1/manifest.json`
SHA256 `4c2d9208a4cba6e3667c96835dd480b0ff45aa12421ef885832e02519d77ff4b`.
Each shader does eight exact FP32 integer additions per loop pass; the zero-filled probe and the
bounded `iterations >> 31` preserve the closed-form output. Design knobs are scalar load count,
VMEM-load-to-next-wait spacing, live-register count and dependent wait chain. Requested 32;
compiled 32/32 in both `stock-wave32@32` and `stock@64`; final-ISA `min_signature`, changed
code digest and actual wave passed 32/32 per mode. Validated 32/32 per mode at count 65,
iterations 64 (every readback checked by C++ and independent Python oracle); zero-work,
partial-write and corrupt-output controls were caught under each mode. Recorded sessions:
wave32 [qualification](../../../data/sessions/microbench/20261026-105821_microbench_pattern-attack-qualify/reports/pattern_attack_qualification.json)
and [validation](../../../data/sessions/microbench/20261026-105845_microbench_pattern-attack-validate/reports/pattern_attack_validation.json);
wave64 [qualification](../../../data/sessions/microbench/20261026-105832_microbench_pattern-attack-qualify/reports/pattern_attack_qualification.json)
and [validation](../../../data/sessions/microbench/20261026-105857_microbench_pattern-attack-validate/reports/pattern_attack_validation.json).
Both use the same runner SHA256 `f23d8c7e8e3b47f2a3f0fbe3ddb9896c3ca590c73869013e81ae58b3d9e0ca68`
and RADV library SHA256 `75b83d909854d2d2654c9e0b4d2af4e044d6221145926902a65da86198ab8ea6`.

| Source register words | Baseline | 16 | 32 | 48 | 72 | 96 | 128 | 160 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| wave32 emitted VGPRs | 24 | 72 | 96 | 96 | 96 | 120 | 144 | 168 |
| wave32 physical-wave capacity | 16 | 16 | 16 | 16 | 16 | 12 | 10 | 9 |
| wave64 emitted VGPRs | 12 | 48 | 48 | 60 | 84 | 108 | 144 | 192 |
| wave64 physical-wave capacity | 16 | 16 | 16 | 12 | 9 | 7 | 5 | 4 |

RADV's raw `Subgroups per SIMD` is wave32-equivalent slots; wave64 physical-wave capacity is
half the raw value. All listed variants had zero reported spills and scratch. This is **allowed
capacity, not achieved occupancy or time**. The corpus medians select source targets but do not
reproduce their emitted register budgets: 48 and 72 source words both become 96 VGPRs in wave32.
SOTTR has 72 VGPRs in the *fragment census*; Elden Ring has 48. The sample's
`load_use_distance_mean` is VMEM load to next `vmcnt` wait, not actual use or latency. Saved CSVs
do not identify their source corpus snapshot; the Cyberpunk corpus was refreshed later.

**Five gates by claim.** (1) Identity/input PASS for the generated shaders, profile, runner, ICD
and driver files; **limited** for attribution of the old sampled CSVs to today's corpus.
(2) Effect/null PASS for a non-vacuous *static* ladder (changed code and capacity); A/A timing
NOT RUN. (3) Coverage/joins PASS for 32/32 generated and emitted cases, with stage sample/census
denominators in the spec; no dynamic game weighting. (4) Correct execution PASS for exact outputs
and negative controls; timing preflight FAIL. `tcc gpu env --check` on 2026-10-26 failed E3 clock
write grant, E4 persistent udev rule and E6 avoidable GPU clients. (5) Interpretation/replication
PASS for the scoped static allocation staircase under two actual wave sizes; cost, speedup,
achieved occupancy and causal game attribution NOT RUN. No timing or improvement is claimed.

**Next move:** A1 VOPD operand/pressure contrast compile and output qualification under the same
independent Track A route. The MB-021 capacity ladder can be timed only after E7 preflight and
the pinned-clock A/A protocol pass; it must remain open as a *goal requirement* until then.

**MB-021 correction, later 2026-10-26.** The copied runner initially retained its predecessor's
exploratory time mode. The present `pattern_attack` Python owner and C++ executable now both reject
timing until an E7/pinned-clock/A/A owner exists; the direct rejection is recorded in session
`20261026-110848_microbench_pattern-attack-time-refusal` (return code 1). Rebuilt binary SHA256
`0ff04586be0461539a40364b2eeedc6701e19332afab6212eb80d38a16b07d1d`; 32/32 final-ISA
qualification and exact-output validation were repeated in both modes: wave32
[qualification](../../../data/sessions/microbench/20261026-110741_microbench_pattern-attack-qualify/reports/pattern_attack_qualification.json),
[validation](../../../data/sessions/microbench/20261026-110808_microbench_pattern-attack-validate/reports/pattern_attack_validation.json);
wave64 [qualification](../../../data/sessions/microbench/20261026-110754_microbench_pattern-attack-qualify/reports/pattern_attack_qualification.json),
[validation](../../../data/sessions/microbench/20261026-110821_microbench_pattern-attack-validate/reports/pattern_attack_validation.json).
The older sessions above remain immutable evidence of the earlier runner; use these latest sessions
for the current owner. No table value or interpretation changed.

## MB-022 — VOPD operand and register-pressure attacks

**2026-10-26 · OPEN.** Question: can wave32 VOPD be made to pair or fail on demand through
destination parity, source-bank ports, shared literal encoding and register pressure, and can a
code/ACO change recover a useful missed pair without lowering allowed occupancy? This is Track A;
no replay inputs are used.

**Frozen design before GPU results.** Six fixed-physical-register fixture pairs in
[`cases.json`](../../../src/microbench/vopd_operands/cases.json), SHA256
`04ab1d98e4d2d18907dc94c202fe2a62fe6807da71519c4fc6d632fc55d62910`:
legal, destination-parity conflict, source-bank conflict, shared literal, two conflicting
literals, SGPR plus literal. The pinned ACO scheduler source SHA256 is
`1e054791edefb77f09a741c99ba1eb46f00f274092ea2a0fec2078202254bc93` and the
ACO-aligned parser SHA256 is `569dac8dc9f079c2668a29631e0e59bd6e0b4f757e4bd1f043bb3a0e710b2d4d`.
The [recorded audit](../../../data/microbench/vopd_operands/20261026-111406_microbench_a1-fixed-register-fixtures.json)
matches all six expected source-level classifications. **These are hypothetical final-ISA
operands, not emitted kernels**; GLSL does not assign physical VGPRs. The audit is design
evidence only.

**Execution freeze.** Owner `src/microbench/vopd_operands/`, an independent exact oracle and
runner to be added. Candidate source variants: two independent FP32 chains with legal pairing,
equal/different non-inline literal steps, source-order permutations and a live-register-pressure
ladder. Compile each under `stock-wave32@32` and `stock-wave32-novopd@32`; `stock@64` is a
structural control. Primary *static* outcomes: actual VOPD pair count, emitted physical
operands and per-port bank masks, code digest, VGPRs and normalized physical-wave capacity.
Requested/emitted/qualified and false-signature counts are separate denominators. Every variant
must use the same exact useful-work definition within its B/C pair and pass both oracles plus
wrong-output controls. A fixture that GLSL/ACO will not emit is recorded as an unmaterialized
design case; it cannot support a performance claim.

**Stop for this increment:** every requested operand variant has either a checked emitted-code
classification and exact output, or a named failed qualification with raw evidence. Cost and
an improvement attempt remain goal requirements after the E7/pinned-clock/A/A gate; ≤15 threads,
≥20 GB free. Five gates today: (1) identity PASS for fixture source; emitted identity NOT RUN;
(2) effect/null NOT RUN; (3) six fixture predictions covered, emitted join NOT RUN;
(4) GPU correctness/timing NOT RUN; (5) source-level interpretation only. Next action: implement
the independent A1 kernel runner and compile the literal/pressure matrix.

**Progress 2026-10-26 — actual emitted kernels, MB-022 remains OPEN.** The independent A1 runner
and exact oracle now exist. Ten generated sources ([manifest](../../../data/microbench/vopd_operands/generated/20261026-111805_microbench_a1-operand-source-matrix/manifest.json),
SHA256 `136f3a7ec6f773ebdf79c5484e9b20fd90feb65e83cd22af0a7b7ab77c64d363`) request
base, one/equal/conflicting literals under two source orders, and 16/48/96 live register words.
Each makes the same eight two-chain additions per loop pass; the auxiliary checksum contributes
zero under the enforced iteration range. Runner binary SHA256
`1c7a720a01bb538a6b1089252bacfc7afbd7d0591432939b6baf1d4d3a273886`, RADV library
`75b83d909854d2d2654c9e0b4d2af4e044d6221145926902a65da86198ab8ea6`.
Under `stock-wave32` and `stock-wave32-novopd`, actual wave32, 10/10 compiled and passed
case-specific static gates per arm; 10/10 exact-output validations per arm checked every readback,
and all three negative controls were caught per arm. [Pair-enabled qualification](../../../data/sessions/microbench/20261026-112205_microbench_a1-operand-qualify/reports/vopd_operands_qualification.json),
[disabled qualification](../../../data/sessions/microbench/20261026-112212_microbench_a1-operand-qualify/reports/vopd_operands_qualification.json),
[enabled validation](../../../data/sessions/microbench/20261026-112220_microbench_a1-operand-validate/reports/vopd_operands_validation.json),
[disabled validation](../../../data/sessions/microbench/20261026-112229_microbench_a1-operand-validate/reports/vopd_operands_validation.json).
The copied C++ runner rejects direct `--mode time` (recorded session
`20261026-112326_microbench_a1-time-refusal`, return code 1).

| Literal design (source order 0) | Same 257 + 257 | Different 257 + 259 | Same, VOPD disabled | Different, VOPD disabled |
|---|---:|---:|---:|---:|
| Emitted VOPD | **9** | **8** | 0 | 0 |
| Instructions | **40** | **41** | 49 | 49 |
| Code bytes | 236 | 240 | 240 | 240 |
| VGPRs / physical-wave capacity | 24 / 16 | 24 / 16 | 24 / 16 | 24 / 16 |
| ACO inverse throughput (model, not time) | 136 | 148 | 244 | 244 |

The paired ISA contains one `v_dual_add_f32` carrying the **same 257 literal on both halves**.
The conflicting source emits separate `v_add_f32` instructions with 257 and 259, and the
ACO-aligned parser reports `literal_conflict=1`. The two source orders show the same pair-count
contrast. This is a **static constraint realized in actual emitted code**, with one extra pair at
unchanged VGPR capacity; it is not a cost or speedup. Pressure 16/48/96 emitted VGPRs 72/96/120,
capacity 16/16/12, while all retained eight base pairs. That is a resource tradeoff candidate,
not proof that pairing improved or regressed time. Source-order changes sometimes altered other
code bytes, so no source-order null is claimed.

The first parser attempt failed because it expected Fossilize's `Final Assembly` section header;
the second caught RADV's `(then repeated N times)` compressed ISA text (base: five printed VOPD
lines but driver statistic eight). Both failed sessions are closed with raw artifacts. The final
qualifier adds the section envelope **without modifying the retained assembly**, expands repeated
instructions for counts, and requires agreement with RADV's VOPD statistic. Its 10/10 gate is
case-specific: shared literals must form the extra pair; conflicting literals must leave a
literal-conflict candidate and no extra pair; pressure must raise emitted VGPRs; `novopd` must
emit zero pairs.

**Five gates for this progress:** (1) identity PASS for real generated sources, SPIR-V, profiles,
runner and driver; (2) compile effect PASS, A/A timing NOT RUN; (3) requested/emitted/validated
10/10 per arm, fixed-register hypothetical fixture linkage remains partial; (4) exact execution
PASS and wrong-output controls PASS, E7 timing FAIL (grant/clients); (5) static literal mechanism
PASS within these kernels, runtime cost and improvement NOT RUN. Next: try to materialize SGPR plus
literal and a parity/bank-limited pair in emitted code, then an operand-allocation/source change.

**MB-022 signature revision, 2026-10-26.** The generated manifest now declares a per-case
`min_signature` (actual wave32; enabled VOPD delta from base; disabled exact zero; shared-literal
pair, literal-conflict and register-pressure requirements). The qualifier enforces those fields
instead of relying only on a broad “some VOPD” check. New manifest
`data/microbench/vopd_operands/generated/20261026-112556_microbench_a1-min-signature-freeze/manifest.json`
SHA256 `bbfc150baff208c32fdf0cad4bcc1cef9ddf1cfca2d7180bc1efd2cac026cd88` retains the
same ten shader source digests as the earlier matrix. New [paired qualification](../../../data/sessions/microbench/20261026-112601_microbench_a1-operand-qualify/reports/vopd_operands_qualification.json),
[disabled qualification](../../../data/sessions/microbench/20261026-112609_microbench_a1-operand-qualify/reports/vopd_operands_qualification.json),
[paired validation](../../../data/sessions/microbench/20261026-112617_microbench_a1-operand-validate/reports/vopd_operands_validation.json)
and [disabled validation](../../../data/sessions/microbench/20261026-112627_microbench_a1-operand-validate/reports/vopd_operands_validation.json)
again pass 10/10 each. Numeric findings above did not change. The earlier manifest and sessions
remain historical evidence for the earlier gate implementation.

**MB-022 SGPR probe, later 2026-10-26; increment still OPEN.** Added one frozen
`sgpr_literal_o0` source to the [eleven-case manifest](../../../data/microbench/vopd_operands/generated/20261026-112821_microbench_a1-sgpr-literal-probe/manifest.json),
SHA256 `732163aa32f98267fbb8697c3a898c728c1134a996f6a994c14d2eba216a2d7a`.
The source requests `fma(sum.x, float(pc.iterations), 257.0)` to test whether the
uniform iteration count remains an SGPR alongside a literal. Qualification command:
`uv run python -m microbench.vopd_operands.qualify --manifest <manifest> --profile
<stock-wave32|stock-wave32-novopd> --subgroup-size 32 --label <ao9|ao10>`;
then `microbench.vopd_operands.validate` with the corresponding report and labels
`aov7`/`aov8`. Both profiles emitted and executed 11/11 cases with exact outputs
and three caught negative controls each, but only 10/11 passed the requested
static signatures. [Paired qualification](../../../data/sessions/microbench/20261026-112828_microbench_a1-operand-qualify/reports/vopd_operands_qualification.json),
[disabled qualification](../../../data/sessions/microbench/20261026-113141_microbench_a1-operand-qualify/reports/vopd_operands_qualification.json),
[paired validation](../../../data/sessions/microbench/20261026-113152_microbench_a1-operand-validate/reports/vopd_operands_validation.json),
[disabled validation](../../../data/sessions/microbench/20261026-113156_microbench_a1-operand-validate/reports/vopd_operands_validation.json).
The final paired ISA converts `s4` via `v_cvt_f32_u32_e32 v2, s4`, then emits
`v_fmaak_f32 v2, v4, v2, 0x43808000`; no single instruction uses both an SGPR
and the literal. The paired and disabled reports both mark `sgpr_literal_o0`
`static_qualified=false`, with no `sgpr_and_literal` ineligible reason. This
**fails the requested signature**; it does not show the SGPR restriction is absent
in hardware or that a missed pair has zero cost.

Five gates for this addition: (1) generated source, SPIR-V, executable/driver,
profile and report identity PASS; (2) ten static effects PASS, SGPR target FAIL,
A/A timing NOT RUN; (3) 11 requested/compiled/validated per profile, 10 targeted
signatures PASS per profile; (4) exact execution and negative controls PASS,
timing NOT RUN because E7 remains unmet; (5) bounded compiler-lowering finding
PASS, SGPR cost/remedy NOT RUN. The auxiliary checksum is multiplied by zero at
the tested iteration range, so this matrix probes **emitted structural rules**;
it does not yet provide a same-useful-work performance contrast for that
auxiliary arithmetic. Next: find an actual emitted parity/bank or SGPR-literal
rejection, and design a remedy whose affected work contributes to the output.

## Review 2026-10-26 (evening) — Codex's MB-021/MB-022 checked; exploratory timing restored

**Checked and correct:**
- MB-021's capacity tables: all 14 values recomputed from the METRICS formula agree.
- The generated kernels chain plain `sum += zw` adds, not the factorable `fma(zw, one, sum)`
  that NIR folded in MB-013b/014. The emitted base keeps 8 VOPD pairs, so 16 adds survive.
- Static gates, exact oracles, negative controls and the failure records are sound, and earlier
  sessions are preserved.

**Corrected:**
1. **Gate mislabel.** MB-021/022 recorded timing as blocked by "E7 … (grant/clients)". E7 is the
   GPU-idle gate. The failing gates were E3/E4 (clock write grant and its persistence) and E6
   (avoidable GPU clients); E7 passed when re-checked (median 1%).
2. **Timing refusal against the standing direction.** Both folders' runners and `run.py` refused
   `time` until a pinned-clock owner exists. That contradicts the user's 2026-10-24 direction (time
   without the root grant, telemetry beside every duration) and the protocol of MB-005…020, whose
   required gates are E1/E5/E7/E8. No record of a user instruction to wait was found. Restored, so
   the user can overrule it:
   - each runner accepts `time` again (rebuilt; new source-addressed identity);
   - `run.dispatch` admits it only inside `exploratory_timing()` (device lease);
   - each folder's new `explore.py` enforces E1/E5/E7/E8, rotated blocks with an A/A twin and
     telemetry per repetition. A case is timed only if this folder's qualification report for the
     same manifest and profile marks it qualified, and only if the timed final ISA has the
     qualified code digest;
   - every timed dispatch still passes both oracles.

   Results are labelled exploratory: gate 4 is unmet.

**MB-022 exploratory timing, run `mb022-t1` (2026-10-26 evening).**
- Session `20261026-210432_microbench_vopd-operands-explore`; summary in
  `data/microbench/vopd_operands/explore/mb022-t1/summary.json`.
- Manifest `…112821_microbench_a1-sgpr-literal-probe`, with Codex's qualification reports for
  `stock-wave32` and `stock-wave32-novopd`.
- 6 blocks; `full` = 61,440 invocations × 4,096 steps, `low` = 3,840 × 65,536.
- Every timed executable matched its qualified digest, and both oracles checked every readback.

| Case (VOPD pairs on) | `full` time | VOPD off / on, `full` | `low`: VOPD off / on |
|---|---|---|---|
| base (8) | 99.2 µs | **1.198** | 1.015 (n.s.) |
| equal literal 257+257 (9) | 104.9 µs | **1.236** | 1.008 (n.s.) |
| conflicting literal 257+259 (8) | 108.3 µs | **1.202** | 1.006 (n.s.) |
| pressure 16 / 48 / 96 (8) | 379 / 895 / 1,673 µs | 1.019 (n.s.) / **1.023** / 1.011 (n.s.) | ≤1.014 |

- **VOPD is worth 17–19% of this VALU-bound kernel at full occupancy, and nothing with few
  waves** (MB-007's pattern).
- **The shared literal's extra pair:** equal vs conflicting literals take 104.9 against 108.3 µs
  with pairing, −3.1%, and 129.4 against 130.3 µs without it, −0.7%. About 2.4% of the difference
  comes from the pair that two different literals block.
- **The pressure cases** add per-iteration integer work to keep registers live, which dominates
  their time (×3.6–15). They cannot isolate the cost of capacity, which is 16 → 16 → 12; Codex
  had already noted that the pressure work is not same-useful-work.
- **A5 remedy queued:** keep 259 but take it from a register, per-lane VGPR or uniform SGPR, so
  the auxiliary pair no longer needs two literals. Predicted: the pair returns (+1 VOPD) and the
  ~2.4% is recovered.

**MB-021 exploratory timing, run `mb021-t1` (2026-10-26 evening).**
- Session `20261026-210627_microbench_pattern-attack-explore`; slots `stock-wave32@32` (reference)
  and `stock@64`, with the latest qualification reports; 6 blocks.
- Every timed executable matched its qualified digest, and both oracles checked every readback.

| Source registers (VGPRs w32 / w64; capacity w32 / w64) | `full`: time vs baseline (w32) | `full`: w64 / w32 | `low`: w64 / w32 |
|---|---|---|---|
| baseline (24/12; 16/16) | 1 | 0.979 | 1.014 (n.s.) |
| 16 (72/48; 16/16) | 3.52 | 1.003 (n.s.) | **1.434** |
| 32 (96/48; 16/16) | 5.86 | 1.015 (n.s.) | **1.600** |
| 48 (96/60; 16/12) | 8.23 | 1.018 (n.s.) | **1.674** |
| 72 (96/84; 16/9) | 11.8 | 1.004 (n.s.) | **1.743** |
| 96 (120/108; 12/7) | 15.4 | 0.996 (n.s.) | **1.786** |
| 128 (144/144; 10/5) | 20.1 | 1.008 (n.s.) | **1.845** |
| 160 (168/192; 9/4) | 25.5 | 0.993 (n.s.) | 1.012 |

**Design limit, found in review.** Each live register is updated by three or four integer
instructions per loop pass, so the work grows with the ladder: the time column measures that work,
not capacity. Capacity is not resolved here. At full occupancy wave64 matches wave32 even at
capacity 4 against 9, because 16–160 independent chains supply enough parallelism.

**Weak spot found.**
- With few waves, **wave64 runs these integer ALU chains 1.43–1.85× slower than wave32**, and the
  gap widens with the number of chains, approaching the 2× of two-pass wave64 issue. Wave64 is the
  RADV default for graphics stages.
- At 160 registers the gap closes (1.01), while wave32's own time jumps 2.3× for 1.25× the work.
  The cause is not identified; it could be a VGPR bank or register-file limit at 168 VGPRs. It is
  flagged, not interpreted.

**Next.** A constant-work ladder is to be added: 480 register updates per pass spread across
L = 16…240 live registers. It isolates the trade a compiler actually makes, more independent
chains (ILP) against fewer resident waves, at fixed useful work.

**MB-022 A5 remedy (2026-10-26 evening).** Two remedy cases were added to the generator; the 11
original sources are byte-identical. Both keep the conflicting 259, but take it from a register so
the auxiliary pair no longer needs two literals: `k259 = 259 + float(gid >> 31)` (per-lane VGPR)
and `259 + float(opaque)` (uniform SGPR).
- **Static.** The pairs returned with more than predicted: **10 and 11 VOPD**, against 8 for the
  conflict case and 9 for the shared literal. The conflict case was also blocking a bank-conflict
  pair (its pairing report shows `literal_conflict` 1 and `bank_conflict` 1).
- **Gate fix.** The first qualification marked both remedies failed because the gate demanded
  exactly +1. The hypothesis was "the pair returns", so remedy cases now require at least +1 and
  record the exact count (`vopd_delta_is_minimum`). The manifest `a5-literal-remedy-v2` was
  regenerated (sources identical) and requalified: 13/13 static-qualified and validated under both
  profiles.
- **Replication** (`mb022-a5`): base, shared and conflicting literals reproduce `mb022-t1` within
  1%. VOPD off/on is 1.200, 1.231 and 1.204. The shared literal's advantage over the conflict is
  −3.6% with pairing against −0.8% without (≈ 2.8% from the blocked pair).
- **Remedy timing** (`mb022-a5r`, `full`, 6 blocks), per-block difference-in-differences against
  the conflict case (with VOPD ÷ without), median and 95% block-bootstrap interval:

| Remedy | Pairs | With VOPD | VOPD off | Difference-in-differences |
|---|---|---|---|---|
| hoisted to VGPR | 10 | 0.992 | 0.994 | 0.992 [0.981, 1.068] |
| hoisted to SGPR | 11 | 0.991 | 1.006 | 0.981 [0.965, 1.000] |

**Reading.**
- The remedy works in the code: moving the constant out of the instruction stream restores 2–3
  pairs.
- In time it recovers at most ~2%, and is not separated from noise at 6 blocks.
- More pairs did not mean proportionally less time: +3 pairs gave at most −1.9%, while the shared
  literal's single pair gave −2.8%. The pairs a remedy adds are not the ones on the critical path.
- Resolving effects of 1–2% needs more blocks (≥20) or the pinned clock.
- Weak spot confirmed and bounded: a second distinct literal blocks dual issue, worth about 3% in a
  VALU-bound loop. The source remedy (constant in a register) restores pairing statically, but its
  time benefit is unresolved.

**MB-021 constant-work ILP ladder, run `mb021-ilp` (2026-10-26 evening).**
- New generator mode `register_ilp`: 480 register updates per loop pass, spread over L live
  registers, with the same exact output. The 32 earlier sources are byte-identical; manifest
  `ilp-ladder-v1`.
- Qualified and validated in wave32 and wave64 with no spills.
- Static instruction counts grow about 40% across the ladder, mostly in setup and checksum outside
  the loop.

| L (VGPRs w32/w64; capacity w32/w64) | `full`: w32 time vs L=16 | `full`: w64/w32 | `low`: w32 time vs L=16 | `low`: w64/w32 |
|---|---|---|---|---|
| 16 (96/48; 16/16) | 1 | 1.05 (n.s.) | 1 | **1.92** |
| 32 (96/48; 16/16) | 1.06 | 0.99 (n.s.) | 1.01 | **1.93** |
| 48 (96/60; 16/12) | 1.04 | 1.01 (n.s.) | 1.01 | **2.04** |
| 96 (120/108; 12/7) | 1.10 | 1.01 (n.s.) | 1.04 | **1.99** |
| 160 (168/192; 9/4) | 1.21 | **0.92** | **2.02** | 1.00 |
| 240 (256/252; 5/3) | 1.12 | 1.00 (n.s.) | 1.12 | **1.83** |

**Readings.**
1. **Capacity at fixed work costs little at full occupancy.** Capacity 16 → 5 costs wave32 about
   +12% (+21% at L=160). With many waves, the waves that do fit still cover the latency.
2. **With few waves, wave64 runs integer ALU chains about 2× slower than wave32** at every L
   except 160. This is the two-pass issue of wave64 on a 32-lane SIMD, with nothing else to
   overlap it. It confirms MB-021 t1's 1.43–1.85× at constant work. Wave64 is RADV's default for
   graphics, so this is a weak spot of the default policy for latency-exposed integer work.
3. **A compiler weak spot at 168 VGPRs (wave32).** In both kernels, the original ladder at 160
   source registers and the ILP ladder at L=160, emitted code at 168 VGPRs carries a burst of
   `s_delay_alu` hints:

   | Ladder | 144 VGPRs | 168 VGPRs | 256 VGPRs |
   |---|---|---|---|
   | Original | 37 | **124** | — |
   | ILP | — | **296** | 112 |

   Neighbouring ILP points carry 9–31. The latency-exposed time doubles at that point. ACO's
   scheduling under that register pressure leaves dependent instructions adjacent; occupancy
   hides it at full load. Wave64 shows similar bursts (209 and 200 at L=48 and 96).
   - Remedy test queued: `noilp`, `presched-only` and `nosched` profiles on L=96/160/240.

**MB-021 scheduler test of the 168-VGPR anomaly, run `mb021-sched`.**
- `register_ilp` L=96/160/240 qualified and validated under `stock-wave32-noilp`,
  `-presched-only` and `-nosched`, then timed against stock-wave32.
- Static `s_delay_alu` counts:

  | Profile | L=96 | L=160 | L=240 |
  |---|---|---|---|
  | stock | 31 | 296 | 112 |
  | noilp | 163 | 380 | 350 |
  | presched-only / nosched | 319 | 380 | 426 |

| Few waves (`low`), time vs stock | L=96 (120 VGPRs) | **L=160 (168 VGPRs)** | L=240 (256 VGPRs) |
|---|---|---|---|
| stock time | 6,878 µs | **13,300 µs** | 7,354 µs |
| no post-RA ILP scheduler | 1.148 | 1.007 | 1.279 |
| pre-RA scheduler only | 1.877 | 1.016 | 1.825 |
| no scheduling | 1.875 | 1.015 | 1.826 |

At full occupancy every profile is within 0–7% of stock.

**Weak spot, measured.**
- With few waves, ACO's post-RA scheduling is worth 1.8–1.9× at 120 and 256 VGPRs, and **nothing
  at 168 VGPRs**. There, stock code runs as slowly as unscheduled code, twice its neighbours'
  time.
- The same 168-VGPR point carries the delay-hint burst in two independently built kernels.
- No compiler profile recovers it, so a remedy must come from the source or from ACO.
- Likely mechanism, not yet shown: the register assignment at that pressure creates false
  dependencies (WAR/WAW) the post-RA pass cannot reorder (register allocation before scheduling,
  as for VOPD in the reference study).
- Next: bracket the VGPR count; vary the update order in the source; read the final ISA for
  register reuse; then an ACO patch or RA hint as the A5 remedy.

**168-VGPR mechanism read from the final ISA.** Loop block (`BB4`), stock-wave32:

| L (VGPRs) | Loop instructions | `s_delay_alu` | `v_swap_b32` | Core ALU ops |
|---|---|---|---|---|
| 96 (120) | 1,982 | 5 | 0 | 480 each of xor3 / lshr / lshl / add |
| **160 (168)** | **2,316** | **254** | **106** | the same 4 × 480 |
| 240 (256) | 2,111 | 50 | — | the same 4 × 480 |

- At 168 VGPRs the register allocator recycles each freed temporary at once: the lshr/lshl/add
  temporaries of one update land in the registers the previous update just released. It also adds
  106 register swaps.
- That turns independent chains into a write-after-read sequence the post-RA scheduler cannot
  reorder, hence the delay burst and the 2× latency-exposed time.
- 168 VGPRs is exactly the largest wave32 allocation that still keeps 9 waves per SIMD (192 would
  give 8). The allocator appears to squeeze to hold an occupancy step. At 256 VGPRs (L=240) no step
  is left to defend, and the code is clean.
- With few waves this trades ILP for occupancy the workload cannot use.
- Interpretation from the ISA and ACO's known occupancy-aware allocation; the exact ACO decision
  point is not yet traced in source. A5 remedy candidates: an ACO change or option that does not
  squeeze for occupancy when the dispatch is small, or a source shape that avoids the boundary.

**MB-022 A5 remedy resolved, run `mb022-a5r20` (20 blocks, `full`).**
- Per-block ratios against the conflicting-literal case, median and 95% block bootstrap (seed
  20261026, 2,000 resamples).
- A/A twin 0.997 [0.992, 1.002].

| Variant | With VOPD | VOPD off | Difference-in-differences (pairing share) |
|---|---|---|---|
| shared literal 257+257 (9 pairs) | **0.974 [0.972, 0.979]** | 0.995 [0.989, 1.000] | **0.979 [0.973, 0.984]** |
| 259 hoisted to SGPR (11 pairs) | **0.987 [0.980, 0.997]** | 1.001 [0.993, 1.007] | **0.988 [0.982, 0.997]** |
| 259 hoisted to VGPR (10 pairs) | 1.013 [1.005, 1.019] | 1.017 [1.009, 1.021] | 0.993 [0.981, 1.008] |

**A5 outcome.**
- The source remedy that keeps the second constant in a uniform register (SGPR) is a **measured
  improvement of ~1.3%** on this VALU-bound loop. About 1.2% of it comes from the restored pairing.
- Hoisting it into a per-lane VGPR does not pay: materializing the value costs ~1.7% even without
  VOPD, which cancels the pairing gain.
- The literal-blocked pair costs ~2.1%, the shared-literal contrast. The SGPR remedy recovers
  most of it, the VGPR remedy none.
- Exploratory: unpinned clock, one kernel family.

**168-VGPR cliff bracketed: a sawtooth at every occupancy step, run `mb021-bracket`.**
- The `register_ilp` generator now spreads non-divisor remainders over the first registers;
  every case still makes exactly 480 updates, and the earlier sources are byte-identical
  (manifest `ilp-bracket-v2`).
- Wave32 only, qualified and validated; 6 blocks.
- The aco-slack variant build ran in parallel at low priority. Durations are GPU timestamps inside
  batched submissions.

| L | VGPRs (capacity) | `s_delay_alu` | `low` time | `full` time |
|---|---|---|---|---|
| 96 | 120 (12) | 31 | 6,886 µs | 8,694 µs |
| **136** | **144 (10)** | **285** | **13,084 µs** | 8,908 µs |
| 144 | 168 (9) | 41 | 6,944 µs | 8,834 µs |
| 152 | 168 (9) | 89 | 7,204 µs | 8,475 µs |
| **160** | **168 (9)** | **296** | **13,277 µs** | 9,011 µs |
| 168 | 192 (8) | 54 | 7,188 µs | 9,057 µs |
| 176 | 192 (8) | 95 | 7,459 µs | 8,656 µs |
| **184** | **192 (8)** | **306** | **13,510 µs** | 9,744 µs |
| 240 | 256 (5) | 112 | 7,353 µs | 8,999 µs |

**Weak spot, general form.**
- Whenever the live values sit just under an allocation step (144, 168, 192 VGPRs), ACO hands the
  allocator that step's full budget and nothing more. Temporaries are recycled, post-RA scheduling
  is blocked, and latency-exposed time doubles.
- A few more live values (L=144 against 136) push the allocation up one step and **halve** the
  time. Here more register pressure is faster.
- At full occupancy the penalty shrinks to +3–12%.
- Root cause located in source: `aco_live_var_analysis.cpp` `update_vgpr_sgpr_demand` (lines
  684–705) sets `num_waves` to the maximum the demand fits and `max_reg_demand` to that wave
  count's budget, with no slack for temporaries. The pre-RA scheduler's headroom (36 VGPRs in
  wave32, `aco_scheduler.cpp:1332`) does not carry into the allocator's budget.
- A5 compiler remedy in progress: `scripts/aco-patches/slack/0001` gives up one wave when fewer
  than 16 VGPRs would be spare. Built as a separate variant
  (`scripts/build_mesa_aco_variant.sh slack`, never touching lib/mesa) and selected by profile
  `stock-wave32-slack`.

**MB-021 worst-title patterns timed, run `mb021-patterns` (2026-10-26 night).**
- Codex's frozen pixel-stage cases (manifest `…frozen-v1`, with its own qualification reports):
  the scalar-load density, load-to-wait spacing and wait-chain knobs at each title's corpus median.
- `stock-wave32@32` against `stock@64`, 6 blocks; every timed executable had the qualified digest.

| Pattern | Title | `full`: w64/w32 time | `full` cycles vs baseline (w32 / w64) | `low`: w64/w32 |
|---|---|---|---|---|
| scalar loads | Elden Ring | **0.651** [0.648, 0.654] | **2.83 / 1.60** | 1.003 |
| scalar loads | SOTTR | **0.652** [0.649, 0.655] | 2.40 / 1.34 | 1.004 |
| scalar loads | Cyberpunk 2077 | **0.642** [0.595, 0.647] | 2.72 / 1.52 | 0.998 |
| wait chain | all three | **0.730–0.732** | 3.12–3.14 / 2.11–2.12 | 1.001–1.003 |
| load-to-wait spacing | all three | 0.953–0.963 | 3.86–5.76 / 3.75–5.58 | **1.067–1.074** |

**Weak spot measured: scalar and wait work is paid per wave.**
- At full occupancy, wave32 runs the worst titles' scalar-load pattern **35% slower** than
  wave64, and dependent wait chains 27% slower.
- Scalar loads, scalar ALU and wait instructions execute once per wave. Two wave32 waves covering
  64 lanes do them twice, one wave64 once.
- RDNA3 doubled vector FP32 issue, but this scalar path is not doubled. It is exactly the property
  the uplift study found in the worst titles (scalar/descriptor-heavy, UD-016), and Elden Ring's
  higher scalar density costs most (2.83× baseline cycles in wave32).
- With few waves the wave size does not matter here, except load-to-wait spacing, where wave64
  is 7% slower.
- This is the first direct measurement of the per-wave fixed cost proposed for the replayed AC6
  frames' wave32 penalty (+9–16%; replay-scenes Phase 3). The join phase should weigh the frames'
  scalar density against it.

**A5 compiler remedy measured: aco-slack, run `mb021-slack` (2026-10-26 night).**
- Patch `scripts/aco-patches/slack/0001-aco-register-slack.patch` (SHA256 `b2014a1b…f364`) in
  `update_vgpr_sgpr_demand`: when the chosen wave count would leave fewer than 16 VGPRs spare above
  the demand, give up one wave.
- Built as `build/install_aco_slack` (BUILD.json records the commit, patch and library hashes)
  without touching `lib/mesa`; profile `stock-wave32-slack`.
- Qualified and validated on the 44-case bracket manifest. It changed the code of only 7/44
  kernels, exactly the near-boundary ones.

| L | stock VGPRs / cap / delays | slack VGPRs / cap / delays | `low`: slack/stock | `full`: slack/stock |
|---|---|---|---|---|
| 96 | 120 / 12 / 31 | identical code | 0.998 (null control) | 0.999 (null control) |
| **136** | 144 / 10 / 285 | 168 / 9 / 41 | **0.539** [0.538, 0.542] | **0.966** [0.964, 0.969] |
| 144 | 168 / 9 / 41 | identical code | 1.000 (null control) | 1.001 (null control) |
| **160** | 168 / 9 / 296 | 192 / 8 / 46 | **0.531** [0.530, 0.533] | **0.952** [0.939, 0.968] |
| 168 | 192 / 8 / 54 | identical code | 1.000 (null control) | 1.000 (null control) |
| **184** | 192 / 8 / 306 | 216 / 7 / 54 | **0.531** [0.529, 0.535] | **0.932** [0.926, 0.939] |
| 240 | 256 / 5 / 112 | identical code | 1.000 (null control) | 0.996 (null control) |

**Result.**
- Giving the allocator 16 VGPRs of slack removes the scheduling cliff: latency-exposed time is
  **1.86–1.88× faster** at every squeezed point.
- At full occupancy the patch is **3–7% faster**, although it gives up one wave of capacity. The
  scheduled code is worth more than the lost wave in these kernels.
- Untouched kernels compile identically and time identically (null controls within 0.4%).

**Not yet shown.** The effect on real game shaders: some may lose a wave where occupancy, not
scheduling, binds. Next: a static corpus census (A1-style replay) under `stock-wave32-slack` for
AC6 and Elden Ring, counting changed pipelines and capacity changes, then the Track B join on
replays.

**MB-023 (A2): the wave64 lane-mask rewrite hazard, measured (run `t2-mb-023`, 2026-10-27).**
- Kernel `src/microbench/mechanisms/kernel_execmask.comp`: per step, MASKS compare-and-select
  pairs (`c ? zw : zw*one_b`, both sides equal at run time, exact oracle).
- Static gate `s2-mb-023`:
  - wave64 (stock): ACO puts every compare result in `vcc`. When a `v_cmp` rewrites `vcc` right
    after a `v_cndmask` read it, the next `v_cndmask` waits on `s_waitcnt_depctr 0xfffd`.
  - That costs 3 waits per loop pass from MASKS = 2 on, and none at MASKS = 1, where the mask is
    never rewritten.
  - wave32 has no such wait: the selects pair into `v_dual_cndmask_b32` straight after the
    compare.

| MASKS | wave64 `depctr` | `low`: wave64 / wave32 time | `full`: wave64 / wave32 time |
|---|---|---|---|
| 1 | 0 | 1.002 [0.987, 1.009] (not separated) | 1.010 [0.967, 1.031] (not separated) |
| 2 | 3 | **1.278** [1.268, 1.282] | **1.127** [1.110, 1.156] |
| 4 | 3 | **1.525** [1.516, 1.529] | **1.105** [1.080, 1.111] |
| 8 | 3 | **1.579** [1.576, 1.583] | **1.069** [1.031, 1.119] |

A/A twins stay within 0.3% at `low` and 3% at `full`.

**Reading.**
- Without the rewrite (MASKS = 1), wave64 equals wave32 here, as on plain adds in MB-009.
- With it, the default wave64 code is 28–58% slower when latency is exposed and 7–13% slower at
  full occupancy. This is the GFX11 VALU mask-write hazard of the A2 list: an `unpredicted`
  insertion that comes from register choice (`vcc` reuse), not from the source.
- wave32 removes it (measured above). It also pairs these selects into VOPD, so at full
  occupancy part of its lead is VOPD. MB-022 found VOPD worth about 0 at few waves, so the
  `low` gap is the hazard.
- Elden Ring's fragment shaders write masks most of the three pattern titles (4.72 per 100
  instructions).

**Remedies.**
- Measured: wave32 for this pattern.
- Queued: MB-023b, `kernel_execmask_bfi.comp`. It builds the same selects from bits
  (`b - 1u` mask, `v_bfi_b32`), with no compare and no lane mask, in wave64 and wave32.
- Untried compiler option: give successive wave64 masks different SGPR pairs instead of
  reusing `vcc`.

**Descriptor reload in loops (A3), static so far (2026-10-27).**
- Found in the pattern_attack scalar kernels: `nir_opt_licm` hoists only from blocks that
  dominate the loop exit. The body of a top-tested `for` loop never does.
- So a loop-invariant descriptor `s_load_b128` runs on every pass, followed by `lgkmcnt(0)`
  before the data loads.
- Census of the 2026-10-10 n1000 isa_structure sample (same seed; script and tables in
  `data/analysis/isa_structure/loop_reload/`). Shaders with an `s_load*` inside a loop body under
  stock:

| Title | Shaders reloading in a loop (stock) |
|---|---|
| eldenring | 223 / 1,949 (11.4%) |
| sottr | 281 / 1,052 (26.7%) |
| cyberpunk2077 | 313 / 1,960 (16.0%) |
| armoredcore6 | 250 / 2,029 (12.3%) |

**Remedies under test.**
- Rotated (`do … while`) source loops: pattern_attack modes `scalar_rotated` and
  `wait_chain_rotated`.
- Patch `scripts/aco-patches/licm/0001`: hoist `ACCESS_CAN_SPECULATE` loads with their
  invariant address chain from non-dominating loop blocks, and flag RADV's uniform descriptor
  loads speculatable.

**v1 of the patch** (ALU-only address chain):
- It cut Elden Ring from 223 to 75 shaders and left the others unchanged.
- SOTTR's reloads start from a descriptor-set pointer argument read inside the loop. v2 also
  hoists source-free reorderable intrinsics, and its census is running.
- Cyberpunk's reloads index the vkd3d descriptor heap with a value that changes every pass.
  Hoisting cannot remove them, and they are a separate cost.
- v1 tables are kept as `*.stock-licm-v1.csv`. Timing of the kernels (`a3-descriptor`) and the
  A5.1 corpus census follow in round 7.

**licm v2 census** (library `6b475e65…`, same sample; shaders with an in-loop `s_load*`):

| Title | stock | licm v1 | licm v2 |
|---|---|---|---|
| eldenring | 223 | 75 | **65** |
| sottr | 281 | 281 | **19** |
| cyberpunk2077 | 313 | 312 | **196** |
| armoredcore6 | 250 | 250 | **236** |

**Reading.**
- Most of Elden Ring's and SOTTR's in-loop reloads are invariant descriptor loads that stock
  NIR could not hoist; v2 hoists 71% and 93% of the affected shaders.
- Cyberpunk and AC6 (both through vkd3d) mostly index the descriptor heap with a
  loop-varying value. They keep it, and the descriptor-heap reload is their own A3 weak spot.
- This is static. Whether the hoist pays, and what the longer SGPR live ranges cost, is
  measured next: kernels `a3-descriptor`, then the A5.1 census.

**A3 descriptor reload, timed: `a3-descriptor-r2` (2026-10-27).**
- The first run (`a3-descriptor`) died in block 3 of 6 with the 00:48 shutdown and left no
  table. Its telemetry is kept; `explore` now writes `rows.partial.csv` after every block.
- r2: 10 cases × 4 profiles plus the A/A twin × 2 geometries × 6 blocks; 2,400 rows.
- Every rotated case under licm, `baseline` and `register_ilp_96` is code-identical and within
  the twin floor (twin 1.000 [0.998, 1.007] `low`, [0.994, 1.008] `full`).
- The figures below are paired per-block ratios (median [95% block bootstrap]) from `rows.csv`.

| Case | licm/stock w32 | licm/stock w64 | rotated/plain w32 | rotated/plain w64 |
|---|---|---|---|---|
| `low` eldenring_fragment_scalar | 0.992 [0.978, 1.001] | 1.000 | **0.954** [0.938, 0.961] | **0.960** |
| `low` eldenring_compute_wait_chain | **0.971** [0.965, 0.973] | **0.969** | **0.958** [0.956, 0.961] | **0.959** |
| `low` sottr_fragment_scalar | 0.996 | 0.999 | **0.944** [0.905, 0.949] | **0.946** |
| `low` cyberpunk2077_fragment_scalar | **0.973** [0.966, 0.979] | 0.981 [0.966, 1.015] | **0.942** | **0.944** |
| `full` eldenring_fragment_scalar | 0.992 [0.987, 0.992] | 0.994 | 1.033 [1.015, 1.109] | **0.982** |
| `full` eldenring_compute_wait_chain | 0.982 | 0.987 | **0.971** | 0.974 [0.967, 1.019] |
| `full` sottr_fragment_scalar | 0.992 | 0.996 | 0.981 [0.945, 1.024] | 0.991 |
| `full` cyberpunk2077_fragment_scalar | 0.981 | **0.986** [0.981, 0.991] | **0.964** | **0.970** |

**Reading.**
- **The descriptor reload itself is cheap.** Hoisting it (licm) saves 0–3%. The scalar cache
  serves the repeated descriptor quickly, so the dependent round trip is short.
- **Rotating the loop pays 4–6% when latency is exposed and 2–4% at full occupancy, in both
  wave sizes.** The one exception is Elden Ring's scalar kernel at full occupancy in wave32,
  which is 3% slower.
- The reason is in the ISA (wait_chain, wave32): the top-tested form keeps
  `s_cmp_ge_u32 + s_cbranch_scc0` in a separate header block. ACO schedules within one block,
  so the loop test runs serialized after the body's last wait. The rotated loop is one block,
  and the scheduler moves `s_cmp` above the final `s_waitcnt`.
- **The weak spot is structural:** NIR does not rotate ordinary counted loops.
  `opt_loop_peel_initial_break` (nir_opt_loop.c) fires only with a constant loop-carried phi
  source or a foldable break.
- **Remedy under test:** patch `scripts/aco-patches/rotate/0001` also rotates loops whose
  header has at most 16 instructions and work after the break. Rotation also makes the body
  dominate the exit, so stock LICM then hoists the descriptor.
- The vkd3d descriptor-heap reload (a loop-varying index) costs at least the same dependent
  round trip. Hoisting can't remove it, but rotation still removes the serialized loop test
  around it.
- The per-wave scalar cost stands: wave64 is 30–31% faster than wave32 on these scalar
  patterns at full occupancy (stock@64 vs stock-wave32 = 0.674–0.696), and the default policy
  already uses wave64.

**Join prep: Track A weak spots in the AC6 replays (2026-10-27).**
- New owner `src/analysis/weakspot_join.py`: llvm-objdump through `provenance.stream_recorded`;
  session `20261027-084420_armoredcore6_weakspot-join`; tables in `data/analysis/weakspot_join/`.
- Scene 164204, same scene under both profiles. 6,270 stages, 300,755 recorded commands
  (draws + dispatches, never time).

| Signature (Track A source) | stock: stages / command share | stock-wave32: stages / share |
|---|---|---|
| `depctr_va_vcc`, lane-mask rewrite (MB-023) | 488 / 1.9% | **0** / 0% |
| `at_allocation_step` (MB-021 candidates) | 622 / 4.5% | 14 / 0.2% |
| `loop_pointer_loads` (A3) | 468 / 1.4% | 468 / 1.4% |
| top-tested loop test in its own block (A3) | 153 / 0.3% | 78 / 0.3% |
| any loop (backward branch) | 506 / 3.6% | 506 / 3.6% |
| `depctr_va_vdst` (VALU forwarding / transcendental waits) | **3,359 / 37.5%** | 3,348 / 36.8% |

**Reading.**
- MB-023's hazard is real in AC6's frames and wave64-only, as predicted.
- AC6's frames are loop-poor (3.6% of commands), so the A3 loop remedies have little to act on
  in this title. The join needs loop-heavy titles: the census found SOTTR at 26.7%.
- The register-step candidates move almost entirely away under wave32, because the allocation
  granule changes.
- **New lead:** `va_vdst` waits sit in stages that carry 37.5% of the recorded commands. They
  are the most common hazard wait in real frames, wave-independent, and not yet attacked in
  Track A (A2: transcendental use and VALU partial forwarding).
- **What the `va_vdst` waits are.** In the first 400 AC6 code objects, 3,569 of 3,619
  `s_waitcnt_depctr 0xfff` follow a transcendental (`v_exp/log/rcp/rsq/sqrt/sin/cos`) within 8
  instructions. That is GFX11's TransUse hazard (`aco_insert_NOPs.cpp`: a wait when
  num_trans ≤ 1 and num_valu ≤ 5 since the transcendental wrote the register).
- The wait drains every outstanding VALU, not only the transcendental. With six or more
  independent VALU ops between a transcendental and its use there is no wait. ACO's pre-RA
  scheduler does not know about the hazard.
- **Next A2 target:** a ladder of transcendental → use distances (0…6 independent VALU ops),
  wave32 and wave64, plus a remedy that interleaves independent work (source order or a
  scheduler patch).

**CORRECTION to MB-023 (2026-10-27): the wave64 gap is not the lane-mask hazard.**
- MB-023b (`t1-mb-023b`) builds the same selects from bits. Its wave64 code has **no**
  `s_waitcnt_depctr` (static `s1-mb-023b`), yet wave64/wave32 at `low` is still
  1.093 / 1.282 / 1.554 / 1.585 for MASKS 1/2/4/8. MB-023, with the waits, gave
  1.002 / 1.278 / 1.525 / 1.579.
- The gap is the same with and without the waits, so the `va_vcc` waits cost nothing
  measurable here. The wave64 penalty is the dependent-VALU-chain cost wave64 pays with few
  waves resident (MB-021: integer chains ~2× slower at constant work).
- MB-023's "28–58% from the hazard" is withdrawn. What stands: ACO inserts the waits in wave64
  only, and wave32 runs this select-heavy code 28–58% faster at low occupancy and 7–13% at
  full. At `full` MB-023b gives 1.03–1.04.
- The bit-select code is slower in absolute time in both wave sizes (2,471 vs 1,890 µs wave64,
  1,557 vs 1,197 µs wave32 at MASKS = 8). With bits, the compiler can no longer merge the masks
  (more instructions). It is not a remedy.
- **MB-023c / maskvcc (timed `t1-mb-023c`).** The code does change; an earlier line here
  claimed it was byte-identical, read from the MASKS = 8 row only.
  - Without the affinity, ACO allocates the same SGPR pair `s[6:7]` for every mask, so the
    rewrite hazard stays (`depctr` 3 → 2 at MASKS 2/4, 3 at 8).
  - Every compare and select takes the 8-byte VOP3 encoding. The larger loop makes ACO lower
    `s_set_inst_prefetch_distance` from 0x2 to 0x1.
  - Result: at `low` it is **slower**: 1.229 [1.226, 1.234] at MASKS = 1, where neither build
    has a wait, and 1.022–1.024 at 2/4. At MASKS = 8 and at `full` it is not separated
    (twin [0.997, 1.004]).
  - The VCC-plus-e32 choice is the better one, and the waits it causes are cheap. The patch and
    profile stay as a recorded negative result.
- Consequence for the join: AC6's 488 wave64 stages with `va_vcc` waits are a static
  signature, not a demonstrated cost.

**A3 remedy timed: the `rotate` patch, `a3-rotate` (2026-10-27).**
- Patch `scripts/aco-patches/rotate/0001` (nir_opt_loop.c): rotate loops whose header has at
  most 16 instructions and work after the break. Profiles `stock-rotate`, `stock-wave32-rotate`;
  qualification `a3x-*` on manifest `a3-rotated-v1` (56/56 qualified both wave sizes).
- **Static:** it changes 19 of 56 cases: every plain loop and `baseline`. In each changed loop
  the descriptor load leaves the loop (`loop_pointer_loads` 1 → 0): once rotated, the body
  dominates the exit and stock LICM hoists it. A patched plain loop is within 2 instructions
  and one wait of the source-rotated loop (the guard before the first iteration). The 37
  other cases, the source-rotated ones included, are code-identical to stock.
- **Timing:** 10 cases × 4 profiles plus the A/A twin × 2 geometries × 6 blocks; paired
  per-block ratios (median [95% block bootstrap]) from `rows.csv`. All 15 code-identical null
  controls and every twin sit at 0.998–1.003.

| Case | rotate/stock w32 | patch vs source-rotated w32 | rotate/stock w64 | patch vs source-rotated w64 |
|---|---|---|---|---|
| `low` baseline (16 FP adds) | **0.777** [0.766, 0.781] | – | **0.730** [0.717, 0.739] | – |
| `low` eldenring_fragment_scalar | **0.960** [0.957, 0.961] | 1.000 | **0.960** | 1.000 |
| `low` eldenring_compute_wait_chain | **0.958** [0.957, 0.959] | 1.001 | **0.957** | 1.001 |
| `low` sottr_fragment_scalar | **0.949** [0.943, 0.953] | 1.000 | **0.954** | 1.002 |
| `low` cyberpunk2077_fragment_scalar | **0.941** [0.939, 0.944] | 1.001 | **0.949** | 1.005 |
| `full` baseline | **0.957** [0.937, 0.981] | – | **0.960** | – |
| `full` eldenring_fragment_scalar | 1.083 [1.000, 1.089] | 1.002 | **0.985** | 1.004 |
| `full` eldenring_compute_wait_chain | **0.983** | 1.003 | **0.980** | 1.006 |
| `full` sottr_fragment_scalar | 0.987 [0.984, 1.119] | 1.003 | **0.995** | 1.005 |
| `full` cyberpunk2077_fragment_scalar | **0.983** | 1.005 | **0.982** | 1.002 |
| `register_ilp_96` (code identical), `low` · `full` | 1.001 · 1.001 | – | 1.000 · 0.996 | – |

**Reading.**
- **The compiler remedy reproduces the source remedy.** The patch gives the hand-rotated
  loop's 4–6% at low occupancy and 1–2% at full, in both wave sizes; patch vs source-rotated
  is 1.000–1.006.
- **The cost of the separate loop test is largest on short ALU loops.** `baseline` (eight
  steps of two FP adds, no memory) is 22–27% faster rotated at low occupancy. In stock,
  `s_cmp_ge_u32 + s_cbranch_scc0` sit alone in the header block, reached by an `s_branch`
  from the preheader. With one wave per SIMD nothing hides the compare→branch latency. In the
  rotated loop ACO places `s_cmp` right after the counter's `s_add`, among the VALU adds.
- **One regression, open:** wave32 Elden Ring scalar at full occupancy is +8% (interval down
  to 1.000, bimodal across blocks), the same in the source-rotated form (r2: +3%). VGPRs are
  unchanged (24). The loop differs only in `s_delay_alu` placement around the SALU address
  chain, and the reload it no longer has used to overlap that chain. Not explained; wave64
  gains 1.5% on the same case.
- Track B: AC6 has top-tested loops on 0.3% of commands, so this remedy needs loop-heavy
  titles (SOTTR) for the join. The `rotate` arms are in A5.1's census.

**A5.1 census aborted at the bite gate; A5.2 replaces it without the rotate arms (2026-10-27).**
- Run `data/results/A5.1/20261027-134343`, pilot Elden Ring, 51,569 joined stages. Bites:
  `stock-slack` vgprs differ on 9.7%, `stock-licm` latency differs on 8.3% (both pass the
  pre-set 0.5%), `stock-rotate` code_size differs on **0.06%** (fail). The runner stops at the
  first failed bite, so `stock-wave32-rotate` was not checked and no census pairs exist.
- **Reading.** The rotate patch's trigger (header ≤16 instructions, work after the break)
  matches about 31 Elden Ring stages. It fully reproduces the hand-rotated gain on the
  pattern kernels, but game loops rarely take that form. Why the A3 census's top-tested loops
  mostly fall outside it (header size, unrolling, or loops already in another shape) is open.
  The gate is kept, not lowered.
- A5.2 (`config/experiments/A5.2.toml`) is A5.1 with the rotate arms removed and everything
  else unchanged. Queued as round 13, after round 12's timing, so its 15 compile workers never
  overlap GPU timing.

**MB-024 first static run, a kernel fix, and a session registry lost (2026-10-27).**
- `s1-mb-024` / `s1-mb-024b` (session `20261025-182359_microbench_mechanisms`): 8
  `s_waitcnt_depctr 0xfff` per loop at every GAP, both orders, both wave sizes. The ISA shows
  why. The GAP FMAs formed one dependent chain, so ACO put one FMA between each `v_exp_f32`
  and its use, then waited; the rest trailed the loop as a serial tail. Source order (ORDER 1)
  made no difference, because ACO reorders anyway. NIR also merged the `zw·t` accumulations
  into adds of `t` plus one final FMA (the shared-multiplicand factoring recorded on
  2026-10-26).
- The kernel now gives each of the GAP FMAs its own chain (`u0..u5`). The timing `t1-mb-024`
  was stopped by PID after one step; no result is used from it.
- **Incident.** Stopping it truncated that session's `artifacts.json` mid-write (501,405 bytes;
  1,192 complete entries survive, about 25,000 files of MB-013…MB-024 are no longer listed).
  `session.json` (4,048 steps) and every measurement file are intact; only the per-file
  hashes recorded at creation are lost. Cause: `core.util.write_json` truncated and wrote in
  place, and `Session.save()` rewrites both files after every step. It now writes a temporary
  file and renames it (test `tests/test_util_write_json.py`). The damaged session is left
  untouched until the user decides on a repair (e.g. re-register the files with `weak`
  confidence). MB-024 moves to session `20261027-105823_microbench_mechanisms-transuse`
  (round 14: static `s3-*`, timing `t3-*`, after the A5.2 census).

**A5.2 aborted at the stock-wave32 bite; split into A5.3 and A5.4 (2026-10-27).**
- Run `data/results/A5.2/20261027-135601`: slack 9.7% and licm 8.3% pass again;
  `stock-wave32` moves subgroup size on 96.6% of Elden Ring stages against its pre-set 99%
  (calibrated on solcesto, UD1's pilot). Elden Ring's stock build already runs 3.4% of its
  stages in wave32, and no knob can move those. A5.1 would have stopped here too.
- The gate is kept. `stock-wave32` is the baseline of the forced-wave32 pairs, not a remedy,
  so the census is split by baseline: A5.3 (stock, stock-slack, stock-licm; control stock)
  and A5.4 (stock-wave32 and its two remedies; control stock-wave32). The runner does not
  bite-check a control; every remedy keeps its own bite. Queued as round 15 after round 14.

**MB-024 v2 static (`s3-mb-024*`, session `20261027-105823_microbench_mechanisms-transuse`).**
- With GAP independent FMA chains per step, the TransUse waits per loop (8 transcendentals)
  are 8/8/8 at GAP 0/1/2 and only 5–6 (wave64) or 4–5 (wave32) at GAP 6, with 48 independent
  FMAs available per loop. ACO leaves most gaps unfilled even when independent work exists.
- Writing the FMAs inside the gap (MB-024b, ORDER 1) gives the same counts, since ACO
  reorders them. Timing `t3-mb-024*` runs in round 14.

**MB-024 / MB-024b timed (`t3-mb-024*`, 2026-10-27).** Exploratory, 6 blocks; every A/A twin
0.995–1.007. "vs GAP 0" is time against the same profile with no extra work; depctr counts are
from `s3-mb-024*` (8 transcendentals per loop).

| GAP (independent FMAs per step) | 0 | 1 | 2 | 3 | 4 | 6 |
|---|---|---|---|---|---|---|
| wave32 TransUse waits, MB-024 · MB-024b | 8 · 8 | 8 · 8 | 8 · 8 | 7 · 7 | 5 · 6 | 4 · 4 |
| `low` wave32 time vs GAP 0, MB-024 | 1 | 1.021 | 1.032 | **0.971** | **0.950** | 1.046 |
| `low` wave32 time vs GAP 0, MB-024b | 1 | 1.022 | 1.032 | **0.971** | **0.964** | **0.975** |
| `low` wave64 time vs GAP 0, MB-024 · MB-024b | 1 | 1.013 · 1.010 | 1.033 · 1.025 | **0.943 · 0.935** | 0.974 · 0.962 | 1.046 · 1.011 |
| `full` wave32 time vs GAP 0 (both) | 1 | 1.08 | 1.22 | 1.46 | 1.73–1.74 | 2.27–2.32 |

**Reading.**
- **With latency exposed, the transcendental chain and its waits set the time, and up to 48
  extra FMAs per loop ride almost free.** Six independent FMAs per step cost 1–5%.
- **Where ACO happens to fill gaps, the loop gets faster even though it does more work.** At
  GAP 3–4, 24–32 extra FMAs and 1–3 fewer waits run 3–6% below GAP 0 (both wave sizes, both
  orders). An unfilled TransUse gap therefore costs more than four FMAs at one wave per SIMD.
- **ACO is not hazard-aware.** At GAP 2 it has the work but fills no gap (8/8 waits); at GAP 6
  half the waits remain. Writing the work into the gap helps only where ACO keeps that order:
  MB-024b is 7% faster than MB-024 at wave32 GAP 6 and 3% in wave64 (cross-run, each against
  its own twin), with the same wait count but different placement.
- **With many waves the waits are invisible.** At full occupancy time grows linearly with the
  FMAs (throughput-bound), as in MB-016; wave64 is 9–29% faster there (MB-009 pattern) and
  12–20% slower at `low`.
- Remedy to try next: a hazard-aware ACO scheduler (prefer an independent VALU after a
  transcendental). The ceiling here is about 5% on latency-bound transcendental chains; the
  AC6 join puts trans-then-use waits on stages with 37.5% of recorded commands, but how many of
  those run latency-bound is a Track B question.

**A5.3 census, default wave policy: ACCEPTED (run `20261027-141147`, 2026-10-27).**
- Gates: bites pass (slack 9.7%, licm 8.3%), null check moved nothing over 51,569 stages,
  coverage 99.9–100% per title and arm, join 100%. Review entry #1 (positive).
- Readout `data/analysis/a5_census/a53_pairs.{py,json}` (ACO static metrics; latency and
  inverse throughput are ACO's model, never time). "Changed" = any metric differs from stock.

| Pair, title | stages | changed | capacity on changed stages (waves −1 / 0 / −2) | ACO latency falls on | median latency change |
|---|---|---|---|---|---|
| slack, eldenring | 51,569 | 11.5% | 79% / 15% / 6% | 69% | −0.11% |
| slack, armoredcore6 | 17,491 | 9.5% | 67% / 24% / 9% | 50% | −0.004% |
| slack, cyberpunk2077 | 61,458 | **25.5%** | 87% / 2% / 11% | 74% | −0.23% |
| licm, eldenring | 51,569 | 8.3% | no change | 99% | −1.2% |
| licm, armoredcore6 | 17,491 | 1.3% | no change | 89% | −1.6% |
| licm, cyberpunk2077 | 61,458 | 11.8% | no change | 63% | −0.44% |

**Reading, against the criteria written before the run.**
- **Slack: register squeeze is not a worst-title pattern (falsified).** The control,
  Cyberpunk, has 2.2–2.7× the changed share of Elden Ring and AC6. Nearly all changed stages
  are wave64 (99.8–100%): under the default policy the patch acts on wave64 allocation steps.
- **Slack does not always cost exactly one step**, so it does more than MB-021's model: 2–24%
  of changed stages keep their capacity (the VGPR count moves within a step) and 6–11% lose
  two. VGPRs rise by a median of 12; instructions fall about 0.5%; no spill changes.
- **ACO's latency estimate barely moves** (median −0.004% to −0.23%), although it falls on
  most changed stages in Elden Ring and Cyberpunk (50% in AC6). On game code the remedy's
  value in ACO's model is close to nil and its cost is capacity. Whether that capacity binds
  is a Track B timing question. MB-021's 1.86× was a synthetic squeeze game code does not show.
- **Licm moves ACO's latency 0.4–1.6% on 1–12% of stages and never touches capacity.** In
  Cyberpunk it raises spills and scratch on 118 stages that already spilled (none newly), and
  latency rises on 17% of its changed stages. AC6 (vkd3d) is barely touched (1.3%), matching
  the loop-varying heap index the A3 census found.
- **A5.4 (forced wave32) aborted at its first bite:** `stock-wave32-slack` changes VGPRs on
  0.1% of Elden Ring stages against the pre-set 0.5% (run `20261027-142317`). Under wave32
  the slack patch practically does not touch Elden Ring. The licm wave32 arm was not reached.
  Gate kept; no further split.

**A5.5 census, licm under forced wave32: ACCEPTED (run `20261027-142803`, 2026-10-27).**
- A5.4 without its failed slack arm (definition `config/experiments/A5.5.toml`). Gates: licm
  bite 8.3%, null check moved nothing, coverage 99.9–100%, join 100%. Review entry #1.
- Readout `data/analysis/a5_census/a55_pairs.json` (same script, control `stock-wave32`):

| Title | changed | capacity | ACO latency falls on | median latency change | spills changed |
|---|---|---|---|---|---|
| eldenring | 8.3% | no change | 99.8% | −1.2% | 0 |
| armoredcore6 | 1.3% | no change | 91% | −1.5% | 0 |
| cyberpunk2077 | 11.8% | no change | 65% (rises on 21%) | −0.46% | 118 |

- **Reading.** Licm acts the same under both wave policies: same stages, same small latency
  gain, no capacity cost, and the same 118 Cyberpunk stages gain spills. With A5.3 the census
  review is complete. The slack remedy acts on wave64 stages under the default policy and
  barely at all under wave32 (A5.4's 0.1% bite); licm is cheap and small everywhere.

**MB-025 / 025b / 025c: the vkd3d descriptor-heap reload, timed (`t1-mb-025*`, session
`20261027-105823_microbench_mechanisms-transuse`, 2026-10-27).** Exploratory, 6 blocks; every
A/A twin median 0.998–1.003.
- New runner option `--heap H`: binding 2 is an array of H storage-buffer descriptors (16 B
  each), all of the zero probe. Each pass reads two words per lane through `probe[h]`, with h
  dynamically uniform and pseudo-random over the heap. Static (`s1-mb-025*`, oracle exact): in
  MB-025 every pass runs `s_load_b128` descriptor, `s_waitcnt lgkmcnt(0)`, `buffer_load`,
  `s_waitcnt vmcnt`, add, the vkd3d chain. MB-025c (index fixed for the dispatch) still reloads
  its descriptor every pass (top-tested loop, A3). MB-025b loads the next pass's descriptors
  and words at the end of the pass; its adds wait only on the previous pass's loads.

| wave32, µs per dispatch | heap 1 | 64 | 1,024 | 16,384 | 65,536 |
|---|---|---|---|---|---|
| `low` MB-025 (varying index) | 684.6 | 850.4 | 858.5 | 1,267.3 | 1,768.3 |
| `low` MB-025b (pipelined) | 537.3 | 722.6 | 733.9 | 1,141.1 | 1,637.8 |
| `low` pipelined / plain | **0.785** | **0.850** | **0.855** | **0.900** | **0.926** |
| `full` MB-025 | 179.0 | 189.5 | 197.0 | 252.7 | 253.8 |
| `full` MB-025b | 195.0 | 258.2 (twin [0.996, 1.086]) | 210.8 | 243.1 | 243.7 |
| `full` pipelined / plain | 1.089 | (noisy) | 1.070 | **0.962** | **0.960** |

MB-025c (fixed index): heap 1 683.3 / 178.8 µs, heap 65,536 809.8 / 183.0 µs (`low` / `full`).

**Reading.**
- **The varying index costs little while the touched descriptors stay in the scalar cache**:
  heap 64–1,024 (1–16 KB) is 5–6% (`low`) and 4–8% (`full`) slower than the fixed index.
- **Past the cache it dominates.** Heap 16,384 (256 KB) and 65,536 (1 MB) run 1.56–2.18× the
  fixed index at `low` and 1.38–1.39× at `full`. The words all hit (one 4 KB probe), so this is
  the descriptor fetch alone. The index here is random over the heap, so these are upper
  bounds; real heaps have more locality.
- **Source pipelining recovers 7–21% at low occupancy**, least where descriptors miss: the
  next pass's descriptor load still waits inside the pass before its `buffer_load` can issue.
  **At full occupancy it costs 7–9% on cache-resident heaps** (more instructions: 88 vs 63)
  and gains 4% on large ones. It is a latency remedy, not a throughput one.
- wave64 is 1.5–9% slower than wave32 at `low` and 0–5% at `full` on this pattern.
- **Next remedy:** prefetch the descriptor two passes ahead and its words one pass ahead, so
  neither wait sits in the pass. A compiler would need a loop pipeliner that knows descriptor
  loads; NIR/ACO have none.

**Registry repair, session `20261025-182359_microbench_mechanisms` (2026-10-27, user decision:
re-register as weak).** `data/analysis/registry_recovery/recover_mechanisms_20261025.py`
kept the truncated file as `artifacts.json.truncated-20261027` and kept the 1,192 complete
entries as `exact`. It added 20,998 unlisted files of the kinds the mechanisms owner registers
as `weak` (sha256 taken now, timestamp = file mtime), and skipped the 7,214 files session
`20261027-105823_microbench_mechanisms-transuse` lists. No file was modified after the
truncation. The session loads again (22,190 artifacts, 4,048 steps), and a session note
records the repair. Hashes of MB-013…MB-024 files are therefore post hoc, not
creation-time: they prove the files have not changed since 2026-10-27, not before.
# Suite review and compiler comparison — 2026-11-01

**DONE (recorded); static and correctness only.** The active user goal is the
microbenchmark-only battery. See [suite inventory](MICROBENCH_SUITE_INVENTORY.md)
for the existing-case map, paper sections inspected and remaining work.

Question: can an existing shader be compiled and validated across stock and
modified RADV/ACO with identical input SPIR-V? The `mechanisms` shader build
cache previously omitted the target environment and shader tool identities from
its lookup. Its owner now keys and verifies those, retaining old artifacts.
CPU regression checks target changes, tool path and contents, and metadata
tampering; this does not repair independent copies in other contexts.

Run: `tcc microbench mechanisms --session
20261101-190856_microbench_suite-compiler-check --mode static --ladder MB-023c
--label suite-mb023c-device-20261101` (via `uv run`, device access enabled).
The first sandbox attempt, label `suite-mb023c-20261101`, failed Vulkan device
enumeration because `/dev/dri` was absent and remains recorded. The retry ran
without GPU timing. Definition: `src/microbench/mechanisms/ladders.json`,
MB-023c, four MASKS values, stock, stock-maskvcc, stock-wave32, two geometries.
Summary SHA-256 `f41a4a70aa2f009ab9a01b5cde957c89889b2c6a8ef4339bf3309175e850132b`,
`data/microbench/mechanisms/static/suite-mb023c-device-20261101/summary.json`.

- **Identity/input:** 12 compilation records, one SPIR-V hash per MASKS value
  shared across all three profiles; stock and maskvcc ICD/library hashes differ.
  For MASKS=2 SPIR-V is `97e65e237ee749ff1af35de87c9e964369e44ce42c820c471a8b36c213398299`.
- **Effect/null:** stock and maskvcc at MASKS=2 emit 70 vs 69 reported
  instructions and 3 vs 2 `s_waitcnt_depctr`; output differences do not
  establish cost. A timed A/A is NOT RUN.
- **Coverage/joins:** 12/12 requested value/profile compilations and 24/24
  requested value/profile/geometry output validations completed. The static
  signature gate passed all 12. This is not cross-device coverage.
- **Correct execution/timing:** 24 normal validations passed the runner and
  Python oracles; zero-work, partial-write, corrupt-output controls were
  rejected on the reference profile only. Timing NOT RUN: E3/E4 failed the
  read-only environment check; no pinned clock proof.
- **Interpretation/replication:** same-SPIR-V static comparison supported for
  this run; no timing or generalized compiler ranking. An independent rerun and
  formal recorded research review remain outstanding.

Expected: driver variant may alter emitted mask code. Observed: changed static
counts in the MASKS=2 case; GPU time not measured. Model update: no new hardware
claim; retain MB-023 correction and do not treat wait count as a stall measurement.
Next: independently fix and qualify the other source-only shader caches.

## Suite cache qualification — 2026-11-01

**DONE (recorded): cache and artifact-identity repair, not performance.**
`pattern_attack` and `vopd_operands` separately implement target and shader
tool identity for cache keys, preserve existing artifacts, and reject cache
metadata/artifact mismatch. Their validation compares the SPIR-V and emitted
machine-code digests to the individual qualification; exploration checks each
profile's SPIR-V before sizing. Binary hashes do not identify linked libraries
or every environment influence; driver/profile identity across qualification
and validation remains a separate audit. No historical record was changed.

**Run:** session `20261101-191107_microbench_suite-cache-qualification` used
`tcc microbench vopd-operands --mode qualify|validate` for the existing
`a5-literal-remedy-v2` manifest, `stock-wave32` and `stock-wave32-novopd`,
and `tcc microbench pattern-attack --mode qualify|validate` for the existing
`ilp-bracket-v2` manifest, `stock-wave32@32`. All operations were static or
correctness only; no GPU timing. Output and full commands are in the session.

- **Identity/input:** all 13 VOPD inputs had the same SPIR-V across the two
  profiles, with separate qualification records. Final executable digests in
  validation matched their qualification. The first pattern qualification
  (`suite-cache-pattern-stock`) crossed a change to `explore.py`: 10 and 34
  records used different orchestration hashes. It is rejected as a stable
  frozen run; the repeated `suite-cache-pattern-frozen` has the same
  orchestration hash in all 44 compile and 47 validation/control records.
- **Effect/null:** VOPD base emitted 8 pairs under `stock-wave32` and 0 with
  VOPD disabled, from qualification reports. Timed A/A NOT RUN.
- **Coverage/joins:** pattern 44/44 static signatures passed. VOPD 12/13 passed
  the static gate under each profile: `sgpr_literal_o0` did not materialize its
  targeted SGPR/literal signature. It remains a failed static case.
- **Correct execution/timing:** pattern 44/44 qualified cases and VOPD 13/13
  cases per profile passed exact-output validation, with three rejected negative
  controls per validation run. Passing output alone does not rescue the failed
  signature. Confirmatory timing NOT RUN: E3/E4 remain unmet.
- **Interpretation/replication:** this establishes artifact matching and the
  specific static effect for these runs, not a speedup or general compiler
  ranking. A formal recorded research review remains outstanding.

Pattern qualification report SHA-256
`0fb131c02902ba7b3e035299e6b5a5834556049051e515aec0d89cba88e40f70`;
validation report SHA-256
`296ec2bd4e55d6a459382968c19ad5ca164ee5903724e1fe2ce1379d9dfe6764`.
CPU baseline 419 passed; after changes 429 passed. No new hardware model
claim. Next audit driver identity and RADV LLVM backend support.

## Suite driver identity and LLVM smoke probe — 2026-11-01

**DONE (recorded): two-backend functional probe; performance NOT RUN.**
The previous goal turn made progress; this increment strengthens the
`pattern_attack` and `vopd_operands` qualification records with the profile
hash, explicit compiler environment excluding the session-specific cache path,
ICD/library hashes, device/vendor IDs and driver-info string. Validation and
exploratory timed runs compare those values to the qualification as well as
SPIR-V and machine code. Reports without these fields require requalification.
These hashes do not capture every dynamically linked dependency or firmware.

**Frozen inputs and commands:** session
`20261101-191527_microbench_suite-llvm-probe` ran the `fp32-vopd` smoke case
with `tcc microbench fp32-vopd --mode compile|validate --case smoke` under
profiles `stock` and `stock-llvm`, with normal, zero-work, partial-write and
corrupt-output validation. It uses the existing independent fp32-vopd owner;
no timing was run. This is a targeted microbenchmark probe, not the
corpus-based `tcc profile audit`, which is outside the user's current scope.

- **Identity/input:** both compile and validation records use SPIR-V SHA-256
  `b1ae262324f2b9378b87d66fd8bad8515a7348824b7bb476f34502c9b9c33c5c`
  and the same driver binary. Session child environments show
  `RADV_DEBUG=nocache` vs `llvm,nocache`, with no `ACO_DEBUG` inherited.
  Both report actual subgroup size 64. Mesa pinned source recognizes `llvm`
  in `radv_instance.c:50` and `radv_use_llvm_for_stage` returns the selected
  backend in `radv_physical_device.h:280`.
- **Effect/null:** retained compiler representations name ACO IR versus LLVM
  IR. The retained assembly SHA-256 is
  `914a7f0a0314fe8f26dcbb04ab3722c61865ecfc68750474f50355c1a3a7e8b7`
  versus `266e6facb56a4e47671bebe0d76ed090e61988046e2b4889c9dae091acee9c9a`;
  within each arm compile and normal-validation assembly bytes match. Code
  sizes reported 116 vs 148 bytes. A/A timing and the generic corpus profile
  audit NOT RUN. ACO-only statistic fields from LLVM are not valid zeros.
- **Coverage/joins:** one smoke shader, two compiler profiles, two compile
  records and eight normal/control executions; this is not a suite-wide claim.
- **Correct execution/timing:** both profiles pass 3/3 normal readbacks; each
  rejects zero-work, partial-write and corrupt-output controls with return code
  3. Timing NOT RUN; prior E3/E4 clock gates remain unmet.
- **Interpretation/replication:** backend activation is supported for this
  shader by the retained IR and effective environment. No relative speed or
  general compiler ranking is established. Independent replay and formal
  research review NOT RUN.

**New identity qualification:** session
`20261101-191614_microbench_suite-driver-identity` compiled and validated the
existing `a5-literal-remedy-v2` VOPD cases (`stock-wave32`, 12/13 static,
13/13 outputs) and `ilp-bracket-v2` pattern cases (`stock-wave32@32`, 44/44
static and outputs). The VOPD SGPR/literal signature remains failed. Each
qualification's cases have one identical compiler identity; validation checked
it per result. CPU tests reject changed/missing identity and altered SPIR-V.
Pattern qualification/validation SHA-256:
`e605c0bbaee3b135e698b746b83632f8418f5541360a68f5f6ad5debc8c04981` /
`b9a2005cbc817c2bfd2dbaf08c312ff7a6613d7cef6076b9ff9dbb7eb44a8c6b`.

A full CPU test run collided with the active GPU session because two fake-card
clock tests used the real shared lease. The tests now use temporary lease paths;
this fixes the test-isolation error without changing device control. No hardware
model update is warranted. Next: implement a backend-neutral suite comparison
that accepts missing ACO-only counters, retains independent ACO/LLVM records,
and applies mechanism-specific signatures only where applicable.

## Suite backend comparison — 2026-11-01

**DONE (recorded), functional comparison only.** Added
`tcc microbench fp32-vopd --mode compare-backends --case smoke --profiles
<profile>,<profile> --label <fresh>` using this benchmark's own runner and
oracles. Per profile it retains compile, normal and three negative-control
executions, checks SPIR-V, profile hash, child environment, device, driver
files and emitted code remain consistent within that arm, and reports subgroup
differences across arms. It keeps backend-specific ACO metrics missing for LLVM
or unknown IR; the full raw driver statistics remain in each raw result. It
does not perform timing, automatically qualify other benchmark families, or
support a driver that cannot retain a text `Assembly` representation.

Session `20261101-191946_microbench_suite-backend-compare-final` ran both
`stock,stock-llvm` (label `suite-backends-final`) and
`stock-wave32,stock-wave32-novopd` (label `suite-backends-vopd-control`).
Summary artifacts and SHA-256 respectively:
`data/microbench/fp32_vopd/summaries/suite-backends-final.json`
`73127e58c56a482aa06fa3ecbf29e8c9d83625988e8dd6fa8184236585a42a17`;
`data/microbench/fp32_vopd/summaries/suite-backends-vopd-control.json`
`da2ac352b5006f2e367d263db4dfcfe0d0daf6367bdf17adf4d9481036e4fd98`.
An earlier comparison before profile hashes were added was retained under
`suite-backends-smoke`; it is not evidence for that later check.

- **Identity/input:** one frozen smoke shader and one SPIR-V hash across both
  profiles in each comparison; retained compiler/driver/environment identity
  matches all five records per arm. Actual subgroups match within each pair.
- **Effect/null:** ACO/LLVM IR and final-code digests differ at wave64; reported
  code sizes are 116 and 148 bytes, with LLVM ACO-only counters missing. Wave32
  VOPD-enabled/disabled code differs with driver VOPD count 1 vs 0. A timed A/A
  is NOT RUN; no speed inference follows from either difference.
- **Coverage/joins:** 2/2 profiles and 5/5 runs per profile for each comparison;
  one smoke shader, not the whole suite or a cross-device comparison.
- **Correct execution/timing:** each normal case has three exact readbacks; each
  arm rejects zero-work, partial-write and corrupt-output controls. Confirmatory
  timing NOT RUN because E3/E4 remain unmet.
- **Interpretation/replication:** same-SPIR-V functional comparison supported
  for these profiles and this specimen; no compiler ranking or hardware-model
  update. Independent replication and formal research review NOT RUN.

Next: extend equivalent backend-aware qualification to the mechanism families,
including same-work adverse and remedy cases, without importing a sibling
benchmark implementation.

## Mechanism ladder backend qualification — 2026-11-01

**DONE (recorded), selected static/output cases; timing NOT RUN.** Added an
independently owned `mechanisms --mode compare-backends` path. It compiles and
validates selected existing ladder values under explicit profiles, captures
driver files, profile hash, effective child environment and device identity,
compares each arm's compile and validate code, runs negative controls per
profile, and reports mechanism-signature failures without treating them as a
zero runtime effect. ACO-only statistics are null for LLVM or unknown IR.

Session `20261101-192206_microbench_suite-mechanisms-backends` ran ACO `stock`
versus `stock-llvm` without timing. It selected values from 16 ladders:
MB-013b, 014, 015, 015b, 016, 017, 018, 019, 020, 023, 023b, 024, 024b,
025, 025b and 025c. Full exact commands and each source/driver/child record
are retained in the session. The closed artifact registry SHA-256 is
`a8234bbffbf8fbefa62d1ea9b76d75208be6365ba6d61c33cbdb13b7c1c8730e`.

- **Identity/input:** per value, both profiles use identical SPIR-V and the
  same device; compile and validate match code and compiler identity per arm.
  The profiles here all happened to report equal subgroup sizes per value;
  this is recorded, not assumed by the comparator.
- **Effect/null:** ACO and LLVM retain distinct compiler IR and frequently
  differ in final code. No timed A/A or speed result is asserted.
- **Coverage/joins:** 76 value/profile rows completed across the 16 selected
  ladders; 74/76 passed their prescribed static signatures. Both MB-023b LLVM
  values, 2 and 8, lack `v_bfi`, although outputs passed. Their gate stays
  failed; another legal lowering has not been established as equivalent for
  this mechanism. Remaining ladder values are not covered by these numbers.
- **Correct execution/timing:** 76/76 normal cases passed both oracles, with
  two readbacks per case. There were 96 negative-control executions, three for
  each of two profiles in each ladder, and each was rejected by both oracles.
  These runner controls use a separate probe-free shader. The tested shaders'
  zero probe and oracle do not independently prove every memory operation ran;
  the emitted signature gate is a separate requirement. Timing NOT RUN.
- **Interpretation/replication:** these runs qualify selected synthetic
  correctness and static signatures; they do not establish performance,
  cache miss rates or a compiler ranking. Independent replication and formal
  research review remain outstanding. No hardware-model update is warranted.

Next: broaden remaining ladder values and distinguish equivalent LLVM lowering
from genuinely missing mechanisms, then implement backend comparison for the
other independently owned pattern and operand families.

## Full existing mechanism matrix — 2026-11-01

**DONE (recorded), untimed, with four failed signature cases.** Session
`20261101-192611_microbench_suite-complete-ladders` ran every declared value
of the 20 existing `mechanisms/ladders.json` ladders with `stock` and
`stock-llvm`, using `tcc microbench mechanisms --mode compare-backends`.
This covers the existing ladder definitions only, not every family or remedy
required by the broader suite goal. MB-023c used the explicitly supplied
`stock,stock-llvm` profiles; this run does not test the `maskvcc` patch.

- **Identity/input:** the [offline audit](audit_full_mechanism_suite.py)
  rechecks each retained SPIR-V file hash, record/summary driver identities,
  per-value cross-profile SPIR-V and device IDs, final assembly digest and
  signature counts. The audit output is
  `data/analysis/suite-backend-audit/20261101-full.json`, SHA-256
  `07306ff8961e948a32799585870aa829bc085d81797890a5095b51889b02ba20`;
  the closed session registry hash and each summary hash are in that output.
  The code digest uses the mechanisms owner's existing parser, not a second
  disassembler. Retained record hashes do not prove historical tool identity
  outside the explicitly captured files and environments.
- **Effect/null:** both compiler IR types are retained; this increment makes
  no universal code-difference or timing claim. Independent A/A timing NOT RUN.
- **Coverage/joins:** all 20/20 ladder definitions, 91/91 declared values,
  and 182/182 requested profile/value pairs have records. Of these, 178/182
  satisfy the existing signature. Four LLVM MB-023b cases (MASKS 1/2/4/8)
  fail because no `v_bfi` was emitted. Keep the gate failed.
- **Correct execution/timing:** all 182 normal cases passed the runner's two
  readbacks and the audit rechecked the retained final readback with the Python
  oracle. All 120 distinct per-profile negative-control executions failed as
  intended under the runner and the Python oracle. These controls use a
  separate probe-free shader. Clock-controlled timing NOT RUN.
- **Interpretation/replication:** LLVM's retained MB-023b assembly contains
  bitwise operations instead of `v_bfi`, but the shader's two selected values
  coincide at runtime, so its output oracle cannot establish distinct-input
  select equivalence. The emitted alternative is a lead, not a passed gate or
  a runtime result. The audit is a recorded cross-check, not independent GPU
  replication or formal `tcc experiment review`. No hardware-model update.

Next: build a separate bit-select benchmark with distinct observable inputs
and a truth-table oracle, qualify both compiler lowerings, then extend
cross-backend support to the pattern and operand owners.

## MB-026 — distinct-input select control, 2026-11-01

**DONE (recorded), static/output only.** Added
`src/microbench/mechanisms/kernel_select_distinct.comp` (SHA-256
`54954036faf4990d4130e82f96c704340f8fc792a8e0315c7a6b8030380af1ae`) and
ladder MB-026. Each iteration selects either `zw` or `zw + 1/2` according to
lane/step parity. A known parity-dependent correction after the loop returns
the original closed-form expected output. The largest intermediate, at the
runner's maximum iterations and input, remains below 2^24. The independent CPU
test checks both choices and shows that consistently inverting the predicate
does not pass the oracle for either lane parity.

Session `20261101-193422_microbench_suite-distinct-select` used
`tcc microbench mechanisms --mode compare-backends --ladder MB-026` with
`stock,stock-llvm` (default wave64) and `stock@32,stock-llvm@32` (required
wave32). Result paths under `data/microbench/mechanisms/backend_compare/`:
`suite-distinct-select/summary.json` SHA-256
`d340c4c1c1c2aaa72241d4ba96da53c1826bdb5a6d2cdf8c62cff0fa7ddd146e`;
`suite-distinct-select-w32/summary.json` SHA-256
`585c3d38e2b0af1d5a21b05fe8da032cdd4dc266381de45df5a91ade747568ca`.

- **Identity/input:** two source modes, same SPIR-V for each mode across
  profiles, with separately retained driver/profile and executable identity;
  compile and validation code matched within each arm.
- **Effect/null:** in the wave64 final assembly both compilers emitted eight
  `v_cndmask` instructions for conditional mode and eight `v_bfi` for bitwise
  mode. At wave32, ACO emitted eight dual conditional encodings and LLVM three
  dual plus five ordinary conditional encodings; both emitted eight `v_bfi`
  in bitwise mode. These are static instruction counts, not runtime cost.
- **Coverage/joins:** 8/8 mode/profile/wave combinations passed the broad
  signature gate. Manually checked representation is limited to those cases.
- **Correct execution/timing:** 8/8 passed two exact readbacks each; three
  probe-free negative controls were rejected per profile per comparison. A
  consistently inverted select was tested in CPU arithmetic, not injected on
  the GPU. Some balanced individual selection errors could cancel in the final
  aggregate; arbitrary float bit patterns are not covered. Timing NOT RUN.
- **Interpretation/replication:** this demonstrates `v_bfi` can be emitted by
  both compilers for this *new* distinct-input source and that these specific
  outputs pass; it does not retroactively qualify LLVM MB-023b's missing `v_bfi`
  or establish arbitrary select equivalence. No hardware-model update.

**Audit preservation:** appending MB-026 changes the live ladder definition.
The earlier 20-ladder definition and audit script were preserved under
`data/analysis/suite-backend-audit/` as `ladders-20261101.json` and
`audit_full_mechanism_suite-20261101.py`; the latter's SHA-256 matches the
original audit's recorded source hash. The active audit now reads the frozen
definition. Its repeated output is `20261101-frozen-definition.json`, SHA-256
`488c0abfb2b965cabd6e923eb7746739bbfe3151da896ceb296352feda93bb6d`;
it again reports 20 ladders, 182 rows and four failures.

Next: add an actual GPU-injected reversed-predicate control for MB-026 and
extend backend-aware comparisons to the independent pattern/operand owners.

## MB-026 GPU-injected predicate fault — 2026-11-01

**DONE (recorded), untimed.** The original MB-026 source remains unchanged
(`54954036faf4990d4130e82f96c704340f8fc792a8e0315c7a6b8030380af1ae`).
`kernel_select_distinct_inverted.comp` is a separately retained copy differing
only by XORing the select predicate with one (SHA-256
`09393d1ddc0edb5693d9463489c5028ffe9a6efcf2bf355399e4d4ac632f3aee`);
a CPU regression checks that exact one-line difference. New
`tcc microbench mechanisms --mode select-fault` compiles and runs the normal
and faulty source in both conditional and bitwise modes, refusing a fault that
does not produce an actual recorded output mismatch under both oracles.

Session `20261101-193718_microbench_suite-select-gpu-fault` ran profile slots
`stock@32,stock-llvm@32,stock@64,stock-llvm@64`, `--label suite-select-fault`.
The summary `data/microbench/mechanisms/select_fault/suite-select-fault/summary.json`
has SHA-256 `3b2c59398d5c376810f479a1a3f3076dfca8a2bfe476d67a57fcce19ac23706a`.

- **Identity/input:** normal and mutant use the same generated inputs, 64
  invocations and 64 iterations; their SPIR-V and final machine-code digests
  differ, while profile, driver, child environment, device and wave match.
  Compile/validate identities and code match inside each arm.
- **Effect/null:** this deliberately reverses the predicate; it is a fault
  control, not an optimization or performance contrast. No timing A/A ran.
- **Coverage/joins:** 8/8 combinations of source mode, compiler and required
  wave have one normal and one fault run. Input values are the existing
  integer-valued FP32 generator, not an exhaustive float bit-pattern sample.
- **Correct execution/timing:** all 8 normal variants passed two readbacks.
  Each mutant exited 3 as a recorded output mismatch: the runner checked one
  readback and found 64/64 invocations wrong, and the independent Python oracle
  rechecked that retained readback and found the same 64/64. Crashes, missing
  records and generic errors are not accepted as fault rejection. Timing NOT RUN.
- **Interpretation/replication:** the MB-026 instrument detects this injected
  inversion on the tested inputs under both backends and wave sizes. Other
  balanced, per-selection errors could still cancel in its aggregate output;
  MB-023b's four original LLVM signature failures remain failed. No hardware
  performance conclusion or model change follows.

Next: extend equivalent backend comparisons to pattern and operand owners,
and add case-specific correctness checks where aggregate outputs allow masking.

## Pattern and operand backend comparisons — 2026-11-01

**DONE (recorded), untimed.** Each independent owner now has a
`--mode compare-backends` path that separately qualifies and validates a
generated manifest under explicit profile/wave slots, records the arm reports,
and checks cross-arm SPIR-V and device identity. An added per-arm consistency
guard rejects a changed compiler identity across cases. The VOPD qualifier
checks the driver VOPD statistic against ISA only when ACO IR is present;
LLVM's ACO-only statistic is reported missing, while the VOPD count itself is
parsed from retained final assembly. An unknown or ambiguous compiler IR fails
closed. The pattern qualifier marks loop-pointer-load analysis unavailable for
LLVM, whose label format the current analyzer does not support; a rotated-loop
gate cannot pass on that missing value.

Session `20261101-193949_microbench_suite-pattern-operand-backends` ran
`pattern-attack --mode compare-backends` on the `ilp-bracket-v2` manifest and
`vopd-operands --mode compare-backends` on `a5-literal-remedy-v2`, with
`stock@32,stock-llvm@32`. After adding the per-arm identity guard, the operand
comparison was repeated in session `20261101-194223_microbench_suite-backend-final`.
No timings were run.

- **Identity/input:** 44/44 pattern cases and 13/13 operand cases had identical
  SPIR-V per case across profiles. Each arm's recorded compiler identity was
  constant across its cases; the pattern run was checked after completion,
  before the later guard was added. The repeated operand run used the guard.
  Both comparisons retain per-case qualification and validation records.
- **Effect/null:** actual parsed VOPD counts for operand baseline/equal literal/
  conflicting literal were ACO 8/9/8 and LLVM 10/10/9. ACO's statistic agreed
  with parsed ISA; LLVM's ACO-only statistic is null. No timed A/A ran.
- **Coverage/joins:** pattern 44/44 static-qualified under each backend; each
  profile validated 44/44. Operand static gates: ACO 12/13, LLVM 3/13. Both
  profiles executed and validated all 13 operand cases; a correct output does
  not turn a failed mechanism signature into a pass. The LLVM gate failures
  include pairing and literal-conflict expectations originally set for ACO;
  they are retained as failed, not interpreted as incorrect computation.
- **Correct execution/timing:** exact readbacks and three baseline negative
  controls passed per profile through each owner's independent runner/Python
  oracles. Timing NOT RUN, and no game or compiler performance ranking follows.
- **Interpretation/replication:** this covers these two existing manifests at
  wave32, not all shader inputs or stages. LLVM loop-pointer analysis is still
  unavailable. Independent timing and formal research review remain outstanding;
  no hardware model change.

Pattern summary `data/microbench/pattern_attack/backend_compare/suite-pattern-backends/summary.json`
SHA-256 `4fab1bf25982e8d7d96867b2b6179afaba718cdf095487f3619154503180748c`;
final operand summary `data/microbench/vopd_operands/backend_compare/suite-operands-backends-final/summary.json`
SHA-256 `9b95df86521c528cba2ccc29afd68f19b1c504f4ca33f48d66c756c4862c9fe0`.
Next: strengthen select observability and extend the battery with missing
memory and throughput cases; do not treat an ACO-specific signature as a
portable instruction-semantics test.

## MB-027 — lane-stride memory ladder, 2026-11-01

**DONE (recorded), static/output qualification only; performance NOT RUN.**
Added `src/microbench/mechanisms/kernel_lane_stride.comp` (SHA-256
`962ddb3c29a37205dbca19b15b5f211deedd9e5c6df26ba08eb33ba8fd79bebb`)
and ladder MB-027. It changes lane spacing across 1/2/4/8/16/32/64 vec4
elements, with a fixed 16 MiB zero-filled probe and four source-level vec2
loads per four loop steps. The logical read payload is 8 bytes per active
invocation per step; it is not a count of cache-line transactions or physical
DRAM bytes. Workgroup spacing and iteration offsets are defined in the shader;
this is not a randomized workload. CPU fixtures check bounds and uniqueness
for representative groups, iterations and all stride values.

**Source audit:** van Stigt et al., [*Isolating GPU Architectural Features Using
Parallelism-Aware Microbenchmarks*](https://research.spec.org/icpe_proceedings/2022/proceedings/p77.pdf),
§7.1 describes varying access layouts and launch parameters for bandwidth
experiments. MB-027 adapts the idea of controlled access layouts, not their
CUDA/PTX transpose or per-warp timestamp instrument. No paper code was copied.

Session `20261101-194436_microbench_suite-lane-stride` ran
`tcc microbench mechanisms --mode compare-backends --ladder MB-027 --profiles
stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-lane-stride`.
Comparison summary SHA-256
`f988fc21bad2cfb306dbd6bafcdc88ae221c60b22c2fa4df684fcd6c39c49197`.

- **Identity/input:** the same SPIR-V per stride was used across all four
  profiles, with actual wave size and driver identities retained. Validation
  used 64 invocations × 64 steps and a 16,777,216-byte VRAM probe; this is
  not an occupancy or saturation measurement.
- **Effect/null:** the seven stride variants have different source-level
  address spacing. No measured cost, transaction count or timed A/A is
  asserted. Final address-generation instructions differ across profiles.
- **Coverage/joins:** 28/28 requested stride/profile cases passed the broad
  static signature. The retained-ISA audit `audit_mb027.py` independently
  checks 28/28 have one `buffer_load_b128` and four `buffer_load_b64`
  encodings, and rechecks the last output with the Python oracle. The audit
  output `data/analysis/suite-backend-audit/20261101-mb027.json` has SHA-256
  `5610b8fa020fcbb7487d2bc5d5963604a41ab7a44480546ded8a09e64436873a`.
  Inspection of stride-64 wave32 ACO and LLVM assembly places the four b64
  loads in their loop bodies; the audit's count alone does not establish that
  placement for every case or prove dynamic execution.
- **Correct execution/timing:** all 28 cases passed two exact readbacks; the
  standard three probe-free negative controls were rejected per profile. The
  output oracle cannot detect an incorrect probe address when every probe
  element is zero. Timing NOT RUN because E3/E4 clock-control gates fail.
- **Interpretation/replication:** this qualifies the source and observed ISA
  for a controlled lane-spacing lead, not cache behavior, memory bandwidth,
  coalescing efficiency or a compiler ranking. A nonzero address-sensitive
  probe and actual controlled timing remain necessary. Formal research
  review and independent GPU replication remain outstanding; no hardware
  model update.

The previous live ladder definition was preserved as
`data/analysis/suite-backend-audit/ladders-after-mb026-20261101.json` before
adding MB-027. Next: build an independent address-sensitive memory instrument
and deliberately test incorrect addressing before using this ladder for claims.

## MB-028 — address-sensitive lane-stride control, 2026-11-01

**DONE (recorded), static/output qualification only; performance NOT RUN.**
`kernel_lane_stride_checked.comp` reads the mechanisms runner's deterministic
nonzero input at a stride-dependent index and subtracts the expected value,
adding the residual to the exact output. Strides are 1/2/4/8/16/32/64 vec4
elements; four reads occur per four source-level steps. The checked shader's
SHA-256 is `a3f723136163f121aa65341e6c1bd143ab39960dbb46fab4e5c9d23977e4e76d`.
The new `stride_low` and `stride_full` cases have 4,096 × 65,536 and 65,536 ×
4,096 invocations × steps; the ladder definition enforces power-of-two counts.
These planned geometries have not been timed or GPU-validated in this run.

This is an adaptation of the controlled memory-layout idea in van Stigt et al.,
[*Isolating GPU Architectural Features Using Parallelism-Aware Microbenchmarks*](https://research.spec.org/icpe_proceedings/2022/proceedings/p77.pdf),
§7.1, not a copy of its CUDA/PTX transpose or its timestamp instrument.

Session `20261101-195941_microbench_suite-checked-stride` ran
`tcc microbench mechanisms --mode compare-backends --ladder MB-028 --profiles
stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-checked-stride`
and `--mode address-fault` with the same profiles and label
`suite-checked-stride-fault`. The session is closed. The live ladder definition
hash was `3abadf012ecfec3040f45ed3d618ecb192dda8e823e783d94a5a975837a4bcf5`;
the previous definition is preserved in
`data/analysis/suite-backend-audit/ladders-after-mb027-20261101.json`.

- **Identity/input:** each stride used the same SPIR-V across the four slots;
  the records retain driver, compiler representation, device, subgroup and code
  identities. Validation used 64 invocations × 64 steps, for which large
  strides alias; it does not verify the proposed larger geometries on GPU.
- **Effect/null:** changing stride changes source-level address spacing; no
  measured cost or timed A/A is asserted. A wrong-address shader differing
  only by reading element zero instead of the intended index was tested at
  strides 1 and 64. Its SPIR-V and final code differ from the normal shader;
  within each arm compile and validation identities agree.
- **Coverage/joins:** all 28 stride/profile combinations passed the broad load
  signature and two exact readbacks. The signature includes the initial input
  load and alone does not establish probe dataflow. Manual inspection of the
  stride-64 wave32 ACO and LLVM assembly found one initial b128 load and four
  b64 reads in the loop body; this does not prove placement for every case.
- **Correct execution/timing:** the three standard probe-free negative controls
  failed as intended per profile. In all eight mutant/profile/stride cases,
  retained records show the expected output-mismatch return and both the C++
  and Python oracles rejected all 64 invocations; the normal control passed.
  GPU timing was NOT RUN because E3/E4 clock-control gates fail.
- **Interpretation/replication:** the input values repeat and the output sums
  residuals, so some wrong reads or balanced errors may be invisible. The
  expected-value and index arithmetic also adds work and can dominate timing;
  MB-028 is not a standalone peak-bandwidth measurement. This result does not
  establish transaction counts, cache behavior, performance or compiler ranking.
  Formal research review and independent replication remain outstanding.

Comparison summary
`data/microbench/mechanisms/backend_compare/suite-checked-stride/summary.json`
SHA-256 `da56ad047f163fef67e2c72aba1741c35309dc14ee2422fb1172598c9e4ce666`;
fault summary
`data/microbench/mechanisms/address_fault/suite-checked-stride-fault/summary.json`
SHA-256 `00637111b76de29a6852d2f93ff04eede08fdf7112d990b1320fa0e6cc8e795b`.
Next: improve per-access observability and add matched address-generation
controls before drawing conclusions from timing.

## MB-029 — per-read mismatch observability, 2026-11-01

**DONE (recorded), untimed instrument qualification.** Question: can a
per-read value-mismatch flag catch a wrong-address permutation that is invisible
to an aggregate-residual check? The [pre-run design](MB-029-DESIGN.md)
SHA-256 `33ebe9964fd40450eda0ac23b0d69f3c4d5fe3db45aa30a47c296e2564861d00`
specifies the workload, fault, expected outcomes and stopping rule. Shader
`kernel_lane_stride_observed.comp` SHA-256
`33229549bc6b071fa4d98bd6deb689f2d24fb48344575e0d4de2fee54d15b5d8`
provides separate aggregate and flagged modes. This adapts the lane-spacing
test in MB-028, whose source and prior result are unchanged.

Session `20261101-205613_microbench_suite-observed-stride` ran:

```text
tcc microbench mechanisms --session 20261101-205613_microbench_suite-observed-stride --mode address-observe --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-observed-stride-fault
tcc microbench mechanisms --session 20261101-205613_microbench_suite-observed-stride --mode compare-backends --ladder MB-029 --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-observed-stride
```

- **Identity/input — PASS for these records:** all arms used deterministic
  runner inputs, count 64, 64 iterations, and the listed actual device,
  compiler and subgroup identities. Compiler profiles compared the same SPIR-V
  for each normal stride; qualification and validation code/identity matched
  within each arm. The ladder definition SHA-256 was
  `1c51af9aee5b13863d7d771abb17698d745042daca68bf481f6c8ac5ba7556ae`.
  The prior definition was preserved as
  `data/analysis/suite-backend-audit/ladders-after-mb028-20261101.json`.
- **Effect/null — PASS for the specified fault; timing N/A:** `index ^ 1`
  permutes all 64 visited indices. Fault and normal SPIR-V and machine-code
  identities differ in both checking modes. Normal outputs passed; the
  aggregate-residual fault passed too, as predicted. A timed A/A was not run.
- **Coverage/joins — PASS for requested cases:** the normal ladder passed
  28/28 broad load signatures and 56 exact readbacks across seven strides and
  four compiler/wave slots. The 2-stride × 4-slot × 2-check × 2-fault matrix
  completed 32 validation arms. Manual inspection of normal stride-64 wave32
  ACO and LLVM ISA found four b64 loads in the loop and compare/OR operations;
  the generic load-count gate alone does not establish dataflow for every arm.
- **Correct execution/timing — PASS for the narrow checks; timing NOT RUN:**
  the aggregate faulty shader passed both exact oracles in all eight profile/
  stride combinations. In the same eight combinations, both oracles rejected
  all 64 invocations of the flagged faulty shader, while both normal modes
  passed. The normal ladder's three probe-free controls were rejected per
  profile. No GPU timing was attempted; E3/E4 clock-control gates remain unmet.
- **Interpretation/replication — limited:** this demonstrates a specific
  cancellation failure in an MB-028-style aggregate check, not a retroactive
  fault injection into the old shader. Input values repeat (e.g. elements 0
  and 15), so even per-read value checking cannot detect every wrong address;
  comparison and flag instructions add overhead. No physical traffic,
  bandwidth, performance or architectural conclusion follows. Formal research
  review and independent device replication remain outstanding; no model change.

Fault summary
`data/microbench/mechanisms/address_observe/suite-observed-stride-fault/summary.json`
SHA-256 `3c15d7fa0c4fa28a5d3dc903ae7f3729184314f7dcc33b6984f3d24670a4901f`;
backend summary
`data/microbench/mechanisms/backend_compare/suite-observed-stride/summary.json`
SHA-256 `8fb534a5ed58b0cc361eb54bdbe31e6c16321a71882f5d8d35907ab1cdc4e921`.
Next: add matched address-generation and read-reuse controls with explicit
limitations before interpreting any future memory timing.

## MB-030 — unique probe and locality ladder, 2026-11-01

**DONE (recorded), untimed qualification.** The [pre-run design](MB-030-DESIGN.md)
SHA-256 `daca429cba4fabdc78d8e9f77d491bed5637630d8936d0c1360cc02774ebc0be`
defines a 16 MiB `uvec4` probe whose word `k` equals `k ^ 0xa5a5a5a5`.
Unlike MB-029's 15-element repeating values, this mapping distinguishes every
word in the probe. An opt-in runner path initializes it through host-visible,
host-coherent device-local memory; the normal zero-fill path remains the default.
The shader checks returned words against each intended index and propagates a
mismatch flag to the exact output. Its SHA-256 is
`fedd145ab53b660d82987a66a77abb0473da098eab04e1b75039fe285cf87ced`;
the runner's is `77b38b27fe28f44430550cbad7c17d1f5882626d572ac4fbf003b6206aa57325`.
This extends MB-027's source-audited van Stigt et al. §7.1 adaptation; no
paper code or NVIDIA performance values were copied.

Session `20261101-205955_microbench_suite-indexed-probe` ran:

```text
tcc microbench mechanisms --session 20261101-205955_microbench_suite-indexed-probe --mode probe-fault --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-indexed-probe-fault
tcc microbench mechanisms --session 20261101-205955_microbench_suite-indexed-probe --mode compare-backends --ladder MB-030 --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-indexed-locality
tcc microbench mechanisms --session 20261101-205955_microbench_suite-indexed-probe --mode compare-backends --ladder MB-027 --values 1,64 --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-zero-probe-regression
```

- **Identity/input — PASS for these records:** compiler/device/subgroup and
  machine-code identities are retained; compile and validation matched within
  each arm. All four compiler/wave slots used the same SPIR-V per normal
  locality value. The ladder definition SHA-256 was
  `406bdae374563b52f052cda7c53576a2d59b1eab1cf452f96a2c4d59dce892d0`;
  the previous definition is at
  `data/analysis/suite-backend-audit/ladders-after-mb029-20261101.json`.
  On the recorded device, the unique probe used memory type 3, heap 1; the
  zero-probe regression used type 0, heap 1. Placement is thus not identical.
- **Effect/null — PASS for tested fault, N/A for timing:** the deliberate
  `index ^ 1` faulty shader differs in SPIR-V and emitted code from normal.
  Both oracles rejected all 64 lanes in 8/8 backend/wave/range combinations;
  normal controls passed. The fault exercises a particular wrong address, not
  all potential device or verification faults. Timed A/A was NOT RUN.
- **Coverage/joins — PASS for output and broad signatures; equal-load
  contrast FAIL for range 0:** 16/16 normal compiler/wave/range rows passed
  two exact readbacks and the generic load signature. With one offset
  (`RANGE_LOG2=0`), all four profile slots report two load instructions total;
  manual wave32 ACO inspection identifies one initial b128 input load and one
  b64 probe load in the loop. The source specifies four probe reads. The 4-,
  16-, and 256-offset values each report five loads per profile, and manual
  ACO inspection of the 256-offset case identifies four b64 loop probe loads.
  The broad signature counts alone do not prove all placements or dynamic
  behavior. The one-offset case is a compiler reuse/code-size contrast, not
  an equal emitted load-count locality control.
- **Correct execution/timing — PASS for tested cases; timing NOT RUN:** the
  16 normal rows passed and the three probe-free negative controls were rejected
  per profile. The changed runner's existing MB-027 zero-probe subset passed
  8/8 compiler/wave/stride rows, not the entire historical battery. Each
  qualification used 64 invocations × 64 steps; the 256-offset case does not
  exercise all offsets. E3/E4 remain unmet and no timing was attempted.
- **Interpretation/replication — limited:** uniqueness follows from the
  reversible XOR on the finite word range and the CPU model, while the actual
  GPU exercised only its visited addresses. Load elimination, checking and
  address arithmetic, overlapping addresses, initialization, memory type and
  unknown cache traffic confound any future timing. No cache-level, bandwidth,
  compiler speed or architecture conclusion is supported. Formal review and
  independent replication remain outstanding; no model change.

Fault summary SHA-256
`6f85addd71c9b8b848fe542f9b32a89a440c25b6cf1d4b24a50adac747d4b9c2` at
`data/microbench/mechanisms/probe_fault/suite-indexed-probe-fault/summary.json`;
normal summary SHA-256
`a8ec746e9edc83f47178c3f9ecb8cf145dfcd2bdeda25adce648f4031b099a94` at
`data/microbench/mechanisms/backend_compare/suite-indexed-locality/summary.json`;
zero-probe regression SHA-256
`2141132c04554120753649d3bb358c024eb8cee6bef9113637102ee4ac1161de` at
`data/microbench/mechanisms/backend_compare/suite-zero-probe-regression/summary.json`.
Next: devise equal-emitted-load locality and address-work controls, and validate
their final ISA before treating them as timing contrasts.

## MB-031 — volatile locality control, 2026-11-01

**DONE (recorded), untimed output/static qualification; the LLVM range-0
equal-load gate FAILED.** The [pre-run design](MB-031-DESIGN.md) SHA-256
`950e9379a9a00437a4bf03912126f93fd130a9fa5c0a3337f7b858372bc48b06`
defines the 16 MiB unique-probe workload, two compilers, two wave sizes and
four offset ranges. MB-031 changes only the `volatile` qualifier relative to
MB-030's source. Shader SHA-256
`fda3e87f8cfb527d23f6b498e3817877a89033d900ad655e0d807ea48cb2bb13`;
the ladder definition hash is
`0efd7c216d0709c962b8441964a6334168171244549c11537eb34c905a90d04e`,
with the prior definition preserved as
`data/analysis/suite-backend-audit/ladders-after-mb030-20261101.json`.

**Source audit:** [Khronos SPIR-V specification, Volatile decoration and
memory operand](https://registry.khronos.org/SPIR-V/specs/unified1/SPIRV.html)
describes restrictions on eliminating, duplicating or combining volatile
accesses within an invocation. The retained SPIR-V declares Logical GLSL450
memory model and decorates the probe member and variable Volatile and Coherent;
the specification separately restricts use of those decorations with the
*Vulkan memory model*, which is not the model declared by this module. Static
instruction counts alone do not establish an observable API violation.

Session `20261101-210316_microbench_suite-volatile-locality` ran:

```text
tcc microbench mechanisms --session 20261101-210316_microbench_suite-volatile-locality --mode compare-backends --ladder MB-031 --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-volatile-locality
tcc microbench mechanisms --session 20261101-210316_microbench_suite-volatile-locality --mode probe-fault-volatile --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-volatile-probe-fault
```

- **Identity/input — PASS for recorded arms:** each backend/wave slot used the
  same SPIR-V per range, with separate qualification and validation identities
  and actual subgroup size. Normal validation used 64 invocations × 256 steps,
  exercising all 256 source offsets in the largest range for each invocation.
  Fault validation used 64 × 64. This is not full-occupancy qualification.
- **Effect/null — PASS for tested fault; timed null NOT RUN:** the intentionally
  wrong `index ^ 1` SPIR-V and code differ from normal; both oracles rejected
  all 64 lanes in all eight backend/wave/endpoint combinations. No timed A/A.
- **Coverage/joins — 16/16 outputs; 14/16 broad signatures:** all 16 normal
  cases passed two readbacks. The two signature failures were LLVM range 0 at
  wave32 and wave64. Offline audit found one b128 initial input load and four
  b64 probe loads in all eight ACO cases and six LLVM cases; the two LLVM
  range-0 cases retained one b64 probe load. All retained b64 loads carried
  `glc`; volatile changes the memory-policy encoding versus the inspected
  unqualified MB-030 loads. In the two LLVM failures, the retained NIR each has
  four `coherent|volatile|readonly` SSBO loads, but retained LLVM IR has one
  matching buffer-load call and final ISA has one. An audit of instruction
  counts does not independently measure dynamic execution or cache behavior.
- **Correct execution/timing — PASS for tested readbacks; timing NOT RUN:**
  normal outputs and three probe-free negative controls passed per slot; the
  fault mismatch was independently confirmed from retained readbacks. The
  probe is constant within a dispatch, so these outputs cannot distinguish
  one read from four reads of the same address. E3/E4 clock gates remain unmet.
- **Interpretation/replication — provisional lowering lead:** the one-offset
  LLVM lowering is inconsistent with the intended four-load benchmark gate and
  deserves a synchronized changing-value discriminator and standards review;
  it is not here asserted to be a proven compiler bug. The volatile and ordinary
  memory semantics and actual traffic may differ. No performance, cache-level,
  game, or architecture conclusion follows; independent device/compiler
  replication and formal research review remain outstanding. No model change.

Backend summary SHA-256
`acf79b61c9013517cb1217f3695de8122dace2e7d6731aac26d923de29da14d1` at
`data/microbench/mechanisms/backend_compare/suite-volatile-locality/summary.json`;
fault summary SHA-256
`e0567ddda2ec57c7f362f3a0d6cd00ff8202eb98826036a8e72d5aa9b00e1e2e` at
`data/microbench/mechanisms/probe_fault_volatile/suite-volatile-probe-fault/summary.json`.
Independent offline cross-check:

```text
./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb031.py data/microbench/mechanisms/backend_compare/suite-volatile-locality/summary.json data/analysis/suite-backend-audit/20261101-mb031.json
```

Audit script SHA-256 `8c9ebc0583bddd6f3b481ddf9f80355d9ef7b35dbc1af6d104c0178fe45c8ccd`;
output SHA-256 `08e14a94568ea218a97c89cf582bf2d8520597d6376c941c0f18d0211a9b9eb4`.
Next: design a synchronized changing-value control and verify its memory-model
legality before using it to evaluate the LLVM lowering lead.

## MB-032 — dependent versus independent indexed reads, 2026-11-01

**DONE (recorded), untimed output/static qualification.** The
[pre-run design](MB-032-DESIGN.md) SHA-256
`476f238d8b816f6387af0f4323e17146ef6618cfd605439d54bc9d077ae16f31`
specifies two 64 KiB/16 MiB unique-value probes, a reconstructed-index
dependent mode and a counter-derived independent control. Four source reads
cover the same expected indices per four steps, with four useful vector
additions and per-read value checks. The probe stores a unique word derived
from its index; this is a reconstructed-index chain, not a stored linked-list
pointer array. Shader SHA-256
`3e82be7f8353c0bffba926ec117c8f6edef150ef122329e36978abf3c70b0942`.

**Source audit:** [Abdelkhalik et al., Ampere microbenchmark paper](https://arxiv.org/html/2208.11174),
§IV-B uses dependent reads to serialize a memory access chain, along with
device clock reads and NVIDIA-specific cache operators. MB-032 adapts the
dependency/control idea in Vulkan; it does not copy PTX, measure individual
load cycles, or assume NVIDIA cache operators apply to RDNA 3. Section IV's
emitted-code inspection motivates the separate ISA checks below.

Session `20261101-210657_microbench_suite-pointer-dependency` ran:

```text
tcc microbench mechanisms --session 20261101-210657_microbench_suite-pointer-dependency --mode compare-backends --ladder MB-032-small --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-pointer-small
tcc microbench mechanisms --session 20261101-210657_microbench_suite-pointer-dependency --mode compare-backends --ladder MB-032-large --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-pointer-large
tcc microbench mechanisms --session 20261101-210657_microbench_suite-pointer-dependency --mode pointer-fault --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-pointer-fault
```

- **Identity/input — PASS for recorded arms:** same SPIR-V per mode and size
  across ACO/LLVM slots, with actual subgroup and per-arm compile/validation
  identities retained. Validation used 64 invocations × 256 steps; fault tests
  used 64 × 64 with the 16 MiB probe. The ladder definition SHA-256 was
  `db74689be5b22960e81140a74eb570ad4c2480bc8d2d9ebbaceb1c6ff308937f`;
  the previous definition is preserved in
  `data/analysis/suite-backend-audit/ladders-after-mb031-20261101.json`.
- **Effect/null — PASS for tested fault; timed null NOT RUN:** the deliberate
  `index ^ 1` address fault changes SPIR-V and emitted code and was rejected
  by both oracles for all 64 lanes in all eight backend/wave/mode combinations.
  Normal controls passed. Timed A/A was not run.
- **Coverage/joins — PASS for broad static signatures and readbacks:** all
  16 size/backend/wave/mode rows passed five-load broad signatures and two
  exact readbacks. Manual inspection of small-probe wave32 ACO and large-probe
  wave32 LLVM assembly found four b32 loop loads in each mode. In both
  dependent specimens the loaded word is waited on and decoded into the next
  address. In the inspected ACO independent specimen all four loads precede
  their consumption; in the inspected LLVM independent specimen one load is
  waited on before the other three are issued. These observations are limited
  to the inspected code; generic signatures do not prove every arm's dataflow.
- **Correct execution/timing — PASS for tested outputs; timing NOT RUN:**
  probe-free zero-work, partial-write and corruption controls were rejected per
  profile. The fault test covers the large probe only. The CPU model also checks
  both sizes and all 256 reference steps, including the faulty address.
  E3/E4 clock gates remain unmet; no time or latency was measured.
- **Interpretation/replication — limited:** the source computes the same
  expected address sequence, but dependency decoding, checking instructions,
  wait placement, register allocation and code size differ across arms. Probe
  size does not establish cache residency or physical bytes. The tested sequence
  is a regular stride, not a randomized pointer permutation. No memory-cycle,
  bandwidth or hardware-topology inference is supported. Independent device
  replication and formal research review remain outstanding; no model change.

Small summary SHA-256
`5b39a7227777f585dcfa8b840c004c0a13f4efec8e27f543f9579a8c1bef7059` at
`data/microbench/mechanisms/backend_compare/suite-pointer-small/summary.json`;
large summary SHA-256
`baf29622b5359ee12e2f12cf839481eae5c1e80eb86f33104dedea00c6a39add` at
`data/microbench/mechanisms/backend_compare/suite-pointer-large/summary.json`;
fault summary SHA-256
`e3fb891f48518527006a831f9447d6fa11872dff2651c402ae62a0eda49579aa` at
`data/microbench/mechanisms/pointer_fault/suite-pointer-fault/summary.json`.
Next: add randomized valid pointer sequences and a working-set ladder, then
qualify their controls and final-code dependency before planning timing.

## MB-033 — stored permutation pointer chain, 2026-11-01

**DONE (recorded), untimed output/static qualification.** The
[pre-run design](MB-033-DESIGN.md) SHA-256
`622bf109991ef2e9849811eb3366780da780635fc204a3b31ac786de02b67b2c`
defines an opt-in `lcg` probe: element i stores next index
`(1664525*i + 1013904223) & (N-1)` and tag `i ^ 0xa5a5a5a5`. The CPU test
exhausts each 2^12, 2^16 and 2^20 cycle; the host runner self-test also checks
the 2^12 cycle. This deterministic full-cycle permutation is not a uniform
random shuffle. The shader uses the stored next index in the dependent arm
and a separately calculated reference sequence in the independent arm, with
the same four expected reads and four useful vector additions per group. Shader
SHA-256 `e7a32ffb148929375ee2e40442a793a372fb4847f84f180709d5740d5116b267`;
runner SHA-256 `85cd3ba2760cc6a313932d395aa0ace4195686f80b6ce4a46c3be9ce766692cb`.
This extends the source-audited Ampere paper §IV-B adaptation in MB-032; no
PTX, NVIDIA clock instruction or cache behavior was imported.

Session `20261101-211021_microbench_suite-permuted-pointer` ran:

```text
tcc microbench mechanisms --session 20261101-211021_microbench_suite-permuted-pointer --mode permutation-fault --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-permutation-fault
tcc microbench mechanisms --session 20261101-211021_microbench_suite-permuted-pointer --mode compare-backends --ladder MB-033-small --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-permutation-small
tcc microbench mechanisms --session 20261101-211021_microbench_suite-permuted-pointer --mode compare-backends --ladder MB-033-medium --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-permutation-medium
tcc microbench mechanisms --session 20261101-211021_microbench_suite-permuted-pointer --mode compare-backends --ladder MB-033-large --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-permutation-large
tcc microbench mechanisms --session 20261101-211021_microbench_suite-permuted-pointer --mode compare-backends --ladder MB-032-large --profiles stock@32,stock-llvm@32 --validation-iterations 256 --label suite-permutation-index-regression
tcc microbench mechanisms --session 20261101-211021_microbench_suite-permuted-pointer --mode compare-backends --ladder MB-027 --values 1 --profiles stock@32,stock-llvm@32 --label suite-permutation-zero-regression
```

- **Identity/input — PASS for recorded arms:** within each size/mode the four
  slots used the same SPIR-V, with separate matching compile/validation code,
  device, driver and subgroup identities. Normal checks used 64 invocations ×
  256 steps and probes of 64 KiB, 1 MiB and 16 MiB; this does not exhaust the
  medium or large GPU probe. Fault checks used 64 × 64 at 16 MiB. Definition
  SHA-256 `ce2918198cc5551cf35cd88c5e287f6a0f60187c51cdce8c224d96a6c000684a`;
  prior definition preserved as
  `data/analysis/suite-backend-audit/ladders-after-mb032-20261101.json`.
- **Effect/null — PASS for tested fault; timed null NOT RUN:** `index ^ 1`
  changed both SPIR-V and final code and was rejected by both oracles on all
  64 lanes in 8/8 backend/wave/mode combinations. The normal controls passed.
  A timed A/A did not run.
- **Coverage/joins — PASS for broad signatures/readbacks:** 24/24 normal
  size/backend/wave/mode rows passed the five-load signature and two exact
  readbacks each. In manually inspected large-probe wave32 ACO and LLVM ISA,
  each mode contains four loop b64 loads. In each dependent specimen, a load
  result is waited on and used to form the next address; in both independent
  specimens the loads issue in pairs before corresponding waits. This manual
  dataflow check does not establish the behavior of every other static arm.
- **Correct execution/timing — PASS for tested readbacks; timing NOT RUN:**
  three probe-free negative controls were rejected per profile in each matrix.
  After the runner change, four existing MB-032 index-probe rows and two MB-027
  zero-probe rows passed output and broad signatures. This is a selected
  regression, not a rerun of every prior result. E3/E4 still block confirmation.
- **Interpretation/replication — limited:** the source-level reference path,
  tag comparisons, compiler scheduling, register use and cache policies affect
  any future runtime. Full-cycle coverage in a CPU model does not mean 256 GPU
  steps visit the whole probe, and footprint does not identify a cache level.
  No latency, bandwidth, physical traffic or hardware-topology result follows.
  Formal review and independent replication remain outstanding; no model change.

Summary hashes: small
`8738be069281a363ab58044bc75d3a8dfa107ee39dad9bfd4493a4120bd6e3fd`,
medium `bdbb5b5a8df8f8bde5a36055ca11da434fba721096981be385769e7591e21beb`,
large `ad9f9613b09ccec6ca3c1ae9d8b3513e060476396ba756c56ee309f0a6a6c7b1`
under `data/microbench/mechanisms/backend_compare/suite-permutation-{small,medium,large}/summary.json`;
fault `107f7d389cf4534276cc1a355853b981c17888bb9f9ea435447a7b748f4fd3a1`
at `data/microbench/mechanisms/permutation_fault/suite-permutation-fault/summary.json`.
Regression summary hashes: index
`6b3233b3fc56191868a7119696f80eb3360737e51e1d70461c0d42532f2d8a12`,
zero `d7e65e424752887bb2aedbd8ae6cc8f8e3cd310a32b68bf4aec9bbc14d50e692`,
in their named `backend_compare/suite-permutation-*-regression/summary.json`
directories. Next: matched random-access and address-generation controls plus
independent traffic evidence before planning a memory-performance comparison.

## MB-034 — integer chain optimization control, 2026-11-01

**DONE (recorded), correct output but matched-work mechanism gate FAILED.**
The [pre-run design](MB-034-DESIGN.md) SHA-256
`57933af059d38209286db5e052e509d0d64a28da81b40caf26c2ff07c4ddf4c1`
specified four uint32 affine updates per four steps, either one serial chain or
four independent chains, with an affine exponentiation state check. The
source SHA-256 is
`f437bd71a612d338d22636ea78731edfe804ab4cec50d5abef4e82ab214770be`.
The design adapts the dependent/independent method from
[Abdelkhalik et al., Ampere paper](https://arxiv.org/html/2208.11174),
§IV-A and §V-A; it does not copy PTX or perform instruction-clock measurement.

Session `20261101-211422_microbench_suite-integer-chains` ran:

```text
tcc microbench mechanisms --session 20261101-211422_microbench_suite-integer-chains --mode integer-fault --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-integer-fault
tcc microbench mechanisms --session 20261101-211422_microbench_suite-integer-chains --mode compare-backends --ladder MB-034 --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-integer-chains
```

- **Identity/input — PASS for recorded arms:** compile and validation retain
  matching code and profile/device/subgroup identities, and both backends used
  the same SPIR-V per mode. Normal validation used 64 invocations × 256 steps;
  the multiplier fault used 64 × 64. The definition hash at run time was
  `892176742f62631a2e0afd11e913458bbc25dc65f113285990b9c65189863bd4`,
  preserved as `data/analysis/suite-backend-audit/ladders-after-mb034-initial-20261101.json`.
- **Effect/null — PASS for the specific fault; timed null NOT RUN:** changing
  the multiplier only in the work loop produced distinct SPIR-V and final
  code. Both oracles rejected all 64 lanes in 8/8 mode/profile combinations;
  normal controls passed. No timed A/A ran.
- **Coverage/joins — output PASS, matched-work mechanism FAIL:** all eight
  normal cases passed exact readbacks and the broad arithmetic signature, but
  that signature also counts instructions outside the work loop. An offline
  loop audit identified four integer multiply instructions in the independent
  loop and only one in the serial loop in each of the four profile slots.
  The serial loop uses the composite affine transformation; the compiler has
  not executed the requested four serial source updates as four updates.
  ACO lowers its loop update as multiply plus add; LLVM emits an integer
  multiply-add form. No equal-instruction-count contrast is established.
- **Correct execution/timing — PASS for tested outputs; timing NOT RUN:**
  both normal readbacks and the three probe-free controls per profile passed;
  fault records show output mismatches, not crashes. The affine state checker
  itself has different work in the two modes. Clock-control gates E3/E4 remain
  unmet. After the audit, `timing_blocked` was added to the live ladder and
  `explore()` rejects timing it before environment or GPU work; current
  definition SHA-256 is
  `fb40bdbd2d2796b1bda2c06a22fb47d8a0f7f6d99f29211254e255827017133c`.
  The earlier broad-signature summary is preserved and is not retroactively
  described as passing the stricter work-loop gate.
- **Interpretation/replication — limited:** this is a useful compiler
  optimization of the tested source, not evidence of an integer ALU latency or
  throughput difference. The shader cannot support the intended contrast
  without redesign and renewed final-code qualification. Formal review and
  independent replication remain outstanding; no hardware model change.

Broad summary SHA-256
`36c516068f7bb1c8602f9d9250f7fa861b9740817d4557a5575abda2877d2f03` at
`data/microbench/mechanisms/backend_compare/suite-integer-chains/summary.json`;
fault summary SHA-256
`4db3742ca778b22beca18011fd59357fd4fedb0bd0c422430b3376928d796d87` at
`data/microbench/mechanisms/integer_fault/suite-integer-fault/summary.json`.
The independent loop audit is reproducible with:

```text
./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb034.py data/microbench/mechanisms/backend_compare/suite-integer-chains/summary.json data/analysis/suite-backend-audit/20261101-mb034.json
```

Audit script SHA-256 `2d926c60dffe2dc8597bb75a1af6cd21c2e436b962c541574cc4f95666013b93`;
output SHA-256 `e9cf3e22d9be13ba863d7ecea82fbcce5c908a65e5cf69e5b6b48f2aed8a03b4`.
Next: build a non-collapsible or externally checked serial/independent integer
workload and enforce its work-loop instruction/dataflow gate before timing.

## MB-035 — host-checked nonlinear integer chains, 2026-11-01

**DONE (recorded), untimed output/static qualification.** The
[pre-run design](MB-035-DESIGN.md) SHA-256
`2a968b391d047657021fc4eb897a0f63846ff274fcc47e11e74a124db462337a`
replaces MB-034's foldable affine sequence with uint32
`(1664525*x + 1013904223) ^ (x >> 16)`. Four serial updates or four updates
on independent states occur per loop group. The shader writes four raw uint32
states; separate C++ and Python host recurrences check every output word. The
runner's explicit oracle mode and useful-update count distinguish this contract
from the original float closed form. Shader SHA-256
`601a556911f2b1bc2b25e945762889d5fd346641687acb68864a401056009197`;
runner SHA-256 `79e08bfaa6aeb274ea74a8783dc472bf37b2c4f1a15227245837e950cd75d100`;
Python oracle SHA-256 `0786988ac6bd66a7a4a32a219b52f88476d1025e7caec6cccf3ba73af84b35bc`.
The source-audited dependent/independent method from Abdelkhalik et al. §IV-A
and §V-A is discussed in MB-034. This does not import PTX or cycle estimates.

Session `20261101-211911_microbench_suite-nonlinear-integer` ran:

```text
tcc microbench mechanisms --session 20261101-211911_microbench_suite-nonlinear-integer --mode nonlinear-fault --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-nonlinear-fault
tcc microbench mechanisms --session 20261101-211911_microbench_suite-nonlinear-integer --mode compare-backends --ladder MB-035 --profiles stock@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-nonlinear-integer
tcc microbench mechanisms --session 20261101-211911_microbench_suite-nonlinear-integer --mode compare-backends --ladder MB-027 --values 1 --profiles stock@32,stock-llvm@32 --label suite-nonlinear-float-regression
```

- **Identity/input — PASS for recorded arms:** same SPIR-V per mode across
  four compiler/wave slots, with matching compile/validation code, device,
  driver and subgroup identities. Normal checks used 64 invocations × 256
  steps; fault checks used 64 × 64. The runner records `u32-serial` or
  `u32-independent`; no float comparison is used on the raw result words.
  Ladder definition SHA-256
  `8128d6a9f8930572bc69c628faf9692fd98cd143486e79f64ce7c39e60348266`;
  the previous definition was preserved at
  `data/analysis/suite-backend-audit/ladders-after-mb034-20261101.json`.
- **Effect/null — PASS for the specified fault; timed null NOT RUN:** a
  wrong shift in the work update changed SPIR-V and code and was rejected by
  both oracles for every lane in all eight compiler/wave/mode combinations.
  The normal shader passed. No timed A/A was run.
- **Coverage/joins — PASS for counts, limited dataflow inspection:** all 8/8
  normal cases passed two C++ readbacks and the final Python readback. A
  retained-assembly audit found exactly four integer multiply or multiply-add,
  four shift and four XOR instructions in each work loop. Manually inspected
  wave32 ACO and LLVM serial loops use a dependent sequence; their independent
  loops update distinct state registers. Counts alone do not prove full dataflow
  for every other arm. ACO lowers the multiply and add separately, while LLVM
  uses an integer multiply-add; register counts and code size also differ.
- **Correct execution/timing — PASS for tested cases; timing NOT RUN:**
  zero-work, partial-write and bit-corrupt-output controls ran with the correct
  integer oracle separately for each mode/profile. Selected MB-027 float-output
  regression cases passed 2/2 after the runner change, not the full history.
  Host reference calculation is O(count × iterations); its time is not a GPU
  metric. MB-035 remains explicitly timing-blocked until a work-loop gate is
  enforced by a qualified timing path; E3/E4 clock gates also remain unmet.
- **Interpretation/replication — limited:** matching these opcode counts and
  tested results does not establish equal total instruction counts, occupied
  resources, instruction latency, reciprocal throughput or a speed ranking.
  Formal review and independent device replication remain outstanding; no
  hardware model change.

Backend summary SHA-256
`fe96da3f0bfbe3b7a8b443e973a98d5e4c5b9fa91bcff72a55649be1ba970376` at
`data/microbench/mechanisms/backend_compare/suite-nonlinear-integer/summary.json`;
fault summary SHA-256
`bf79d6c617699f70c72b9dc4736815690d0cc550d7b83082163fd8084c26744c` at
`data/microbench/mechanisms/nonlinear_fault/suite-nonlinear-fault/summary.json`;
float regression summary SHA-256
`a440ea6f0c24f5d6be92c03cb3d75a48c167fabbfbcb631bbc1b95b3b76bc0c0` at
`data/microbench/mechanisms/backend_compare/suite-nonlinear-float-regression/summary.json`.
Offline opcode audit:

```text
./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb035.py data/microbench/mechanisms/backend_compare/suite-nonlinear-integer/summary.json data/analysis/suite-backend-audit/20261101-mb035.json
```

Audit script SHA-256 `08b64f62062bcd4162782fc79398b887b76b7af66596e5c2f38068d7e0508cfe`;
output SHA-256 `629bd6a16161d62e3c0b71460c76019702d13e7edc1d1d71a0f33c70caddb067`.
Next: develop corresponding checked FP32/FP16 contrasts and make work-loop
qualification enforceable before any timing path can use them.

## MB-036 — FP32 chains and repeat-aware ISA, 2026-11-01

**DONE (recorded), untimed output/static qualification.** The
[pre-run design](MB-036-DESIGN.md) SHA-256
`cba7a9056e11d6c7779684a3278e630b8f3ab5a10b075d44783369db96b74934`
specifies four source vec2 additions per loop group on either one serial or four
independent chains. The independent arm adds a final reduction; exact positive
integer sums stay within the float oracle's bound. Shader SHA-256
`e9ccd7846e11d87292f873f191dc5d74717881672a4be78c098e660ac9655224`.
This adapts the source-audited Abdelkhalik et al. dependent/independent
comparison described in MB-034; no PTX or device-clock measurement is copied.

The first session `20261101-212307_microbench_suite-fp32-chains` compared
five profile slots and two modes at 64 invocations × 256 steps. All outputs
and ten 64-step extra-add faults behaved as expected, but only 9/10 broad
signatures passed. Inspection found the failing ACO serial assembly compresses
repeated instructions into `(then repeated 1 times)`: the prior mechanisms
counter ignored this line. Its code digest also ignored repeat annotations,
so distinct repetition counts could collide. The initial summaries are
preserved: normal SHA-256
`26b659cf020f51f64dc3e253eff1f4ca9f9ddab0fc5315fcaaffb22b91091e82`;
fault SHA-256 `b0329569d15f394f0caa98dc2c5b3ccb21886b9765da572d37ea695017bf0726`.

The [follow-up design](MB-036-REPEAT-FIX.md) SHA-256
`cfd9019cd586013caa041c941dbe75eb26d0cf9e9c0bd54b1d8fdd8653f65df3`
froze a mechanisms-local repair: expand valid bounded repeat markers before
signature counts, mnemonic counts and machine-code digests, and fail closed on
malformed markers. Compressed and explicitly expanded equivalent instructions
now hash alike; a changed repeat count changes the digest. Session
`20261101-212543_microbench_suite-fp32-repeat-fix` reran:

```text
tcc microbench mechanisms --session 20261101-212543_microbench_suite-fp32-repeat-fix --mode compare-backends --ladder MB-036 --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-fp32-repeat-fixed
tcc microbench mechanisms --session 20261101-212543_microbench_suite-fp32-repeat-fix --mode fp32-chain-fault --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-fp32-repeat-fault
```

- **Identity/input — PASS for the rerun:** same SPIR-V per mode across five
  profile slots; compile and validation code and identity matched within each
  arm. Actual subgroup, effective driver environment and code hashes are
  retained. Normal validation used 64 × 256 and fault validation 64 × 64.
  The live ladder definition hash at run time was
  `ae23881acc4d1d95188350576ae3b4b7d71d94bf076291b1cc8f55bee71ad2f3`;
  the prior definition is preserved at
  `data/analysis/suite-backend-audit/ladders-after-mb035-20261101.json`.
- **Effect/null — PASS for static treatment and tested fault; timed null NOT
  RUN:** the extra-add fault changed SPIR-V and final code and both oracles
  rejected all 64 lanes in 10/10 mode/profile cases. At actual wave32, the
  recorded ACO VOPD statistic was 10 → 0 for independent and 4 → 0 for serial
  under `ACO_DEBUG=nosched-vopd`, with code digests changing; inspected loop ISA
  also shows paired adds in the baseline and separate adds in the disabled
  independent case. These are whole-executable statistics, not measured cost.
  The general corpus-based `tcc profile audit` was not run under the user's
  microbenchmark-only scope; this is a specimen-specific static effect check.
- **Coverage/joins — PASS for rerun counts, limited dataflow inspection:** all
  10 outputs and repeat-aware broad signatures passed. The separately retained
  work-loop audit counts eight scalar FP32 add operations in every case,
  expanding repeat annotations and counting both VOPD slots. Manually inspected
  wave32 ACO and LLVM serial loops use dependent accumulators and independent
  loops use separate accumulators. Counts alone do not establish dataflow for
  every other arm; the independent arm has a final reduction and may use more
  registers. The previous 9/10 broad result is not rewritten.
- **Correct execution/timing — PASS for tested output; timing NOT RUN:**
  three standard float-output negative controls failed as expected per slot;
  C++ checked two readbacks and Python checked the retained final readback per
  case. The new ladder remains timing-blocked pending an enforced work-loop
  gate and a qualified timing protocol; E3/E4 clock gates remain unmet.
- **Interpretation/replication — limited:** equal loop operation counts do not
  establish equal total work, issue rate, latency, throughput or a compiler
  speed ranking. Formal review and independent device replication remain
  outstanding; no hardware model change.

Rerun normal summary SHA-256
`6e548bb18a8a6d7e206a0c40d1a410f452fc9270c9e012ed3023da5730334d8b`;
fault summary SHA-256
`e3e609eb4c4e70591029d6e2178a9ad1deccf42e7924e909a67975326d54a886`;
work-loop audit script SHA-256
`cea41800919ff6140ab00701bd4cda888e343cc74e4a5382c0dd0a2b7f710361` and
output SHA-256 `65c8735dd8c0781c6fe77eaa92c5ccb7bb5dc94f562721647132e4e2af432eb4`.
Their paths are `data/microbench/mechanisms/backend_compare/suite-fp32-repeat-fixed/summary.json`,
`data/microbench/mechanisms/fp32_chain_fault/suite-fp32-repeat-fault/summary.json`,
`docs/findings/rdna3-behavior/audit_mb036.py` and
`data/analysis/suite-backend-audit/20261101-mb036-repeat-fixed.json`.

**Historical digest impact:** the offline audit below re-read and hash-checked
all 56 retained mechanisms backend-comparison summaries available at this
point: 87 of 474 rows across 29 summaries have a different repeat-aware
digest. No old digest group within an individual summary and subgroup size
split into multiple corrected digests. This bounded result does not rule out
cross-summary collisions, audit all historical timings, or requalify earlier
results. The previous digest was insufficient whenever it ignored a repeat.

```text
uv run python docs/findings/rdna3-behavior/audit_mechanisms_repeats.py data/microbench/mechanisms/backend_compare <fresh-output.json> data/analysis/suite-backend-audit/20261101-repeat-impact.json
```

The last argument freezes and hash-checks the original input list even if new
summaries appear. Script SHA-256 `1fdfae846eb83c08747db23ed250e6c522a156ec36d2b576a2e231d6098c9c6f`;
original and reproduced output SHA-256
`9818a8c2146e2a5cdadafc3531c9cfae033f4447ff8158ab97533f397f806524`.
The separate `pattern_attack` digest has the same omission: a CPU fixture with
one encoded instruction and the same instruction plus two repeated copies
produces equal old hashes. Its repair and independent requalification are the
next increment; do not apply the mechanisms fix implicitly to that owner.

## Pattern repeat handling — 2026-11-01

**DONE (recorded), untimed qualification.** The independently owned pattern
parser now expands bounded RADV repeated-instruction markers before machine
hashing, feature counts, loop-pointer counts and load-to-wait distances. It
rejects malformed, orphaned and excessive markers. The
[pre-run design](PATTERN-REPEATS-DESIGN.md) SHA-256
`6fea4cd6f65859fbd2a94670c39c15e63428dfbd4d0edf0d8b39101dc2a64d4a`;
updated `qualify.py` SHA-256
`eb93a23a4af9fa4cbca65067bb9b400827a597899bbf70d9a74052feb9fa6af1`.

Session `20261101-213517_microbench_pattern-repeat-fix` ran:

```text
tcc microbench pattern-attack --session 20261101-213517_microbench_pattern-repeat-fix --mode compare-backends --manifest data/microbench/pattern_attack/generated/ilp-bracket-v2/manifest.json --profiles stock@32,stock-llvm@32 --label pattern-repeat-fixed
```

- **Identity/input:** the recorded manifest hash is retained, same SPIR-V per
  case across both backends; compile and validation identities are checked by
  the owner. The session is closed.
- **Effect/null:** CPU fixtures distinguish different repeat counts and equate
  expanded/compressed representations. No timed A/A was run.
- **Coverage/joins:** both ACO and LLVM qualified and validated 44/44 cases.
  Comparing the old and new summaries by case, 35 ACO cases and zero LLVM cases
  have different reported digests and instruction counts across sessions; this
  comparison does not by itself exclude other changes between compilations.
- **Correct execution/timing:** exact outputs and the owner's three negative
  controls passed per profile. Timing NOT RUN; clock gates remain unmet.
- **Interpretation/replication:** old records and digests are preserved, not
  retroactively requalified. The CPU counterexample proves the old collision,
  not that a particular old comparison was incorrect. Formal research review
  and independent device replication remain outstanding; no model change.

New summary `data/microbench/pattern_attack/backend_compare/pattern-repeat-fixed/summary.json`
SHA-256 `1e78d55c2e8d12b0b6433e16225f956dd98080c81f63efc463293c15a29fd6cd`.
Next: extend the checked arithmetic battery to FP16 and enforce work-loop
qualification before timing.

## MB-037 — FP16 chains and enforced work-loop gate, 2026-11-01

**DONE (recorded), untimed output/static qualification.** The
[pre-run design](MB-037-DESIGN.md) SHA-256
`c83ba612a3ca272463642a44eddc8d06ed2e860821397f6f300f0bbe28da44d3`
adds `kernel_fp16_chains.comp` (SHA-256
`8aafad9f07fbb6fc32c2faab2e9371b7076632be6abe20c0a791bd57ba72b4f0`) and
promotes the offline loop checks from MB-034..036 into an enforced
`work_loop_gate` in `explore.py` (SHA-256
`ff18e286d840c46b0855548782091bb13869f6fa0a8016e0c5643d46ef062336`),
`backend_compare.py` (SHA-256
`919b29138702e0c4896a4c1a95acc576e2b15947e1038ae0aa16282f364c22e6`) and
`fp32_chain_fault.py` (SHA-256
`17da9e48d26360e82c5db8654b5c27b5452caf3a2fb86260781bf92c43766d10`).
`ladders.json` SHA-256
`c3d0259ac3a1af06887c44d142926ba32347ccb6c7689a4566d4b2cc6443c355`; prior
definition preserved at
`data/analysis/suite-backend-audit/ladders-after-mb036-20261101.json` (SHA-256
`ae23881acc4d1d95188350576ae3b4b7d71d94bf076291b1cc8f55bee71ad2f3`). Adapts
the source-audited Abdelkhalik et al. (arXiv:2208.11174, §IV-A/V-A) contrast and
AMD RDNA3 ISA packed-FP16 rules without importing PTX or cycle counts.

Session `20261101-221141_microbench_suite-fp16-chains` ran:

```text
tcc microbench mechanisms --session 20261101-221141_microbench_suite-fp16-chains --mode compare-backends --ladder MB-037 --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-fp16-chains
tcc microbench mechanisms --session 20261101-221141_microbench_suite-fp16-chains --mode fp16-chain-fault --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-fp16-fault
```

- **Identity/input — PASS for recorded arms:** same SPIR-V per mode across all
  five slots, matching compile/validation code and profile/device/subgroup
  identities, session closed. Normal validation used 64 × 256 (`max_intermediate
  = 1533 < 2048`); fault validation used 64 × 64 (`<= 653 < 2048`).
- **Effect/null — PASS for fault and static work-loop gate; timed null NOT
  RUN:** the extra-add fault (`--mode fp16-chain-fault`) changed SPIR-V and
  final code, failed `work_loop_gate` (10 vs 8 scalar FP16 loop additions), and
  was rejected by both C++ and Python oracles on all 64 lanes across 10/10
  mode/profile combinations. Because `v_pk_add_f16` is a VOP3P opcode (not
  VOPD-eligible), `stock-wave32@32` and `stock-wave32-novopd@32` emit identical
  code (`44de7f35482a...`, `VOPD = 0`) in serial mode; in independent mode,
  `stock-wave32@32` has `VOPD = 1` from pairing two preheader `v_dual_mov_b32`
  zero-initializations outside the loop.
- **Coverage/joins — PASS for work-loop counts and inspected dataflow:** all
  10/10 normal cases passed both output oracles, broad signatures (`4` in
  serial, `7` in independent), and the enforced `work_loop_gate` (`4`
  `v_pk_add_f16` instructions = `8` scalar FP16 additions in `BB4` under ACO
  and `BB0_2` under LLVM). Inspected wave32 ACO and LLVM loops update one
  accumulator sequentially with `s_delay_alu` in serial mode and four distinct
  accumulators in independent mode. Preheader FP32→FP16 packing differs by
  backend and wave size: ACO wave32 uses True16 `v_cvt_f16_f32_e32` high-half
  destinations (`0x7f021507`, `0x7f041505`) that RADV's text disassembler prints
  as `(invalid instruction)` before `; <hex>` (skipped by `_OPCODE`-gated text
  counters/digests), ACO wave64 uses `v_fma_mixlo_f16`/`v_fma_mixhi_f16`, and
  LLVM uses `v_cvt_f16_f32_e32` plus `v_perm_b32` and `v_pack_b32_f16`.
- **Correct execution/timing — PASS for tested output; timing NOT RUN:**
  three negative controls failed as expected per slot; C++ and Python oracles
  checked every normal readback. Timing remains blocked pending E3/E4 clock
  gates and a qualified timing protocol.
- **Interpretation/replication — limited:** equal loop operation counts do not
  establish equal total work (independent mode adds three `v_pk_add_f16`
  reductions outside the loop and entry/exit conversions differ across backends
  and wave sizes). Formal review and independent replication remain open.

Normal summary `data/microbench/mechanisms/backend_compare/suite-fp16-chains/summary.json`
SHA-256 `433a2e57f5e2dcd4d56ccc476aabdaa19cfef6ef244f668bb2c599086ecce2d3`;
fault summary `data/microbench/mechanisms/fp16_chain_fault/suite-fp16-fault/summary.json`
SHA-256 `d20e24b2ea8856d82c57b87a79a3592f7d04202a2502c564320156e94c00fd8a`.
Offline audit:

```text
./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb037.py data/microbench/mechanisms/backend_compare/suite-fp16-chains/summary.json data/analysis/suite-backend-audit/20261101-mb037.json
```

Audit script SHA-256 `29c4183894a02e208d609fc4c05661cb59231e64f1b44eab5316020777ee30c1`;
output SHA-256 `e74ba788eaa471ccd99083c9c0a2a3586a0b61a2118abc149c64bca71c6bd816`.
Next: add checked FMA (`fma`/`fmac`) serial versus independent chains under the
enforced work-loop gate, then target an emitted VOPD bank/parity conflict past
ACO's commutative swap.

## MB-038 and MB-039 — FP32 FMA chains and NIR NoContraction gap, 2026-11-01

**DONE (recorded), untimed output/static qualification.** The
[MB-038 design](MB-038-DESIGN.md) SHA-256
`4ef43fcba6066a0699d82dd6e9a3d610a9bc014ede438b05e64bed112a3ea278` tested
addend-accumulated `acc = fma(input_value.zw, one, acc)` (`kernel_fma_chains.comp`
SHA-256 `332e5979af21ef338b9e0ac68273cf9a43d3c5b928aac76045d5c3a42f28b643`;
prior ladder definition preserved at
`data/analysis/suite-backend-audit/ladders-after-mb037-20261101.json` SHA-256
`c3d0259ac3a1af06887c44d142926ba32347ccb6c7689a4566d4b2cc6443c355`) in session
`20261101-222145_microbench_suite-fma-chains`:

```text
tcc microbench mechanisms --session 20261101-222145_microbench_suite-fma-chains --mode compare-backends --ladder MB-038 --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-fma-chains
```

All 10/10 normal outputs passed, and all 5/5 independent (`SERIAL = 0`) cases
passed `work_loop_gate` with `8` scalar FP32 FMAs (`4 x v_dual_fmac_f32` under
`stock-wave32@32`, `8 x v_fmac_f32_e32` under the other four slots). However,
all 5/5 serial (`SERIAL = 1`) cases failed `work_loop_gate` (`fp32_fma = 2 !=
8`), and `fma-chain-fault` aborted on `suite-fma-fault_p0_m0_fault` because its
fifth FMA folded into `8` loop FMAs instead of `10`. Disassembling the SPIR-V
and retained NIR (`result.json.ir0.txt`) showed that `glslangValidator` emits
`OpDecorate ... NoContraction` only on core arithmetic instructions, not on
`OpExtInst ... Fma`, despite `precise vec2 a, b, c, d`, so Mesa's
`lib/mesa/src/compiler/nir/nir_opt_algebraic.py:240`
(`(('~ffma', a, b, ('ffma(is_used_once)', a, c, d)), ('ffma', a, ('fadd', b, c), d))`)
factors sequential addend-accumulated `ffma` updates into `v_mul_f32_e64 v1,
s0, 4.0` plus two scalar `v_fmac_f32` ops across both ACO and LLVM.

The [MB-039 design](MB-039-DESIGN.md) SHA-256
`69ce24bb931d12b325daee8b215da872bc352e96231d947f7044ee0898becbd3` places the
accumulator in the multiplicand slot (`acc = fma(acc, one, input_value.zw)` in
`kernel_fma_multiplicand.comp` SHA-256
`bc36258768b2f1a269fc8e15329b984faeb182ce379ae39e2351d0c313643b99`; prior
definition preserved at
`data/analysis/suite-backend-audit/ladders-after-mb038-20261101.json` SHA-256
`ebff3cb26ea7ca15ab814a9e1527df3f402c2675059252d9e87904151b4ac7d2`; updated
`ladders.json` SHA-256
`bcf56345242d660f3872e9d12792dc7455f5aaab674fd6fe68f2e56a1b69f77d`; updated
`fp32_chain_fault.py` SHA-256
`51365098a3e08b01ab577aa520b2a55eb2c762b69f04d5e67cca96b6548c23a7`). Session
`20261101-222830_microbench_suite-fma-mult-chains` ran:

```text
tcc microbench mechanisms --session 20261101-222830_microbench_suite-fma-mult-chains --mode compare-backends --ladder MB-039 --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --validation-iterations 256 --label suite-fma-mult-chains
tcc microbench mechanisms --session 20261101-222830_microbench_suite-fma-mult-chains --mode fma-chain-fault --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32,stock@64,stock-llvm@64 --label suite-fma-mult-fault
```

- **Identity/input — PASS for recorded arms:** same SPIR-V per mode across all
  five slots, matching compile/validation code and profile/device/subgroup
  identities, sessions closed.
- **Effect/null — PASS for `work_loop_gate` and fault control; timed null NOT
  RUN:** `work_loop_gate` rejected all 5/5 folded serial arms of MB-038 while
  passing all 5/5 independent arms (`4 x v_dual_fmac_f32` in `stock-wave32@32`,
  `8 x v_fmac_f32_e32` in `stock-wave32-novopd@32`). In MB-039, 10/10 normal
  arms passed `work_loop_gate` (`8 x v_fma_f32`) and 10/10 fault arms failed
  `work_loop_gate` (`10 != 8`) and were rejected on all 64 lanes by both C++ and
  Python oracles. Because `input_value.zw` is loop-invariant in the addend slot,
  MB-039 emits VOP3 `v_fma_f32` (`VOPD = 0` inside the loop; `stock-wave32@32`
  and `stock-wave32-novopd@32` emit identical serial code `73196e2e6c377338...`).
- **Coverage/joins — PASS for work-loop counts and inspected dataflow:** in
  MB-039, serial mode updates `(v4, v5)` (ACO) or `(v0, v1)` (LLVM) sequentially
  with `s_delay_alu instid0(VALU_DEP_2)`, while independent mode issues eight
  independent `v_fma_f32` instructions without in-loop `s_delay_alu` and adds
  three `vec2` reductions after the loop.
- **Correct execution/timing — PASS for tested output; timing NOT RUN:**
  three negative controls failed as expected per slot; C++ and Python oracles
  checked every normal readback. Timing remains blocked pending E3/E4 clock
  gates and a qualified timing protocol.
- **Interpretation/replication — limited:** MB-038 remains timing-blocked by its
  folded serial loop; MB-039 preserves equal loop FMA counts (`8 x v_fma_f32`)
  at the cost of VOP3 encoding and outside-loop reduction additions in
  independent mode. Formal review and independent replication remain open.

MB-038 summary `data/microbench/mechanisms/backend_compare/suite-fma-chains/summary.json`
SHA-256 `d4aaeb59ad67dfd8e981d2f20ed921edb4c09dd101f8d8d7b2934b56916d745c`;
MB-039 summary `data/microbench/mechanisms/backend_compare/suite-fma-mult-chains/summary.json`
SHA-256 `60751ae32c839a10cc6ea4651bf20db4e3ffed2e38669316d92f1700b8e9735f`;
MB-039 fault summary `data/microbench/mechanisms/fma_chain_fault/suite-fma-mult-fault/summary.json`
SHA-256 `6cd830af180a82932416d377dca360b9bb78a535f4f41e07abf33836c0f6273f`.
Offline audit:

```text
./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb038_mb039.py data/microbench/mechanisms/backend_compare/suite-fma-chains/summary.json data/microbench/mechanisms/backend_compare/suite-fma-mult-chains/summary.json data/analysis/suite-backend-audit/20261101-mb038-mb039.json
```

Audit script SHA-256 `0bfbcbfa5bfe16527dea559d3ce258100b2ba0687c9969058f35895ef6b44b54`;
output SHA-256 `c887509abac1628027994c1c81fba3904a3586f370d7af7b978d28ae988a3410`.
Next: design and qualify an emitted VOPD bank/parity conflict past ACO's
commutative swap in `vopd_operands`.


## VOPD bank conflict and bank-nudge remedy — 2026-11-01

Question: can an exact-output RDNA3 wave32 work loop emit eight useful
`v_add_f32` pairs that fail VOPD pairing past ACO's commutative operand swap
(`65dfb27f8f96`), and does nudging the shared step VGPR from bank 0/1 to bank 2
restore all eight `v_dual_add_f32` pairs without adding loop instructions or
changing the exact output contract? Untimed qualification only; pre-run design
[VOPD-BANK-CONFLICT-DESIGN](VOPD-BANK-CONFLICT-DESIGN.md) has SHA-256
`2f5b1a5f94e1ac35bcc02869365820462b5e81117359feb267e96af909eb2e3b`.

`src/microbench/vopd_operands/probe_bank.py` (`--mode bank-probe`, SHA-256
`21e2f9b2e9adcf78d47fc4f66d6d8026d9a5cfb631d7736a8a9a95b9bf76a0d5`) and
`src/microbench/vopd_operands/run.py` (SHA-256
`31d29844ed8b10482b96720b52b7451b3b240f59dce027a0879d0c4c7275222d`) generate,
compile, work-loop-audit and exact-validate four normal variants
(`bank0_blocked`, `bank1_blocked`, `bank2_remedy`, `shared_z_compensated`) plus
one extra-add fault variant (`bank1_fault`) across `stock-wave32@32`,
`stock-wave32-novopd@32` and `stock-llvm@32`.

```text
./build/venv/bin/pytest src/microbench/vopd_operands/tests -q
./build/venv/bin/tcc session new --game microbench --scene suite-vopd-bank-probe --note "VOPD unswappable bank conflict and bank-nudge remedy qualification; no timing"
./build/venv/bin/tcc microbench vopd-operands --session 20261101-225020_microbench_suite-vopd-bank-probe --mode bank-probe --label suite-vopd-bank-probe --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32
./build/venv/bin/tcc session close 20261101-225020_microbench_suite-vopd-bank-probe
```

- **Identity/input — PASS for recorded arms:** identical SPIR-V per variant
  across all three wave32 slots (`bank0_blocked`
  `6457368e196476b95f292a16eaa6d63fcb6aa6a9d6a7e60740d5fc6246093c66`,
  `bank1_blocked`
  `360e4e090ffee19ca1078a5e6f565677187e1e73172219492eeb29ebc1188cbf`,
  `bank2_remedy`
  `9abaeab0dde1fa8497536908abeb0720007ddc55757786a16ca1734b9e108ea3`,
  `shared_z_compensated`
  `7d0bfe3b9140d584e78f677898bfcda760d2dbcb749b8868c2add03b12cb8c80`,
  `bank1_fault`
  `d4983e5e939823003b7b3794b345aa065580c71f0e30bab4655aadc3b8f57c17`),
  matching compile/validation code digests and compiler/device identities,
  session closed.
- **Effect/null — PASS for work-loop bank gates and fault control; timed null
  NOT RUN:** in `aco_scheduler_ilp.cpp` (`are_src_banks_compatible`), two
  commutative additions `v4 = v4 + v_step` (bank 0) and `v5 = v5 + v_step`
  (bank 1) sharing `v_step` in bank `b = reg & 3` can be paired by swapping one
  operand if and only if `b` is neither `0` nor `1`. Under `stock-wave32@32`,
  `bank0_blocked` (`step_z` in `v0`, bank 0) and `bank1_blocked` (`step_z` in
  `v1`, bank 1) both emit `loop_vopd = 0`, `loop_bank_conflict = 11`, `16`
  scalar `v_add_f32` loop instructions, and byte-identical machine code to
  `stock-wave32-novopd@32` (`8bb64c3bfd2851e0...` and `301a1b751ca7814a...`,
  47 instructions, 24 VGPRs). Keeping `gid` (`v0`) and `gid << 4` (`v1`) live
  across the loop (`bank2_remedy`) nudges `step_z` into `v2` (bank 2),
  restoring all eight `v_dual_add_f32` loop pairs under `stock-wave32@32`
  (`loop_vopd = 8`, `loop_bank_conflict = 0`, `16` scalar loop additions, 42
  instructions vs 50 under `stock-wave32-novopd@32`), matching
  `shared_z_compensated` (`v6`, bank 2, `loop_vopd = 8`, 37 instructions vs 45
  under `stock-wave32-novopd@32`). Under `stock-llvm@32`, all four normal
  variants emit `loop_vopd = 0` inside `BB0_2` (`16` scalar loop additions,
  `loop_would_pair_with_swap = 8`).
- **Coverage/joins — PASS for work-loop counts and inspected banks:** all 12/12
  normal slot/variant pairs passed the 16-add work-loop gate; all 3/3
  `bank1_fault` arms failed the 16-add work-loop gate (`18 != 16`) and were
  rejected on all 65 lanes by both C++ and Python oracles.
- **Correct execution/timing — PASS for tested output; timing NOT RUN:** all
  12/12 normal slot/variant pairs passed 3 exact readbacks (`65` invocations ×
  `64` iterations) and 3 negative controls per slot. Timing remains blocked
  pending E3/E4 clock grants.
- **Interpretation/replication — limited:** preheader `step_z` setup and
  post-loop `sum.y` compensation remain confounders outside the `BB4`/`BB0_2`
  work loop; static VOPD pair counts are not a measured execution-time claim.

Summary `data/microbench/vopd_operands/bank_probe/suite-vopd-bank-probe/summary.json`
SHA-256 `fe8f43bc86b581da579878739beefffb7a43a4767a86434ef740685e23463c48`.
Offline audit:

```text
./build/venv/bin/python docs/findings/rdna3-behavior/audit_vopd_bank_probe.py data/microbench/vopd_operands/bank_probe/suite-vopd-bank-probe/summary.json data/analysis/suite-backend-audit/20261101-vopd-bank-probe.json
```

Audit script SHA-256 `b4b5c270b23f0c5f6cf6f6c06986ef5afa0b7d14fc8137f896cde3b4b314729a`;
output SHA-256 `3034be0620e2f9999a382d1bc05e8017f5bd1513b842a75f2873553ba46fd999`.
Next: audit and qualify a same-work `TransUse` / scheduler placement control in
`mechanisms`.

## MB-040 — same-work TransUse placement

**2026-11-02 · DONE (untimed qualification); timing NOT RUN.** The frozen
[design](MB-040-DESIGN.md) contrasts grouped and interleaved filler work.
The shader SHA-256 is `d645eac8589bb8094d05e8107b8e08b9d2cca88b24a6499b6f30677e9bfbc729`.
Six profile/wave slots × two orderings were compiled and output validated;
all 12/12 work loops contain eight `v_exp_f32` and 48 scalar FMA slots.
Each normal case passed two exact readbacks. The extra-step shader was
rejected in 12/12 cases by both oracles on all 64 invocations and by the
work-loop gate (nine exp and 50 FMAs). Standard wrong-output controls were
also checked by the comparison owner. [Qualification](../../../data/microbench/mechanisms/backend_compare/mb040qual02/summary.json)
SHA-256 `113daaa2028577a415d1ca89ea7e922667e240a49c78a8d21180e8cf422fe812`;
[fault controls](../../../data/microbench/mechanisms/transuse_fault/mb040fault01/summary.json)
SHA-256 `b0c51ad88d3aa8d18c37e6ecb50334325e5edfbaac281a5d5139830376c63e80`.

| Profile and actual wave | Grouped: `va_vdst=0` waits | Interleaved: `va_vdst=0` waits |
|---|---:|---:|
| ACO wave32 | 7 | 8 |
| ACO wave32, scheduler off | 8 | 8 |
| ACO wave32, forced dependency waits | 66 | 65 |
| ACO wave64 | 7 | 8 |
| RADV LLVM wave32 | 7 | 8 |
| RADV LLVM wave64 | 7 | 8 |

Counts are static work-loop encodings, not measured stalls or proof every wait
serves a transcendental hazard. In particular the forced-dependency profile
inserts broad waits. The independent filler affects a value multiplied by zero
for the tested range; its effect on scheduling is observable but it is extra
synthetic work. Equal FMA counts alone do not prove identical dependency graphs
or that the scheduler preserved the intended source placement.
[Audit](../../../data/analysis/suite-backend-audit/mb040-waits-20261102.json)
SHA-256 `fda7450dbebdf8d0e9b6a8096e5bc01f907644dd94d7893aafaa8f59ebda8edc`;
reproduce with `./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb040.py
data/microbench/mechanisms/backend_compare/mb040qual02/summary.json
data/analysis/suite-backend-audit/<fresh-output>.json`. The first audit attempt
rejected symbolic dependency-wait operands; the retained script decodes the
instruction encoding for both numeric and symbolic forms.

Gates: identity/input PASS for recorded sources, SPIR-V, profiles and drivers;
effect/null PASS for the static signatures and fault, A/A timing NOT RUN;
coverage PASS 12/12; correct execution PASS for tested outputs, timing NOT RUN
(clock grant E3/E4 missing); interpretation limited to emitted code. Session
`20261102-103143_microbench_mb040-transuse` also retains the initial sandboxed
attempt which failed Vulkan enumeration because `/dev/dri` was absent. Next:
inspect instruction dataflow and make a matched no-hazard control before any
causal timing claim.

**MB-040 dataflow review, 2026-11-02.** The retained
[audit](../../../data/analysis/suite-backend-audit/mb040-dataflow-20261102.json)
(SHA-256 `fd6cae6c827ad0e667eabce06396fac4078b04eaaf761d54c4e165d550c0797e`)
traces each of eight exp destinations to its first subsequent vector read in
the same work-loop block. It checks the original assembly and code hashes,
expands repeat markers, counts a VOPD encoding once, and refuses an overwrite
or missing consumer. Reproduce with `./build/venv/bin/python
docs/findings/rdna3-behavior/audit_mb040_dataflow.py
data/microbench/mechanisms/backend_compare/mb040qual02/summary.json
data/analysis/suite-backend-audit/<fresh-output>.json`. Script SHA-256
`4556d1d394a2c392425b33456688bb27b9ef06432db84d2b08d41e5f878fc054`.

| Profile | Grouped: vector instructions before first read (eight exp results) | Interleaved: same |
|---|---|---|
| ACO stock wave32 and wave64 | 0,0,0,0,0,0,0,8 | 0,0,0,0,0,0,0,0 |
| ACO wave32 scheduler off | 0,0,0,0,0,0,0,0 | 0,0,0,0,0,0,0,0 |
| ACO wave32 forced waits | 0,0,0,0,0,0,0,8 | 0,0,0,0,0,0,0,0 |
| RADV LLVM wave32 and wave64 | 0,0,0,0,0,0,0,8 | 4,4,4,4,4,4,4,4 |

In stock ACO, interleaved source filler appears before each exp in final ISA,
not between exp and its first read. The last grouped exp has eight intervening
vector instructions and no intervening dependency wait in stock ACO/LLVM;
forced waits insert nine waits over that interval. LLVM interleaving leaves
four vector instructions but still has a dependency wait on each path. LLVM's
first vector consumer is often the next `v_mul_f32`, whereas ACO's is the
output FMA. Therefore these profiles do not form a clean matched no-hazard
contrast; final ISA alone does not identify which compiler pass moved the work.
These are static traces, not elapsed cycles or proof that any wait stalls.
The audit's overwrite and VOPD counting behavior is CPU-tested. Next candidate
and failure conditions are frozen in [MB-041](MB-041-DESIGN.md).

## MB-041 — longer same-count TransUse spacing

**2026-11-02 · DONE (untimed qualification); matched timing contrast NOT RUN.**
[Design](MB-041-DESIGN.md) and shader
`src/microbench/mechanisms/kernel_transuse_gap.comp` SHA-256
`e4aea686244be6b366b81f9b03d0b24db4d6a73f05622a14fc6fa2ad5ed5695c` were
frozen before the six-profile × two-order run. All 12/12 loops retained eight
exp and 80 scalar FMA slots and passed two exact readbacks per case. All 12
extra-step faults were rejected by the loop gate (nine exp, 82 FMA) and both
output oracles on 64/64 invocations. [Qualification](../../../data/microbench/mechanisms/backend_compare/mb041qual01/summary.json)
SHA-256 `8b0224c65cd842395f15c9b934c7f5bee6d376751c3e5e5be3b956c2817520f5`;
[fault report](../../../data/microbench/mechanisms/transuse_gap_fault/mb041fault01/summary.json)
SHA-256 `a927dcafe6d3f8360166011bab3c3186a27fbccdbbaf002d9dae5504f355ee62`.
Session `20261102-103924_microbench_mb041-spacing` is closed.

The recorded entry points were `tcc microbench mechanisms --session
20261102-103924_microbench_mb041-spacing --mode compare-backends --ladder MB-041
--label mb041qual01 --profiles stock-wave32@32,stock-wave32-nosched@32,stock-wave32-forcedeps@32,stock@64,stock-llvm@32,stock-llvm@64
--values 0,1 --validation-iterations 64` and the same profile list with
`--mode transuse-gap-fault --label mb041fault01`.

| Profile | Grouped: eight exp-to-first-read vector distances | Interleaved: distances | Frozen all-path classification |
|---|---|---|---|
| ACO stock wave32/wave64 | 0,0,0,0,0,0,0,8 | 0,0,0,0,0,0,0,0 | Interleaved close/wait; no long/no-wait case |
| ACO wave32 scheduler off | 0,0,0,0,0,0,0,0 | 0,0,0,0,0,0,0,0 | Both close/wait |
| ACO wave32 forced waits | 0,0,0,0,0,0,0,8 | 0,0,0,0,0,0,0,0 | Interleaved close/wait; no long/no-wait case |
| RADV LLVM wave32/wave64 | 0,0,0,0,0,0,0,8 | 8,8,8,8,8,8,8,8 | Interleaved long/no-wait; grouped fails all-close criterion |

Distances count encoded vector instructions, not cycles. LLVM's eight
interleaved intervals have no intervening dependency wait; its grouped final
interval has no wait, while the other seven have one. Thus no tested profile
offers both frozen all-path controls. Filler is masked from final output and
is synthetic work; code scheduling, dependencies and registers differ. Static
counts do not establish a hardware stall or speedup.
[Dataflow audit](../../../data/analysis/suite-backend-audit/mb041-dataflow-20261102.json)
SHA-256 `ade6546b7836f1221fe4dbcdbda8a1ae8f6b99d0cc106bc653b2ef7d825b334e`;
script `docs/findings/rdna3-behavior/audit_mb041_dataflow.py` SHA-256
`893f77eddede3ecaa924ba6e1e0257cf4d22d01e1a95020298624d0815932b00`.
Reproduce with `./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb041_dataflow.py
data/microbench/mechanisms/backend_compare/mb041qual01/summary.json
data/analysis/suite-backend-audit/<fresh-output>.json`.

Gates: identity/input PASS; effect/null PASS for emitted work and injected
fault, timing A/A NOT RUN; coverage PASS 12/12; execution PASS for tested
outputs, timing NOT RUN (E3/E4); interpretation limited to the recorded ISA,
and the matched all-close versus all-long comparison FAILS its static gate.
Next: make the grouped filler depend on the final transcendental result to
discourage its movement before the final consumer; retain the same FMA count
and explicitly assess the changed filler dataflow.

## MB-042 — post-consumer marker for TransUse spacing

**2026-11-02 · DONE (static and output qualification); timing NOT RUN.**
The [pre-run design](MB-042-DESIGN.md) SHA-256
`c837e97b96345bd45e551999022924a9f7f38d3540a050a72d5f6b790987e084`
freezes an added marker (`sum.x * zero`) in both orders, with grouped filler
dependent on the marker and interleaved filler dependent on `x`. Both values
are zero under the enforced iteration bound, so the output and filler values
match there; their dependency graphs differ deliberately. The shader SHA-256 is
`8351c4897fcbf9133abb8a39ce077c593384cc71f171d60f39ed9241f3f0e8dc`.

Six profile/wave slots × two orders compiled, passed actual-wave and work-loop
gates (eight exp and 80 scalar FMA slots), and passed two exact readbacks per
case. All 12 extra-step faults were rejected by the gate (nine exp/82 FMAs)
and both oracles on all 64 invocations. [Qualification](../../../data/microbench/mechanisms/backend_compare/mb042qual01/summary.json)
SHA-256 `a58c7ecdd57622710262fc69e50229b34e5effc302083635b7684772218c4934`;
[fault controls](../../../data/microbench/mechanisms/transuse_marker_fault/mb042fault01/summary.json)
SHA-256 `887b405d3667fd0153779d2c01fd3cb34aeb22ab2fd9400736902636c4c54f1c`.
Session `20261102-104317_microbench_mb042-marker` is closed.

| Profile | Grouped: vector instructions before each first exp read | Interleaved: same | Classification |
|---|---|---|---|
| ACO stock wave32/wave64 | 0,0,0,0,0,0,0,0 | 0,0,0,0,0,0,0,0 | both close/wait |
| ACO wave32 scheduler off | 0,0,0,0,0,0,0,0 | 0,0,0,0,0,0,0,0 | both close/wait |
| ACO wave32 forced waits | 0,0,0,0,0,0,0,0 | 0,0,0,0,0,0,0,0 | both close/wait; broad forced waits |
| RADV LLVM wave32 | 0,0,0,0,0,4,4,2 | 0,9,8,9,8,8,8,8 | grouped close/wait; interleaved first path fails long/no-wait |
| RADV LLVM wave64 | 0,0,0,0,0,4,4,2 | 8,8,8,8,8,8,8,8 | **grouped close/wait; interleaved long/no-wait** |

The LLVM wave64 output-buffer SHA-256 is identical for both validated orders
(`59a55c92c6f976b993715ba6600df834ded1470e238dc8860fc721a532988de0`).
The same profile and actual wave thus give a static all-close/all-long
candidate. This does not isolate wait cost: grouped/interleaved have 28/24
VGPRs and 1,116/1,036 code bytes; both report zero VGPR spills and scratch,
and their filler dependencies and final scheduling differ. LLVM's unavailable
instruction/model counters remain missing. A count of intermediate instructions
is not an elapsed-time measurement. The synthetic filler is masked from output.

An independent work-loop mnemonic census found that the LLVM wave64 grouped
and interleaved loops each have eight `v_exp_f32`, 80 `v_fma_f32` and nine
`v_mul_f32` encodings. They differ in `s_waitcnt_depctr` (8/0) and
`s_delay_alu` (37/25). These are static encodings, not wait or delay cycles;
different operands and dependencies remain. [Loop census](../../../data/analysis/suite-backend-audit/mb042-loopcounts-20261102.json)
SHA-256 `a08e2269fa6c3e8f430e457c228cb2accf343043ca235de352cd104833f78205`,
script SHA-256 `ea7b4f9f86a36f6c60a4b378c2e6af64427bd1ccb51d905bbec304d1856ccba7`.
Reproduce using `./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb042_loopcounts.py
data/microbench/mechanisms/backend_compare/mb042qual01/summary.json
data/analysis/suite-backend-audit/<fresh-output>.json`.

The [dataflow audit](../../../data/analysis/suite-backend-audit/mb042-dataflow-20261102.json)
SHA-256 `1333643c8e5c9d7dfa3990f79e4a1c7ef4ab123d0965bd85c9ffff0598ae1381`;
script SHA-256 `4e7c28b18d00a6a88a301b9d37a3c5574c84fb2a3c5700a35f42795dfa7d0fc5`.
Reproduce with `./build/venv/bin/python docs/findings/rdna3-behavior/audit_mb042_dataflow.py
data/microbench/mechanisms/backend_compare/mb042qual01/summary.json
data/analysis/suite-backend-audit/<fresh-output>.json`. The two GPU invocations
were `tcc microbench mechanisms --session 20261102-104317_microbench_mb042-marker
--mode compare-backends --ladder MB-042 --label mb042qual01 --profiles
stock-wave32@32,stock-wave32-nosched@32,stock-wave32-forcedeps@32,stock@64,stock-llvm@32,stock-llvm@64
--values 0,1 --validation-iterations 64`, and the same profile list with
`--mode transuse-marker-fault --label mb042fault01`.

Five gates: identity/input PASS; static effect and injected fault PASS, timing
A/A NOT RUN; coverage PASS 12/12; exact execution PASS, timing NOT RUN (clock
grant E3/E4 and competing GPU clients E6); interpretation limited by changed dataflow, allocation and code
size. Next: inspect matching resources and devise a control that reduces the
allocation/dataflow confounders before attributing any eventual timing effect.

## MB-015b correction — unsynchronized neighbor access (2026-11-02)

**Withdraw the MB-015b barrier-cost interpretation.** In
`kernel_lds.comp`, each invocation writes its own slot and reads a neighbor's
slot in every step. With `BARRIER=0`, another invocation can write the read
location without a control barrier. The [GLSL shared-variable specification](https://docs.vulkan.org/glsl/latest/chapters/variables.html#shared-variables)
does not define the ordering of such unsynchronized cross-invocation accesses.
Zero initialization and passing output checks do not establish a valid
same-work comparison. Also, the `BARRIER=1` macro contains **two** barriers
per step, not one as the historical paragraph says. The old raw runs and
paragraph remain historical; their reported +18–23% and +0.8–1.6% must not be
used as a barrier-cost result or as evidence of a physical mechanism.

The old ladder now refuses execution of `BARRIER=0` in both `explore` and
`compare-backends`; a CPU test checks rejection before build/dispatch. This
does not retroactively validate old data. The barrier-on MB-015 stride cases
are a separate question and still require their own timing and address audits.
[MB-043](MB-043-DESIGN.md) freezes a per-invocation control with unique slots,
while explicitly distinguishing atomic semantics from ordinary LDS access.

## MB-043 — per-invocation LDS pilot (2026-11-02)

**DONE (untimed pilot and synchronized stride qualification).**
[Design](MB-043-DESIGN.md); shader SHA-256
`fb249748a006265fcf923eb3309bdcfaaeaba272b7788ead6dedc6c9d1829a09`.
Five profile/wave slots × two barrier modes produced 10/10 exact-output cases,
but only the five barrier-on cases retained the LDS signature and work-loop
gate. Barrier-off final ISA and NIR have no LDS operation. The input SPIR-V
contains four atomic exchanges and four atomic ORs in the source loop, but
the barrier-on NIR and final ISA lower these to shared stores and loads; no
claim of retained machine-level atomic instructions is justified.

After this pilot, the gate was frozen at four `ds_store_b32`, four
`ds_load_b32` and 16 scalar FP32 add slots per loop pass. A fresh synchronized
seven-stride × five-profile run passed this gate and exact output in 35/35
cases. Five barrier-on stride-1 extra-add fault cases were rejected by both
oracles on 64/64 invocations and by the work gate (18 versus 16 adds).
[Barrier report](../../../data/microbench/mechanisms/backend_compare/mb043barrier02/summary.json)
SHA-256 `5e6862e84e2116f044e833d676e5f66864f28fafad1db15072d16f9ffe42198d`;
[stride report](../../../data/microbench/mechanisms/backend_compare/mb043stride02/summary.json)
SHA-256 `cf872a858b8264fbf8d258d11b3175d11171d20b9d4c8c4fe231d4b882e51ed3`;
[fault report](../../../data/microbench/mechanisms/lds_private_fault/mb043fault01/summary.json)
SHA-256 `5c2ff917b2d9bbb812a3c87f0439922147e9ca03d935601c83a59e393ecc3564`.
The count gate is pilot-informed, not held-out. Session
`20261102-104836_microbench_mb043-lds` is closed.

Identity/input PASS; static effect FAIL for a matched barrier-off comparison,
PASS for the synchronized stride signatures; coverage 10/10 and 35/35
outputs, with only 5/10 barrier signatures; correct execution PASS for tested
outputs and five faults; timing and A/A NOT RUN; interpretation limited to
emitted code and the no-barrier optimization. Do not interpret elapsed time or
infer an LDS atomic cost. The next candidate is MB-044.

## MB-044 — ordered per-invocation LDS and barrier control (2026-11-02)

**DONE (untimed qualification); timing NOT RUN.**
[Design](MB-044-DESIGN.md); shader SHA-256
`4868ee2e764e1440dbf73f31641f328c69d5fcb5aec76ccdd3cefcaf306489a5`.
Both source modes add shared-memory ordering at the same points; only one mode
adds workgroup control barriers. Each lane owns a unique slot and inactive tail
lanes still execute every barrier. At stride 1, 10/10 profile/barrier cases
retained four LDS stores, four loads and 16 scalar FP32 adds and passed two
exact readbacks. A separate 65-invocation test exercised a partially populated
workgroup in all ten cases: zero-work, partial-write and corrupt-output controls
were caught, and each extra-add fault was rejected by both oracles on all 65
invocations and by the work gate (18 versus 16 adds).

Two seven-stride × five-profile sweeps passed the same gate and exact output
in 35/35 barrier-off and 35/35 barrier-on cases. An independent paired audit
matched input and output hashes for all 35 profile/stride pairs. At each
stride, the wave32 modes emit zero versus eight `s_barrier` instructions per
loop pass. ACO wave64 emits no `s_barrier` and has identical code for both
modes in 7/7 pairs; LLVM wave64 also emits no `s_barrier` but its code differs
in all seven pairs. At stride 1, LLVM wave64's loop has eight versus 16
`s_waitcnt` encodings. Reported LDS allocation is 1,024 bytes at strides 1–4,
then 2,048/4,096/8,192/16,384 bytes at strides 8/16/32/64; Mesa describes
this statistic in bytes per workgroup. These allocations, additional shared
memory ordering, compiler scheduling and emitted waits are confounders. No
bank-conflict or barrier cost, achieved occupancy or hardware topology is
measured by these static records.

[Barrier report](../../../data/microbench/mechanisms/backend_compare/mb044barrier01/summary.json)
SHA-256 `b27035b15f702bcd055b9d632ac791e2c6e0f399a043ecb3d82bcdae8f906d38`;
[65-invocation controls](../../../data/microbench/mechanisms/lds_ordered_fault/mb044tail02/summary.json)
SHA-256 `614945f2dc88639813aaf41ed762f263294fb60147c70d04f123a64cf9b47639`;
[barrier-off stride sweep](../../../data/microbench/mechanisms/backend_compare/mb044stride0/summary.json)
SHA-256 `388cd7d6c0003a1b4ed8def19bc4632798f88a5b4ebe38046b4d457614632374`;
[barrier-on stride sweep](../../../data/microbench/mechanisms/backend_compare/mb044stride1/summary.json)
SHA-256 `7f0cf7a1c125ad8b88ef01361ab2790baa4690c4d0117a6e83900b94e2312642`.
[Stride join audit](../../../data/analysis/suite-backend-audit/mb044-strides-20261102.json)
SHA-256 `27b9c0867bf06bed127c01764d3cc4cf98fbd32007c0ab193c21af13b868675d`;
script `docs/findings/rdna3-behavior/audit_mb044_strides.py` SHA-256
`a177e3a8b3d7064b496d51a9fe39e3391eae31897749d7a622f5c8a2ba904d97`.
The [stride-1 ISA census](../../../data/analysis/suite-backend-audit/mb044-lds-20261102.json)
SHA-256 `52a878cc0bfff457e48591210e4cc26e25ff2086c9d31a1416e56a3e27ef09c7`.
Session `20261102-105301_microbench_mb044-ordered` is closed; exact commands
and compiler environments are retained in it.

Gates: identity/input PASS for recorded profile/driver/SPIR-V and paired input
hashes; effect PASS for wave32 barrier encodings and ACO wave64 code null,
A/A timing NOT RUN; coverage PASS 10/10 initial and 35/35 pairs; execution
PASS for exact outputs, tail and fault controls, timing NOT RUN (E3/E4/E6);
interpretation limited to final code with allocation and ordering confounders.
Next: develop a synchronized cross-lane LDS control with a nonzero independent
oracle, and retain MB-044 as the same-lane barrier baseline.

## MB-045 — synchronized cross-lane LDS control (2026-11-02)

**DONE (untimed qualification); timing NOT RUN.** The frozen
[design](MB-045-DESIGN.md) SHA-256
`a6f3ba06e8a619e64673c9a41b8b856f64a25e06d22385045c81e109f51add52`;
shader SHA-256 `06cef56b52cfca632ead7e2acfeb663a0bf302fbb3c9eb1f7e350d905cef74b3`.
Each lane writes its nonzero lane-specific value, synchronizes, reads its
neighbor and synchronizes again. The independent expected neighbor value
contributes a residual to the output, so a wrong address is observable.
Inactive tail lanes participate throughout.

Five compiler/wave profiles × seven strides passed exact readback and the
predeclared four-store/four-load loop gate (35/35); the five stride-1 pilot
cases also passed. In a separate 65-invocation stride-1 qualification, all
five normal cases passed two exact readbacks and caught zero-work,
partial-write and corrupt-output controls. The same-count wrong-neighbor
mutant passed the static count gate but both oracles rejected its outputs for
all 65 active invocations in each profile. This is stronger evidence of the
specific address fault than instruction counts alone, not a proof that every
possible address error is detected. At stride 1 the recorded wave32 ISA has
eight `s_barrier` per four-step pass in both stock ACO and LLVM; ACO wave64
has none. Loads and stores are retained, but a complete machine-code dataflow
audit across all cases is still needed.

Reported LDS allocation is 1,024 bytes for strides 1–4 and
2,048/4,096/8,192/16,384 bytes for 8/16/32/64; allocation, address work,
barriers and compiler scheduling affect any future contrast. No bank-conflict
cost, topology, occupancy or instruction latency is measured here. The
same-value repeated writes also limit its use as a general memory stressor.

[Pilot](../../../data/microbench/mechanisms/backend_compare/mb045pilot02/summary.json)
SHA-256 `7e6d81e7f9a5a5810964e49345275f143e9ba864804d6790cf4fd36a3ac4fb01`;
[35-case sweep](../../../data/microbench/mechanisms/backend_compare/mb045stride01/summary.json)
SHA-256 `f42890e286bd972ddc01dd5130a042eca3539a90f6204a2c55f35a721d84e29f`;
[tail and fault controls](../../../data/microbench/mechanisms/lds_exchange_fault/mb045fault01/summary.json)
SHA-256 `fb998aabaf11a809104fd08dff781a8b5077f8b12c65a4ae48c91e56c3082c14`.
The initial `mb045pilot01` was rejected before GPU work by an invalid gate key;
the key was corrected without changing the predeclared counts. Session
`20261102-110320_microbench_mb045-exchange` is closed and retains commands.

Gates: identity/input PASS for recorded profiles and inputs; effect PASS for
the retained operation count and injected wrong address, timing A/A NOT RUN;
coverage PASS 35/35, tail/fault 5/5 at stride 1; exact execution PASS on the
tested device, timing NOT RUN (E3/E4/E6); interpretation is limited by the
confounders above. Next: audit emitted cross-lane address/dataflow and design
a fixed-allocation control before any bank-related timing interpretation.

## MB-046 — fixed-allocation cross-lane LDS control (2026-11-02)

**DONE (untimed qualification); timing NOT RUN.** [Frozen design](MB-046-DESIGN.md)
SHA-256 `8f8514764504574609dcc11f146ce45f50f4ae6de57841577f81ec19a0f8f6f4`;
shader SHA-256 `7c456162869d4c40bc20c92ed278c2974a976d899edff693d2d5eca7f594f121`.
A synchronized runtime value stored in the last shared-array element forces a
high-water allocation in the tested compilers; its checked residual is added
once before the loop. The five-profile, seven-stride sweep passed exact output
and the predeclared four-load/four-store loop gate in 35/35 cases. An independent
join verified all 35 fixed cases report **16,384 bytes LDS per workgroup**,
match the corresponding MB-045 inputs and outputs, and retain the recorded
assembly hash and work gate. The five stride-1, 65-invocation wrong-neighbor
faults were rejected by both oracles for all active outputs, while the same
instruction-count gate passed; zero-work, partial-write and corrupt-output
controls were also caught. Tail/fault tests cover stride 1 only.

All 35 MB-045/046 code digests differ. At stride 1 the VGPR statistics remain
24 for ACO and 16 for LLVM in both variants, but code size increases by
68–92 bytes. The padding operation adds entry work and a common barrier;
same reported allocation does not prove equal achieved occupancy or physical
bank mapping. Differences in address arithmetic and emitted instructions
remain possible across strides, and no bank cost, throughput, barrier latency,
or hardware topology was measured. A complete address/dataflow audit and a
qualified held-clock timing protocol are still required.

[Pilot](../../../data/microbench/mechanisms/backend_compare/mb046pilot01/summary.json)
SHA-256 `c42247446bd072eafb4a2287b78721a7478c1a388e869d05751edfaec35817c6`;
[stride sweep](../../../data/microbench/mechanisms/backend_compare/mb046stride01/summary.json)
SHA-256 `51c396f677330b55097cc9335b284ad780b267ff2e097b1df6ad83b7740b429a`;
[tail and faults](../../../data/microbench/mechanisms/lds_fixed_fault/mb046fault01/summary.json)
SHA-256 `143565d7fb8c1314f3c9a2bd139f3726b2b3683194682bb68268c14ea4eaf20f`;
[paired audit](../../../data/analysis/suite-backend-audit/mb046-allocation-20261102.json)
SHA-256 `5d1a94a64053b62d47e1e2624ce32f86284e4008b26f11b886d93956a1cdd2b8`;
audit script `docs/findings/rdna3-behavior/audit_mb046_allocation.py` SHA-256
`ee8a9a30c3c924f4e10577c5ecb72420aecc58c10969a9f966b61dfc3efb24cf`.
Session `20261102-110554_microbench_mb046-fixed` is closed.

Gates: identity/input PASS for recorded paired inputs/outputs; effect PASS for
fixed reported allocation, work-loop counts and wrong-address controls,
timing A/A NOT RUN; coverage PASS 35/35, fault/tail 5/5 at stride 1;
execution PASS for tested outputs, timing NOT RUN (E3/E4/E6); interpretation
is limited by entry work and the unverified physical bank mapping. Next: audit
the emitted stride address and value dependencies before interpreting timing.

**MB-046 NIR address/dataflow audit, 2026-11-02.** In all 35 retained
compiler/stride dumps, a fail-closed audit evaluates the shared store value
and byte address and the shared neighbor-load byte address for every lane
0–63. It verifies the four `store → workgroup shared barrier → load → workgroup
shared barrier` sequences and that all four loaded SSA values reach the output
store. Synthetic wrong-address, missing-barrier and missing-dependency tests
are rejected. This establishes the checked relationships in **NIR**, not a
formal proof of final ISA dataflow or a physical bank mapping. The recorded
machine-code count gate and GPU wrong-address controls remain separate evidence.
[Audit](../../../data/analysis/suite-backend-audit/mb046-nir-20261102.json)
SHA-256 `c7d9c61af0b91e513d3d732e6670b990c60f0cbbde12aa0931f19cef1113b873`;
script `docs/findings/rdna3-behavior/audit_mb046_nir.py` SHA-256
`0de7ede71479f3a01f168333196af9c87c8f5dd0c455294b89fca849d601a5f5`.
Next: audit final-ISA address/dataflow or report the remaining gap before any
timed stride interpretation.

**Representative final-ISA check.** Stock ACO wave32 at stride 1 derives
`lid + 1`, masks the neighbor to 0–63, shifts both local and neighbor indices
by two for byte addresses, stores the lane value, and loads through the
neighbor address; its four loaded registers are converted and contribute to
the FP32 residual. [Assembly](../../../data/microbench/mechanisms/runs/mb046stride01_p0_v1_compile/result.json.ir2.txt).
LLVM wave32 at stride 64 similarly shifts the local and neighbor indices by
eight bits and uses them for the store and load, respectively; its final
code uses paired instructions in setup and also consumes the loads in the
residual. [Assembly](../../../data/microbench/mechanisms/runs/mb046stride01_p3_v64_compile/result.json.ir2.txt).
These are two manual code inspections, not a complete formal audit of the
other 33 cases or evidence of actual bank transactions.

## MB-047 — predicate-observable branch/select pilot (2026-11-02)

**DONE (untimed pilot and partial structural census); timing NOT RUN.**
[Design](MB-047-DESIGN.md) SHA-256
`4d0a84f744c79fdf2e6c7bf0ba9f290d53ab070ed5f57d71f43d68bcccc944ab`
(includes the explicitly pilot-informed census); shader SHA-256
`9cecd176d938e84523f2aa6c2c78caf0264c25c4c5d1eb45e0e23096f419795b`.
The source branch has two 16-step FMA arms, while the source-select arm
chooses an opaque multiplier before the same 16-step body. For bounded tested
inputs both multipliers are one. A separately checked per-lane marker makes
the branch predicate observable to the existing exact oracles.

All 30 compiler/wave/predicate/mode pilot cases passed two output readbacks and
the broad full-shader signature: 64 static scalar FMA slots in branch cases,
32 in select cases. In a 65-invocation alternating-predicate test, all ten
profile/mode cases caught zero-work, partial-write and corrupt-output controls;
the deliberately inverted decision failed both oracles on all 65 active lanes.
Only the alternating predicate received this fault test. The marker is extra
work, the two multipliers are equivalent only under the recorded bounds, and
code size/selection/register placement may differ.

The retrospective, **pilot-informed** multi-block census checked loop-region
blocks instead of treating a full-shader count as a per-path proof. It passed
9/9 ACO branch cases (two 32-FMA blocks and two execution-mask branches) and
15/15 select cases (one 32-FMA block). Six LLVM branch cases remain
**UNVERIFIED**: their layout contains multiple backward textual edges and the
single-edge census refuses to identify a loop. These are analysis failures,
not proof the generated code is wrong. Even passing census results do not
prove all control-flow paths or dynamic active masks. The existing ordinary
`work_loop_gate` checks only the backward target's single basic block and
cannot qualify this multi-block comparison. All three MB-047 ladders remain
hard-blocked from timing; no branch cost or wave-size performance conclusion
is supported.

[Branch pilot](../../../data/microbench/mechanisms/backend_compare/mb047brancha01/summary.json)
SHA-256 `140092eeadbcddfd01636a529665e69a9b1f960988f25a9cbedaa87aa09c58d7`;
[select pilot](../../../data/microbench/mechanisms/backend_compare/mb047select01/summary.json)
SHA-256 `c59307c685668e707a2c5fa355e4f3bce1f3117163773dda91e3d2e0ea3985fc`;
[predicate fault](../../../data/microbench/mechanisms/branch_select_fault/mb047fault01/summary.json)
SHA-256 `349e8b837748bb4dabc076c96bde262d3794c72154e174e2377e8194819c3c3a`;
[block census](../../../data/analysis/suite-backend-audit/mb047-blocks-20261102.json)
SHA-256 `d65fdf606410ed693df620b9891d3c46a24b0c966424248fd32d17642582b7e2`,
script `docs/findings/rdna3-behavior/audit_mb047_blocks.py` SHA-256
`3c57780094b81b2e0cfd1e4288ba897b15e284849f9a520fd0feda575daad1ec`.
Session `20261102-111001_microbench_mb047-branch` is closed.

Gates: identity/input PASS for recorded cases; static effect PARTIAL, 24/30
census cases pass, LLVM branch loop identification unverified, timing A/A NOT
RUN; coverage PASS 30/30 output cases; execution PASS for tested outputs and
ten alternating-predicate faults, timing NOT RUN; interpretation limited by
the marker, code and control-flow confounders. Next: a control-flow-aware
loop/path audit that handles LLVM layout, then a fresh qualification with the
frozen criteria before considering timing.

## Correction — reported LLVM assembly versus uploaded code (2026-11-02)

The `code_sha256` in the `mechanisms` comparison and fault reports hashes
instruction words from RADV's **reported assembly text**, not an independently
captured uploaded shader binary. The recorded MB-047 LLVM listing has symbolic
branch targets and zero branch-immediate words; the controls nevertheless
complete with the expected loop result. This is evidence that those displayed
branch words cannot by themselves establish the executed branch encoding.

At pinned Mesa commit `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`,
`radv_pipeline.c:1036–1040` exports `shader->disasm_string` as “Final
Assembly”; `radv_shader.c:2907–2925` copies the RTLD `.AMDGPU.disasm`
section into that string. Separately, `radv_shader.c:2619–2641` uploads via
`ac_rtld_upload`, and `ac_rtld.c:546–556` can apply relocations to the
uploaded data. The exact reason for every zero in this representation has not
been proven; do not assert that a particular relocation caused it. The
runner's `binary_sha256` hashes the host runner, not the GPU shader.

**Correction scope:** Previous claims that an LLVM `code_sha256` proves exact
uploaded machine bytes, branch encodings, or runtime binary identity are
withdrawn. Interpret LLVM instruction counts, delay/wait observations and
matching digests as properties of the driver-reported representation, with
GPU output validity supported separately by readbacks and fault controls.
The same caution applies to all reported assembly unless identity with the
uploaded bytes is independently shown. This does not invalidate those output
checks or prove that the driver executed incorrect code. MB-047's six
unclassified LLVM loop layouts remain unverified. New `mechanisms` comparison
rows and fault summaries label the identity scope explicitly; old artifacts
are preserved. Next: determine whether a supported, captured uploaded binary
can establish executable identity and disassemble the relocated code.

## MB-039 clocked twin — OPEN (2026-11-02)

The mechanisms owner has a CPU-tested stamp analyzer for the planned raw
32-byte per-wave layout. It computes same-wave 20-bit modular deltas, checks
realtime order and the calibrated wrap guard, subtracts the median supplied
empty-region overhead, and compares effective frequency with the supplied
target. It rejects poisoned fields conservatively, including an otherwise
possible all-ones counter word. Calibration provenance and matching empty-run
identity are caller obligations and are not yet enforced by this parser.

Status: implementation PARTIAL. MB-039 now has `CLOCK=1` and `CLOCK=2`
source variants. All four SERIAL/FAULT default SPIR-V builds matched the
pre-edit bytes, including explicit CLOCK=0; clocked and empty variants compiled
and passed `spirv-val` under Vulkan 1.2. A repeatable CPU test covers all
SERIAL/FAULT/CLOCK combinations. Source placement does not prove the compiler
brackets the measured instructions; CLOCK=2's realtime span still includes the
work while its cycle bracket is adjacent, so it cannot establish work-region
effective frequency. Runner feature negotiation and buffer readback, bracket
audit, device tests, calibration and timing are NOT RUN. Next: implement the
runner and audit emitted code. [Plan](../../plans/CYCLE_COUNTER_INSTRUMENTATION.md).

**Pilot update, 2026-11-02.** The mechanisms runner now queries and enables
both shader-clock features for `--clock 1`, uses sparse binding 3, poisons
per-wave stamps before each dispatch, checks active rows and retains a file per
validated readback. Its clock path refuses timed/counter mode, batches, probes
and heaps. The untimed `clock-twin-pilot` on stock ACO wave32 exercised serial
and independent chains with measured and empty variants: 4/4 cases passed two
exact output readbacks and two active wave rows per readback. [Summary](../../../data/microbench/mechanisms/clock_twin/mb039clock01/summary.json)
SHA-256 `25668bbe66cc8293855e6e0fc99c46b2ec291fe0a653d50e665d1e25aff7a013`;
session `20261102-172603_microbench_mb039-clock` closed. Raw stamps are
uncalibrated and no frequency, cycle cost or timing claim follows.

**Bracket gate NOT PASSED.** In the serial wave32 reported assembly, the first
cycle read precedes multiplier setup and the input wait, and the second follows
the FMA loop without an established result-dependent completion instruction.
Instruction order alone does not show that the final result completed before
the second read. The independent arm, other compiler/wave profiles, partial
tails, faults, full bracket equality and empty-overhead control remain to be
qualified. Next: establish a result-dependent bracket and audit it against
the unclocked loop before further device qualification.

**Result-dependent end-read pilot, 2026-11-02.** [Frozen design](MB039-CLOCK-DEPENDENCY.md)
SHA-256 `af9f895d1a94243a49d34637e40e1c29de6598ca9900cf301cbf03fb16ddcf48`.
CLOCK=1 now performs end reads and elected-lane stores only after both output
components pass a nonnegative check. The four pre-change unclocked SPIR-V
variants remain byte-identical. Serial/independent × CLOCK=1/2 × ACO/LLVM
wave32/wave64 produced exact outputs and stamp rows in 16/16 untimed cases.
[Summary](../../../data/microbench/mechanisms/clock_twin/mb039dep01/summary.json)
SHA-256 `a075f713cd1960857d8f82da56082cdaae913b796e804e1b9a1986d6067690be`;
session `20261102-172754_microbench_mb039-dependency` closed.

Manual inspection of the ACO wave32 serial and LLVM wave32 independent
reported listings shows comparisons consuming both result components and
execution-mask branches before the end cycle read. This is a representative
static observation, not a complete path or uploaded-binary proof. The
condition adds work and suppresses stamps if results are negative; the tested
oracle's valid outputs are positive. The start read still precedes input wait
and setup in the inspected cases. Bracket equivalence, tail/fault cases,
calibration and timing remain NOT RUN. Next: devise a start dependency and
audit both brackets and the unclocked work loop across all profiles.

**Input-dependent start pilot, 2026-11-02.** [Frozen design](MB039-CLOCK-START.md)
SHA-256 `330daa2b4de3fae4d204cd7c23570281902f0aebb60189cc48f93e27ab7b92b1`.
Both clock variants now reject nonpositive input components or a multiplier
below one before reading clocks. Those conditions add work and are restricted
to this positive-input workload. All four unclocked pre-edit SPIR-V modules
remain byte-identical. The untimed serial/independent × measured/empty × four
ACO/LLVM wave slots passed exact outputs and stamp checks in 16/16 cases.
[Summary](../../../data/microbench/mechanisms/clock_twin/mb039start01/summary.json)
SHA-256 `5afcbe67e32db8dcd9b7541350d2e277f55340cb2f1b306761719e1cc4d6b869`;
session `20261102-172906_microbench_mb039-start` closed.

In manually inspected ACO and LLVM wave32 serial reported listings, the
multiplier setup, input load wait, checks and mask branch precede the first
cycle read. Loop setup and control remain inside the bracket. This is not a
complete all-profile bracket audit or proof of the uploaded LLVM branch words;
the matching unclocked loop, fault/tail behavior, empty overhead, calibration
and timing remain unqualified. Next: compile an unclocked same-target baseline
and compare reported work loops and bracket placement across all slots.

**Same-target loop comparison, 2026-11-02.** Fresh unclocked Vulkan 1.2
baseline `MB-039-clock-baseline` passed the eight-FMA loop and output gates in
8/8 serial/profile cases. Its paired CLOCK=1 cases have matching input and
output hashes and eight-FMA loop counts, but **0/8 reported loop-word digests
match**. Four ACO pairs move an `s_waitcnt` out of the loop (one versus zero);
the four LLVM pairs have the same mnemonic sequence, but differing words and
unverified register/dataflow differences. A matching opcode sequence alone is
not proof of equivalent work or an unchanged machine encoding. The clocked
twin therefore does not meet the required unchanged-loop gate; no timing or
cycle cost may be inferred. LLVM reported words remain subject to the uploaded
binary caveat.

[Baseline](../../../data/microbench/mechanisms/backend_compare/mb039base12/summary.json)
SHA-256 `f788e53fb0bf56fe547d686fe5b9612588a5d7445c70107aa96af63907cdea50`;
[paired audit](../../../data/analysis/suite-backend-audit/mb039-clock-loops-20261102.json)
SHA-256 `cc0d9e41b22a4da9ff640cb4568e428031e1a1a941625fda92d4f6ff55cbb0eb`;
script SHA-256 `0550b3d1c25675dfdf92f463dc7293943ae815e6ad8b85cb32c90eb6ef9728fa`.
Session `20261102-173008_microbench_mb039-clock-baseline` closed. Next: design
a matched control that avoids moving the input wait, then freeze a new audit
before qualification; do not relax the equality gate to obtain a pass.

**Guarded baseline pilot, 2026-11-02.** [Frozen design](MB039-CLOCK-MATCH.md)
SHA-256 `52c1df9dbc7b7271f574d35d069bc9faaf94df5e570f29dde022716e79dbb09f`.
The new restricted `GUARD=1,CLOCK=0` baseline shares the positive-input guard
with the clocked variants; default original SPIR-V remained unchanged in four
SERIAL/FAULT cases. Eight unclocked baseline cases and 16 clocked/empty cases
passed untimed output checks. All eight matched pairs have equal input/output
hashes and eight FMA slots. Unlike the previous comparison, their reported
loop mnemonic counts agree in all pairs. Nonetheless, **0/8 loop-word digests
match**, so the predeclared strict gate fails. In one manually inspected ACO
wave32 serial pair, the eight FMA encodings and delay hints agree, while the
scalar loop-counter add uses `s5` versus `s10`. That example does not prove
that all other words or paths differ only by harmless register renaming.

[Baseline](../../../data/microbench/mechanisms/backend_compare/mb039guardbase01/summary.json)
SHA-256 `ef0b03047fede582a3d3f752eb13ecea548e022f19d16f27d75d213a458a39f1`;
[twin](../../../data/microbench/mechanisms/clock_twin/mb039guardtwin01/summary.json)
SHA-256 `aaeffee61f702bb7791233f6f74827635a10dd659e2c6eba61ff0e32436bf79e`;
[paired audit](../../../data/analysis/suite-backend-audit/mb039-guard-loops-20261102.json)
SHA-256 `a4a8938ddd40314621ca31fb3ca082a76502fe69d72324a4f14c94872beec048`;
script SHA-256 `31856c1c255cb2fe7152d3919b8a55ae5294dc2f0a1e56ea3ff595d09160d88c`.
Session `20261102-173142_microbench_mb039-guard` closed. No timing is qualified.
Next: audit operands, live ranges and loop-control dependencies in all eight
pairs before deciding whether a separately justified equivalence criterion is
possible; do not change the strict pilot result.

**Within-block register mapping, 2026-11-02.** A retrospective descriptive
audit compares the ordered instructions in all eight guarded reported work-loop
blocks, permitting only a bijective, same-class physical-register mapping and
requiring all other text (including opcodes, operands, literals, delay hints and
branch labels) to match. All eight admit such a mapping. ACO cases only rename
the scalar loop counter within the selected blocks. LLVM's independent cases
also permute several VGPR source registers, while LLVM serial changes scalar
registers. A synthetic fixture rejects changed aliasing, literals and unsupported
register ranges. [Audit](../../../data/analysis/suite-backend-audit/mb039-register-map-20261102.json)
SHA-256 `3bf2c089fa6751b7380341bfe8fce5cfd012548fd3772d3a676cb7785b1fbd93`;
script SHA-256 `12cbd4ddd097ae3e9cefbb26e82575c56e2d58335143746057443e24cbbf4fd2`.

This checks register references **inside one selected block only**. It does not
verify the values entering it, branches or values leaving it, register-bank
effects, occupancy, bracket equivalence or uploaded LLVM bytes. It is not the
predeclared identical-word gate, which remains failed 0/8. Timing remains
unqualified. Next: audit the preheader and exit dataflow under the same mapping
and assess physical-register implications before proposing any new criterion.

**ACO loop-boundary inspection, 2026-11-02.** Manual review of the four
guarded ACO baseline/twin pairs (serial and independent, wave32 and wave64)
found the same input-load destination `v[4:7]` and multiplier construction in
the reported preheaders. The loop counter is initialized to zero and compared
with the same iteration argument in each pair, using the scalar register
mapping identified by the within-block audit. The independent cases also
initialize the same six extra accumulator registers to zero and reduce the
same register values into the output; output descriptor registers differ.

This inspection exposes a further bracket confounder: in both ACO independent
twins the six accumulator initializations occur **after** the start cycle read,
and their reductions and output-result checks occur **before** the end read.
The serial twin also includes loop control and the result-dependent check.
Thus the interval is not just the selected FMA block, even when the input wait
and multiplier setup precede it. These are reported-assembly observations,
not cycle-cost measurements. LLVM boundaries, physical register effects and
all-profile bracket validation remain open; the strict identical-word gate is
still failed. Next: inspect LLVM boundary mappings and redesign the bracket.

**LLVM boundary inspection, 2026-11-02.** The guarded LLVM independent-chain
wave32 and wave64 twins initialize their six extra accumulators before the
start read, unlike the ACO twins, but perform the final reduction and its
result checks before the end read. The reported LLVM wave32 baseline reduction
uses two `v_dual_add_f32` encodings plus two scalar vector adds; the clocked
twin uses three `v_dual_add_f32` encodings. Both perform six scalar additions,
but their encoding and scheduling differ. Wave64 emits six separate adds in
both. Consequently neither the selected FMA block nor its strict word digest
is sufficient to characterize the entire measured interval.

A supplementary within-listing check joined the selected FMA block to the
following header and found consistent register renamings for LLVM wave64
independent and both serial cases. The LLVM wave32 independent joined blocks
failed that textual check because their instruction counts differ: the
unclocked header contains an additional delay-hint instruction. This is a
descriptive, retrospective check, not a path proof or hardware-stall result;
LLVM assembly branch encodings still have the reported/uploaded-code caveat.
All four pilot outputs passed, but the bracket remains unqualified and no
timing was run. Next: redesign the measured interval or its matched overhead
control, freeze criteria, then independently qualify before timing.

**Per-chain end-read pilot, 2026-11-02.** [Frozen design](MB039-CLOCK-CHAINS.md)
SHA-256 `ce8104e11fe2037b397870291202f9e1885fa7ae35d8c7d40b0db7db729dc1a6`.
The measured twin now conditionally reads the end clocks after checking each
accumulator and before the source reduction; invalid lanes suppress stamps.
Default unclocked SPIR-V remains byte-identical in four SERIAL/FAULT cases.
Sixteen untimed ACO/LLVM wave32/wave64 serial/independent measured/empty
cases passed output and stamp checks. [Summary](../../../data/microbench/mechanisms/clock_twin/mb039chains01/summary.json)
SHA-256 `23578e10f285ebb2bd718c164b868a9ce09a7e561032b53f6a431a837db4ce4e`;
session `20261102-173644_microbench_mb039-chain-end` closed.

The inspected ACO and LLVM wave32 independent listings consume all eight
accumulator components in comparisons/mask operations before the end read
and emit the six-add reduction after it. Those checks add work inside the
interval, and ACO still initializes independent accumulators after the start.
Other profile paths and uploaded LLVM bytes are not established by these two
inspections. [Paired loop audit](../../../data/analysis/suite-backend-audit/mb039-chains-loops-20261102.json)
SHA-256 `2ecf7ee2a9651b771acca050dacf86d0d25424bc141a7ef0b24781a70c3b8152`
finds matching output and eight FMA slots but 0/8 identical reported loop-word
digests versus the earlier same-target guarded baseline. The strict gate,
all-profile bracket audit, tail/fault controls, calibration and timing remain
unqualified. Next: inspect all brackets and design a matched completion-overhead
control; do not treat this pilot as a validated cycle measurement.

**Per-chain bracket census, 2026-11-02.** The eight retained CLOCK=1 reported
listings each contain two cycle and two realtime reads. Textually between the
cycle reads, each has eight `v_fma_f32` encodings and either two FP32 compare
encodings (serial) or eight (independent); none has a realtime read between
the cycle reads. All four independent listings have FP32 add encodings after
the second read (3/6/4/6 encodings for ACO wave32/64, LLVM wave32/64). These
are encoding counts, not scalar-operation counts, elapsed cycles or a proof
that the intended reads and values lie on every path. An independent fixture
checks missing-read rejection and the in-bracket realtime flag.
[Census](../../../data/analysis/suite-backend-audit/mb039-bracket-census-20261102.json)
SHA-256 `0989d3a4a66679a479b75f672b8eb1480802720eab196c40d3237afe42e87f26`;
script SHA-256 `8b9c919e9547036b85c2d46f68cec71894c56428214c014c3eb18fa664953891`.
The strict loop-word gate remains failed; runtime dataflow, all-path control,
matched overhead, calibration and timing remain unqualified. Next: audit each
accumulator's dependency into the end-read control and design the control.

**Completion-control pilot, 2026-11-02.** [Frozen design](MB039-CLOCK-COMPLETION.md)
SHA-256 `8e5008142bf053981c0309659aa8f37cbffead3e5d4e1bfda2e59211bb6f6d46`.
Added CLOCK=3 as a proposed supplemental control: source places the starting
reads after the work loop and before the same result checks. The original
unclocked SPIR-V remains byte-identical in four SERIAL/FAULT cases. The
measured, adjacent-read and proposed completion-control variants passed
output/stamp checks in 24/24 untimed profile/mode cases. [Summary](../../../data/microbench/mechanisms/clock_twin/mb039completion01/summary.json)
SHA-256 `f4f900e0d18c377436d2e03283d9841ebf23de0bac6bf9811ec3b94267c369eb`;
session `20261102-173906_microbench_mb039-completion` closed.

**Control gate FAILED.** In all four LLVM CLOCK=3 reported listings the
compiler places all result-check comparisons before the first cycle read,
leaving none between reads. In all four ACO listings the comparisons appear
between reads, but the first read has no established dependency forcing the
preceding FMA results to complete; the control can include residual FMA
latency. Textual position alone is not completion evidence. These observations
do not establish uploaded LLVM bytes. CLOCK=3 is not a qualified subtraction
or clock check; the pre-existing strict loop gate also remains failed. No timing
was run. Next: design a control with independently auditable dependency and
comparison placement, or explicitly bound this overhead without subtraction.

**Clock subgroup validation correction, 2026-11-02.** The former stamp check
assumed a partial workgroup's active invocations occupy lower-numbered
subgroups. Vulkan does not define a direct relationship between subgroup-local
and workgroup-local invocation indices ([Khronos reference](https://docs.vulkan.org/refpages/latest/refpages/source/SubgroupLocalInvocationId.html));
the previous skip rule was not portable. No previous clock pilot used a partial
workgroup, but those pilots also did not request full subgroups and cannot
establish a portable subgroup-layout guarantee.

The clock path now rejects partial workgroups and missing explicit wave size
before build/dispatch; it queries `computeFullSubgroups`, requires it and asks
for full subgroups at pipeline creation. It checks every allocated stamp row.
These guards do not affect unclocked work. A fresh untimed ACO/LLVM wave32/64
pilot passed 24/24 measured, adjacent-read and completion-control cases with
full-subgroup mode. [Summary](../../../data/microbench/mechanisms/clock_twin/mb039full01/summary.json)
SHA-256 `7d11394b0204ee1e7ced8b2a12069e3a5aac10d76693ef26cd92ccc234210bf6`;
session `20261102-174028_microbench_mb039-full-subgroup` closed. The runner
change and pipeline flag mean earlier bracket audits cannot be assumed valid
for these new executions. Partial-tail instrumentation, strict loop identity,
completion overhead and timing remain unqualified. Next: audit the fresh
full-subgroup emitted code and redesign the failed overhead control.

**Full-subgroup reported-code comparison, 2026-11-02.** An independent join
of all 24 old/new measured, adjacent and completion-control cases verifies the
same SPIR-V hash, driver files, recorded input/output hashes and reported-code
digest in 24/24 pairs. Runner binary and pipeline flags differ by design; the
join does not establish uploaded executable-byte identity, particularly for
LLVM. A fresh census of the eight measured listings finds eight FMA encodings,
two/eight compare encodings between cycle reads and no realtime instruction
between them, as before. This is textual evidence, not a complete dependency or
control-flow proof. The failed completion-control interpretation still applies
to the matching reported listings; a full-subgroup unclocked baseline has not
been compared under a matching pipeline mode.

[Join](../../../data/analysis/suite-backend-audit/mb039-full-compare-v2-20261102.json)
SHA-256 `315f0da56ea476adf66f5b8108a6afa13b0cf0f14b3f8ad7af527ddcfb5b9967`;
script SHA-256 `349e40ed9ce04733d61f66b1485c2df6d3077e1b0951a165dd37202cc039b616`.
[Census](../../../data/analysis/suite-backend-audit/mb039-full-bracket-20261102.json)
SHA-256 `9605a2bf45fb1777738c4f98deff80e1e72d1442c43a89378c70298872f0c7b5`.
Timing and overhead subtraction remain unqualified. Next: implement an
explicit matching full-subgroup unclocked pipeline and redesign the control.

**Matched full-subgroup baseline, 2026-11-02.** The runner and recorded
dispatch now support an explicit unclocked `full_subgroups` option, requiring
a wave size, complete workgroups and device support. `compare-backends` passes
the option to both controls and workload cases for the new guarded baseline;
unmodified ladders retain their previous behavior. A fresh session used the
same runner and explicit full-subgroup flag for baseline and twins. Eight
unclocked profile/serial cases passed output and eight-FMA gate checks; 24
clocked/empty/control cases passed output and stamp checks. A paired audit
verified both recorded pipeline flags, matching inputs/outputs and eight-FMA
counts in 8/8 measured pairs. **0/8 reported loop-word digests matched**;
the strict equality gate remains failed. No timing or physical-code identity
claim follows.

[Baseline](../../../data/microbench/mechanisms/backend_compare/mb039fullbase01/summary.json)
SHA-256 `48d58b1c8f456c3a4e97f6446dc029cb0d56203c436ae7b9cd99674895b2ff6f`;
[twins](../../../data/microbench/mechanisms/clock_twin/mb039fulltwin02/summary.json)
SHA-256 `f9c2ce2ac8276481302ba9b900d1661ac00233c143e1203fd73d1df6f782cd41`;
[paired audit](../../../data/analysis/suite-backend-audit/mb039-matched-full-20261102.json)
SHA-256 `271dc749f09cf1c23e418c6d80dba7f1fbab4fbd6f566cc338340b27f90316e3`;
script SHA-256 `b09cf836a5dbde9ec8306c46a81ce086b7d318e0e1b76062016c5923230bdc7c`.
Session `20261102-174319_microbench_mb039-matched-full` closed. Next: redesign
the completion-overhead control and qualify bracket dataflow and overhead.

**Dependent control pilot interrupted, 2026-11-02.** Before reaching the new
CLOCK=4 arm, session `20261102-174531_microbench_mb039-control4` stopped on
the existing independent CLOCK=3 LLVM wave64 case `mb039control4_s0_c3_p3`:
the runner reported invalid stamp width or realtime order on a repetition.
The previous repetition's stamps and the failure record are retained; the
failing repetition's raw stamps were not saved by that runner. No GPU reset
was reported. The reason cannot be determined from the incomplete record and
the result is not valid data. Earlier successful pilots do not erase it.

The runner is being changed to save each raw stamp buffer immediately after
fence completion, before output or stamp checks, so future failed repetitions
can be diagnosed. Next: rerun with fresh labels under the same validation gates,
retaining any failure; never relax realtime or stamp validation to pass.

**Raw preservation and CLOCK=4 feasibility, 2026-11-02.** The runner now
saves each stamp buffer immediately after fence completion, before output and
stamp checks, and distinguishes subgroup-width from realtime-order errors. A
fresh untimed `stock-llvm@64` diagnostic ran serial/independent × CLOCK=1/2/3/4
successfully (8/8). This does not explain the earlier failed repetition or
justify discarding it. [Diagnostic](../../../data/microbench/mechanisms/clock_twin/mb039control4diag/summary.json)
SHA-256 `768c994ad6a97bc8cc564c1aec22dcdc526b471c437f59c423db86fb6f7527cf`;
session `20261102-174616_microbench_mb039-stamp-diagnosis` closed.

[Frozen CLOCK=4 design](MB039-CLOCK-CONTROL4.md) SHA-256
`04e1828b76b64b84accf200163c51153692aec150f0f9b66f4a3b17efb6fbd0b`.
In the inspected LLVM wave64 independent listing, component comparisons and
mask control precede the first cycle read; a clock-derived threshold and a
second set of comparisons appear before the second read. This is a single
reported listing, not a complete dependency proof or uploaded-binary audit.
The threshold and prechecks add different instructions, so this is not an
equivalent overhead subtraction. The strict loop gate and timing remain
unqualified. Next: inspect other profiles, independently test fault controls,
and investigate any recurrence with preserved stamps.

**CLOCK=4 full-profile pilot, 2026-11-02.** A fresh untimed full-subgroup
matrix covering serial/independent × CLOCK=1/2/3/4 × ACO/LLVM wave32/64
passed 32/32 output and stamp cases. [Summary](../../../data/microbench/mechanisms/clock_twin/mb039control4matrix/summary.json)
SHA-256 `c066941e50c8a46504f2a7e94ebd08f5895f7699fbf2b9b880a01f6467347a13`;
session `20261102-174717_microbench_mb039-control4-matrix` closed. This does
not explain or invalidate the earlier failed CLOCK=3 repetition.

In all eight CLOCK=4 reported listings, the second cycle read follows two
serial or eight independent FP32 compare encodings after the first read. In
one inspected ACO wave32 independent listing, the first cycle value feeds a
bit operation and threshold used by those comparisons; the previously inspected
LLVM wave64 listing also shows the two comparison sets straddling the read.
Counts and two representative traces do not establish all-profile dataflow or
uploaded code. CLOCK=4 adds prechecks and a dynamic threshold absent from the
measured arm, so it is **not** a qualified equivalent-overhead subtraction.
Strict loop identity, full control-flow audit, calibration and timing remain
unqualified. Next: audit all profile dependencies and test fault sensitivity;
investigate any recurring stamp failure using the newly preserved raw buffers.

**CLOCK=4 threshold text trace, 2026-11-02.** A retrospective, deliberately
narrow script finds in 8/8 retained CLOCK=4 listings: eight textual FMA
encodings and two/eight result-comparison encodings before the first cycle
read; a visible copy of the first cycle value into a vector register; a
bit-derived threshold; two/eight subsequent comparisons using that threshold;
and an execution-mask operation before each read. A fixture rejects a missing
FMA and an unrelated threshold input. [Trace](../../../data/analysis/suite-backend-audit/mb039-clock4-trace-v3-20261102.json)
SHA-256 `1805dfceb18365d4131bc3d4a7d9ffe835c87f8b4492461dcabb285407c5905f`;
script SHA-256 `183920617e0c960c0174417a1b16c00c76910ce48cfb01c699211cc3606c880f`.

This is a **text pattern**, not a control-flow or full register-dependency
proof: alternate EXEC-masked writes appear in ACO, and scalar reads should not
be assumed predicated merely because EXEC changes. The script does not prove
that every comparison consumes the intended FMA result or that the mask data
controls every path. It cannot establish uploaded LLVM code or equivalent
overhead. The strict loop gate and timing remain unqualified. Next: trace the
accumulator-to-mask chains with explicit control-flow semantics.

**CLOCK=4 precheck register trace, 2026-11-02.** A restricted textual
dataflow script follows the selected FMA block's two serial or eight
independent destination registers through observed scalar/vector moves,
result comparisons and scalar ANDs to the first `s_and_saveexec` mask update.
It finds all selected destinations represented in that mask in 8/8 reported
ACO/LLVM wave32/wave64 CLOCK=4 cases. The fixture rejects a missing result or
broken mask dependency. [Trace](../../../data/analysis/suite-backend-audit/mb039-precheck-20261102.json)
SHA-256 `aed4deb450704f8efb715291bf1d82f1c18c1ef82c6003eb7bb7256cf5e8cede`;
script SHA-256 `ebd226e05d24d7b0ccaf7a02a41a807805fbfff38142093d1a8122bc92121a2c`.

The analysis is deliberately limited to the retained instruction patterns
and textual block order; it is not a complete CFG or hardware scheduling
model. In particular, EXEC-mask changes alone do not prove that a subsequent
scalar clock instruction is predicated on active lanes. The mapping does not
prove uploaded LLVM bytes, end-to-end clock ordering, equivalent overhead or
the strict loop-word gate. Timing remains unqualified. Next: establish the
scalar ordering semantics from the ISA and audit the end-read path.

## MB-039 clock scalar-mask claim audit (2026-11-02)

AMD's [RDNA 3 ISA guide](../../../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf),
cover revision 15 August 2023, SHA-256
`d87bdd09e85839e86c1374b5485f76c57cbb81a3bfbd4eb8a5ab197509151a72`,
§3.2.2 states that EXEC affects vector ALU/memory, LDS/GDS and exports, but
does not affect scalar execution or branches. Section 5.4 identifies explicit
EXECZ/EXECNZ conditional branches; §5.6 says hardware resolves most data
dependencies with documented exceptions, while §3.2.1 distinguishes instruction
issue from completion. Section 3.4.10 describes the 20-bit per-wave graphics
clock and separately describes REALTIME; §16's `S_SENDMSG_RTN_B64` entry
requires an appropriate LGKM wait before using the returned value.

**A — documented:** an EXEC-mask update alone does not predicate a scalar
instruction. **B — reported:** ACO CLOCK=4 wave32's listing has result-derived
comparisons/ANDs and `s_and_saveexec` before `s_getreg_b32`, but no intervening
conditional EXEC branch. Hence the mask alone cannot justify describing the
clock read as conditionally executed. The scalar mask operation consumes
comparison-derived values in the restricted trace, but the cited passages do
not by themselves establish the exact completion time of every FMA relative
to `s_getreg`; that remains unverified. LLVM's reported explicit branch is a
separate control-flow pattern and its uploaded branch words are not captured.
This is not evidence that the driver or hardware is incorrect.

For the earlier invalid CLOCK=3 stamp, the failing row was not retained; the
available evidence cannot distinguish width mismatch, non-increasing REALTIME,
or another cause. No inference from a later successful retry is valid. All
clocked intervals and overhead controls remain unqualified for timing. Next:
design a source or compiler-level control with an auditable explicit branch,
and test counter-resolution limits with retained raw failures.

**Clocked extra-FMA fault controls, 2026-11-02.** A separate untimed
`clock-twin-fault` run compiled FAULT=1 for serial/independent × CLOCK=1/2/3/4
× ACO/LLVM wave32/64. All 32 cases produced the specific recorded output
mismatch and both host oracles rejected all 64 invocations; a crash, missing
record or generic error cannot pass the check. Each failing repetition's raw
stamp buffer was retained and hashed, but the runner stops after output
mismatch, so the fault-run stamp **contents were not validated**. This is an
output-fault check, not proof that the correct code has a valid clock bracket.
[Summary](../../../data/microbench/mechanisms/clock_twin_fault/mb039clockfault01/summary.json)
SHA-256 `f568c0389981bf5bb123cdeab39404eec80a1807c02b046a74575372ba3ef1cf`;
session `20261102-174833_microbench_mb039-clock-fault` closed. Strict loop
identity, completion-control equivalence, the earlier unexplained stamp
failure, calibration and timing remain open. Next: audit CLOCK=4 dependencies
across all profiles without treating the fault outputs as valid measurements.

**MB-039 explicit-exit clock control (`CLOCK=5`) and preserved realtime-resolution failure, 2026-11-02.**
[Frozen design](MB039-CLOCK-EXIT.md) SHA-256
`0618531ebf547640e34936fba4601563174165fea58aa09270b208b0385c69fa`.
`CLOCK=5` keeps `CLOCK=4`'s precheck and clock-derived threshold (`0.5` or its
next float via `c0.x & 1u`), but exits immediately (`if (!prevalid) return;`
and `if (!valid) return;`) before each scalar clock read. Default `CLOCK=0`
SPIR-V hashes remain unchanged across all four `SERIAL`/`FAULT` combinations.

In all eight `CLOCK=5` reported listings (`mb039exit01_s{0,1}_c5_p{0..3}` across
`stock-wave32@32`, `stock@64`, `stock-llvm@32`, and `stock-llvm@64`), both ACO
and LLVM emit accumulator-dependent / threshold-dependent comparisons, AND the
resulting mask into `exec` (`s_and_saveexec_b32/b64` in ACO, `s_and_b32/b64
exec..., s...` in LLVM), and immediately emit an explicit `s_cbranch_execz` to
the exit block before each `s_sendmsg_rtn_b64` / `s_getreg_b32` pair.

During the 40-case untimed pilot (`mb039exit01`, session
`20261102-175410_microbench_mb039-explicit-exit`, closed), the first 39
dispatches passed exact output and stamp validation (118 wave stamp samples).
The 40th case, `mb039exit01_s1_c5_p3` (`SERIAL=1`, `CLOCK=5`, `stock-llvm@64`),
failed on warmup repetition 0 (`returncode = 1`, `gpu_reset = false`) with
`mechanisms: clock realtime did not advance: start=200061454386 end=200061454386`.
[Record](../../../data/microbench/mechanisms/runs/mb039exit01_s1_c5_p3/record.json)
SHA-256 `326d13bc7310435295af953331e4fad7cfcd73f5b1fd40096f85b12516961b94`;
preserved raw stamp buffer
[`result.json.stamps.0.bin`](../../../data/microbench/mechanisms/runs/mb039exit01_s1_c5_p3/result.json.stamps.0.bin)
SHA-256 `e04ce4b602a472cbbc4a4fc7cf838045e32ab738b2a4b1c6d85ec48d2a5f5268`.

Unpacking the preserved 32-byte wave64 row shows `c0 = 612048`, `c1 = 612094`
(`dc = 46` shader cycles), `r0 = 200061454386`, `r1 = 200061454386` (`dr = 0`),
and `width = 64`. Across all 119 retained wave stamp rows in `mb039exit01`,
`dr = r1 - r0` is quantized in multiples of 4 realtime ticks (`CLOCK=1`
`[48, 52, 56, 60]`, `CLOCK=2` `[44, 48, 52, 56]`, `CLOCK=3` `[4, 8, 12]`,
`CLOCK=4` `[8, 12, 16]`, `CLOCK=5` `[0, 4, 8, 12]`). Because `CLOCK=3..5` place
both `r0` and `r1` after the 64-iteration FMA loop—bracketing only the short
post-loop comparison sequence (`dc = 44..46` cycles in serial `CLOCK=5`, or down
to `15` cycles in serial `CLOCK=3`)—both `MSG_RTN_GET_REALTIME` reads can sample
the same 4-tick realtime quantum (`dr = 0`) even though the 20-bit shader cycle
counter advanced by 46 cycles. By contrast, `CLOCK=1` and `CLOCK=2` place `r0`
before the 64-iteration loop and `r1` after the loop (`dr = 44..60` ticks).
This diagnoses the post-loop realtime-span failure without relaxing the `r1 > r0`
gate or erasing the earlier unsaved `CLOCK=3` failure. Next: separate the
realtime span (`r0` before loop, `r1` after loop, as in `CLOCK=2`) from any
post-loop cycle-counter bracket, and qualify an auditable explicit-exit end-read
bracket (`CLOCK=1` replacement) whose `r0..r1` spans the full loop.

### MB-039 explicit-exit loop-spanning brackets (`CLOCK=6` and `CLOCK=7`, 2026-11-02)

[Frozen design](MB039-CLOCK-BRACKET67.md) SHA-256
`df433c4d5679972215c56f49c3ec054c74bcd1e951d9173473f847015bb1ef86`. `CLOCK=6`
places `r0 = clockRealtime2x32EXT()` and `c0 = clock2x32ARB()` before the
64-iteration FMA loop (after an explicit-exit input-readiness check) and places
`if (!valid) return;` before `c1 = clock2x32ARB()` and `r1 = clockRealtime2x32EXT()`
after the loop, followed by the reduction/output store and stamp store. `CLOCK=7`
keeps `r0` before the loop and `r1` after `c1` (so `r0..r1` always spans the full
loop), while placing both `c0` (after `if (!prevalid) return;`) and `c1` (after
the clock-dependent `if (!valid) return;`) after the loop. All 12 prior
`SERIAL=0,1` × `CLOCK=0..5` SPIR-V hashes remain byte-identical.

Session `20261102-181525_microbench_mb039-bracket67` (closed):
- [Pilot summary](../../../data/microbench/mechanisms/clock_twin/mb039bracket67/summary.json)
  SHA-256 `e816a9fbf24aa9013f02f17ddae4f5f94908666d3e049c3616ad253bdeb0b6e9`:
  **32/32 cases passed** exact output and stamp validation across `CLOCK=1, 2, 6, 7`,
  `SERIAL=0, 1`, and `stock-wave32@32`, `stock@64`, `stock-llvm@32`, `stock-llvm@64`
  (96 wave stamp rows total). Per-mode ranges: `CLOCK=1` `dc = 858..1019`,
  `dr = 52..64` ticks; `CLOCK=2` `dc = 8..8`, `dr = 44..60` ticks; `CLOCK=6`
  `dc = 862..1043`, `dr = 52..60` ticks; `CLOCK=7` `dc = 44..669`, `dr = 56..84`
  ticks (all `dr` values are positive multiples of 4 ticks).
- [Fault summary](../../../data/microbench/mechanisms/clock_twin_fault/mb039fault67/summary.json)
  SHA-256 `62824ba07d5e217db59a14ddb2a8a2813682de758e75d7a2c44290d9879fd1bf`:
  **32/32 extra-FMA fault cases rejected** by both output oracles with 64/64
  mismatched invocations and preserved stamp buffers.
- [Bracket & loop audit](../../../data/analysis/suite-backend-audit/mb039-bracket67-20261102.json)
  SHA-256 `b32c8510567bb390ff5fa095c7c15dd8e3d84be34bbaa5a035f4e01d26b95508`
  ([script](audit_mb039_bracket67.py) SHA-256
  `546832c0b7c7f11bfc8764e30fb3744ce508601abd766907948e84eefb372776`):
  all 16 `CLOCK=6` and `CLOCK=7` listings pass `work_loop_gate` (`8` scalar
  `v_fma_f32`), bracket ordering (`r0 < c0 < loop < c1 < r1` for `CLOCK=6` and
  `r0 < loop < c0 < c1 < r1` for `CLOCK=7`, zero realtime reads inside `(c0, c1)`,
  explicit `s_cbranch_execz` before `c0` and `c1`, and reduction/output stores
  after `c1`). Crucially, replacing `CLOCK=1`'s `if (valid) { c1 = ...; }` merge
  with `CLOCK=6`'s `if (!valid) return;` **eliminates all VGPR renamings** in the
  backward-branch loop block relative to `mb039fullbase01` across all 8/8
  `CLOCK=6` cases (`zero_vgpr_renames = true` in 8/8; exact `same_loop_words = true`
  with zero SGPR/VGPR renames in `stock-llvm@32` `SERIAL=0,1`, and 1–2 SGPR loop
  counter/multiplier renames in the remaining 6 cases because `r0` and `c0` are
  live across the loop). Next: wire the owner-local bracket audit in
  `src/microbench/mechanisms/` and extend clocked twins across the mechanism suite.

### MB-039 clocked twin — owner-local bracket audit & untimed qualification (2026-11-02)

[Frozen design](MB039-CLOCK-BRACKET-AUDIT.md) SHA-256
`516aacd3f530ccfd6462557b4ed22fe7128eea881fca626192b41b7d7b2af668`.
`src/microbench/mechanisms/clock_twin.py` now implements `compare_loop_blocks()`
and `bracket_audit()`, and `pilot()` compiles and validates the same-session
unclocked full-subgroup baseline (`CLOCK=0`, `GUARD=1`, `full_subgroups=True`)
alongside `CLOCK=1, 2, 6, 7`, failing closed if any `CLOCK=6` case fails
`bracket_audit` or input/output byte identity against `CLOCK=0`. CPU unit tests
in [`test_clock_bracket.py`](../../../src/microbench/mechanisms/tests/test_clock_bracket.py)
check a passing listing and reject loop VGPR renames, `s_waitcnt` or `REALTIME`
reads inside `(c0, c1)`, missing post-loop `s_cbranch_execz`, and stores before
`c1`.

Session `20261102-182943_microbench_mb039-clock-qualify` (closed):
- [Qualification summary](../../../data/microbench/mechanisms/clock_twin/mb039qualify01/summary.json)
  SHA-256 `dce86117297dd17e9ea615494395a3f1af74f4c38e3000b31bddfe25e80250d1`:
  **8/8 unclocked `CLOCK=0` (`GUARD=1`) baselines** and **32/32 clocked cases**
  (`CLOCK=1, 2, 6, 7` × `SERIAL=0, 1` × `stock-wave32@32`, `stock@64`,
  `stock-llvm@32`, `stock-llvm@64`) passed exact output and stamp validation, and
  **8/8 `CLOCK=6` pairs passed `bracket_audit`** (`passed = true`,
  `zero_vgpr_renames = true`, `waits_or_msgs_inside = []`, `all_fmas_in_loop = true`,
  `execz_before_c0 = true`, `execz_after_cmps_before_c1 = true`, `same_input = true`,
  `same_output = true`). Combined with the 32/32 extra-FMA fault rejections in
  [`mb039fault67`](../../../data/microbench/mechanisms/clock_twin_fault/mb039fault67/summary.json),
  `MB-039` is untimed-qualified for its clocked twin (`CLOCK=6` measured bracket,
  `CLOCK=2` empty bracket, `CLOCK=7` post-loop completion control); calibrated
  quiet-run timing (`f_rt`, `f_eff`, and ≥10-run perturbation ratio) remains
  gated on user quiet-run execution.




## MB-039 quiet_battery01 — first quiet-run timing, profile_standard (2026-11-02)

Battery `quiet_battery01` (session `20261102-202212_microbench_quiet-quiet-battery01`),
[summary](../../../data/microbench/mechanisms/quiet/quiet_battery01/report/summary.json)
SHA-256 `f7e7a6100707f845dc28e3a556f9020884e950b570e083da4d69fb76aa128937`. RX 7800 XT (Navi 32, 60 CU / 120 SIMD32), RADV ACO, desktop detached,
`profile_standard` held (under-load sclk 1533–1535 MHz in `full`, 1543–1544 MHz in
`low`, mclk 1218), 10 valid runs per unit, two palindromic steps per run. Exploratory:
the clocked twin's perturbation ratio is not measured.

| case | mode | wave64 µs | wave32 µs | wave64/wave32 | CV |
|---|---|---|---|---|---|
| full (960 WG) | SERIAL=0 | 178.638 | 232.634 | 0.768 [0.768, 0.768] | ≤0.06% |
| full | SERIAL=1 | 181.497 | 222.035 | 0.818 [0.817, 0.818] | ≤0.05% |
| low (60 WG) | SERIAL=0 | 587.396 | 587.567 | 1.000, within noise | ≤0.10% |
| low | SERIAL=1 | 675.962 | 676.911 | 0.999, within noise | ≤0.10% |

Both cases dispatch 503,316,480 FMAs. `full` reaches 37–48% of the single-issue FP32
peak at the held clock (60 CU × 64 lanes × 1534 MHz); serial ≈ independent there (8
wave64 / 16 wave32 per SIMD hide the dependency). In `low` one loop trip costs ~55
(independent) / ~64 (serial) cycles per wave for 8 FMAs plus ~4 scalar/branch
instructions, and serial is only 15% slower: the case is dominated by per-wave issue and
loop overhead, not by FMA dependency latency, so it does not isolate latency as designed
(open: unroll or slope design). Wave64 beating wave32 in `full` and matching it in
`low` with half the waves is consistent with single-pass wave64 FP32 issue; a
hypothesis for the clocked twin, not a finding. Driver statistics: wave64 12 VGPRs /
"32 subgroups per SIMD", wave32 24 VGPRs / 16; the case note claiming `full` reaches
the occupancy limit was wrong for wave64 and is corrected in `ladders.json`.

Process findings, fixed the same day: (1) the plan sized batches at the rehearsal's
boost clock (~2.57 GHz), so each step ran 10.6 s instead of the planned 3.6 s of load
(1.7× longer work plus ~4 s of per-combination process overhead); sizing now scales to
the reference clock. (2) One run (`20261102-202642-q_MB-039_full_09`) was rejected
by the under-load filter (18 < 20 samples) because fdinfo credits ~170 ms submissions
unevenly across 100 ms samples; the filter now uses sustained-activity segments
(replayed: 73 samples, clock ok). It was replaced by a new run; no data was affected.
(3) `gfx_activity_mean` reads 100% under `profile_standard` and is meaningless here.
User decision after this battery: `profile_standard` is too low to be useful; the next
battery uses `max` (top DPM level, 2213/1218 MHz, no boost) and, with OverDrive, +6%.

## MB-039 quiet_battery02 — `max` profile, hwmon verification fails on `full` (2026-11-02)

Battery `quiet_battery02` (session `20261102-211334_microbench_quiet-quiet-battery02`),
[summary](../../../data/microbench/mechanisms/quiet/quiet_battery02/report/summary.json)
SHA-256 `cc8562bb522cbb640fb80a900eebf83fda9d81c4b7784f807b604ef442e3afc0`. Profile `max` (`manual`, top DPM level). Calibration
(`20261102-211334-ref`, hwmon) gave 2267/1218 MHz.

- **MB-039.low: 10/10 valid**, hwmon 2283–2286 MHz. v0 393.9 µs (wave64) vs 393.8 µs
  (wave32), ratio 1.000 within noise; v1 457.8 vs 458.7 µs, 0.998 [0.997, 0.998]. CV ≤0.09%.
  In cycles, 900k (v0 at 2285 MHz) vs 906k in quiet_battery01 (at 1543 MHz): 0.7% apart,
  so `low` scales with sclk.
- **MB-039.full: 0/3 valid, dropped**: the quiet run's hwmon medians read 1999–2164 MHz
  (`mismatch` vs 2267), but every in-window gpu_metrics sample read 2265–2269 MHz, power
  was 77–89 W (cap 228 W), and per-dispatch time stayed at 113.8–114.6 µs. Under `manual`
  the GPU drops its clock (deep sleep / gfxoff) in the host gaps between repetitions
  (61,440-element poison and validation) and between combinations; `profile_standard`
  disables that gating, which is why quiet_battery01 read flat. The timed work ran at the
  target; the verification signal was wrong. Its cycles per dispatch (258k at 2267 MHz vs
  274k at 1534 MHz) also show a part of `full` that does not scale with sclk.

Fixed the same day: clock verification and calibration use in-window evidence written by
the step (`<run_dir>/stepNN.clock.json`), references from hwmon are refused; plan step
estimates use the rehearsal's measured repetitions (02 underestimated `low` by 35%); a
step-time model (within ~1% of 02) drives packing several units per quiet run and the ETA;
the load floor drops to 2 s / 3 repetitions. Full battery: 59 units, 17 packs, 170 quiet
runs, estimated ~3 h 15 min including calibration and plan (unpacked at the old floor ~5 h).

## Quiet battery consolidated to 22 units (design, 2026-11-02)

User decision: fewer, significant tests; profiles only `max` and `both6` (OverDrive, sclk and
mclk +6% together), one battery each, run by the user. The 59 eligible (ladder, case) units
are reduced to 22 in 12 families (`src/microbench/mechanisms/battery.json`, `units` with a
reason per unit and a `dropped` map), sized from the exploratory results above:
- **Latency exposure moves to the occupancy axis.** MB-013b (FMA chain) and MB-013c (DRAM
  chain) at ≥8, 4 and 1 waves per SIMD (LDS cap) put one wave on every SIMD, instead of the
  `.low` ALU cases that use half the SIMDs and were loop-overhead-bound (MB-039.low in
  quiet_battery01). MB-036/037/039 keep only their throughput (`full`) cases.
- **Ladders keep endpoints and knee**: e.g. MB-015 strides 1/8/32, MB-017 loads 1/4/16,
  MB-018 bodies 18.7/37 KB, MB-025 heaps 64/65,536.
- **Out**: answered nulls (MB-013a, MB-020), resolved remedies (MB-023b/c), throughput cases
  whose effects were n.s. or linear (MB-016/017/018/024/025 `full`), and qualification or
  observability variants whose checking arithmetic confounds timing (MB-026, MB-028–031),
  MB-032 and MB-033-medium (subsumed by MB-033's endpoints).
Mechanisms are not merged into one kernel: a mixed kernel cannot attribute its time to one
mechanism (the isolation argument of van Stigt et al. 2022, §4), so units are combined at the
run level instead: five packs of 3–6 units share each quiet run, every unit with its own
palindromic A/A. Estimate: 50 quiet runs, ~45 min plus ~4 min calibration and plan.

## quiet_core01_max: step overruns, host gaps and the full battery restored (2026-11-02)

Run by the user (`./scripts/run_quiet_battery.sh`, label `quiet_core01_max`, session
`20261102-214651_microbench_quiet-quiet-core01-max`). Calibration: `max`, 2268/1218 MHz from
124 in-window samples. Five units reached 10/10 valid runs (MB-013c.full, MB-025c.low,
MB-017b.full, MB-025.low, MB-027.full); MB-017.low and both MB-033 `.low` units reached 2/10;
packs 1, 2, 4 and 7 were dropped after three failures each; the battery ended after 43m 46s.
Not analysed as data here: the selection is superseded (below).
- **Every failure was the runner's own step-budget guard** (`error: <unit> block 0: <combo>
  would overrun the N s step budget` in `stepNN-max.out.log`), not a clock mismatch: packs
  planned at ≤28.8 s of step ran past 31 s before their last units. The orchestrator printed
  only "step 0 command exited 1" and retried the same pack three times.
- **Cause 1, session saves.** Every `record_step`/`record_artifact` rewrote and validated the
  whole session registry: 6,949 artifacts (3.1 MB), 0.29 s per save, ~7 saves per runner
  dispatch. Steps grew ~0.2 s per run (MB-013c pack 25.1 → 27.5 s; MB-017b pack 29.3 →
  31.5 s), and the plan's rehearsals, run while the session was still small, underestimated
  the overhead of later steps.
- **Cause 2, uncached readback.** The runner checked each repetition's output element by
  element straight from the mapped buffer. Median host gap between timed repetitions in the
  rehearsals: 700 ms for `vram` units at 61,440 elements (MB-013c/017b/027), 56 ms for `host`
  full units, 45 ms for `vram` low units, 3.6 ms for `host` low units. MB-013c spent 21 s of
  its 23 s step outside timed work, and the clock fell to deep sleep in those gaps.
- **Fixes:** `Session.deferred_saves()` (one save per step and per planned unit);
  per-process cache of the 123 MB driver-library hash (65 ms per dispatch); the runner copies
  the output mapping once and checks host memory (outside the timestamps; timed region
  unchanged, new build identity); the orchestrator shows the runner's error line, splits an
  overrunning pack instead of retrying it, names dropped units at the end (exit 3; the old
  "100% 56/56" hid them), and learns the ETA from passing runs only (failed
  attempts had pulled the old factor to x0.63); step model refitted (`COMBO_FIXED_S` 0.35 s,
  `HOST_S_PER_ELEMENT` 4e-7 s upper bound, plan 2.0 s per combination).
- **User decision:** restore every removed unit; the full battery must fit 4 h. Battery
  `quiet_full01_max`: all 59 eligible (ladder, case) units with full ladders, 574
  (value, slot) combinations, 17 packs, model estimate ~2h50m of quiet runs + ~23 min plan
  ≈ 3h14m. The plan's rehearsals replace the model before the first run.

## MB-048/048b/049 — corpus-derived ladders from the best/worst uplift contrast (design, 2026-11-02)

Status: built, CPU-tested (every value compiles to SPIR-V and passes the ladder checks); not
yet planned, statically audited on the device or timed. Source: the case contrast in
[RX7900XTX_UPLIFT_SUMMARY](../uplift-dissection/RX7900XTX_UPLIFT_SUMMARY.md) (UD-014/UD-016),
one best title against three worst; a contrast to probe, not a law.
- **MB-048** (`kernel_scalar_density.comp`, LOADS 1/2/4/8/16 per pass of 8 vector adds):
  worst titles issue 4.0–5.9 scalar loads and 7.3–10.4 waits per 100 compute instructions,
  Cyberpunk 2.2 and 6.1. Uniform loads at a pass-varying index from a 4 KiB zero probe; the
  signature gate requires scalar loads (`s_buffer_load|s_load`) to survive in the code.
  **MB-048b** is the control with a dispatch-fixed index (LICM may hoist).
- **MB-049** (`kernel_live_accumulators.comp`, LIVE 8–128 vec2 accumulators, fixed useful
  work): register demand to the spill point; worst titles spill in 7–8% of pixel shaders,
  Cyberpunk 0.1%. Read VGPRs, subgroups per SIMD, spilled VGPRs and scratch per value.
- Middle titles (Control 0.965, Metro Exodus 0.99 of the source average) sit between the two
  ends on these features; the ladders' intermediate values cover that range.
**Static audit on the device (2026-11-02, untimed, session
`20261102-232518_microbench_static-corpus-ladders`; exact outputs validated, negative controls
caught):**
- MB-048: LOADS 1/2/4/8/16 emit 1/2/4/8/16 `s_buffer_load_b64` in the loop body (16 counted in
  block BB4 at LOADS 16, wave32), 4 static waits at every value, VGPRs 12 (w64) / 24 (w32).
- MB-048b was set up wrong as a hoisting control: RADV keeps the dispatch-fixed loads in the
  loop (the same 19 scalar loads as MB-048 at LOADS 16). It is kept as an index-arithmetic
  control, and **MB-048c** (MODE 2: the words loaded once before the loop, the same additions
  reused) is the hoisting remedy: all 16 loads in the pre-loop block, none in the loop.
- MB-049: VGPRs 24/48/72/144/256 for LIVE 8/16/32/64/128; wave64 occupancy 32/32/20/10/4
  subgroups per SIMD (wave32 16/16/16/10/5); at LIVE 128 the register file is full and static
  waits jump from 4 to 266 (scratch spill traffic).
Next: a quiet battery batch with these units.

## qf01_b01 — first batch of the full battery (`max`, 2026-11-03)

Agent-run (user permission 2026-11-02; pinned helper with `--allow-quiet-runs`). Label
`qf01_b01`, units MB-013c.full, MB-016.low, MB-039.low, MB-033-medium.low (pack 1) and
MB-028.stride_full (pack 2). **20/20 quiet runs valid on the first attempt** (no overrun,
split or drop), 12m56s against a 15m estimate; pack run time flat at 44.6–44.8 s (the
quiet_core01_max growth is gone); MB-013c.full's rehearsal overhead 4.95 s for 10
combinations (21.2 s for 6 before the bulk readback). Run-level CV 0.01–0.28%; within-run
A/A 0.9995–1.0001. Claim level: clock-held exploratory (no clocked twin qualified).
Readings (median time ratios, run-resampled 95% CIs within ±0.3% unless noted):
- **MB-013c.full** (DRAM-latency chain per workgroup, occupancy set by LDS): 1.012× at
  8 KiB, 1.07× at 16 KiB, 1.78× at 32 KiB, 3.34–3.39× at 64 KiB of the no-LDS time; wave64
  and wave32 within ±1.1%. Memory-latency-bound code loses time steeply once occupancy
  falls past the knee: relevant to the register-pressured worst titles (MB-049 next).
- **MB-016.low** (exp2 chains): one chain 2.03× the four interleaved chains (wave32);
  forced full dependency waits (`forcedeps`) cost 1.60× (one chain), 3.00× (four chains:
  ILP destroyed), 1.93× (VALU_TRANS_USE); wave64 1.14–1.17× wave32 in every mode.
- **MB-039.low**: serial 1.17× independent, wave-size neutral (≤0.2%). **Set up wrong for
  its question**: four vec2 FMAs per pass leave the loop overhead comparable to the chain.
  Added **MB-039u** (`kernel_fma_unrolled.comp`, 32 vec2 FMAs per pass; static audit: 64
  FMAs in the loop, 20 dependency hints in the serial mode, exact outputs); MB-039 is
  unchanged (its clocked twins are qualified against that code).
- **MB-033-medium.low** (1 MiB permutation reads): dependent 1.30–1.32× independent;
  wave64 1.18–1.20× wave32.
- **MB-028.stride_full** (lane stride, checked addresses): wave64 faster than wave32 at
  every stride (0.58× at stride 2, 0.91–0.95× at 1/16/32/64); time vs stride 1 rises to
  5.0–5.1× at stride 16 and falls back to 4.0–4.4× at 32/64 (non-monotonic; channel or
  cache-set mapping is a candidate explanation, not tested).

## qf01_b02 — corpus-derived ladders in the quiet battery (`max`, 2026-11-03)

Units MB-048.full, MB-048.low, MB-048c.full, MB-049.full, MB-039u.low in one pack: **50/50
unit-runs valid on the first attempt**, 7m33s (plan estimate 9m10s). CV 0.03–1.6%, A/A
0.9999–1.0008. Clock-held exploratory.
- **MB-048 scalar-load density.** Full occupancy: time vs 1 load per pass rises to 3.29×
  (wave32) and 2.54× (wave64) at 16 loads; **wave64 is 0.82× → 0.63× of wave32** as loads
  grow. Low occupancy: 2.44× at 16 loads, wave size neutral (≤0.6%). Candidate mechanism
  (not tested): scalar loads are per wave, so wave32 issues twice as many for the same
  work once the SIMDs are full. Corpus link: the worst-uplift titles are scalar-load heavy;
  RADV's wave32 preference (which enables VOPD) would cost most exactly there.
- **MB-048c (loads hoisted by hand) vs MB-048**, full: 166 vs 476 µs (wave32) and 164 vs
  300 µs (wave64) at 16 loads, 104 vs 145 µs (wave32) at 1. MB-048c still rises 1.60× from
  1 to 16 because the 16 extra additions remain.
- **MB-049 live accumulators**, full: LIVE 8→64 is 0.86–0.95× of LIVE 8 although occupancy
  falls 32→10 subgroups per SIMD (more independent chains offset fewer waves; ILP and
  register demand change together here, so occupancy alone is read from MB-013b, not this
  ladder); **LIVE 128 (VGPR spill to scratch) is 14.8–15.2×**. Wave size within ±4%.
- **MB-039u.low**: serial 1.89–1.90× independent (MB-039.low: 1.17×): the loop-amortized
  design measures the chain. Wave-size neutral.

## qf01_b03 — interrupted quiet battery (2026-11-03)

The requested five units were MB-048b.full, MB-048b.low, MB-048c.low, MB-049.low
and MB-039u.full. The plan and recorded source identities are in
`data/microbench/mechanisms/quiet/qf01_b03/plan.json`; the report has **0/10 valid
runs for each unit and no result rows**. All three attempted pack runs aborted with
`QuietError: console was switched during the run` (run IDs
`20261103-003037-p01_r01`, `20261103-003100-p01_r01`, and
`20261103-003123-p01_r01`). The first reports clock `ok` but `vt_ok: false` and
restoration to `auto` without errors; a clock readback cannot repair lost isolation.

Gate 1 identity/input: recorded in the plan and run artifacts. Gate 2 effect/null:
NOT RUN for inference; gate 3 coverage: FAIL (0/10 per unit); gate 4 correct
execution/timing: FAIL (console isolation); gate 5 interpretation/replication:
NOT RUN. No ratio or mechanistic conclusion is supported by this attempt. Rehearsal
values are planning data, not replacements for valid quiet measurements. A fresh,
separately labelled retry is needed, retaining this failed record.

**Retry `qf01_b03_retry01`:** preflight refused three times because
`gnome-text-edit` held a GPU device; no new quiet run was created and its report
has 0/10 per unit. The orchestrator misleadingly printed the original console-switch
reason because pack labels are reused and it selected an older `result.json`.
`scripts/run_quiet_battery.py` now snapshots existing result paths before each
invocation and reads a result and step error only from a newly created artifact;
the same correction applies to calibration. A CPU regression test covers refusal
with a prior result and a subsequent new result. No tolerance or client list was
relaxed. Close the client and retry only after the preflight can pass.

## qf01 middle-title density audit (2026-11-03)

**Correction to the MB-048/048b/049 design record above:** an intermediate uplift
label does not establish an intermediate scalar-load density, and the ladder's
LOADS values have not been calibrated to a corpus per-instruction density. The
original claim that both middle titles sit between the extremes on these features,
and that intermediate ladder values cover their range, is not established.

Reproduce with `./build/venv/bin/python scripts/audit_qf01_middle.py`. The script
reads the UD-014 `*.n1000.csv` samples, prints each input's SHA-256, filters
`stage == compute` and takes the median of `smem_loads_p100` across sampled
executables (equal weight per executable, not sum/sum). Results, loads per 100
final instructions: Cyberpunk 2.207 (n=101), Control 3.718 (n=270), Metro EE
1.038 (n=2), Elden Ring 4.390 (n=23), SOTTR 5.882 (n=14), Guardians 4.048
(n=90). The sample and parser limitations in UD-014 apply; two Metro compute
executables cannot characterize the title. These observations describe selected
samples, not dynamic traffic or a cause of uplift.

Gate 1 identity/input: PASS for the named local CSVs and their printed hashes;
gate 2 effect/null: N/A for descriptive medians; gate 3 coverage: limited to
sampled compute executables, with Metro particularly sparse; gate 4 execution:
N/A for static data; gate 5 interpretation: no title-level causal inference.
Next: use Control as a candidate for an explicitly calibrated middle-density
fixture, and audit its emitted instruction denominator and useful work before
calling it representative. Keep Metro's sparse result as a separate case, not an
assumed midpoint.

## MB-050 — corpus-density calibration candidate (2026-11-03)

**OPEN; timing blocked.** A separate `kernel_scalar_density_long.comp` extends
MB-048's pass from eight to 32 vec2 additions, with 1/2/4/8 pass-varying uniform
probe loads. Full and low cases, stock wave64 and stock-wave32, use the same
closed-form output and 32-add work budget. The probe is zero, so correct output
alone cannot establish that each intended load reaches the sum. This is an
exploratory density fixture, not a game shader.

Frozen ladder/source and runner identity are in session
`20261103-075316_microbench_qf01-mb050-static` and
`data/microbench/mechanisms/static/mb050_static01/summary.json`. Command:
`./build/venv/bin/tcc microbench mechanisms --session 20261103-075316_microbench_qf01-mb050-static --mode static --ladder MB-050 --label mb050_static01`.
It recorded 8/8 broad signatures and 16/16 exact-output case/profile/value
checks; its generic corrupt-output, zero-work and partial-write controls ran.
`./build/venv/bin/python scripts/audit_mb050.py` hashes the eight recorded
listings, expands repeat markers for the loop gate, and checks each has exactly
64 useful scalar additions plus 2 per probe load, and the requested 1/2/4/8
`s_buffer_load_b64` instructions in BB4. All 8/8 checks pass; this offline gate
is not yet enforced by the timing owner.

The UD-014 parser's **whole-listing** numerator includes descriptor loads as well
as probe loads, and its unexpanded representation counts respectively 4/112,
5/122, 7/141, 11/177 SMEM loads/instructions in wave64 and 4/63, 5/73, 7/90,
11/122 in wave32. Repeated-instruction markers compress these listings: expanding
them gives denominators 113/122/142/178 and 80/88/106/138 respectively. Thus the
wave64 1-load candidate is near Control's sampled 3.718 per 100 (3.54 expanded),
but the parser representation mismatch and other instructions prevent a precise
corpus match. Wave32 differs; no common best/middle/worst calibration is proven.

Gate 1 identity/input: recorded; gate 2 effect/null: static comparisons only, no
timed null; gate 3 coverage: 8/8 emitted listings and 16/16 output cases for this
fixture; gate 4 execution/timing: untimed outputs and generic controls pass, but
load-specific negative controls and timing isolation are open; gate 5: a density
candidate, not a performance or game claim. Next: make the emitted work/load
gate enforceable per value, add an address/value-sensitive load fault, and resolve
the corpus parser's repeat handling before timing or title calibration.

**Per-value gate follow-up:** `explore.work_loop_gate_for_value` now resolves an
explicit complete count map for every ladder value; both static/quiet planning and
backend comparison use the selected value, and incomplete or ambiguous maps fail
closed. A fresh static audit, session `20261103-075544_microbench_qf01-mb050-gated`,
label `mb050_gated01`, passed the enforced load/add counts for all 8/8 listings
and the exact-output checks for 16/16 cases. Tests exercise a mismatched value,
missing and extra map entries, and selection through `_static`. This removes the
gate-enforcement gap only; the zero-probe fault control, representation matching,
and timing block remain open.

**Address-observable control:** session `20261103-075803_microbench_mb050-fault`,
command `./build/venv/bin/tcc microbench mechanisms --session 20261103-075803_microbench_mb050-fault --mode scalar-density-fault --label mb050_fault01 --profiles stock@64,stock-wave32@32`.
The separate checked shader uses the same pass/index formula and 32-add work,
but compares an address-unique `index` probe against its expected word pair and
adds a mismatch flag to output. Across LOADS 1/2/4/8, both wave sizes passed all
8/8 normal cases; each of the 15 individual load sites was separately shifted
to `index ^ 1`, and 30/30 fault cases produced an independently verified output
mismatch for all 64 invocations. Compile/validate identity and code checks pass;
artifacts are under `data/microbench/mechanisms/scalar_density_fault/mb050_fault01/`.
This checks that the **instrumented control** detects each wrong address. It adds
comparisons and changes the probe type and emitted code, so it does not prove
dataflow or address sensitivity of the original zero-probe timing kernel. That
kernel's load observability and corpus calibration remain open; timing stays blocked.

**Unchanged-shader impulse control:** session `20261103-080114_microbench_mb050-impulse`,
command `./build/venv/bin/tcc microbench mechanisms --session 20261103-080114_microbench_mb050-impulse --mode scalar-density-impulse --label mb050_impulse01 --profiles stock@64,stock-wave32@32`.
The same MB-050 SPIR-V and reported assembly used in the normal zero-probe case
were run with an untimed host-initialized probe containing one `(1.0, 1.0)` at a
selected element and zero elsewhere. Each of the 1/2/4/8 load sites in each of
two passes has a unique address under the 64-iteration control. Across both wave
sizes, 8/8 zero-probe cases passed; all 60/60 individual impulses changed both
output components by exactly one in all 64 invocations. The C++ and Python
zero-probe oracles rejected all impulses; a separate exact increment check also
passed. The enforced work gate, SPIR-V hash, reported code digest, profile,
device and compiler identity matched within each baseline/impulse comparison.
`data/microbench/mechanisms/scalar_density_impulse/mb050_impulse01/summary.json`
retains the cases and artifact hashes. The nonzero probe uses host-visible
device-local memory, so this proves the sampled short-run dataflow, not identical
memory placement or performance in a quiet run. The runner permits `impulse:N`
only in untimed compile/validate modes and checks the element bound. Corpus
representation matching remains unresolved, so MB-050's timing block stays set.

**Repeat-parser correction and Control extraction attempt:** the original
`analysis.isa_structure.features` ignored RADV `(then repeated N times)` markers.
The retained MB-050 wave32 LOADS=1 listing demonstrates a 63-to-80 instruction
denominator change on expansion; this is a parser representation issue, not a
change in executed work. The parser now expands markers, fails closed for malformed
or excessive repeats, and has a CPU regression covering instruction classes and
load-to-wait distance. `scripts/audit_mb050.py` still reproduces both the old and
new counts. The historical UD-014 `n1000` tables are unchanged and their original
assembly dumps were deleted: whether their source dumps contained repeat markers
and the resulting bias remain unknown. The separate `isa_mix` parsing paths also
need review before using repeat-compressed inputs.

To inspect the source format without modifying a corpus, five Control compute
pipelines were requested using `tcc isa extract --session
20261103-080429_control_qf01-density-asm-pilot --driver stock --hash
0016ca8b0b7bc04a --hash 0043dbedb8bce133 --hash 01eeb046c0f5b5bd --hash
02bd038bd40846f8 --hash 033fd5409b2887af`. The first `fossilize-disasm` process
exited -11 before producing a file; the remaining four were not attempted. The
failed command and effective profile are in the session. Current Control corpus
SHA-256 is `aed534724beb12680f78f69d3f858b431ae23d641435cfce7f5378564727c17f`;
the 20261009 stats table used to choose the five has SHA-256
`d775e7d317f305b2b1938b82f60257e32401a5002cb323621376e7921997506c`.
No corpus repeat-rate or corrected title median follows from this failed pilot.
Next: use a recorded single-thread RADV assembly replay of a frozen, hashed sample
and recompute both historical and repeat-aware metrics before mapping MB-050 values.

**Recorded repeat-aware replay:** `tcc isa repeat-audit` now freezes the sampled
pipeline hashes, source/whitelist hashes, stock profile and replayer identity; it
replays one thread under the device lease, retains the assembly log, and produces
legacy and repeat-expanded tables from the same dump. The audit refuses to parse
logs over 128 MiB; failure-line scanning in the replay owner now streams the log.
All runs were untimed, seed 0, 1,000 requested sample entries (or all when fewer).

| Title/session | Selected pipelines | Stats rows / parsed shader rows | Compute rows | Compute rows with changed instruction count | Old → repeat-aware compute SMEM median per 100 |
|---|---:|---:|---:|---:|---:|
| Control `20261103-080756_control_qf01-repeat-full` | 772 | 1,275 / 1,275 | 270 | 41 | 3.718 → 3.718 |
| Cyberpunk `20261103-080902_cyberpunk2077_qf01-repeat-archive` | 1,000 | 2,138 / 1,960 | 101 | 16 | 2.207 → 2.207 |
| Elden Ring `20261103-081021_eldenring_qf01-repeat-full` | 1,000 | 2,037 / 1,949 | 23 | 0 | 4.390 → 4.390 |

The frozen input JSON, selected IDs, CSVs, logs and hashes are retained under
each session's `isa/<label>/` and `logs/`. The old vs new columns are paired by
the same output order, not a shader-identity join. For each title the multiset
of `(instructions, smem_loads)` across the replay's legacy compute rows matches
the corresponding historical `n1000` table (270/270, 101/101 and 23/23). This
supports reproducing that pair of metrics, not per-pipeline identity or unbiased
corpus coverage. Reproduce the multiset comparison and print all CSV hashes with
`./build/venv/bin/python scripts/audit_qf01_repeat_compare.py`. Stats rows exceed parsed rows for the latter two titles; these
are distinct boundaries, and the missing representation is not assumed random.
The replay log contains 83/518/645 repeat markers and 54/387/159 changed shader
instruction counts, respectively; unchanged medians do not mean no rows changed.

Cyberpunk's current corpus refused the frozen selection because one pipeline was
absent; its preserved `data/archive/corpus-before-2026-10-24/cyberpunk2077/corpus.foz`
(SHA-256 `8de2f241a95ce138563a3629058f8a954beba7ed74ee866e0cc19b3ccc7ed552`)
contained the selected sample. No current corpus was modified. Control and Elden
Ring used their current corpora, with hashes recorded in the input manifests.

MB-050's wave64 1/2/4/8-load whole-listing repeat-aware densities are approximately
3.54/4.10/4.93/6.18 per 100 (including descriptor loads); its 1-load point is
near the Control sample median and its 2-load point is near Elden Ring, but none
reaches Cyberpunk's 2.207. These are static whole-program densities with changed
instruction mixes, not matched game workloads or dynamic rates. Wave32 has a
different denominator. Next: add and qualify a longer-work, lower-density fixture
before assigning a best-title candidate; keep MB-050 timing blocked until the
intended comparisons and controls are frozen.

## MB-051 — lower scalar-density candidate and b15 freeze (2026-11-03)

Separate source `kernel_scalar_density_xlong.comp` SHA-256
`d9908e944ed4fedd89101ad08ebccb26be2a7f18c62032f7783175cca6e7696a` retains
the MB-050 probe pattern but does 64 vec2 additions per loop pass. LOADS=1/2/4/8,
stock/stock-wave32 and full/low cases use the same closed-form output. Static
command: `./build/venv/bin/tcc microbench mechanisms --session
20261103-081327_microbench_qf01-mb051-static --mode static --ladder MB-051 --label
mb051_static01`. It passed all 8/8 enforced per-value work gates (128 useful
scalar adds plus two adds per probe load and the selected number of scalar loads)
and 16/16 normal output cases; generic runner negative controls were checked.
Static summary SHA-256 `309f4b42bdd44b58ec0cc86e67a9f0d6885b3c2c4f3bcc4df46c094d2d6329ba`.

`./build/venv/bin/python scripts/audit_mb051.py` reproduces listing hashes, gate
counts and repeat-aware whole-listing densities. Wave64 at LOADS 1/2/4/8 has
4/197, 5/207, 7/225 and 11/261 scalar loads/instructions (2.030/2.415/3.111/4.215
per 100); wave32 has 4/128, 5/136, 7/154 and 11/186 (3.125/3.676/4.545/5.914).
The first two wave64 values bracket Cyberpunk's sampled 2.207; this is a static
whole-listing analogy, not a matched shader or dynamic rate. Descriptor loads are
included in numerator; the compiler/wave and changed instruction mix matter.

The unchanged-shader impulse command `./build/venv/bin/tcc microbench mechanisms
--session 20261103-081410_microbench_qf01-mb051-impulse --mode
scalar-density-impulse --ladder MB-051 --label mb051_impulse01 --profiles
stock@64,stock-wave32@32` passed 8/8 zero-probe cases and 60/60 single-address
impulses across both 64-add passes and wave sizes, with all 64 invocations showing
the exact expected increments and matching compiled identities within each
comparison. Summary SHA-256
`6c90138bdf009d7d412ff80fe05f845eec660958d1e75122e2460f12f2eef883`.
The injected probe uses host-visible device-local memory and a short 128-iteration
test; it does not establish performance or all runtime addresses.

Gate 1 identity: recorded in sessions and hashes above. Gate 2 effect/null: no
timed null yet. Gate 3 coverage: 8/8 listings, 16/16 output cases and 60/60
impulses, limited to named profiles and test geometries. Gate 4: untimed output
and impulse checks pass; quiet isolation and clocks not run. Gate 5: no timing
inference. The `qf01_b15` plan freezes both MB-050 and MB-051 full/low, 10 runs,
actual wave checks and within-ladder contrasts. These cases are eligible for that
exploratory battery after b14; clocked twins and confirmatory timing remain open.

## qf01_b01/b02 correction — per-value A/A noise floors (2026-11-03)

The original quiet report pooled A/A ratios from every ladder value as if they
were independent samples. Values in one run share that run; the pooled sample
size (for example 50 for five values in ten runs) overstated independent evidence
and supplied the same noise floor to every value. `quiet.report` now forms one
reference step-1/step-0 ratio per independent run **for each value**, then uses
the same 2,000-resample, seed-42 whole-run bootstrap and frozen [0.98, 1.02]
margin. Other time and paired-contrast estimators are unchanged. A CPU regression
uses deliberately different value-level A/A ratios and checks ten runs per value.

Reanalysis command: `./build/venv/bin/python scripts/audit_qf01_aa.py` (the
existing `report_aa_fix02` directories must not be overwritten). It records
hashes of plan, original and revised summaries, report code, audit code and every
available input result/step JSON. The original reports remain intact; revised
reports, the hashed audit script used for the reanalysis and the full value-level comparison are in each label's
`report_aa_fix02/`. b01: 41 report rows, 19 value-level A/A checks, **0 changed
reading labels**; per-value A/A medians 0.9980–1.0013, interval half-widths
0.00015–0.00649, all 19 intervals inside the frozen equivalence margin. b02: 38
rows, 19 value-level checks, **1 changed reading label**; medians 0.9971–1.0013,
half-widths 0.00041–0.02424. MB-048.full LOADS=4 and MB-049.full LIVE=32 have
A/A intervals not entirely within the margin.

Specifically, b02 MB-049.full LIVE=32 stock wave64 versus stock-wave32 remains a
median time ratio 0.9894 (95% interval [0.9800, 0.9936], 10 runs), but its own
A/A interval is [0.9778, 1.0263] (10 runs), not the former pooled 50-value
interval [0.9996, 1.0009]. Its reading is **within noise**, replacing the earlier
"faster than reference" label. This does not erase the other reported ratios,
but the earlier batch-wide A/A summaries in the b01/b02 entries are superseded
by these per-value floors. Clocked-twin and confirmatory limitations are unchanged.
The `report_aa_fix02/quiet_source.py` and `analyze_source.py` copies retain the
exact report and bootstrap source versions named by `audit.json`; their hashes
were checked against that manifest after the later plan-coverage changes.

## qf01 runner plan-coverage correction (2026-11-03)

The orchestrator previously dropped plan-refused units from its completion
denominator and could return success for the accepted remainder. `quiet.report`
also omitted those units. Both now retain explicit `refused` entries with zero
valid runs; an all-refused or partially refused batch returns exit 3, and the
denominator includes every planned unit. A resumed explicit unit list must match
the full frozen plan, including refused units; the requested profile and run
budget must also match. New plans record the requested profile and run budget,
including an accurate `both6` claim label. A dry run rejects unknown/duplicate
units rather than silently omitting them. CPU tests cover partial and total refusal,
resume mismatches, and plan metadata; no timing was run for this correction.

`./build/venv/bin/python scripts/audit_qf01_plans.py` hashes and checks the four
recorded b01/b02/b03/retry01 plans: each contains five `ok` units and the
`max,max` rotation, with no plan refusals. This defect therefore did not hide a
refused unit in those plans; b03 remains incomplete for the previously recorded
console-switch and preflight reasons. Their raw reports are unchanged.

The earlier b03 retry plan's source identity no longer matches the current ladder,
runner and `quiet.py` hashes. Once preflight is clear, use a fresh label such as
`qf01_b03_retry02`; do not overwrite or resume the stale `retry01` plan.

## qf01_b01/b02 — retained-run integrity audit (2026-11-03)

`./build/venv/bin/python scripts/audit_qf01_integrity.py --manifest
data/verification/qf01_b01_b02_integrity01.json` independently read 232 unique
input files. For all ten planned units it found 10/10 valid runs, no invalid runs,
both `max` steps with clock `ok` and exit 0, matching run/step/plan identities,
and the complete expected value/slot/repetition matrix with matching batch size,
reported code digest, subgroup and finite positive duration. The input-hash map's
SHA-256 is `ba97b64235242732c13c916f63a56eb26a69d90e211e13b612eb6406aaf69eb8`;
the manifest and a hash-matched source copy are retained in `data/verification/`.
These checks do not establish the clocked-twin or causal interpretation gates.

The previous `quiet.collect` trusted `valid: true` and step-file count without
independently checking the frozen identities or repetition matrix. It now rejects
and lists a run if quiet-step status, profile, clock, plan, run/unit/block identity,
row coverage, code, subgroup, batch or duration is inconsistent. Malformed JSON or
row types also fail closed. Tests inject mismatched clocks, plans, block indices,
missing/duplicate rows, code, subgroup, NaN and malformed row/step types. This
protects future batches from producing plausible numbers out of inconsistent data.

`./build/venv/bin/python scripts/audit_qf01_collector.py` checked the frozen input
hash manifest, reran the stricter collector, and produced `report_integrity03/`
for each batch: **5/5 units and all 41 b01 / 38 b02 rows exactly match the
per-value A/A-corrected `report_aa_fix02` JSON**. Original reports were not
modified. A first `report_integrity01` b01 attempt falsely flagged a comparison
because Python tuples were compared directly to JSON lists; its persisted JSON
matched. The audit now compares normalized JSON and reran under fresh labels;
the retained `report_integrity02/` and `report_integrity03/` contain hashes and
source copies. The current b03 retry must still use a fresh plan because the
collector source changed after `retry01`.

## qf01 preflight before rehearsal (2026-11-03)

The earlier `qf01_b03_retry01` planned and rehearsed five units before the
root-visible quiet preflight rejected `gnome-text-edit`; those rehearsals are not
quiet-run data. The orchestrator now runs the existing read-only helper preflight
before creating a session, calibrating or rehearsing a plan. If calibration is
needed, it checks calibration mode first and checks the requested profile again
after calibration. A missing reference with `--skip-calibration`, malformed
preflight output, or a blocker stops the run. A blocked battery dry-run now exits
nonzero. The quiet-run owner still repeats its own preflight immediately before
detaching; the early check does not substitute for that later check.

CPU tests cover a blocker stopping before session/plan creation, malformed helper
output, calibration/profile rechecking, and dry-run exit status. A live invocation
of `./scripts/run_quiet_battery.sh --units
MB-048b.full,MB-048b.low,MB-048c.low,MB-049.low,MB-039u.full --label
qf01_b03_retry02 </dev/null` returned exit 1 at the read-only preflight, naming
`gnome-text-edit` as an unrecognized GPU client. No `retry02` plan, rehearsal or
measurement was created. This check does not relax the client list; resume with
that fresh label after the client closes.

## qf01_b03_retry02 — b03 completed (`max`, 2026-11-03)

The user closed `gnome-text-edit`; the unchanged preflight then passed with no
`--keep-client` exemption. Label `qf01_b03_retry02` (fresh plan; the failed
`qf01_b03` and `qf01_b03_retry01` records are retained). Units MB-048b.full,
MB-048b.low, MB-048c.low, MB-049.low and MB-039u.full in one pack: **50/50
unit-runs valid on the first attempt**, 6m55s, every step `clock: ok`. Retained-run
audit: `scripts/audit_qf01_integrity.py --labels qf01_b03_retry02` (new option;
default unchanged) passes, 111 hashed inputs, manifest in
`qf01_b03_retry02/report_integrity01/audit.json`. CV 0.03–1.10%; every per-value
A/A interval lies inside the frozen [0.98, 1.02] margin (widest MB-049.low
LIVE=64, [0.987, 1.008]). Clock-held exploratory (no clocked twin qualified).
Readings (median time ratios, run-resampled 95% intervals):
- **MB-048b.full** (scalar loads at a dispatch-fixed index): wave64/wave32 0.938
  [0.934, 0.944] at 1 load, **0.636 [0.635, 0.636] at 16**; 16 vs 1 load 3.34×
  (wave32), 2.27× (wave64). Medians against b02's MB-048.full (unpaired, other
  batch): 391 vs 476 µs (wave32) and 248 vs 300 µs (wave64) at 16 loads. Removing
  the per-pass index arithmetic shortens the pass but **does not remove the
  wave-size gap** (0.64 here, 0.63 in MB-048), so that gap is not index
  arithmetic. The per-wave scalar-load issue explanation remains a candidate.
- **MB-048b.low**: wave-size equivalent (1.002–1.004); 16 vs 1 load 2.17×
  (MB-048.low, b02: 2.44×).
- **MB-048c.low** (hoisted): 16 vs 1 load 1.92–1.93×, wave-size equivalent; 589–591
  µs at 16 against MB-048b.low's 1108–1110 µs in the same runs (medians): at low
  occupancy, keeping the 16 loads in the loop roughly doubles the pass.
- **MB-049.low** (live accumulators, low occupancy): time vs LIVE 8 is 0.69/0.47/0.39
  (wave64) and 0.57/0.40/0.28 (wave32) at LIVE 16/32/64: with few waves, independent
  accumulators buy a lot (b02 full occupancy: 0.86–0.95). **Wave64/wave32 1.13,
  1.37, 1.33, 1.59** at LIVE 8–64; LIVE 128 (scratch 1792/1024 B) is 24.1×/26.9×
  LIVE 8 and wave-size equivalent (1.013). Static record
  (`static_MB-049_20261102`): equal VGPRs per slot; wave64 has 0 VOPD, wave32
  31/63/127/255 at LIVE 8–64. Candidate: wave32's dual-issue pairs supply the
  instruction-level parallelism that, at full occupancy, other waves supply.
  Not isolated here → **MB-049v** (below).
- **MB-039u.full**: serial/independent 1.034 [1.032, 1.034] (wave64), 1.049 [1.044,
  1.054] (wave32), against 1.89–1.90 at low occupancy (b02): full occupancy hides
  the FP32 dependency chain almost entirely. Wave64 0.807–0.819× wave32 here,
  wave-size equivalent at low.

Gates: identity (plan, retained-run audit) PASS; coverage 50/50 PASS; execution and
clock PASS; interpretation exploratory (no clocked twin, single battery).

**MB-049v (new ladder, static audit passed):** MB-049's kernel at LIVE 8/32/64,
cases low and full, slots stock, stock-wave32 and `stock-wave32-novopd`. Static
audit `static_MB-049v_20261103` (session `20261103-085847_microbench_mb049v-static-audit`):
exact outputs; novopd has 0 VOPD with VGPRs (24/72/144) and subgroups per SIMD
(16/16/10) equal to stock-wave32, and the same instruction count as wave64. The
stock-wave32 vs novopd contrast therefore changes dual-issue pairing only (with
instruction count, which pairing itself removes). Queued after b15.

## qf01_b04 — occupancy, divergence and LDS-stride ladders (`max`, 2026-11-03)

Units MB-013a.full, MB-013b.full, MB-014.full, MB-014.low (pack 1) and MB-015.full
(pack 2): **50/50 unit-runs valid on the first attempt**, every step `clock: ok`;
pack run time 52.9–53.0 s and 24.0–24.4 s. Retained-run audit
(`audit_qf01_integrity.py --labels qf01_b04`) passes, 121 hashed inputs,
`qf01_b04/report_integrity01/audit.json`. CV 0.01–1.38%; every per-value A/A
interval inside [0.98, 1.02] (widest MB-013b.full LDS=0, [0.986, 1.007]).
Untimed static audits `qf01_b04_static_{013b,014,015}` (session
`20261103-083301_microbench_qf01-b04-static-audit`) validated exact outputs and are
used below only for emitted-code and resource facts. Clock-held exploratory.
- **MB-013a.full** (per-lane random DRAM chain, occupancy set by LDS): 49.0 ms at
  every LDS value, ≤1.9% from LDS=0, wave-size equivalent. This reproduces the
  bandwidth-bound null the kernel header records (each lane chases its own line,
  so even one wave per SIMD keeps the DRAM busy). It does not answer the
  occupancy question for latency; MB-013c (b01: 3.34–3.39× at 64 KiB) is the
  latency-bound replacement. No new ladder.
- **MB-013b.full** (dependent FP32 FMA chain, occupancy set by LDS; static
  subgroups per SIMD wave64 32/8/4/2/2, wave32 16/8/4/2/1 at 0/8/16/32/64 KiB, code
  otherwise fixed): time vs LDS=0 is 1.02/1.30/2.08/**4.30** (wave64) and
  0.98/1.10/2.00/**3.41** (wave32) at 8/16/32/64 KiB. Wave64/wave32 0.79, 0.83,
  0.94, 0.83, 1.00. Answer to the ladder's question under these conditions: the
  dependency chain is hidden down to the 8 KiB setting; from 16 KiB (wave64) or
  32 KiB (wave32) the time rises steeply. Together with MB-039u (full 1.03–1.05×
  vs low 1.89–1.90×), the sequence is: **VALU latency is an occupancy problem only
  below a few resident waves per SIMD**. This is the occupancy-only counterpart
  MB-049 lacked (its ILP and register demand change together).
- **MB-014** (branch divergence, 16 FMA steps per side; static: equal instruction
  count and 4 branches in every slot). Time vs uniform, low occupancy: alternate
  lanes, one-in-four and one-per-workgroup all **1.25–1.28×** in both wave sizes;
  **lane-32 split: wave32 1.004, wave64 1.250**, so the split costs wave64 exactly
  the full divergence penalty and wave32 nothing, as designed. Full occupancy:
  divergent patterns 1.56–1.59× (wave32) and 1.26–1.30× (wave64); split 0.996
  (wave32) vs 1.26 (wave64). Wave64/wave32 0.80 uniform, 0.65–0.66 divergent,
  1.014 split. The divergent cost is below the doubled FMA work in every case;
  why wave32 pays more at full occupancy is not tested.
- **MB-015.full** (LDS stride, write-barrier-read): time vs stride 1 is
  1.02/1.07/1.29/2.36/**4.58/4.58** (wave32) and 1.03/1.11/1.48/2.70/**5.23/5.24**
  (wave64) at stride 2/4/8/16/32/64; times saturate at stride 32 (32 and 64 equal
  within 0.1%). Candidate, not tested: the conflict degree stops growing at 32,
  consistent with 32 distinct banks per access. **Set-up limitation for the wave
  contrast:** with 64-invocation workgroups a wave64 workgroup is one wave, and
  the wave64 listing has **0 `s_barrier`** (wave32: 9, each preceded by
  `s_waitcnt_depctr`). Wave64/wave32 0.875–0.905 at strides 1–4 therefore mixes
  barrier elision with wave size; at strides ≥8 both converge (1.000–1.005),
  where conflicts dominate. The per-slot stride readings stand; the wave contrast
  is not a barrier or wave-size effect by itself. The runner fixes
  `LOCAL_SIZE = 64`, so a two-wave wave64 control needs runner work; the ordered
  LDS controls MB-044/044b/044c already isolate barrier presence and remain
  timing-blocked pending qualification. The MB-015b address/synchronization
  correction is unaffected.

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory (no clocked twin, single battery).

## qf01_b05 — transcendental, load-clause and instruction-cache ladders (`max`, 2026-11-03)

Units MB-016.full, MB-017.low, MB-017b.full (pack 1), MB-017.full and MB-018.low
(pack 2): **50/50 unit-runs valid on the first attempt**, every step `clock: ok`,
packs 49.4 s and 50.5 s. Retained-run audit passes (121 hashed inputs,
`qf01_b05/report_integrity01/audit.json`). CV 0.01–0.87%; every per-value A/A
interval inside [0.98, 1.02] (widest MB-018.low BODY=4096, [0.996, 1.010]).
Clock-held exploratory.
- **MB-016.full** (exp2 chains; MODE 0 one chain, 1 four interleaved chains, 2
  VALU_TRANS_USE): four chains 0.934× one chain (wave32) at full occupancy, against
  b01's low-occupancy 2.03× the other way round (one chain vs four): with many
  waves, ILP inside a wave buys almost nothing. Forced full dependency waits cost
  1.11×/1.21×/1.07× (MODE 0/1/2) here vs 1.60×/3.00×/1.93× at low (b01). Wave64
  1.02×/0.96×/0.99× wave32 (low: 1.14–1.17×).
- **MB-017** (independent L2 loads grouped before one wait). **Full:** time scales
  with the load count (1.97/3.87/7.72/15.4× at 2/4/8/16), i.e. throughput-bound;
  forced waits ≤1.008×, no scheduling 1.022–1.024×. **Low:** 1.35/2.63/5.24/10.47×;
  forced waits cost 1.07/1.41/1.36/1.32/1.30× at 1/2/4/8/16 loads, no scheduling is
  equivalent up to 2 loads then 1.19/1.27/1.31× at 4/8/16. Clauses and scheduling
  matter only when few waves are resident.
- **MB-017b.full** (4 L2 loads, occupancy set by LDS): forced waits are equivalent
  (0.998–1.014×) from 0 to 32 KiB and cost **1.347× only at 64 KiB**; the stock
  time is flat (≤0.3%) across LDS. Answer to the ladder's question: only at the
  lowest occupancy tested do forced waits reach AC6's replayed +25–34%.
- **MB-018.low** (loop body size): time per step vs BODY 64 falls to 0.69–0.72× at
  BODY 1024–4096 (loop overhead amortized), then rises to **1.38× (wave64) /
  1.52× (wave32) at BODY 8192**, about 2.2× BODY 4096. Static code size from
  `qf01_b06_static_018` (all 15 hashes match the timed code of b05 and b06; the
  older `s1-mb-018` matched only stock-wave32): 18,708 B at BODY 4096 and 37,140 B
  at 8192, so the cliff lies where the body passes the
  32 KiB instruction cache. VOPD vs novopd is equivalent at the cliff (0.999) and
  1.005–1.029 below it. In that record VOPD does **not** shrink the code (4,108
  VOPD at 8192, +16 B vs novopd): its "denser encoding" premise does not hold for
  this body. Wave64 1.13–1.18× wave32 below the cliff, 1.03× at it. This replicates the
  2026-10-25 exploratory record (cliff 1.58×, VOPD saves no bytes) under the
  quiet protocol.

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b06 — instruction cache at full occupancy, subgroup ops, store policy, mask hazards (`max`, 2026-11-03)

Units MB-018.full_ic, MB-019.full, MB-020.full, MB-023.full (pack 1) and MB-023.low
(pack 2): **50/50 unit-runs valid on the first attempt**, every step `clock: ok`.
Retained-run audit passes (121 hashed inputs, `qf01_b06/report_integrity01/`).
CV 0.02–0.58%; every per-value A/A inside [0.98, 1.02] (widest MB-018.full_ic
BODY=8192, [1.000, 1.015]). Fresh untimed static audit `qf01_b06_static_018`
(session `20261103-094531_microbench_qf01-b05-b06-static-audit`): exact outputs,
hashes equal to the timed MB-018 code in b05 and b06. Clock-held exploratory.
- **MB-018.full_ic** (480 workgroups, many waves): time vs BODY 64 0.93–0.96 up to
  BODY 4096 and **0.98–1.02 at 8192**: no cliff once many waves share the fetched
  lines (low occupancy, b05: 1.38–1.52×). Wave64 0.94–0.97× wave32; VOPD off
  1.02–1.07×. Replicates the 2026-10-25 record (full_ic 1.03).
- **MB-019.full** (subgroup ops, size pinned per pipeline): wave64 is faster for
  every operation, 0.79–0.90× wave32 (add 0.86, inclusive scan 0.88, shuffleXor
  0.90, broadcastFirst 0.79, max 0.86). The kernel header's premise (wave64 needs
  extra cross-half steps) does not show up as a cost at full occupancy; per-wave
  work halving is a candidate, not tested. Relative to subgroupAdd, the scan costs
  1.08–1.10×, shuffleXor 0.36–0.38× and broadcastFirst 0.37–0.40×; max equals add.
- **MB-020.full** (store cache policy): QUAL 0/1/2 (none/coherent/volatile) times
  equal within 0.03%, and the plan records **one code hash for all three**: ACO
  emits identical stores for the three qualifiers here. The ladder's first
  question is answered statically (no change of cache-policy bits for these
  stores); the timing contrast is a null by construction, not a measured
  equivalence of policies. No rerun; a policy contrast would need a qualifier or
  extension that changes the emitted bits (not designed).
- **MB-023** (compare-written lane masks read by `v_cndmask`): time vs 1 mask, full:
  1.33/1.93/3.39× (wave32) and 1.51/2.15/3.62× (wave64) at 2/4/8 masks; low:
  1.32/1.36/2.04× (wave32) and 1.70/2.10/3.27× (wave64). **Wave64/wave32 at low
  occupancy 1.00/1.29/1.54/1.60** at 1/2/4/8 masks (full: 1.01/1.15/1.13/1.08).
  Corpus link (Track A2): mask-heavy code costs wave64 more, most when few waves
  are resident. Static audit `qf01_b07_static_023` (hashes equal to the timed
  code): wave64 has 3 `s_waitcnt_depctr` at 2–8 masks (0 at 1), wave32 none;
  see qf01_b07 for what removing them does.

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b07 — lane-mask remedies and TransUse placement (`max`, 2026-11-03)

Units MB-023b.full, MB-023b.low, MB-023c.full, MB-023c.low (pack 1) and MB-024.full
(pack 2): **50/50 unit-runs valid on the first attempt**, every step `clock: ok`.
Retained-run audit passes (121 hashed inputs, `qf01_b07/report_integrity01/`).
CV 0.02–0.10%; every per-value A/A inside [0.98, 1.02] (widest MB-024.full GAP=2,
[0.996, 1.001]). Untimed static audits `qf01_b07_static_{023,023b,023c,024}`
(session `20261103-095853_microbench_qf01-b06-b07-static-audit`): exact outputs;
hashes equal to the timed code (MB-023 8/8 in b06; MB-023b 8/8, MB-023c 12/12,
MB-024 12/12 in b07). Clock-held exploratory.
- **The wave64 lane-mask cost is not the hazard waits.** MB-023b (selects built
  from bits) has **0 `s_waitcnt_depctr` in wave64** at every MASKS value (MB-023:
  3 at 2–8), yet at low occupancy wave64/wave32 is still 1.10/1.29/1.59/1.57 at
  1/2/4/8 masks (MB-023, b06: 1.00/1.29/1.54/1.60). At full occupancy 1.04–1.05.
  Removing the waits does not remove the gap; it also makes both wave sizes slower
  than MB-023 at most mask counts (b06 medians, unpaired: wave32 low 643 vs 657 µs
  at 1 mask, 1749 vs 1341 µs at 8), so the bit construction is not a remedy here.
  The remaining wave64 cost is unexplained (candidate: per-wave issue of the
  select sequence, not tested).
- **MB-023c (`maskvcc` ACO patch)** spreads masks over SGPR pairs but removes only
  one of three waits (3→2 at 2 and 4 masks, 3→3 at 8; hashes differ from stock at
  every value, so the patch applies, but partially). Timing against stock wave64:
  low 1.026/1.021/1.000 at 2/4/8 and **1.242 at 1 mask**; full 1.029 at 1, 1.000–
  1.002 otherwise. Wave32 stays 0.63–0.78× wave64 at low. At 1 mask the listing
  differs only in encoding (`v_cmp_class_f16_e64`/`v_cndmask_b32_e64` with
  `s[6:7]` instead of the 4-byte VCC forms) and `s_set_inst_prefetch_distance`
  1 instead of 2; the regression's cause is a candidate among those two, not
  tested. The compiler remedy as written does not recover the wave64 cost.
- **MB-024.full** (independent FMAs after a transcendental's use, GAP 0–6): time vs
  GAP 0 1.03–1.44× (wave64) and 1.08–2.17× (wave32), growing with the added work;
  wave64 0.68–0.98× wave32 (0.68 at GAP 6). Static: `s_waitcnt_depctr` 8 at GAP
  0–2 and 5–7 at GAP 3–6 in both wave sizes: **ACO only partly fills the gap
  with the independent work**; most TransUse waits remain. Every remaining wait is
  an `s_waitcnt_depctr 0xfff` immediately after a `v_exp_f32` (listing check);
  MB-024b (the gap filled by hand) is in qf01_b08.

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b08 — TransUse source remedy and descriptor-heap footprint (`max`, 2026-11-03)

Units MB-024.low, MB-024b.full, MB-024b.low (pack 1), MB-025.full and MB-025.low:
**50/50 unit-runs valid on the first attempt**, every step `clock: ok`.
Retained-run audit passes (`qf01_b08/report_integrity01/`). CV 0.01–0.09%; every
per-value A/A inside [0.98, 1.02]. Untimed static audits
`qf01_b08_static_{024b,025}` (session `20261103-101250_microbench_qf01-b08-static-audit`):
exact outputs, hashes equal to the timed code (12/12, 10/10). Clock-held exploratory.
- **MB-024.low**: time vs GAP 0 0.94–1.05× (wave64), 0.95–1.05× (wave32): at low
  occupancy the added independent FMAs are nearly free (GAP 3–4 is even 3–6%
  faster). Wave64 1.13–1.20× wave32.
- **MB-024b (the gap filled by hand in the source) does not remove the waits:** its
  listings keep 8/8/8/6–7/6/4–5 `s_waitcnt_depctr` at GAP 0–6 (MB-024: 8/8/8/6–7/
  5–6/5–6), each an `s_waitcnt_depctr 0xfff` directly after `v_exp_f32`. Only 3
  of 12 codes are identical to MB-024, so the source order reaches the compiler,
  but the scheduler places the wait right after the transcendental and moves the
  filler. Timing follows: full occupancy within 0–2% of MB-024 (GAP 6: 479 vs
  489 µs wave32), low GAP 6 0.93× (wave32) and 0.96× (wave64) of MB-024 (medians,
  same batch). The source remedy is not effective under ACO's scheduling; a
  compiler change would have to keep the filler between the transcendental and
  its use (not built).
- **MB-025** (loop-varying descriptor-heap index; static: same 73/63 instructions
  for HEAP ≥64, 1 clause, 0 depctr): time vs one descriptor, full: 1.02–1.05×
  up to 1,024 descriptors, **1.31–1.33× at 16,384 and 65,536**; low: 1.22–1.26×
  at 64–1,024, 1.74–1.81× at 16,384, **2.30–2.41× at 65,536**. Wave64 1.02–1.07×
  wave32. The footprint, not the instruction stream, sets the cost (the code is
  the same from 64 descriptors up); few resident waves expose it most. MB-025b
  (software pipelining) runs in b09.

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b09 — heap pipelining, FMA and FP16 chains; MB-037u (`max`, 2026-11-03)

Units MB-025b.full, MB-025b.low, MB-039.full, MB-037.fp16_full, MB-037.fp16_low:
**50/50 unit-runs valid on the first attempt**, every step `clock: ok`.
Retained-run audit passes (`qf01_b09/report_integrity01/`). CV 0.01–0.37%; every
per-value A/A inside [0.98, 1.02]. Clock-held exploratory.
- **MB-025b** (descriptor heap with software pipelining) against MB-025 (b08,
  unpaired medians): full 0.97× at 16,384/65,536 descriptors; low 0.78× at 1,
  0.84–0.85× at 64–1,024, 0.90× at 16,384, **0.92× at 65,536** (both wave sizes).
  Pipelining recovers 3–22%, most at low occupancy, but the footprint growth
  remains (2.66–2.82× of one descriptor at 65,536, low). One anomaly: full,
  HEAP 64, wave32 is 1.20× its HEAP 1 (wave64 1.05×); not investigated.
- **MB-039.full**: serial 1.022× (wave64) and 0.966× (wave32) of independent: the
  same loop-bound signature as MB-039.low (b01). MB-039u (b02/b03) already
  answers the chain question: 1.03–1.05× full, 1.89–1.90× low.
- **MB-037 is set up wrong for timing.** FP16 serial vs independent is 1.004×
  (fp16_full, 73 µs per dispatch) and 1.035–1.050× (fp16_low, **6.7 µs** per
  dispatch). Binary16's exact-integer bound (2048) caps the fp16 cases at 256
  iterations of 4 vec2 adds, so launch and loop control dominate. MB-037's own
  question (do the dependencies survive compilation) is static and stands; its
  timing does not measure FP16 chain latency. **Added MB-037u**
  (`kernel_fp16_chains_unrolled.comp`): each pass keeps MB-037's 4 net `+= step`
  (the oracle contract) and adds 7 exact `+= step; -= step` pairs per chain,
  60 vec2 operations per pass (one 60-deep chain, or four of 15). The bound is
  on net additions, so every intermediate stays below final + step < 2048 and
  each operation is exact. Static audit `static_MB-037u_20261103` (session
  `20261103-102243_microbench_mb037u-static-audit`): exact outputs in every slot;
  frozen work-loop gate **120/120 scalar FP16 add/sub per pass** (no pair folded)
  in all four slots; 31 dependency hints in serial vs 11 independent. MB-037 is
  unchanged. Queued with MB-049v (b16).

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b10 — FP32 add chains and permutation reads (`max`, 2026-11-03)

Units MB-036.full, MB-036.low, MB-033-small.full, MB-033-small.low,
MB-033-medium.full: **50/50 unit-runs valid on the first attempt**, every step
`clock: ok`. Retained-run audit passes (`qf01_b10/report_integrity01/`). CV
0.02–0.56%; every per-value A/A inside [0.98, 1.02] (widest MB-036.full SERIAL=0,
[1.000, 1.006]). Clock-held exploratory.
- **MB-036 is loop-bound like MB-039 was.** Serial vs independent FP32 adds:
  1.016× (wave64) / 1.024× (wave32) full; 1.20× / 1.34× low. Four vec2 adds per
  pass (source check). Its question (do the dependencies survive compilation)
  is static and stands. **Added MB-036u** (`kernel_fp32_chains_unrolled.comp`,
  32 vec2 adds per pass, step 32, same oracle contract). Static audit
  `static_MB-036u_20261103` (session `20261103-103824_microbench_mb036u-static-audit`):
  exact outputs; frozen work-loop gate **64/64 scalar FP32 adds per pass** in all
  four slots; 20/17 dependency hints in serial vs 2/6 independent. MB-036 is
  unchanged; MB-036u is queued in b16.
- **MB-033 (stored dependent vs independent permutation reads).** 64 KiB probe:
  full 0.995× (wave64) / 0.983× (wave32), so with a cache-resident probe and many
  waves the dependency costs nothing; low **1.33× / 1.49×**. 1 MiB probe, full:
  **dependent 0.85× (wave64) / 0.95× (wave32) of independent**, i.e. faster (low,
  b01: 1.30–1.32× slower). Candidate, not tested: at full occupancy the
  independent reads put more lines in flight than the 1 MiB set's cache share
  sustains, and serialization reduces contention. Wave64 0.86–0.97× wave32 except
  medium independent (1.07×).

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b11 — large permutation reads and index-derived dependency (`max`, 2026-11-03)

Units MB-033-large.full, MB-033-large.low, MB-032-small.full, MB-032-small.low,
MB-032-large.full: **50/50 unit-runs valid on the first attempt**, every step
`clock: ok`. Retained-run audit passes (`qf01_b11/report_integrity01/`). CV
0.02–0.29%; every per-value A/A inside [0.98, 1.02]. Clock-held exploratory.
- **MB-033-large** (16 MiB probe): dependent vs independent 1.022–1.027× full
  and **0.82× (wave32) / 0.92× (wave64) low**; 17.7–19.6 ms per dispatch in all
  four slots. With a DRAM-resident set, serializing the reads costs nothing and
  at low occupancy is faster (the same direction as MB-033-medium full, b10).
- **MB-032** (four reads per pass; dependent: each index comes from the loaded
  word; independent: `(base + i·67) & MASK`; the same address sequence).
  64 KiB: low **1.88× (wave64) / 2.01× (wave32)**, as designed, but full
  **0.465× / 0.503×**: the dependent variant takes half the independent time.
  16 MiB, full: 2.28× / 2.34×. The 64 KiB full reversal is not explained by
  index arithmetic alone (both variants compute `expected_index` for the
  mismatch check). Static audit `qf01_b12_static_032-small` (session
  `20261103-104858_microbench_qf01-b11-b12-static-audit`, hashes 4/4 equal to the
  timed code): the independent variant issues its four reads in **one clause**
  (79/74 instructions); the dependent variant has no clause and 19 dependency
  hints (109/104). The code is as designed, so the reversal is a memory-system
  observation: four clause'd reads per wave from a cache-resident 64 KiB set at
  full occupancy take twice as long as the serialized chain. Candidate (not
  tested): per-wave bursts of clause'd reads contend in the texture/L0 path.

Gates: identity, coverage (50/50), execution and clock PASS; interpretation
exploratory.

## qf01_b12 — indexed-locality ladders (`max`, 2026-11-03)

Units MB-032-large.low, MB-031.full, MB-031.low, MB-030.full, MB-030.low:
**50/50 unit-runs valid on the first attempt**, every step `clock: ok`.
Retained-run audit passes (`qf01_b12/report_integrity01/`). Static audits
`qf01_b12_static_{030,031}` (session `20261103-104858_microbench_qf01-b11-b12-static-audit`):
exact outputs, hashes 8/8 equal to the timed code. Clock-held exploratory.
- **MB-032-large.low**: dependent 2.68× (wave64) / 2.96× (wave32) independent;
  with MB-032-large.full (b11, 2.28–2.34×), index-derived dependency serializes
  DRAM-resident reads in both occupancies.
- **MB-031** (volatile indexed reads): 36.6–37.1 ms in every RANGE, case and wave
  size (all within 0.5%): volatile reads cost the same whatever the repeated
  address set. Static: RANGE 0 keeps the full load structure (70/66
  instructions); RANGE 2–8 101/97.
- **MB-030** (non-volatile indexed reads; static: RANGE 2/4/8 compile to the same
  structure, 101/97 instructions and one clause, RANGE 0 to 51/46 with fewer
  reads). **Timing is erratic and wave-size dependent with the code fixed:**
  full: RANGE 2–8 3.4–3.8× RANGE 0, wave64 0.96× wave32. Low: wave64 **12.06×**
  wave32 at RANGE 2 (28.6 vs 2.37 ms), then wave64 0.60× / 0.52× wave32 at RANGE
  4/8, where wave32 reaches the volatile MB-031 level (35–37 ms). **Two cells are
  unresolved** under the frozen gates: full RANGE 0 (A/A [0.974, 1.010],
  inconclusive) and low RANGE 8 wave32 (CV 2.39% > 2%, A/A [0.968, 1.063]). The
  other cells are stable (CV ≤0.39%), so the swings are reproducible across ten
  runs, but their cause is a memory-system effect of the address pattern per
  wave (candidates: cache-set or channel conflicts of the repeated address
  set), not the instruction stream. MB-030 answers its compile question
  statically; its timing needs a dedicated address-pattern ladder before any
  mechanism claim (not designed).

Gates: identity, coverage (50/50), execution and clock PASS; MB-030 two cells
unresolved (noise gates); interpretation exploratory.

## qf01_b13 — lane-stride ladders (`max`, 2026-11-03)

Units MB-029.stride_full, MB-029.stride_low, MB-028.stride_low, MB-027.full,
MB-027.low: **50/50 unit-runs valid on the first attempt**, every step `clock: ok`.
Retained-run audit passes (`qf01_b13/report_integrity01/`). Clock-held
exploratory. Times below are vs stride 1 within each slot.
- **MB-029.stride_full** (lane stride with a persistent mismatch flag): wave32
  1.93/2.41/3.12/**5.05**/3.90/4.10×, wave64 1.23/1.69/2.59/**5.05**/3.99/4.31× at
  stride 2/4/8/16/32/64; wave64 0.58–0.95× wave32. The peak at stride 16 and the
  fall at 32/64 **replicate MB-028.stride_full (b01: 5.0–5.1× at 16, 4.0–4.4× at
  32/64)** in a second kernel variant, so the non-monotonic shape is not a
  property of one kernel's code.
- **MB-029.stride_low** / **MB-028.stride_low**: at low occupancy stride is
  nearly free up to 8 (≤3.4%); then MB-029 1.08–1.24×. MB-028: **wave32 stays
  flat (≤0.7%) up to 32** and is 1.15× at 64, while **wave64 rises from stride 8:
  1.04/1.21/1.39/1.35×** (wave64/wave32 up to 1.38). With few waves, the
  per-wave address spread costs wave64 (64 lanes per access) and not wave32.
- **MB-027** (four unchecked loads, 16 MiB probe): full 1.82–2.20× at 2,
  3.8–4.4× at 4, 7.6–8.6× at 8, 17.4–17.8× at 16, 14.6–17.0× at 32, 29–32× at 64:
  near-linear in stride (each lane touches its own line once the stride passes
  the line), with the same dip at 32. Low: ≤1.2× up to 4, 1.7–1.8× at 8,
  1.3–1.7× at 16, 3.2–3.5× at 32. **Unresolved cells:** low STRIDE 64 (CV
  3.16%/2.04% > 2%; A/A [0.982, 1.085]) and low STRIDE 8 (A/A [1.004, 1.026],
  inconclusive). MB-027 is the unchecked original; the checked MB-028/MB-029
  are the interpretable variants.

Gates: identity, coverage (50/50), execution and clock PASS; MB-027.low two cells
unresolved (noise gates); interpretation exploratory.

## qf01_b14 — select forms and the fixed-index heap control (`max`, 2026-11-03)

Units MB-026.full, MB-026.low, MB-025c.full, MB-025c.low: **40/40 unit-runs valid
on the first attempt**, every step `clock: ok`. Retained-run audit passes
(`qf01_b14/report_integrity01/`). CV 0.02–0.07%; every per-value A/A inside
[0.98, 1.02]. Clock-held exploratory. This completes b01–b14 of the full battery.
- **MB-025c** (heap index fixed for the dispatch, the reload LICM could hoist):
  full 1.013–1.018× from 1 to 65,536 descriptors (MB-025: 1.31–1.33×); low
  1.16–1.20× (MB-025: 2.30–2.41×). With a dispatch-uniform index the footprint
  hardly matters; the loop-varying index (the vkd3d-proton pattern) carries most
  of MB-025's growth. Same batch structure as b08, unpaired.
- **MB-026** (conditional vs bitwise select with distinct values; four distinct
  codes): bitwise 1.14× (wave64) / 1.16× (wave32) of conditional at full; at low
  0.88× (wave64) and 0.99× (wave32). Wave64 0.92–1.03× wave32.

Gates: identity, coverage (40/40), execution and clock PASS; interpretation
exploratory.

## qf01_b15 — frozen corpus-density comparison MB-050/MB-051 (`max`, 2026-11-03)

Run exactly as frozen in the batch plan (`max,max`, 10 valid runs per unit, full
1/2/4/8 LOADS ladders, stock/stock-wave32). **40/40 unit-runs valid on the first
attempt**, every step `clock: ok`; recorded subgroups 64/32 in every unit, so the
wave contrast is usable. Retained-run audit passes (`qf01_b15/report_integrity01/`).
Reference CV ≤0.57% (no cell unresolved); every per-value A/A inside [0.98, 1.02]
(widest MB-050.full LOADS=2, [0.996, 1.014], half-width 0.009). Exploratory.
- **Primary (wave64/wave32 at each LOADS).** MB-051 (64 adds per pass, the
  lower density): full 0.999/1.000/0.989/0.985, low 1.001–1.003, **all
  equivalent**. MB-050 (the longer-loop density candidate): low 1.001–1.003,
  equivalent; full 0.991/1.003/1.002 at LOADS 1/2/4 and **0.909 [0.905, 0.912] at
  LOADS 8**, beyond twice its A/A half-width (0.006). So at these calibrated
  densities the wave32 scalar-load penalty MB-048 showed (wave64 0.63× at 16
  loads, b02) **appears only at MB-050's top density at full occupancy** and is
  absent at MB-051's.
- **Secondary (vs LOADS 1, same ladder, case and slot).** MB-051: full 1.006–1.064×,
  low 1.007–1.161× at LOADS 2–8; MB-050: full 1.002–1.171× (wave32 1.171 at 8,
  wave64 1.078), low 1.021–1.277×. More LOADS also adds address arithmetic and
  probe additions (frozen caveat): these are not isolated scalar-load costs.
- **Reading for the corpus link.** MB-048's large wave-size effect was produced at
  densities above the sampled title medians; at the calibrated, lower densities
  it shrinks to ≤9% and only at the highest LOADS. This tempers the b02
  framing ("RADV's wave32 preference would cost most exactly there"): under the
  tested static-density analogy the cost is small. Absolute MB-050/MB-051 times are
  not compared (different useful work and loop budgets); the static density is
  descriptive, not a game-workload or dynamic-instruction match; clocked twins
  remain unqualified.

Gates: identity, coverage (40/40), execution and clock PASS; frozen comparison
reported as specified; interpretation exploratory.

## qf01_b16 — MB-049v answers the VOPD question; MB-036u.low (`max`, 2026-11-03)

Units MB-049v.low, MB-049v.full, MB-036u.low: **30/30 unit-runs valid on the
first attempt**, every step `clock: ok`. Retained-run audit passes
(`qf01_b16/report_integrity01/`). CV 0.02–0.68%; every per-value A/A inside
[0.98, 1.02] (widest MB-049v.low LIVE=64, [0.988, 1.006]). The timed code is
the code of the static audit `static_MB-049v_20261103` (equal VGPRs and subgroups
per SIMD between stock-wave32 and novopd; novopd 0 VOPD). Clock-held exploratory.
- **MB-049v.low: wave32's lead at low occupancy is its VOPD dual issue.**
  novopd/stock-wave32 = **1.142, 1.334, 1.593** at LIVE 8/32/64, matching
  wave64/wave32 = 1.131, 1.323, 1.585 (b03 MB-049.low: 1.13, 1.33, 1.59); novopd's
  times equal wave64's within 1% (221 vs 219, 103.8 vs 102.9, 86.8 vs 86.4 µs).
  Removing pairing alone, at fixed wave size, registers and occupancy, accounts
  for the entire wave-size gap. This settles the b03 candidate for this kernel.
- **MB-049v.full**: novopd is 1.18/1.24/1.26× stock-wave32, while wave64 (no
  VOPD) is 0.98/0.99/1.05×. At full occupancy wave64 reaches what wave32 needs
  VOPD for, and wave32 without VOPD is the slowest slot. Candidate (not
  tested): wave64 issues each VALU instruction over both SIMD halves, which
  gives it the throughput VOPD gives wave32 once enough waves hide latency.
- **MB-036u.low** (loop-amortized FP32 add chains): serial/independent **1.97×
  (wave64) / 2.49× (wave32)**, against MB-036.low's 1.20/1.34× (b10): the
  amortized ladder now measures the chain. Wave64 1.27× wave32 with independent
  chains (wave32 pairs them; static VOPD 38), equal when serial (1.006).

**Compiler implication (exploratory):** for ILP-rich, register-heavy code at low
occupancy (the worst-uplift pattern), RADV's wave32 choice pays off only through
VOPD; a scheduling change that loses pairing would cost up to 1.6× there, while at
full occupancy wave64 would be an equal alternative.

Gates: identity, coverage (30/30), execution and clock PASS; interpretation
exploratory (single battery, no clocked twin).

## qf01_b17 — loop-amortized FP32/FP16 chains at full and FP16 low (`max`, 2026-11-03)

Units MB-036u.full, MB-037u.fp16_full, MB-037u.fp16_low: **30/30 unit-runs valid
on the first attempt**, every step `clock: ok`. Retained-run audit passes
(`qf01_b17/report_integrity01/`). CV 0.04–1.02%; every per-value A/A inside
[0.98, 1.02]. Static audits `static_MB-036u_20261103` and `static_MB-037u_20261103`
(frozen work-loop gates 64 FP32 adds and 120 FP16 add/sub per pass). Clock-held
exploratory.
- **MB-036u.full**: serial/independent 1.042× (wave64) / 1.027× (wave32); with
  MB-036u.low (b16: 1.97/2.49×) the FP32 add chain behaves like the FMA chain
  (MB-039u: 1.03–1.05× full, 1.89–1.90× low).
- **MB-037u**: fp16_full serial/independent 1.041× in both wave sizes; fp16_low
  **1.49× (wave64) / 1.70× (wave32)** (MB-037.fp16_low: 1.035/1.050×). The
  amortized ladder now exposes the FP16 chain. Limitation: the binary16 cases
  stay short (fp16_low 9.2–15.7 µs per dispatch), so fixed per-dispatch cost
  remains part of each time and the low-occupancy ratio is a lower bound.
  Wave64 1.14× wave32 with independent FP16 chains, equal when serial.

**Across the dependency ladders (b01–b17):** FP32 FMA, FP32 add and FP16 add
chains are exposed only at low occupancy (1.5–2.5×) and hidden at full
(1.03–1.05×); the original MB-036/037/039 ladders mostly timed loop control.

Gates: identity, coverage (30/30), execution and clock PASS; interpretation
exploratory.

## qf01 unresolved cells — noise sources and a per-cell clock audit (2026-11-03)

GPU_CLOCKS keeps a case `unresolved` until its noise source is found; a rerun to
obtain a pass is not allowed. The four cells were diagnosed from their retained
per-repetition rows (time, in-window telemetry), without new measurements:
- **MB-030.low RANGE 8 (wave32) and MB-027.low STRIDE 64 (both slots): the
  workload is bistable at a held clock.** Repetitions jump between a ceiling of
  36.6–36.7 ms and 28.7–34 ms inside one block, with the late-window clock at
  2,288–2,302 MHz, activity 89–100% and 59–63 °C; in MB-030 the wave64 slot of
  the same blocks stays within 0.05% (18.23–18.31 ms). The ceiling equals the
  volatile MB-031 level (36.6–37.1 ms), i.e. the slow state behaves like every
  read missing. The noise is in the case, not the instrument. Both remain
  unresolved as point estimates and are reported as ranges; both have a 1 KiB
  power-of-two lane spacing (MB-030: `gid·64` uvec4; MB-027: STRIDE 64), which is
  what MB-052 tests.
- **MB-027.low STRIDE 8 (wave32): a block-order shift.** Block 1 is 0.3–3.8%
  slower than block 0 in 9 of 10 runs at a held clock (2,243–2,274 MHz); this cell
  runs at the battery's highest power (128–139 W). Source not identified; it
  stays unresolved.
- **MB-030.full RANGE 0 (wave64): the clock was not held for this cell.** Median
  late-window clock 2,141 MHz (floor 2,222.6 = 0.98 × 2,268), minimum 1,837 MHz,
  GPU activity 60%, per-repetition CV 3.34%. RANGE 0 issues one probe read per
  pass to a line every 16,384th invocation shares; the shader engine idles and
  firmware lowers gfxclk although the step passed `clock: ok`. Unresolved; a
  rerun would reproduce it.

**Per-cell clock audit** (`scripts/audit_qf01_cell_clocks.py`, new; manifest
`data/microbench/mechanisms/quiet/audits/cell_clocks_20261103.json`, 1,597 hashed
inputs, all 635 cells of b01–b17): a cell is flagged when its median late-window
clock is below the 2% floor or more than 25% of its sampled repetitions are.
**4 cells** have a median below the floor: MB-030.full RANGE 0 wave64 (2,141),
MB-031.full RANGE 8 wave64 (2,146), MB-030.full RANGE 2 wave32 (2,219.5) and
MB-036u.full SERIAL 0 wave64 (2,222, at the floor). Their absolute times and their
ratios against held-clock cells are clock-unverified. **43 further cells**, all
full-occupancy cases (21 units), keep a held median (2,219–2,292 MHz) but 26–48%
of their sampled repetitions read 2,110–2,220 MHz. Because the firmware table lags
5–7 ms and 20–45% of their repetitions have no late sample at all, this may be
partly a sampling artifact; it is recorded as a limitation of full-case absolute
times (slot ratios within the same blocks share it) and the step-level `clock: ok`
gate is not changed by this audit. Single low repetitions elsewhere are counted,
not flagged.

**MB-052 (new ladder, static audit passed):** MB-028's unchanged checked kernel at
STRIDE 16/17, 32/33, 64/65, 128/129 (256 B to 2 KiB lane spacing, power of two vs
+16 B), stride_full and stride_low, stock and stock-wave32. An odd stride is a
bijection modulo the power-of-two count, so each pair touches the same lines with
one line per lane; only set/channel alignment differs. Static audit
`static_MB-052_20261103` (session `20261103-120542_microbench_mb052-static-audit`):
exact outputs; every pair from 32/33 up has the same structure (130/120
instructions, one clause, 4 loads), STRIDE 16 two instructions fewer (shift).
Timed as qf01_b18.

## qf01_b18 — MB-052: power-of-two lane spacing is the full-occupancy memory cost (`max`, 2026-11-03)

Units MB-052.stride_full, MB-052.stride_low: **40/40 unit-runs valid on the first
attempt**, every step `clock: ok`; retained-run audit passes
(`qf01_b18/report_integrity01/`); the per-cell clock audit flags **0 of 32** cells;
timed hashes equal the static audit's (16/16 per unit). CV 0.01–0.29%; every
per-value A/A inside [0.98, 1.02]. Ratios below are odd/power-of-two time, the
median of per-run paired ratios with a 2,000-resample whole-run bootstrap (seed 42).
| case, slot | 17/16 (256 B) | 33/32 (512 B) | 65/64 (1 KiB) | 129/128 (2 KiB) |
|---|---|---|---|---|
| full, wave32 | **0.542** [0.541, 0.544] | **0.674** [0.673, 0.674] | **0.778** [0.777, 0.779] | **0.828** [0.826, 0.830] |
| full, wave64 | **0.454** [0.453, 0.454] | **0.666** [0.665, 0.667] | **0.759** [0.758, 0.759] | **0.722** [0.722, 0.724] |
| low, wave32 | 1.023 [1.023, 1.023] | 1.002 | 0.876 [0.875, 0.876] | 1.256 [1.254, 1.257] |
| low, wave64 | 0.861 [0.861, 0.862] | 0.864 [0.863, 0.865] | 0.807 [0.805, 0.807] | 1.202 [1.200, 1.203] |
- **At full occupancy, adding 16 B to a power-of-two lane spacing removes 17–55%
  of the time** at the same footprint, line count and instruction structure. The
  MB-028/029 "stride-16 peak" (b01/b13) disappears: STRIDE 17 is the fastest
  value (2.35–3.03 ms vs 5.17–5.58 ms at 16). So the full-occupancy stride shape
  is set/channel **alignment**, not the number of lines a wave touches. Which
  structure conflicts (L0/L1 sets, L2 channels, DRAM banks) is not separated here.
- At low occupancy the alignment effect is smaller and wave-size dependent
  (wave64 0.81–0.86× up to 1 KiB; wave32 ≈1.0 at 256/512 B, 0.88 at 1 KiB), and at
  2 KiB the odd spacing is **slower** (1.20–1.26×); candidate (not tested): with
  few waves, a 2 KiB+16 B spacing spreads a wave over more DRAM pages or rows.
- **Implication for the unresolved and reversed cases:** MB-030 (lanes 1 KiB
  apart), MB-027 STRIDE 64 (1 KiB) and the MB-028/029 peaks all use power-of-two
  lane spacings, which this ladder shows cost up to 2.2× at full occupancy by
  alignment alone. Their reversals and bistability are consistent with conflict
  behaviour of aligned addresses; they remain unresolved as point estimates, and
  any future ladder with lane-indexed addresses should avoid power-of-two
  spacings unless alignment is the variable.

Gates: identity, coverage (40/40), execution, clock (step and per cell) PASS;
interpretation exploratory (single battery, no clocked twin).

## Why the clock looked unheld — telemetry resolution, deep sleep and load-dependent clocks (2026-11-03)

User question: why does the clock not hold? Answer from two diagnostic quiet batches
(`qf01_diag_clock01`, `qf01_diag_clock02`: MB-030.full, MB-031.full, MB-049v.full,
MB-049v.low; 40/40 valid each, integrity audits pass) and unprivileged sysfs probes:
- **Mostly it was the telemetry, not the clock.** The battery read `gpu_metrics` at
  20 Hz (`battery.json` `telemetry_interval_s` 0.05), so a 50–100 ms repetition had
  1–2 readings, often taken in an idle gap between dispatches (gfxclk 0–35 MHz) or
  carried in from before the window. Read at every refresh (~6.5 ms) or every 10 ms,
  **every cell holds its clock**: late-window clock 2,231–2,294 MHz, 0 of 60
  repetitions below the 2% floor in all 34 cells of each batch (the per-cell audit
  flags 0). MB-030.full RANGE 0, the cell recorded above as "clock not held"
  (median 2,141 MHz at 20 Hz), reads 2,279–2,287 MHz, and its timing now passes the
  gates (CV 0.58–0.92%, A/A [0.993, 1.010]). **That verdict and the 4 below-floor
  / 43 low-share flags of the 20 Hz audit are withdrawn as sampling artifacts**;
  the qf01_b12 cell itself stays unresolved as recorded (no rescue), and the b01–b18
  timings are unaffected (GPU timestamps do not depend on telemetry).
- **What the clock really does under `max`:** the profile pins the top DPM level, and
  the firmware still moves gfxclk inside it. (1) **Deep sleep** between dispatches:
  1,679–1,711 idle episodes per batch at ~30 MHz with 8–9% activity, back to full
  within one or two refreshes (a refresh caught mid-ramp reads ~1,800 MHz). Rows'
  `effective_mhz` (whole-window integral) includes these ramps and reads 1,860–2,170
  MHz in full-occupancy cells (activity 74–92%: gaps between dispatches); the late-
  window `steady_mhz` is the held clock. (2) **A load-dependent reduction of up to
  2.5%:** 2,276–2,294 MHz at light ALU load (≈80 W), 2,231–2,257 MHz at MB-049v LIVE
  32/64 (100–123 W), hotspot 62 °C, far below the 228 W cap, with the same two
  throttle-bit patterns at every clock band. Between slots of one ladder this can
  differ by ~1% (MB-049v.low LIVE 32: wave32 2,233 vs novopd 2,253 MHz), small next to
  the 1.33× effect but not next to effects of ≤2%; rows already carry
  `cycles_steady_per_dispatch` for a clock-normalized reading.
- **The `gpu_metrics` read is not free.** The driver fetches the table from the SMU on
  demand and caches it ~5–6 ms (3 ms polls see a new table every other read, 10 ms
  polls every read); each fetch costs ~0.5–0.8 ms of CPU while the kernel waits on the
  SMU. `system_clock_counter` changes once per fetch; `firmware_timestamp`,
  `gfx_activity_acc` and the energy accumulator are unset on this card.

**Fix (user request: sample faster, keep only what changes):** `gputelemetry.Sampler`
gains `on_change=True`: it compares the raw refresh counter before decoding and keeps
a read only when the table was refreshed, recording the counter as a new last column
(older records still parse). The battery now polls every 10 ms with `on_change` (6–11
readings per repetition, ~5% of a core); full resolution (≤6 ms poll, ~10% of a core)
gave identical dispatch times (diag01 vs diag02 median ratio 1.0003, 34 cells) and is
kept for diagnostics. Both diagnostic batches are ~0.4% slower than the original
batches for the same cells (median 1.0036–1.0039); since half the sampler cost gives
the same times, this is attributed to drift between sessions, not to the sampler,
without an interleaved test. Plans written before keep their 20 Hz setting.
GPU_CLOCKS's sampling rule and the core CONTEXT were updated; CPU tests cover the
counter dedup, the raw-counter offset and old-record parsing.

## Idle naps: they do not reach the timed work; fixing the clock by profile (2026-11-03)

User request: measure without disturbing the GPU work; find whether a profile can fix
the frequency, or keep the idle naps out of the measurement. CPU cost is acceptable.

**Where the naps occur.** Each timed repetition is one submit (host fills the output,
submits TOP→batch→BOTTOM timestamps, waits on the fence, reads back and checks on
the CPU); during that host work the engine is idle and enters deep sleep, so every
repetition starts from a nap with the wake-up inside the timestamps.

**How much they cost the timing — measured, small.** New runner option `--preroll N`
(N untimed dispatches of the same kernel before the timed batch, same command buffer,
split by a BOTTOM_OF_PIPE stamp; a third timestamp times them). `qf01_diag_preroll02`
(battery `preroll_ns` 5 ms; MB-030.full, MB-031.full, MB-037u.fp16_low, MB-049v.low,
MB-049v.full; 50/50 valid; integrity and per-cell clocks pass) compares, inside each
repetition, the cold pre-roll's time per dispatch with the warm timed batch's
(median of per-run ratios, 2,000-resample whole-run bootstrap): 0.987–1.008 for
20–499 short pre-roll dispatches (MB-037u 10 µs dispatches 0.995, cold slightly
*faster*), and a consistent **+0.5%** for single 37 ms MB-031 dispatches, i.e. a wake-up
of ~0.2 ms. The engine leaves deep sleep within ~0.2 ms; the telemetry's ~6 ms "ramps"
are the firmware's averaged readings. Per 100 ms repetition the nap is ≤~0.2%, the
same in every slot, so ratios are unaffected. Pre-roll stays available (`preroll_ns`
> 0) but is **off** in the battery: not worth 5% more GPU time and a break with b01–b18.

**Keeping the naps out of the telemetry.** `gputelemetry.window` now also reports
`busy_mhz`/`busy_samples`: the median clock over readings with gfxclk ≥ 500 MHz (the
lowest real DPM level; deep sleep reads 0–35 MHz) and graphics activity ≥ 50%, attached
to quiet rows and preferred by the per-cell clock audit. `steady_mhz` and
`effective_mhz` are kept for continuity.

**Fixing the frequency by profile — what the card allows** (exploratory probes through
the installed helper, `--set max` then `--set standard`, back to `auto`; desktop
attached, not timing data):
| | `max` (manual + top DPM level) | `standard` (`profile_standard`, UMD pstate) |
|---|---|---|
| DS_GFXCLK | enabled | **disabled** |
| GFX_ULV, GFXOFF, power optimizer, OPTIMIZED_VMIN | enabled | enabled |
| idle gfxclk | 0 MHz (naps) | **1,550–1,554 MHz, no naps** |
| loaded gfxclk (MB-049v.low LIVE 32 wave32) | 2,231–2,235 MHz | 1,532–1,536 MHz |
- A UMD stable pstate turns deep sleep off, so a `profile_peak`-based quiet profile
  would remove the naps at full clock. It would **not** remove the 1–2.5% load-dependent
  reduction (still ~1.2% under `standard`: 1,552 idle vs 1,534 loaded), which comes with
  the power optimizer / voltage features that stay enabled.
- `pp_features` is read-only (mode 444) on this card, so DS, GFXOFF and the optimizer
  cannot be switched off one by one at runtime. OverDrive (`pp_od_clk_voltage`, min=max
  sclk) is unavailable because the boot `amdgpu.ppfeaturemask` 0xfff7bfff lacks bit
  0x4000; clearing PP_SCLK_DEEP_SLEEP_MASK (0x8) / PP_GFXOFF_MASK (0x8000) or setting
  0x4000 needs a kernel parameter and a reboot (user decision).
- Recommendation: keep `max` (the naps cost ≤~0.2% and are now excluded from the
  telemetry). A `peak` profile is worth building only if the TCC needs a nap-free clock
  for its own sake; it needs a helper change, the user's reinstall and a new reference,
  and it changes the clock level of all later data.

## MB-060 — per-instruction dependent-issue latency table (`max`, 2026-11-03)

User goal: a per-instruction latency table for the basic instructions. New kernel
`kernel_latency.comp` (one exact identity chain per instruction family, DEPTH 16/32/64,
one 64-invocation workgroup) and ladders `MB-060-<family>` (17 families, cases `lat` and
`lat_mem`), each with a frozen work-loop gate counting the chain instructions per pass
(static audits, session `20261103-*_microbench_mb060-latency-static`). Compiler traps found
and removed before timing: NIR cancels `u^z^z` and folds conversion round trips (f32↔f16,
f32↔i32 → one `v_trunc_f32`), non-`precise` FP16 adds were reassociated into one
`v_fmamk_f16`, and ACO fuses dependent integer adds/xors into `v_add3_u32`/`v_xor3_b32`.
Quiet batches `qf01_lat01`–`qf01_lat04`: **170/170 unit-runs valid**, integrity audits
pass, per-cell clock audit flags 0 of 102 cells (2,304 MHz held), CV ≤ 0.09%, A/A within
[0.9985, 1.0018], every DEPTH fit linear within 0.4%.

Result (cycles, wave32 / wave64): FP32 add/mul/fma, FP16 add, INT `v_add3`/`v_xor3`/shift
**5 / 5**; `v_mul_lo_u32` **8 / 8**; `v_cvt` u32↔f32 5 / 5.5 each; transcendentals
(`v_sqrt`/`v_rsq`/`v_exp`/`v_log`, with ACO's TransUse wait) **22 / 27**; SALU `s_add_u32`
**2 / 2**; scalar-cache load ≈38; LDS load ≈44 / 46; vector L0-hit load ≈86 / 91. AMD's
ISA guide gives no latencies; the table agrees with its `S_DELAY_ALU` semantics (VALU 1–4
back, trans 1–3 back, wave64 1 or 2 passes) and with MB-007/MB-009. Full table, method
and limits: [LATENCY_TABLE.md](LATENCY_TABLE.md).

## MB-061 — latency table part 2: every missing instruction, uncertain rows re-measured (`max`, 2026-11-03)

User goal: extend the MB-060 latency table to the instructions it did not cover and, for
its uncertain rows, use more loops and more constructions. New kernel
`kernel_latency_ext.comp` (MB-060's stays frozen), 96 ladders `MB-061-*` (88 families + 8
seven-DEPTH re-runs), each with a work-loop gate, per-step composition, measured helper
rows to subtract and cross-check groups frozen from static audits (session
`20261103-173831_microbench_mb061-latency-static`). Static audits found and removed further
compiler traps: min/max/clamp chains with loop-invariant operands were reassociated to one
op per pass or removed; `zs & ~zs` folds; `exp2(log2())`/`log2(exp2())` fold even through an
add or integer xor (no pair row); uniform chain starts become SALU (bit counts) or a
scalarized LDS chain with `v_readfirstlane`; signed findMSB expands to `v_cls` + fix-up; ACO
emits f32↔f16 as `v_fma_mix*` in wave64 but `v_cvt_*` in wave32; RADV keeps subgroup
shaders at wave64 under cswave32 (`stock@64`/`stock@32` slots), and wave64
subgroupShuffle lowers to 2 `ds_bpermute` + `v_permlane64`.

Quiet batches `qf01_lat05`–`qf01_lat13`: **960/960 unit-runs valid**, integrity audits pass,
per-cell clock audits flag 0 cells, 2,304 MHz held. Results (cycles, wave32 / wave64):
every simple 32/16-bit VALU op, packed FP16, bitfield, bit count, 24-bit multiply and single
conversion **5 / 5**; a wave64 +1 for rounding ops, `v_maxmin_f32`, f32→f16, VCC pairs and
lane reads; `v_mul_hi_u32` 8 / 11; transcendentals (rcp/sin/cos/exp/log, FP32 and FP16)
**22 / 27**; FP64 add/mul/fma **38 / 64**; SALU 2 (`s_mul_i32` 3, cmp+cselect pair 4); DPP
and permlane moves 6 (seven-DEPTH long-chain slope; three DEPTHs gave 5.5–5.7 from
small-DEPTH overhead); `ds_bpermute` 36; LDS load 44 / 46 (three constructions, spread 0.15);
LDS atomic 46 / 49; scalar-cache load 38; vector memory to use: L0 ≈83 (one line) / 86–91
(8 lines), GL1 ≈129, L2 ≈231–244, Infinity Cache ≈369–386, L2 atomic 279 / 296. Cross-checks:
exp and log agree to 0.01 cycle across helpers; the conversion pair to 0.02. Correction to
MB-060: single conversions are 5.00 in wave64 (the +1 it reported belongs to the pair).
Coherent (`glc`) loads time as L2 hits, not GL1. Table, method, corrections and what is not
measurable: [LATENCY_TABLE.md](LATENCY_TABLE.md) part 2.

## Join tooling T1 — per-draw GPU time in replays (tool validation, 2026-11-04)

Tool, not a finding. `src/layer/tcc_drawtime.cpp` (VK_LAYER_TCC_drawtime) timestamps each draw,
dispatch and ray dispatch and records each pipeline's RADV statistics, including the driver
pipeline hash that equals RGP's `api_pso_hash`; `analysis/drawtime.py` attributes increments per
queue and joins the replay inventory; `tcc capture drawtime`. Validation (exploratory, `auto`;
`data/layer_validation/`): runner span within 0.001% and single dispatch within 0.008% of the
runner's own query timing; draw_app linear in fragment loops (median max residual ≤ 1.1%) through
render pass, dynamic rendering and secondaries; AC6 164251 frames 36–44: 5,463 actions, 100%
joined, layer frame 41 = RGP replay frame 41 (717 actions), serial busy 6.4 ms vs overlap 4.7 ms,
host frame-time overhead +2.75% (A/A 1.38%). Found while testing: apps record command buffers
frames ahead (frames are taken at submission); RADV flushes and invalidates L2 at the end of any
command buffer that wrote a query (a perturbation to quantify before small comparisons).
Plan: [JOIN_TOOLING_PLAN](../../plans/JOIN_TOOLING_PLAN.md); context: `src/layer/CONTEXT.md`.

## Join tooling T3 — throughput and latency-hiding ladders (tool validation, 2026-11-04)

Tool, not a finding. MB-062 (`kernel_throughput.comp`, 10 instruction classes, CHAINS 1-16,
cases `lat`/`full`) and MB-063 (`kernel_hiding.comp`, 5 chains of known latency, LDS_BYTES sets
1-16 waves per SIMD, case `hide`): 15 ladders statically audited (session `join-t3-static`),
gates frozen. Smoke units (`join_t3_smoke01`, `max`, 10/10 valid runs each, integrity and clocks
pass; new kernel 7.0.0-42 → reference recalibrated, 2,275/1,218 MHz): `v_add_f32` issue 1.00 cycle
per instruction in wave64 and 0.41 per program instruction for two wave32 waves (VOPD dual issue);
a dependent L0 load per wave costs 91 → 46 → 23 → 12.2 cycles per step at 1/2/4/8 waves per SIMD
(wave64; wave32 floor 6.0): the latency divides by the resident waves down to a per-SIMD floor.
The remaining 23 units are queued, not run.

## Join tooling T2 — static cost model; MB-064 operand/interleave (2026-11-04)

Tool validation plus one result. `src/analysis/costmodel.py` simulates one wave issuing a shader's
ACO assembly in order with latencies generated from the MB-060/061 tables
(`costmodel_ops.json`, every rule tied to a measured row; derived parameters for VCC masks, carries,
depctr va_vcc and LDS occupancy traced to rows). Known answers: 200/203 MB-060/061 ladder-slots
within 5% (the wave64 u32→f32→u32 pair is a named composition gap). Out of sample: MB-036u.low
serial/independent ratio −5.4% / −4.0%, MB-037u.fp16_low +7.7% / −3.6% (short dispatch: one fixed
per-dispatch cost). Coverage: unknown opcodes 0.04% (Elden Ring), 0.00% (SOTTR, new repeat-aware
sample, session `20261104-102451_sottr_costmodel-coverage`), 0.85% (Cyberpunk 2077: int8 dot
products). Correlation with per-pipeline time in an AC6 replay captured with `--isa`: Spearman 0.27
(report). Result: **MB-064** (quiet smoke `join_t2_mb064`, 10/10 x 5) — a dependent `v_add_f32` chain
costs 4.99 cycles with SGPR or VGPR operand, one chain or two interleaved; MB-036u's form 5.24. The
model's first MB-036u miss came from loop overhead: every latency fit's intercept (34–41 cycles per
pass) is a taken back-edge the model now carries (38 cycles, fitted). Worst-title reports
(`data/analysis/costmodel/20261104/`): median costliest-loop latency is 3.2–3.7× its issue cost at
one wave.

## Join tooling T4 — hardware counters on replays (tool validation, 2026-11-04)

Tool, not a finding. The drawtime layer's counter mode records `VK_KHR_performance_query` groups that
need one pass each (17 counters → 2 groups), one group per replay, joined across deterministic AC6
replays on identical row keys (623 command-buffer rows, 717 draw rows in frame 41, all read);
`analysis/replay_counters.py` gives a per-pipeline table (200 pipelines) and attributes RGP SPM
samples to submissions (exact partition; 98.6% of fetch bytes inside executions). Known behaviour
(runner under the layer, 960 workgroups): random DRAM lines 0.001% L0 hits and 496 MB VRAM reads;
1 KiB working set 99.8% L0 hits; FP32 chain input-only reads. Driver limits found and recorded: the
SQ counters (waves, instructions, VALU/SALU busy) read 0 on gfx1101 (GFX10 SQ selects in
`radv_perfcounter.c`); performance queries are hidden while RGP tracing is armed and accepted only
on the general queue.

## Join tooling T5 — amplification and extraction (tool validation, 2026-11-04)

Tool, not a finding. In-place amplification (`TCC_AMPLIFY=<hash>:K`, drawtime layer) re-issues one
pipeline's actions K times inside one timestamp pair. Under `syncshaders` the time is linear in K
with slope = the single action: draw_app −1.7%, mechanisms runner −0.97%. On the AC6 replay (serial,
frames 36–44) the costliest pipeline scaled ×1.99 / ×3.97 at K = 2 / 4, the 30 next pipelines moved
within the A/A spread, and there was no GPU reset. Method notes: repeats carry no barrier (outside
`syncshaders` small dispatches overlap); at `auto` the DPM state follows the load's duty cycle
(2.41 / 1.71 / 1.15 ms per dispatch states), so amplified runs are compared at equal load. Standalone
extraction of a replayed compute dispatch is a recorded negative: vkd3d-proton binds two
1,000,000-entry `MUTABLE_EXT` heaps indexed by push constants and fills them mostly with
`vkCopyDescriptorSets`, which GFXReconstruct a20d3db's dump-resources does not track (writes only,
one type per binding; it crashes in `DumpDescriptors`). Evidence:
`data/layer_validation/20261104_extraction_ac6/`.

## MB-039 clocked twin — timed qualification (`mb039twin01`, `max`, 2026-11-05)

Plan step 1.1 ([MICROBENCH_CORPUS_GFXR_PLAN](../../plans/MICROBENCH_CORPUS_GFXR_PLAN.md)). The runner now
accepts `--clock` in time mode (stamps poisoned before and saved/checked after each repetition,
outside the timestamps; with a batch the repetition's last dispatch leaves them). Ladders
`MB-039t-s0` (independent) and `MB-039t-s1` (serial): `kernel_fma_multiplicand.comp`, variable
`CLOCK` 0 (GUARD=1 arm) / 6 (result-dependent bracket) / 7 (empty twin), slots `stock@64` and
`stock-wave32@32`, full subgroups. New case `twin_low`: 60 workgroups as `low` but 4,096
iterations, so each wave stays below the 20-bit counter's 2^19-cycle wrap guard (`low`'s 65,536
would wrap). Quiet battery `mb039twin01`: 4 units, **40/40 unit-runs valid**, every step clock ok.
Report `quiet/mb039twin01/twin_report/summary.json` (`clock_twin.twin_report`).

| Unit, slot | waves within 2% of 2,275 MHz | effective MHz median [min] | CLOCK=6 / CLOCK=0 [95% CI] | empty overhead | counted cycles/pass |
|---|---|---|---|---|---|
| s1 (serial) twin_low, wave64 | 3,600/3,600 | 2,297 [2,283] | 1.009 [1.004, 1.019] equivalent | 46 | **58.01** |
| s1 twin_low, wave32 | 7,200/7,200 | 2,294 [2,270] | 1.009 [1.000, 1.019] equivalent | 44 | **58.01** |
| s0 (independent) twin_low, wave64 | 3,600/3,600 | 2,297 [2,286] | 0.995 [0.994, 0.996] equivalent | 159 | 49.39 |
| s0 twin_low, wave32 | 7,200/7,200 | 2,293 [2,269] | 0.997 [0.997, 0.998] equivalent | 130 | 49.03 |
| s1 full, wave64 / wave32 | 57,595/57,600 / 115,109/115,200 | 2,256 [2,228] / 2,256 [2,225] | 0.997 / 1.019 equivalent | 47 / 46 | — |
| s0 full, wave64 / wave32 | 56,551/57,600 / 115,017/115,200 | 2,249 [2,218] / 2,253 [2,224] | 0.997 equivalent / **1.023 practical regression** | 164 / 131 | — |

**Qualified: the twin at the latency geometry (twin_low), both wave sizes, both chain types.**
Bracket audit passes on the timed code in all 8 slots. The serial chain counts 58.01 cycles per
pass = 4 dependent FMAs × 5 (latency table) + the ~38-cycle taken back-edge (MB-064): cycles
counted inside the shader agree with time × clock to 0.02 cycle.
**Not qualified at full occupancy**, for two evidenced reasons: (1) under full ALU load the
firmware lowers the clock up to ~2.5% (waves at 2,218–2,230 MHz; 0.1–1.8% of waves outside the 2%
band), the drop the latency table's limits already noted; (2) the twin's epilogue (≈30–45 more
instructions per wave: clock reads, compare, stamp stores; VGPRs and waves per SIMD unchanged)
adds ~2% to a wave32 dispatch at 16 waves per SIMD. Full-occupancy timings therefore stay
clock-held exploratory; counted latencies use the twin_low geometry. Effective clock at twin_low
reads ~1% above the 2,275 MHz reference (2,293–2,297 median): the reference is the in-window
gpu_metrics level, the counter is the shader clock itself.

## Clocked twins for every timed kernel — rollout and pilot (`twin_pilot02`, `max`, 2026-11-05)

Plan step 1.2. 48 mechanisms kernels now carry `TWIN_*` blocks (`kernel_fma_multiplicand.comp`
keeps its own scheme, MB-039t). `CLOCK=0` SPIR-V is byte-identical to the previous sources for all
419 ladder variants checked (first and last value of every ladder; all values for the six
LDS/subgroup kernels); every `CLOCK=1/2` twin builds and passes `spirv-val` (SPIR-V >= 1.3 env).
A battery unit `<ladder>.<case>_twin` times plain, `#clk1` and `#clk2` slots per profile at an
iteration count cut below the counter's wrap guard; the plan refuses it unless
`bracket_audit_generic` passes on the static listings. `twin_pilot01` failed in planning: the
first empty twin read both realtime stamps back to back and the 100 MHz counter did not advance
(runner check r1 > r0); the empty twin now reads realtime before the loop, as MB-039's CLOCK=7.

`twin_pilot02` (3 units, 30/30 valid runs):
- **MB-060-fadd.lat_twin** (350 iterations) and **MB-062-fadd.lat_twin** (414): every cell passes —
  all waves within 2% (median 2,304–2,307 MHz), plain/#clk1 ratio 1.0000–1.0026 equivalent, bracket
  audit passed. Counted cycles per pass for the dependent `v_add_f32` chain: 122.4 / 202.4 / 362.4
  at DEPTH 16 / 32 / 64, a slope of **5.00 cycles per dependent add** and a 42-cycle intercept
  (loop), the latency table's value now counted inside the shader. Empty-twin overhead 8 cycles.
- **MB-063-fadd.hide_twin** (full GPU, 36 iterations): not qualified. Effective clocks down to
  1,931 MHz while dispatch time and cycle counts stay consistent: the realtime reads are messages
  whose return latency grows under a full GPU and stretches short waves' spans (spans 0.5–0.6 of
  the dispatch: waves run in rounds), and the epilogue adds 1.5–3.4% (wave32 regressions). With
  MB-039's full-occupancy result this is a property of the method, not of one kernel.

Policy: twin units only for low-occupancy cases (count <= 3,840: `lat`, `lat_mem`, `lat_ic`,
`low`, `fp16_low`), 161 units; full-occupancy timings stay clock-held exploratory. Other owners:
`pattern_attack` and `vopd_operands` have no timed path (time mode rejected in code), so a twin
does not apply until they gain one; `fp32_vopd` is the frozen MB-001 instrument outside the quiet
battery, and its question (VOPD pairing) is covered by twin-capable mechanisms ladders (MB-049v).

## MB-044/045/046 final-ISA dataflow and MB-047 control-flow audits (2026-11-05)

Plan step 1.4 (untimed, CPU, over the retained compile listings; listing hashes checked).
- **LDS final-ISA audit** (`mechanisms/lds_audit.py`, `scripts/audit_lds_final_isa.py`): per-lane
  evaluation of the reported assembly (v0 = local invocation index 0..63; a small integer
  instruction set; anything else makes a register unknown and an unknown LDS address fails). In
  every case the four work-loop stores and four loads hit the designed byte address for all 64
  lanes (MB-045/046: store `lid+1` at `lid·STRIDE·4`, load `((lid+1)&63)·STRIDE·4`; MB-044:
  atomics lowered by both compilers to `ds_store_b32` of 0 and `ds_load_b32` at `lid·STRIDE·4`),
  and every loaded value reaches the output store (taint through both VOPD halves).
  **150/150 pass**: MB-044 10/10, MB-044b 35/35, MB-044c 35/35, MB-045 35/35, MB-046 35/35 (ACO and
  LLVM, wave32 and wave64, strides 1–64). Negative tests (wrong neighbour mask, stride, stored
  value, a load not reaching the output, an unmodelled address instruction) fail
  (`tests/test_lds_audit.py`). Audit `data/analysis/suite-backend-audit/lds-final-isa-20261105.json`
  SHA-256 `9935f75801137a2b1dda6347a8a69c490dd3639e1c74fb1d260cbaa6c9fd636b`. This closes the gap the NIR audit and two hand-read listings left; it is a
  textual-order evaluation sufficient for these kernels, not a general CFG analysis, and it says
  nothing about physical bank mapping.
- **MB-047 control-flow audit** (`mechanisms/cfg_audit.py`, `scripts/audit_mb047_cfg.py`): basic
  blocks split after every branch, labels normalized (`.LBB0_6` → `BB0_6`), dominators and
  natural loops. **30/30 pass**, including the six LLVM branch cases the textual census left
  unverified: each has one natural loop (header `BB0_3`) with two latches (`BB0_2`, `BB0_8`) —
  the "multiple backward edges" — two 32-FMA arm blocks behind execution-mask branches (branch
  mode) or one 32-FMA block (select mode), no FMA outside the loop. Audit
  `data/analysis/suite-backend-audit/mb047-cfg-20261105.json` SHA-256 `891d1b1b1527427b3bf335d98b2295462e16809ceb3425c05fb4e671357317ec`.

Next: lift the analysis blocks on MB-044/044b/044c/045/046/047a/047b and time them in the quiet
battery (full occupancy: clock-held exploratory; MB-044.low and MB-047 low also with twins).

## MB-062/063 throughput and latency hiding, with twins (`phase1_tput01`, `max`, 2026-11-05)

Plan step 1.3. 33 units planned; 29 measured with 10/10 valid runs each (290 unit-runs, none
invalid, in-window sclk 2,301–2,305 MHz). Four twin units were refused at planning and go to the
next battery: MB-062-rcp/dadd/lds.lat_twin (the bracket audit then rejected consistent VGPR renames
and 64-bit register ranges; fixed in `clock_twin.bracket_audit_generic`) and MB-062-vmem.lat_twin
(the runner refused clock stamps together with the latency probe; runner patch staged). Report
`quiet/phase1_tput01/report/summary.json` SHA-256 `4ff4b358f89ed6f595882cf2d149371606b80c810bf46332549691b3232dcbab`;
twin report `quiet/phase1_tput01/twin_report/summary.json` SHA-256 `9e7bb2ce63d08f7a84257b4dc45942c2dc8a577f670d917d5782bea62a40397c`.

**Full-GPU issue throughput** (case `full`, 61,440 invocations × 4,096 passes × CHAINS × 16
instructions; lane-operations per clock per CU at the measured 2,304 MHz; 16 chains; ratios
wave64/wave32 with 95% intervals in the report):

| op | wave64 | wave32 | reading |
|---|---|---|---|
| `v_add_f32` | 118.7 | 107.0 | above 64: wave64 issues both halves at once; wave32 reaches it through VOPD |
| `v_fma_f32` | 61.5 | 31.3 | **wave32 at half rate** (ratio 0.5095 [0.5090, 0.5099]) |
| `v_sub_nc_u32` | 61.1 | 61.3 | full rate, no dual issue |
| `v_pk_add_f16` | 61.0 | 61.1 | full rate (two f16 per lane-op not counted) |
| `v_mul_lo_u32` | 15.7 | 15.7 | quarter rate |
| `v_rcp_f32` | 15.8 | 15.8 | quarter rate (transcendental) |
| `v_add_f64` | 2.0 | 2.0 | 1/32 of the FP32 non-dual rate |
| `s_sub_u32` | 1.70 / clk / CU | 1.72 / clk / CU | SALU instructions, not lanes |
| `ds_load_b32` | 28.9 | 28.9 | ~29 dwords/clk/CU |
| `global_load` (L2) | 7.9 | 7.9 | ~8 dwords/clk/CU |

The wave32 FMA listing is VOP3 `v_fma_f32 vN, vN, s1, s0` (two SGPR operands, no VOPD); the
counted twin agrees (below: 2 cycles per FMA in both wave sizes, against 1 for `v_add_f32`).
Hypothesis, not yet measured: a two-scalar-operand VOP3 costs an extra issue cycle that wave64's
two-pass issue hides. A discriminator (VGPR / one SGPR / two SGPR operands, same chain shape) is
a new unit, not a rerun.

**Counted cycles** (`*.lat_twin`, one workgroup; slope between 8 and 16 chains, cycles per
instruction per wave): `v_add_f32` 1.00 (both sizes), `v_fma_f32` 2.02 / 1.99, `v_sub_nc_u32`
1.97 / 0.99 (wave64 / wave32), `v_pk_add_f16` 1.98 / 1.00, `v_mul_lo_u32` 7.93 / 4.00. Counted
cycles per pass agree with the plain units' time × clock within 1% (ffma 16 chains wave64: 556.9
counted, 552 from time; imul 2,086.8 / 2,089; isub 562.5 / 560).

**Twin qualification: 43/60 cells pass.** 12 fail only the per-wave clock criterion: single
dispatches ran at 2,320.6–2,327.3 MHz, 2.0–2.3% above the 2,275 MHz reference (`max`, measured
2026-11-04 under a full-GPU load), while the other waves of the same cells sit at a median of
2,304 MHz; their counted cycles equal the passing sibling cell's (fadd 1 chain: 121.49 wave64
failed, 121.48 wave32 passed). This is the firmware clock under `max` at one-workgroup load, not
a stamp error; the frozen 2% band is kept and these cells stay unqualified. 3 cells fail the
paired ratio — `s_sub_u32` at 2 chains wave64 (0.968) and 8 chains (1.134 / 1.170): the twin's
scalar reads perturb a pure-SALU loop, so SALU twins are not qualified at those depths — and 2 fail
both (`v_mul_lo_u32` 1 chain, ratio 1.02 inconclusive, spans 0.83–0.96 of a short dispatch).

**MB-063 latency hiding** (one dependent chain per wave, occupancy set by LDS_BYTES): the `fadd`
chain is hidden from 8 KiB per workgroup down (82–84 µs, flat), `rcp` from 8 KiB (wave64 2–8%
slower than wave32 in every cell), LDS loads from 4 KiB (95–97 µs), L2 (`glc`) loads from
8 KiB for wave64 (388–403 µs) while wave32 needs ~1.95× the time at the same LDS footprint
(757–801 µs; 32 KiB: equal at 960–970 µs). These are full-occupancy timings: clock-held, no
twin (method limit, `twin_pilot02`).

## MB-062 twins after the warmup fix; latency in counted cycles (partial) (`phase1_lat02`, `p1lat_*`, `max`, 2026-11-06)

Battery B ran as `phase1_lat02` (123 units; stopped by the user after 63 units completed 10/10
valid runs) and then one battery per unit (`scripts/run_quiet_units.py`, labels `p1lat_<unit>`,
with the L2/Infinity Cache flush before each step: `quiet.flush_caches`). Twin units use
`twin_warmup` 2.

**MB-062 twins (10 units, one battery each, all 10/10 valid): 83/100 cells qualify** (battery A:
43/60). Clock band: **3 cells** still fail — fadd 1 chain wave32 (118/120 waves), imul 4 chains
wave64 (59/60), vmem 1 chain wave32 (119/120); the four waves read 2,321.9–2,324.4 MHz (+2.06% to
+2.17% over the 2,275 MHz reference), all in the last timed repetition, so they are no longer a
warm-up transient: under `max` the firmware occasionally runs a whole short dispatch just above the
band (in-window median 2,298–2,300 MHz). Paired ratio: `s_sub_u32` 4 cells (0.965–0.976 at 1–2
chains wave64, 1.136/1.173 at 8 chains) and every `vmem` cell (1.038–1.106: the twin's reads
around a memory-probe chain slow it), `v_add_f64` 1 chain wave32 inconclusive (1.014). These twins
are not qualified; their counted cycles are reported, not used as qualified rows.

**phase1_lat02 twins (63 units): 372/420 measured cells qualify**; 35 fail only the clock band
(waves at 2,321–2,331 MHz; 24/16/11 over-band waves in timed repetitions 0/1/2 of 12,906 each),
13 the paired ratio (all `s_buffer_load` chains, MB-060-smem: 1.06–1.23 — scalar-path chains are
perturbed by the twin's scalar reads, as `s_sub_u32`).

**Latency in counted cycles (step 1.6, 128 rows from the 63 completed units;
`scripts/analyze_counted_latency.py`, `quiet/audits/latency_table_counted_partial.json`):** every
row agrees with the published time × clock table within 0.31 cycles (e.g. `v_sub_f32` 5.00 / 4.98,
`v_rcp_f32` 22.00 / 22.02 wave32 and 27.00 / 27.00 wave64, `v_mul_hi_u32` 13.00 / 13.01 and
16.00 / 16.03, `v_log_f32` 26.74 / 26.98). The same units' own time × clock slope is 8–9% higher
(5.46 for `v_sub_f32`): a fixed **≈220 cycles per dispatch per loop instruction** (median 220,
constant across units of 31–1,031 passes per dispatch and both wave sizes; `v_add3_u32` 450 as one
emitted instruction holds two gated adds) that lies outside the counted bracket and that the
published 16,384-pass dispatches dilute to ≤0.01 cycles. Candidate (not tested): cold instruction
fetch of the loop body at each dispatch. The counted column therefore confirms the published table.
