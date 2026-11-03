# RDNA3 behavioral model — expected, observed, compiler

**Revision 1 — 2026-09-08. Output semantics and pair legality measured on one specimen; timing NOT RUN.** This is the compact knowledge record for the [kickoff](../../plans/RDNA3_BEHAVIOR_KICKOFF.md), serving ARM2 and selected ARM1 observations. The reusable card and evidence rules live in [REPORTING](../../../.rules/REPORTING.md); dated changes live in [INCREMENTS](INCREMENTS.md). Revision 0 is preserved in `docs/attic/2026-09-08/kickoff-implementation/`.

**A = Expected; B = Observed.** These are comparison columns, not experimental profile names. Every card separately names the actual profiles. A model statement can be source-verified without being measured. An absent observation is explicitly NOT RUN.

## Current schematic

```mermaid
flowchart LR
    R["VGPR banks"] -->|"BH-002: documented constraints; emitted pair satisfies them (measured, 1 specimen)"| O["Operand reads"]
    O -. "BH-001: execution description; timing NOT RUN (gate 4 unmet)" .-> E["FP32 / VOPD operations"]
    E -->|"BH-001: output semantics exact on 2 cases × 2 profiles (measured)"| W["Results / writeback"]
    W -. "Physical routing unresolved" .-> R
    C["RADV / ACO choices"] -->|"BH-003: source verified"| I["Emitted instruction sequence"]
    I -->|"BH-003: specimen compiled; pair formed in B, removed in C (measured)"| E
```

This is a behavioral abstraction, not exact physical wiring, cache capacity or pipeline-stage count. Solid edges carry documentary/source constraints or a measured observation with its increment; dashed edges include unresolved or unmeasured behavior. Measured edges apply to the BK-001 specimen on gfx1101 under the recorded build only.

## BH-001 — paired FP32 behavior and its performance boundary

| Field | Current knowledge |
|---|---|
| Scope/source | gfx1101 target; AMD R01 §7.6, cover 15-Aug-2023; section read. Family: legal wave32 FP32 additions, exactly representable integer-valued inputs ([BK-001 claim](BK-001-CLAIM.md)) |
| A — Expected | Documented: paired operations with defined output semantics and parallel execution subject to restrictions. Our hypothesis: useful pairing may lower time. The latter is not a documented universal time ratio |
| B — Observed | **Semantics measured, timing NOT RUN.** Session `20260908-181115_canary_bk002-qualification`, build `0656ae8ced48fe82c4aa`, driver `Mesa 26.1.0-devel (git-6e3d805735)`: outputs bit-exact against the independent integer oracle for 65×7 and 4096×100 invocations×iterations under both `stock-wave32` and `stock-wave32-novopd`, 3 readbacks each; zero-work, partial-write and corrupt-output controls all rejected. Clock pin refused (`Permission denied`), so no duration exists. Historical P1 timing remains inadmissible |
| Compiler comparison | Actual profiles `stock-wave32` (B, `VOPD 1`) / `stock-wave32-novopd` (C, `VOPD 0`), actual wave size 32 in both; see BH-003 for the emitted code |
| Model update | **Supported within tested conditions for output semantics; untested for time.** Retained constraint: legal paired FP32 ADD produces the documented result on this device/build. No counterexample; agreement does not prove universal correctness. Kernel timing, when available, classifies the pass effect and cannot falsify internal parallelism |
| Next discriminator | BK-004 after gate 4 is met: pilot resolution check, then ≥20-block A/A calibration and the B/C ratio against the frozen [0.98, 1.02] margin. Predicted direction from BH-003: ratio < 1 but bounded by scalar loop overhead |

