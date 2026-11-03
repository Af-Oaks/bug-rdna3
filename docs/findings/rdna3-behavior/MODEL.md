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
| BH-005 | **Hazard handling has a price.** Full dependency waits before every instruction cost ×1.6–2.9 where latency is exposed, +7–20% at full occupancy, and +8–16% on AC6's frames. A dependent transcendental chain is 13–17% slower in wave64 at low occupancy  ACO's scheduler does not know the TransUse hazard: with independent work available it fills few transcendental-to-use gaps, and where it fills more, a latency-bound loop runs 3–6% faster despite the extra work | MB-016, MB-024, replay-scenes |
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

## Revision 5 — 2026-10-26 evening: Track A attack results (MB-021, MB-022)

| Entry | Change | Evidence |
|---|---|---|
| BH-001/002 | **Pairing limits cost time.** A second distinct literal blocks a VOPD pair worth ~3% of a VALU-bound loop; VOPD overall is worth 17–19% there and ~0 with few waves. Moving the constant into a register restores 2–3 pairs statically; its time gain (≤2%) is not resolved at 6 blocks | MB-022 |
| BH-004 | **Default wave64 loses on latency-exposed integer work.** With few waves, wave64 runs integer ALU chains ~2× slower than wave32 at constant work (two-pass issue); at full occupancy they tie | MB-021 |
| BH-003/004 | **Register squeezing at occupancy steps, and a fix.** At every wave32 allocation step (144/168/192 VGPRs), ACO's budget leaves the allocator no slack; latency-exposed time doubles. A one-line ACO change (give up one wave when slack < 16 VGPRs) recovers 1.86–1.88× there and 3–7% at full occupancy, and leaves other kernels' code unchanged. In game code (A5.3) it changes 10–26% of stages, almost all wave64, more in the control (Cyberpunk) than in the worst titles; ACO's latency estimate barely moves (median ≤0.23%), so its corpus effect is mostly capacity loss. Under forced wave32 it touches 0.1% of Elden Ring | MB-021 bracket, `mb021-slack`, A5.3, A5.4 |
| BH-004/005 | **Wave64 lane-mask waits: present, cost not measurable** *(corrected 2026-10-27)*. ACO reuses `vcc` and inserts `s_waitcnt_depctr va_vcc` in wave64 only, but a bit-select version with no waits shows the same wave64/wave32 gap (1.28–1.59 at low occupancy), so the gap is wave64's dependent-chain cost, not the hazard. Removing the VCC affinity (maskvcc) keeps one reused SGPR pair, forces VOP3 encodings and is up to 23% slower | MB-023, MB-023b, MB-023c |
| BH-005 | **TransUse waits dominate real frames.** In AC6's replayed frames, stages with `s_waitcnt_depctr va_vdst(0)` carry 37.5% of recorded commands; 99% of those waits follow a transcendental within 8 instructions (GFX11 TransUse hazard). The wait drains all VALU and disappears with ≥6 independent VALU between the transcendental and its use. Cost not yet measured | weakspot_join on AC6 replays |
| BH-003 | **Counted loops are never rotated.** `opt_loop_peel_initial_break` needs a constant loop-carried phi or a foldable break, so a for loop keeps its test in a separate block that ACO's block-local scheduler cannot overlap. A source-rotated loop is 4–6% faster at low occupancy, 2–4% at full; hoisting the descriptor alone gives 0–3%. The `rotate` NIR patch matches source rotation (ratio 1.000–1.006) and hoists the descriptor with it; a short ALU-only counted loop runs 22–27% faster at low occupancy. One regression: wave32 Elden Ring scalar at full occupancy, +8% in both rotated forms, cause open | a3-descriptor-r2, a3-rotate |
| BH-003/006 | **Loop-invariant descriptor loads are not hoisted from top-tested loops.** `nir_opt_licm` only hoists from blocks dominating the loop exit; 11–27% of sampled shaders in four titles reload a descriptor inside a loop  Speculative LICM (patch `licm`) changes 1–12% of stages in three titles and lowers ACO's latency 0.4–1.6% there, without capacity change; in Cyberpunk it adds spills to 118 already-spilling stages. The same under forced wave32. A loop-varying heap index (vkd3d) cannot be hoisted: cheap while the touched descriptors stay in the scalar cache (+4–8%), 1.4–2.2× a fixed index once they do not (random index, upper bound); software pipelining recovers 7–21% at low occupancy and costs 7–9% at full | pattern_attack ISA, loop_reload census, A5.3, A5.5, MB-025 |
| BH-004 | **Scalar work is paid per wave.** Worst-title scalar-load patterns run 35% slower in wave32 than in wave64 at full occupancy (wait chains 27%), because two wave32 waves issue the scalar work twice | MB-021 patterns |
| BH-003/004 | **Occupancy-driven register squeezing defeats the scheduler.** At 168 VGPRs (wave32's 9-wave boundary) ACO recycles registers and adds 106 swaps; the false dependencies leave 254 delay hints and double latency-exposed time. Every scheduler profile is equally slow there, while at 120/256 VGPRs post-RA scheduling is worth 1.8–1.9× | MB-021 |

## What would change this model

A qualified finding can add a measured constraint, confirm a scoped expectation, expose a discrepancy, retract an inference or leave the model unchanged with an explicit reason. Every such change references a closed increment and its raw evidence. Preserve competing explanations until a discriminating observation separates them. New routes remain in the backlog until selected through currentResearch.

Confidence is high in the cited source facts and in the measured semantics/pairing on this specimen. BH-004–006 are documentary entries with audited compile-time interventions and no population measurement yet. Physical timing, routing details and any benefit of the pairing pass remain unresolved. Next (Track A): A1.2 and A1.3 after the user evaluates them. Track B (BK-004) waits for gate 4.

## Revision 5 — 2026-10-26: pattern-source and capacity corrections (MB-021)

| Field | Current bounded result |
|---|---|
| A — Expected | The saved Elden Ring and SOTTR final-ISA samples can guide separate synthetic stress patterns; added source register pressure should lower allowed waves only after an allocation boundary. The parser's distance feature should represent VMEM load→next `vmcnt` wait, not observed use. |
| B — Encountered | The [frozen spec](../../../data/analysis/pattern_attack/20261026-104715_microbench_pattern-attack-spec.json) has Elden Ring sampled fragment median 198 instructions, census 48 VGPR and 7.97% spill share; SOTTR has 1,310 instructions, 72 VGPR and 7.43%; Cyberpunk control has 393 instructions, 48 VGPR and 0.15%. This contradicts the earlier blended “Elden Ring 72 VGPR” description. On gfx1101, 32 generated kernels per wave size passed emitted-code gates and exact-output validation. The register ladder's wave32 physical capacity stayed 16 through 96 emitted VGPRs, then fell to 12/10/9 at 120/144/168; wave64 fell to 12/9/7/5/4 at 60/84/108/144/192. |
| Compiler comparison | The same SPIR-V sources were compiled under `stock-wave32@32` and `stock@64`; emitted code, actual subgroup size, driver files, runner and exact outputs are recorded in [MB-021](INCREMENTS.md#mb-021--corpus-pattern-generator-and-register-capacity-ladder-static-only). Source register words are not emitted VGPRs: 48 and 72 words both yielded 96 wave32 VGPRs. |
| Model update | **Static capacity constraint only.** A compiler allocation step can make source register reductions ineffective until a boundary is crossed. The raw RADV subgroup statistic is in wave32-equivalent slots, so wave64 needs normalization. Neither the source patterns nor the capacity table establish achieved occupancy, cost, game causality or a fix. |
| Next discriminator | After the E7 environment and pinned-clock A/A gate pass, time matched register-ladder cases across the 96→120 VGPR boundary at fixed useful work, then try one code change that crosses it downward. Independently compile/output-qualify A1 VOPD for/against operand cases. |

The 2026-10-10 sample CSVs lack a source-corpus hash; the Cyberpunk corpus was refreshed on
2026-10-24. Keep those pattern links descriptive until a source-identified resample is recorded.

## Revision 6 — 2026-10-26: VOPD literal sharing is materialized (MB-022, open)

| Field | Bounded current knowledge |
|---|---|
| A — Expected | RDNA3's documented VOPD literal slot can be shared by two halves only when both need the same literal; ACO's `is_vopd_compatible` applies that constraint after allocation. A source pair with 257/257 should be pairable, while 257/259 should need two instructions, provided both values remain literal encoded. |
| B — Encountered | Both literals survive final ISA in exact-output wave32 kernels. The equal case contains `v_dual_add_f32` with 257 on both halves: VOPD 9, 40 instructions, 236 B. The conflicting case has two `v_add_f32` with 257 and 259: VOPD 8, 41 instructions, 240 B, and one parsed `literal_conflict`. Both use 24 VGPRs and allow 16 physical waves. With `nosched-vopd`, both have VOPD 0, 49 instructions, 240 B. Ten cases per arm passed source-specific emitted-code and exact-output gates, plus three wrong-output controls per arm. |
| Compiler comparison | At fixed actual wave32, `stock-wave32` versus `stock-wave32-novopd` confirms the pairing pass is effective. The equal/conflict source contrast isolates the literal-sharing rule in this specimen; it is not a runtime B/C ratio because source auxiliary constants differ. Source order 0/1 preserves the pair-count contrast but sometimes changes other machine code. The pressure ladder reaches 120 VGPRs and capacity 12 while retaining eight base VOPD pairs. |
| Model update | **One source-predicted restriction is observed in final ISA and exact output.** Literal equality permits one extra pair at unchanged register capacity here. More source pressure can lower allowed capacity without reducing the pair count, so pair count alone is an incomplete objective. No actual GPU-time cost, occupancy or optimization gain has been established. |
| Next discriminator | Emit a targeted SGPR-plus-literal case and a parity/bank-limited candidate, then test one code/ACO allocation change. Measure cost only after E7 and a pinned-clock A/A, keeping equal useful work and checking any resource change. |

Evidence: [MB-022](INCREMENTS.md#mb-022--vopd-operand-and-register-pressure-attacks) and its
recorded qualification/validation JSON. The separate six-case fixed-register audit is a design
prediction and is not substituted for final-ISA evidence.

## Revision 7 — 2026-10-26: SGPR-plus-literal source probe misses its target (MB-022, open)

| Field | Bounded current knowledge |
|---|---|
| A — Expected | ACO rejects a VOPD candidate instruction containing both an SGPR source and a literal. Derived source prediction: converting the uniform iteration count to float for an FMA with literal 257 might retain that combination. |
| B — Encountered | The 11th source compiled and passed exact outputs in `stock-wave32` and `stock-wave32-novopd`, but its targeted static signature failed in both: `v_cvt_f32_u32_e32 v2, s4` feeds `v_fmaak_f32 v2, v4, v2, 0x43808000`. Ten other source signatures passed per profile. No timing was run. |
| Compiler comparison | The uniform integer is an SGPR at the conversion but a VGPR at the literal-bearing FMA. The final ISA therefore does not exercise the SGPR-plus-literal VOPD exclusion. This does not contradict the ACO rule. |
| Model update | **No new hardware or SGPR legality claim.** The source-level attempt is an unmaterialized design case. The 10/11 static signature denominator must accompany the 11/11 exact-output denominator. The previous literal-sharing result remains scoped to the emitted structural matrix. |
| Next discriminator | Locate a final-ISA candidate that actually combines SGPR and literal, or use an ACO-level constructed case; select a parity/bank candidate in emitted code. Then make affected arithmetic contribute to the output before any performance comparison. |

Evidence: [MB-022 SGPR probe](INCREMENTS.md#mb-022--vopd-operand-and-register-pressure-attacks).

## Revision 8 — MB-040 TransUse placement (2026-11-02)

| Field | Bounded result |
|---|---|
| A — Expected | Derived hypothesis: equal independent work placed between a transcendental instruction and its consumer could change the dependency-wait encoding. |
| B — Observed | On gfx1101, 12/12 compiler/order cases retained eight exp and 48 scalar FMA slots and passed exact-output checks. The work loop contains 7 versus 8 `va_vdst=0` waits in stock ACO wave32/wave64 and LLVM wave32/wave64; ACO scheduler-off has 8/8, forced waits 66/65. |
| Compiler comparison | Profile and actual wave identities, final code and negative controls are in [MB-040](INCREMENTS.md#mb-040--same-work-transuse-placement). Forced waits are a broad intervention. |
| Model update | Static wait counts differ in these compiled loops; their placement, purpose and time cost remain unresolved. No runtime gain or architectural violation is established. |
| Next discriminator | Trace dependencies in the final ISA and qualify a no-hazard matched-work control before timing. |

**MB-040 dataflow refinement (2026-11-02).** In stock ACO, the interleaved
source's filler is emitted before each exp, leaving no intervening vector
instruction before the first read. LLVM instead places four vector instructions
in those intervals and still emits waits. The last exp in grouped stock code
has eight intervening vector instructions and no intervening wait. The first
read can be a next-step multiply rather than the output FMA, so a count of
output FMAs alone cannot establish the hazard distance. This refines the
compiler comparison without establishing timing or a silicon behavior change;
see the [dataflow review](INCREMENTS.md#mb-040--same-work-transuse-placement).

**MB-041 extension (2026-11-02).** With 80 scalar FMA slots per pass, LLVM's
interleaved code has eight vector instructions between each exp and its first
vector read and no intervening dependency wait on all eight paths. ACO's
interleaved code retains close reads and waits; LLVM's grouped code has a long
final path, so it is not an all-close control. This supports a compiler-specific
static spacing observation, not a time or hardware latency estimate. See
[MB-041](INCREMENTS.md#mb-041--longer-same-count-transuse-spacing).

**MB-042 extension (2026-11-02).** On RADV LLVM wave64 the grouped marker
case has eight close exp reads with dependency waits, while the interleaved
case has eight long intervals with no intervening dependency wait. Both retain
eight exp and 80 FMA slots and identical checked output, but use 28 versus 24
VGPRs and different code sizes and filler dependencies. This qualifies a
same-profile static contrast; its time and the individual effect of waits
remain unmeasured. ACO's cases remain close/wait. Evidence: [MB-042](INCREMENTS.md#mb-042--post-consumer-marker-for-transuse-spacing).
LLVM wave64 loops both contain eight exp, 80 FMA and nine multiply encodings;
they also differ in 37/25 delay-hint encodings and 8/0 dependency waits.

**Correction to revision 4 BH-004, 2026-11-02.** Withdraw the claimed
wave32/wave64 barrier costs from MB-015b: its barrier-off case performs
unsynchronized cross-invocation neighbor reads, and its barrier-on source has
two barriers per step. Passing output checks does not repair that comparison.
The older table is retained as historical text; it is not current evidence.
See the [MB-015b correction](INCREMENTS.md#mb-015b-correction--unsynchronized-neighbor-access-2026-11-02).

**MB-044 behavior card, 2026-11-02.** Expected A/B: identical per-lane LDS
work and checked output, with workgroup barriers added in B. Encountered:
the work-loop gate and outputs match in all 35 stride/profile pairs; wave32
emits eight versus zero `s_barrier` instructions per pass. ACO wave64 emits
identical code, while LLVM wave64 changes code and waits despite emitting no
`s_barrier`. Shared-memory ordering is present in both source modes and the
allocated LDS size varies with stride. This is a compiler-code observation,
not measured barrier cost, bank behavior or hardware latency. [Record](INCREMENTS.md#mb-044--ordered-per-invocation-lds-and-barrier-control-2026-11-02).

**MB-045 behavior card, 2026-11-02.** Expected: synchronized neighbor reads
produce their lane-specific value; a next-but-one address makes the check
fail. Encountered: exact output and four loads/stores per pass in 35 stride
and compiler/wave cases; the wrong neighbor failed both output oracles for all
65 active invocations in five stride-1 tail tests. Wave32 and wave64 emit
different synchronization code, and LDS allocation changes with stride. The
result qualifies an address-sensitive instrument on the tested driver/device;
it does not measure physical bank conflicts or barrier latency. [Record](INCREMENTS.md#mb-045--synchronized-cross-lane-lds-control-2026-11-02).

**MB-046 behavior card, 2026-11-02.** Expected: a high shared-memory anchor
keeps allocation at 16 KiB across all stride cases without dropping the four
cross-lane loads/stores. Encountered: both properties and checked output hold
in 35/35 compiler/wave/stride cases, with a detected same-count wrong-address
fault in five stride-1 tail tests. The emitted code changes relative to MB-045;
this constrains allocation within the new sweep without proving equal
occupancy, bank mappings or performance. [Record](INCREMENTS.md#mb-046--fixed-allocation-cross-lane-lds-control-2026-11-02).

**MB-047 behavior card, 2026-11-02.** Expected: source branch and selected
multiplier give the same checked arithmetic while the marker exposes an
inverted predicate. Encountered: all 30 pilot outputs match and the fault is
caught in ten tested profile/mode cases; the retrospective block census
passes 24/30 and cannot identify the LLVM branch loop in six. The control-flow
question and performance remain unqualified. [Record](INCREMENTS.md#mb-047--predicate-observable-branchselect-pilot-2026-11-02).

**Clock mask behavior, 2026-11-02.** A: AMD's ISA says EXEC controls vector
operations and does not affect scalar execution or branches (§3.2.2). B: the
reported ACO CLOCK=4 listing updates EXEC before a scalar clock read without
an intervening conditional branch. The mask update alone therefore does not
predicate that read. Whether dependency resolution makes it wait for all
preceding FMA results is not established by this observation. Adding an explicit
early return (`CLOCK=5`) forces an accumulator-dependent / threshold-dependent
EXEC update followed immediately by `s_cbranch_execz` before each scalar clock
read in 8/8 ACO/LLVM wave32/64 reported listings; however, placing both
`MSG_RTN_GET_REALTIME` reads after the work loop brackets only 44–46 shader
cycles in serial mode and can sample the same 4-tick realtime quantum (`dr = 0`
in `mb039exit01_s1_c5_p3`, while `dc = 46` cycles). Separating the realtime span
so `r0` precedes the 64-iteration loop and `r1` follows `c1` (`CLOCK=6` measured
bracket and `CLOCK=7` post-loop control) gives `dr = 52..84` ticks (multiples of
4 ticks) across all 48 wave rows in `mb039bracket67` (`32/32` pilot cases passed,
`32/32` extra-FMA faults rejected), while `CLOCK=6`'s explicit `if (!valid) return;`
before `c1` emits `s_cbranch_execz` before both `c0` and `c1` and preserves 100%
identical loop opcodes, counts, and VGPR operands (`zero_vgpr_renames = true` in
8/8 cases) relative to the unclocked full-subgroup baseline. [Audit](INCREMENTS.md#mb-039-explicit-exit-loop-spanning-brackets-clock6-and-clock7-2026-11-02).

**Representation correction, 2026-11-02.** LLVM `code_sha256` values identify
the reported assembly representation, not independently verified uploaded
GPU code; symbolic branch words in MB-047 demonstrate why this distinction
matters. Interpret prior compiler A/B observations as reported-code evidence,
and use independent readbacks for the tested execution. [Correction](INCREMENTS.md#correction--reported-llvm-assembly-versus-uploaded-code-2026-11-02).
