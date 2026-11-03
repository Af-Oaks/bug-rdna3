# RDNA3 behavioral model — expected, observed, compiler

**Revision 3 — 2026-10-25 (exploratory timing, appended below the cards; the cards keep their revision-2 text).** Revision 2 — 2026-10-06. Adds BH-004 (registers/occupancy), BH-005 (delay hints) and BH-006 (memory access) as documentary entries with their compile-time interventions; none of the three is measured yet. BH-001–003 unchanged. Timing NOT RUN.** Revision 1 is preserved in `docs/attic/2026-10-06/track-a-rework/` (preservation manifest there). This is the compact knowledge record for the [kickoff](../../plans/RDNA3_BEHAVIOR_KICKOFF.md); since the 2026-10-06 rearrangement it serves Track A (compiler study, [ARM1](../../ARM1_CORPUS.md)) first and Track B (timing) when gate 4 is met. The reusable card and evidence rules live in [REPORTING](../../../.rules/REPORTING.md); dated changes live in [INCREMENTS](INCREMENTS.md). Revision 0 is preserved in `docs/attic/2026-09-08/kickoff-implementation/`.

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

## BH-004 — register allocation, wave size and occupancy

| Field | Current knowledge |
|---|---|
| Scope/source | gfx1101; AMD R01 §2.1 *Wave32 and Wave64* and §3.3.2.1 *VGPR Allocation and Alignment* (sections read 2026-10-06); pinned Mesa R04 `radv_get_max_waves` in `radv_shader.c`, ACO `schedule_program` (`aco_interface.cpp:126`) |
| A — Expected | Documented: wave64 issues each VALU and VMEM instruction twice (low and high half), scalar work once (§2.1). VGPRs are allocated in blocks; devices with 1536 VGPRs per SIMD allocate in blocks of 24 for wave32 and 12 for wave64, up to 256 VGPRs per shader (§3.3.2.1). Derived, not documented: per-thread VGPR demand sets a register-limited wave capacity per SIMD ([metrics table](../../../.rules/METRICS.md#resources-and-occupancy)); the 16-wave ceiling used there comes from RADV's source, not from the manual. Our hypothesis: RADV's wave64 default trades VOPD eligibility for register-allocation and issue behavior, and forcing wave32 changes demand and capacity per executable in title-dependent ways |
| B — Observed | **NOT RUN as a population.** Specimen only: under B and C the BK-001 kernel has 24 VGPRs and 16 subgroups per SIMD with no spills (BK-002/MB-001). P1 reported unchanged B/C VGPRs on 410 Sol Cesto executables, which MB-004 showed is a 15.7% subset (the stock replayer dropped descriptor-buffer pipelines); B/A capacity transitions are untabulated. A1.3 (accepted) and A1.2 now cover the full replayable population |
| Compiler comparison | Two compile-time interventions, both audited: **A→B** (`stock` → `stock-wave32`, wave preference) changes the allocation granularity; **pre-RA scheduler** isolated as `stock-wave32-presched-only` (`nosched-ilp,nosched-vopd`) vs `stock-wave32-nosched` (`nosched`), the only pass that differs between them being `schedule_program`, which trades instruction overlap against register pressure. Audit on Sol Cesto 2026-10-05: `latency` differs on 98.8% of stages for that pair. Note: `analysis/stats.py` currently drops RADV's `Pre-Sched VGPRs` column, which would give register demand before scheduling directly |
| Model update | **Documentary entry; compiler intervention audited; population effect untested.** Classification so far: wave size is a driver policy; allocation granularity is a documented hardware property; pre-RA scheduling is a compiler heuristic. Capacity is an upper bound, never achieved occupancy, and never a time |
| Next discriminator | [A1.2](../../../config/experiments/A1.2.toml) B/A per title: subgroup transitions with VGPR and physical-wave-capacity deltas. [A1.3](../../../config/experiments/A1.3.toml) presched-only vs nosched: does the pre-RA scheduler move VGPRs and capacity, or only ACO's latency model? Literature anchors: [R10](../../BIBLIOGRAPHY.md) (Shobaki, Kerbow, Mekhanoshin, CGO 2020: the occupancy-versus-ILP tradeoff a pre-RA scheduler makes) and [R08](../../BIBLIOGRAPHY.md) (Shobaki et al., CGO 2024: occupancy-aware GPU scheduling, one of the two AA02 papers), adapted to gfx1101 limits rather than copied |

Evidence: [AMD ISA](../../../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf) §2.1 p.9, §3.3.2.1 p.17; [metrics](../../../.rules/METRICS.md); profile audits in [INCREMENTS](INCREMENTS.md).

## BH-005 — delay hints (`S_DELAY_ALU`)

| Field | Current knowledge |
|---|---|
| Scope/source | gfx1101; AMD R01 §5.7 *ALU Instruction Software Scheduling* (read 2026-10-06); pinned Mesa `insert_delay_alu` and `combine_delay_alu` (`aco_interface.cpp:171,177`); [P2 decoder](../delay-hints/FINDINGS.md) |
| A — Expected | Documented: `S_DELAY_ALU` names which earlier VALU instruction a following one depends on; **the hardware decides the number of delay cycles**. It is optional and not required for correct operation, should be inserted only when needed, packs two dependencies (`InstID1`, `Skip`, `InstID0`) into one instruction, and may execute in zero cycles in parallel with the previous instruction (§5.7). Our hypothesis: hint density and dependency classes reflect how much independent work the scheduler found, so they move when the schedulers are ablated |
| B — Observed | **Descriptive only.** P2 decoded hint encodings on live programs; no population census per title, and no ablation |
| Compiler comparison | **No ACO_DEBUG flag disables `insert_delay_alu`.** Observable under the scheduler ablations in A1.3 (`-noilp`, `-presched-only`, `-nosched`), which change what the hints describe; removing hints outright would need a patched Mesa (`custom` driver), out of scope for now |
| Model update | **Documentary entry; observable, not directly ablatable.** Counting hints or summing dependency distances cannot reconstruct stall cycles: the hardware picks the delay. A hint census is evidence about compiler decisions, not about time |
| Next discriminator | A1.3: `S_DELAY_ALU` density and decoded dependency mix per executable under B vs `-noilp`. A hint-removal patch only if a timing route is opened and a specific dependency effect is suspected |

Evidence: [AMD ISA](../../../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf) §5.7 p.44; clause rule (§4: `S_DELAY_ALU` must not occur within a VALU clause); [metrics](../../../.rules/METRICS.md#descriptive-static-metrics).

## BH-006 — memory access: waits, clauses and cache-policy bits

| Field | Current knowledge |
|---|---|
| Scope/source | gfx1101; AMD R01 §4.1.1 *Cache Controls: SLC, GLC and DLC* (read 2026-10-06); pinned Mesa `insert_waitcnt` (`aco_insert_waitcnt.cpp`), `form_hard_clauses`, and the GFX11 branch of `ac_get_hw_cache_flags` (`ac_shader_util.c`) |
| A — Expected | Documented: GLC controls the first-level cache, SLC the L2, DLC the memory-attached last-level cache (MALL) if present; the manual's policy table maps each combination to an LRU/stream/evict policy per level (§4.1.1). Our hypothesis: ACO's wait placement hides memory latency behind independent work, and the emitted cache bits are a compiler/driver choice visible in the ISA |
| B — Observed | **NOT RUN.** No census of waits, clauses or cache bits per title |
| Compiler comparison | Ablation `stock-wave32-forcewait` (`ACO_DEBUG=force-waitcnt`): `insert_waitcnt` emits a wait immediately after any instruction leaving a counter outstanding (`aco_insert_waitcnt.cpp:571`), removing latency hiding. Audit on Sol Cesto 2026-10-05: ACO `latency` differs on 100% of stages. Cache-policy bits need a small ISA parser that does not exist yet |
| Model update | **Documentary entry; wait-placement intervention audited; cache bits unparsed.** Static counts cannot see addresses, reuse or concurrency, so most cache questions (R20–R24) belong to Track B. `force-waitcnt` is a diagnostic ablation, never a shipping configuration |
| Next discriminator | A1.3 B vs `-forcewait`: waits, clauses and ACO's model per executable. Then a cache-bit census over A1.2's titles once the parser exists. Retention/bypass effects only with a runtime route |

Evidence: [AMD ISA](../../../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf) §4.1.1 p.35; [GFX11 cache flags](../../../lib/mesa/src/amd/common/ac_shader_util.c).

## Revision 3 — 2026-10-25: what the exploratory timing adds (MB-005 … MB-008)

This revision is **exploratory, not frozen-rule**. Clocks were not pinned; every duration was read against the sysfs clock, activity and power sampled during it, with an A/A twin and null controls (`docs/plans/TIMING_TELEMETRY_PLAN.md`). The specimens are synthetic (`kernel.comp`, `kernel_unroll.comp`, `kernel_wset.comp`) on one gfx1101 board.

| Card | Change | Evidence |
|---|---|---|
| BH-001 | **Timing observed (exploratory).** The predicted direction holds: ratio < 1, bounded by scalar loop overhead. At U=1 one VOPD saves exactly one issue cycle of a ~23-cycle latency chain (−4%). When the VALU is the bottleneck (U=32, ≥4 waves/SIMD, buffers in VRAM), VOPD saves 1.77–1.88× in cycles and 1.58–1.70× in energy, against ACO's 1.99× model. Time shows only 1.50–1.55×, because the firmware clocks the slower code about 20% higher. Latency-bound code (one wave per SIMD) gains about 1% | MB-006, MB-007 |
| BH-004 | **Population measured (static).** On A1.2's five titles: the default is wave64 for 97.9–100% of stages; forced wave32 adds 25–43% VGPRs and lane capacity falls to 0.50–0.62×; no spills. **New timing constraint:** wave64 matches wave32+VOPD within 1% when FP32-add-bound, and is far ahead when scalar or loop control dominates (2.06 vs 5.58 cycles per step). On this code the default policy loses no FP32 throughput | MB-005, MB-007 |
| BH-006 | **Hierarchy measured from time.** No cache-hit counter of the patched RADV passes a known-answer test on gfx1101. A dependent-load working-set sweep in VRAM resolves the levels instead (MB-008). Buffer placement is itself a first-order effect: system-RAM buffers doubled the cycles per step at full occupancy | MB-007, MB-008 |
| BH-004 (MB-009) | **Opcode ladder.** wave64 equals wave32+VOPD on FP32 add and beats it by 6–26% (cycles) on FMA, mul+add and integer, at ≥4 waves/SIMD. Transcendentals (`v_exp_f32`) reverse it: wave64 is 6–21% slower. ACO's model, which rates wave64 equal to VOPD and no-VOPD at about 2×, misses both effects | MB-009 |
| BH-004 (MB-011) | **Armored Core VI.** Default wave64 is 36–38% cheaper in cycles than forced wave32 on AC6's own dense mix under load; ACO's inverse-throughput model predicted 0.639 and the hardware gave 0.624–0.644. Through that calibration, AC6's static B/A ×1.353 predicts about 26% throughput lost by forcing wave32. VOPD is the smallest lever (−16% to +3%); the scheduler matters more | MB-011 |
| BH-003/006 (MB-012) | **Regime flip.** With AC6's memory share, `force-waitcnt` and the unscheduled build cost 3–11% when loads hit L2 and save 5–11% when they come from the Infinity Cache; DRAM-bound wave64 fetches about 20% less than wave32. Compiler rankings need the serving cache level | MB-012 |
| BH-006 (MB-010) | **Counters validated.** L0/L1/L2 hit ratios track capacity ÷ working set inside one dispatch; MB-007's opposite verdict was a test confounded by inter-dispatch cache invalidation. Infinity Cache hit rate from counters + UMC: 52.6% of L2 misses at 128 MB (model 50%) | MB-010 |
| BH-004 (MB-010) | **Corpus prediction.** Inside VALU-dense code, transcendentals are 3–8% of VALU in all 22 titles. Forcing wave32 should not raise throughput there, except possibly slaythespire2 | MB-010 |
| BH-006 (MB-008) | Working-set sweep: steps at 64 KB, 512 KB, 8 MB and 128 MB match the L0/GL1/L2/MALL capacities. gpu_metrics UMC activity is 0% until the 64 MB MALL is exceeded, then 7–74%, so it is a validated DRAM-traffic signal | MB-008 |
| BH-003 | `force-waitcnt` exposed a stock ACO placement: a `vmcnt` wait for a pre-loop load sits inside the loop body and issues every iteration (+1 cycle per iteration at low occupancy). LLVM leaves loop-carried `v_mov` copies on the dependent chain (1.5–2.1× at U=4) | MB-006, MB-007 |

### The core logic, as the evidence now stands

1. **A compiler choice matters only through the resource that bounds the code.** The same VOPD pass saves 0%, 1%, 4% or 88% in cycles depending on what bounds the shader:
   - scalar/loop control;
   - dependent-chain latency;
   - VALU issue;
   - memory, at a given cache level.
2. **The wave-size policy and VOPD are not separate knobs.** RDNA3 has two ways to double-rate FP32: VOPD in wave32, or wave64's own 64-lane issue. On FP32 adds they deliver the same throughput, so "the default suppresses VOPD" (BH-004, true in the encoding) does not by itself mean lost throughput. Wave32 pays in VGPRs and lane capacity; wave64 pays where the work cannot use both halves. The specimen's adds always can, which is the open limit (below).
3. **Clock and placement are confounders that must be measured, not assumed.** The firmware's clock choice moves with the code (2.10 vs 1.74 GHz for the same work) and with buffer placement. Telemetry cycles, energy and activity are read with every duration for that reason.
4. **The game question is therefore a regime census, not a VOPD count.** *(MB-009 sharpens it: inside VALU-dense code the deciding variable is the transcendental share. Where it is about zero, the default wave64 is at least as fast as forced wave32+VOPD; where it is high, wave32 can win.)* For each title, the useful number is how much shader work is VALU-bound with enough occupancy, versus latency-, scalar- or memory-bound. Only the VALU-bound part can move with wave policy or pairing. Track A can estimate that statically from A1.1/A1.2 rows (VALU share, memory share, occupancy, loop structure). Track B's job is to calibrate those static proxies on specimens whose regime is known.

**Open limits that keep this exploratory.**
- Opcode families: tested in MB-009 (add, FMA, mul+add, integer, `exp2`), each as a pure dependent chain. Real shaders mix them, and conversions, LDS and texture are untested.
- One board, unpinned clocks.
- The cycle estimate assumes the reported clock is the clock the SIMDs ran at.

## Revision 4 — 2026-10-25/26: replayed game frames and the mechanism ladders

Sources:
- [replay-scenes](../replay-scenes/FINDINGS.md): AC6's real frames recompiled per profile, same-frame
  GPU busy;
- INCREMENTS MB-013 … MB-018: exploratory ladders with telemetry, A/A twin and null controls.

Clocks are unpinned throughout.

| Entry | Change | Evidence |
|---|---|---|
| BH-004 | **Measured on real frames.** Forced wave32 removes about 11% of AC6's instructions (VOPD) at equal VALU work, yet same-frame GPU busy rises 9–16% in three scenes (A/A 0–3%). MB-011's direction holds on frames, not only on a synthetic mix | replay-scenes |
| BH-004 | **Occupancy, at fixed code.** *(Corrected 2026-10-26, run t2; t1 had a folded chain.)* A dependent FMA chain needs about 8 resident waves per SIMD: 1.10–1.28× at 4, 1.7–2.0× at 2, 3.1–3.9× at 1; at high occupancy wave64 is 16–21% faster. MB-014 t4: divergence costs wave32 ×1.8 and wave64 ×1.35 at full occupancy, and the lane-32 split costs only wave64 (+23%). Scattered per-lane DRAM loads are bandwidth-bound even at one wave (619 of 624 GB/s), so occupancy buys nothing there | MB-013a/b |
| BH-004 | **Barriers are a wave32 cost.** With 64-invocation workgroups, one barrier per step costs wave32 +18–23% and wave64 1–2%, because the workgroup is one wave64. LDS bank conflicts cost up to ×5 in both | MB-015 |
| BH-005 | **Hazard handling has a price.** Full dependency waits before every instruction cost ×1.6–2.9 where latency is exposed, +7–20% at full occupancy, and +8–16% on AC6's frames. A dependent transcendental chain is 13–17% slower in wave64 at low occupancy | MB-016, replay-scenes |
| BH-006 | **Wait placement and clauses matter most.** In compute, forced waits after each load cost +27–34% at low occupancy and nothing at full occupancy. On AC6's frames they cost **+19–34%**, against a frozen prediction of ±5% | MB-017, replay-scenes |
| BH-006 | **Instruction cache.** A loop body past 32 KB costs 2.3× when few waves run it, and about nothing at full occupancy. VOPD saves no code bytes | MB-018 |
| BH-001 | **VOPD on frames.** Turning the pairing pass off costs 1–4% of AC6's frame GPU time | replay-scenes |

**What revision 4 changes in the core logic.**
- Point 1 holds, with a new term. The resource that bounds the code must be read at the
  occupancy the frames *achieve*, not the capacity the registers allow. AC6's frames have capacity
  16 but respond to wait placement like the low-occupancy ladders.
- In these frames, latency-hiding decisions (wait placement, clauses, hazard waits) are worth 10–30%,
  and VOPD about 2%.
- Wave size enters through mechanisms that cost wave32 a fixed amount per wave: barriers, and
  likely per-wave setup in graphics. These outweigh wave32's latency advantage at low occupancy.
  The per-wave graphics costs are not yet isolated (open).

## What would change this model

A qualified finding can add a measured constraint, confirm a scoped expectation, expose a discrepancy, retract an inference or leave the model unchanged with an explicit reason. Every such change references a closed increment and its raw evidence. Preserve competing explanations until a discriminating observation separates them. New routes remain in the backlog until selected through currentResearch.

Confidence is high in the cited source facts and in the measured semantics/pairing on this specimen. BH-004–006 are documentary entries with audited compile-time interventions and no population measurement yet. Physical timing, routing details and any benefit of the pairing pass remain unresolved. Next (Track A): A1.2 and A1.3 after the user evaluates them. Track B (BK-004) waits for gate 4.