Evidence: [BK-002 record](INCREMENTS.md#bk-002--instrument-qualification), [BK-002-AUDIT.json](BK-002-AUDIT.json), [AMD manual §7.6](https://docs.amd.com/api/khub/documents/UkT_UPQL21KfKAMUBFnZTw/content), [R01 bibliography](../../BIBLIOGRAPHY.md), [P1 correction](../current-research/FINDINGS.md). Evidence class: measured (semantics), source-verified expectation (execution description), untested (time).

## BH-002 — documented operand restrictions versus compiler legality

| Field | Current knowledge |
|---|---|
| Scope/source | Same manual §7.6 and pinned Mesa R04; functions `get_vopd_info`, `are_src_banks_compatible`, `is_vopd_compatible` |
| A — Expected | Four VGPR banks with operand-specific source-cache ports; VOPD source/destination restrictions are requirements for legal execution |
| B — Observed | Hardware port throughput/topology: **NOT RUN**. Emitted pair on the specimen: `v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6`, destinations of opposite parity, src0 banks 1/0, src1 banks 3/2, disjoint without operand swap (recomputed offline in `BK-002-AUDIT.json`); it executed with exact outputs |
| Compiler comparison | ACO's operand-position bank masks `{0x3, 0x3, 0x1}` and opposite destination-parity check accept exactly this pair; no swap path was exercised. The reviewed GFX12-specific exceptions are not gfx1101 behavior |
| Model update | **Source correspondence supported and one legal pair measured as correct; port timing untested.** A rejected pair still does not measure a port stall; never execute an illegal pair as a performance probe |
| Next discriminator | A specimen whose eligible pair needs the swap path or fails a bank check, chosen in BK-005 only if a discrepancy or unused opportunity appears |

Evidence: [ACO scheduler](../../../lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp), [BK-003 record](INCREMENTS.md#bk-003--one-matched-compiled-case). This supports a compiler constraint model, not discovery of a physical cache implementation or a claim that every feasible pair is found.

## BH-003 — compiler phase order and attribution

| Field | Current knowledge |
|---|---|
| Scope/source | Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, clean local source at execution (driver string `git-6e3d805735`); `aco_interface.cpp`, `aco_ir.cpp` flag table |
| A — Expected | Research expectation: trace the actual transformation from allocated instructions to paired final code. AMD's ISA does not prescribe ACO phase order |
| B — Observed | Retained pass-input IR (after spilling, before RA) is identical for B and C and holds two independent `(precise) v_add_f32`. Final ISA differs only in the loop body: one VOPD (B, 21 instructions) versus two VOP2 (C, 22); registers, code size, waitcnts, delay hints and clauses identical; assembly hashes stable across five compilations per profile |
| Compiler comparison | `nosched-vopd` disables `schedule_vopd`, which runs after hardware lowering and before `schedule_ilp`. On this specimen no later pass mediated the difference, so B/C is an isolated encoding contrast here; that is a specimen property, not a general guarantee |
| Model update | **Source-verified phase order and one measured isolated pass effect.** Classification: hardware-required restriction satisfied; policy toggle of one pass; no heuristic miss. Introducing commit, historical motive and Valve attribution remain unresolved and untraced because no discrepancy warranted it |
| Next discriminator | BK-004 timing of this exact contrast; a history trace only if a measured gain or an unused opportunity appears |

Evidence: [ACO interface](../../../lib/mesa/src/amd/compiler/aco_interface.cpp), [R04](../../BIBLIOGRAPHY.md), [BK-003 record](INCREMENTS.md#bk-003--one-matched-compiled-case). ACO is the Mesa backend under review; source presence does not establish employer, author or performance intent.

## What would change this model

A qualified finding can add a measured constraint, confirm a scoped expectation, expose a discrepancy, retract an inference or leave the model unchanged with an explicit reason. Every such change references a closed increment and its raw evidence. Preserve competing explanations until a discriminating observation separates them. New routes remain in the backlog until selected through currentResearch.

Confidence is high in the cited source facts and in the measured semantics/pairing on this specimen; physical timing, routing details and any benefit of the pairing pass remain unresolved. Next: meet gate 4 with the user's approval, then BK-004 pilot and calibration.
