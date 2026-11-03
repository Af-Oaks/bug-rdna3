# RDNA3 behavioral model — expected, observed, compiler

**Revision 0 — 2026-09-08. Source-backed seed; new runtime tests NOT RUN.** This is the compact knowledge record for the [kickoff](../../plans/RDNA3_BEHAVIOR_KICKOFF.md), serving ARM2 and selected ARM1 observations. The reusable card and evidence rules live in [REPORTING](../../../.rules/REPORTING.md); dated changes live in [INCREMENTS](INCREMENTS.md).

**A = Expected; B = Observed.** These are comparison columns, not experimental profile names. Every card separately names the actual profiles. A model statement can be source-verified without being measured. An absent observation is explicitly NOT RUN.

## Current schematic

```mermaid
flowchart LR
    R["VGPR banks"] -->|"BH-002: documented constraints"| O["Operand reads"]
    O -. "BH-001: execution description; timing untested" .-> E["FP32 / VOPD operations"]
    E -. "BH-001: output semantics; test queued" .-> W["Results / writeback"]
    W -. "Physical routing unresolved" .-> R
    C["RADV / ACO choices"] -->|"BH-003: source verified"| I["Emitted instruction sequence"]
    I -. "BH-003: specimen not yet compiled" .-> E
```

This is a behavioral abstraction, not exact physical wiring, cache capacity or pipeline-stage count. Solid edges carry documentary/source constraints; dashed edges include unresolved or unmeasured behavior. No edge is marked hardware-measured in this revision. Later measured edges need an increment/artifact link and scope.

## BH-001 — paired FP32 behavior and its performance boundary

| Field | Current knowledge |
|---|---|
| Scope/source | gfx1101 target; AMD R01 §7.6, cover 15-Aug-2023; section read. Initial family: legal wave32 FP32 additions |
| A — Expected | Documented: paired operations with defined output semantics and parallel execution subject to restrictions. Our hypothesis: useful pairing may lower time. The latter is not a documented universal time ratio |
| B — Observed | New specimen/output/timing: **NOT RUN**. Historical P1 timing is not admissible for this claim because its controls failed; see the reviewed findings |
| Compiler comparison | Planned profiles: `stock-wave32` / `stock-wave32-novopd`. Actual specimen and final-ISA pairing: NOT RUN; compare pass effects separately from internal hardware concurrency |
| Model update | **Untested on the new specimen.** Add the documented expectation, not a measured datapath fact. Wrong legal output is a candidate semantic counterexample only after oracle/mode/instrument checks; kernel timing alone cannot falsify internal parallelism |
| Next discriminator | BK-001: freeze bounded input/output predictions and identify which claim the available observation can actually discriminate |

Evidence: [AMD manual §7.6](https://docs.amd.com/api/khub/documents/UkT_UPQL21KfKAMUBFnZTw/content), [R01 bibliography](../../BIBLIOGRAPHY.md), [P1 correction](../current-research/FINDINGS.md). Evidence class: source-verified expectation, untested hardware behavior. The [September 8 review](../review-2026-09-08/FINDINGS.md) owns historical data and its limits.

## BH-002 — documented operand restrictions versus compiler legality

| Field | Current knowledge |
|---|---|
| Scope/source | Same manual §7.6 and pinned Mesa R04; functions `get_vopd_info`, `are_src_banks_compatible`, `is_vopd_compatible` |
| A — Expected | Four VGPR banks with operand-specific source-cache ports; VOPD source/destination restrictions are requirements for legal execution |
| B — Observed | Hardware port throughput/topology: **NOT RUN**. Source inspection finds operand-position bank masks `{0x3, 0x3, 0x1}` and opposite destination-parity checks |
| Compiler comparison | ACO implements bank/parity checks and can try operand swaps under its compatibility rules. The reviewed GFX12-specific exceptions are not gfx1101 behavior |
| Model update | **Source correspondence supported; hardware timing untested.** Record the legality relation. A rejected pair does not measure a port stall; never execute an illegal pair as a performance probe |
| Next discriminator | BK-003: inspect one generated legal pair and trace any absent pair to a specific eligibility/heuristic condition |

Evidence: [ACO scheduler](../../../lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp), same R01/R04 scope. This supports a compiler constraint model, not discovery of a physical cache implementation or a claim that every feasible pair is found.

## BH-003 — compiler phase order and attribution

| Field | Current knowledge |
|---|---|
| Scope/source | Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, clean local source when read on 2026-09-08; `aco_interface.cpp` |
| A — Expected | Research expectation: trace the actual transformation from allocated instructions to paired final code. AMD's ISA does not prescribe ACO phase order |
| B — Observed | Source sequence: allocation precedes VOPD scheduling; ILP scheduling and wait/hint-related passes follow it. New specimen pass dumps and runtime: **NOT RUN** |
| Compiler comparison | `nosched-vopd` disables the inspected VOPD scheduling call. Later passes can mediate final code differences; this is not a guaranteed one-opcode-only intervention |
| Model update | **Source-verified phase order.** Compiler adaptation/heuristic behavior is a distinct layer from hardware semantics. Introducing commit, historical motive and Valve attribution are unresolved; no measured optimization is claimed |
| Next discriminator | BK-003: follow the same specimen through relevant pass boundaries; inspect one change's history only if the finding warrants it |

Evidence: [ACO interface](../../../lib/mesa/src/amd/compiler/aco_interface.cpp), [R04](../../BIBLIOGRAPHY.md). ACO is the Mesa backend under review; source presence does not establish employer, author or performance intent.

## What would change this model

A qualified finding can add a measured constraint, confirm a scoped expectation, expose a discrepancy, retract an inference or leave the model unchanged with an explicit reason. Every such change references a closed increment and its raw evidence. Preserve competing explanations until a discriminating observation separates them. New routes remain in the backlog until selected through currentResearch.

Confidence is high in the cited source facts; physical timing, routing details and benefit of a specific compiler adaptation remain unresolved. Next: BH-001's frozen preconditions and oracle, followed by existing canary qualification.
