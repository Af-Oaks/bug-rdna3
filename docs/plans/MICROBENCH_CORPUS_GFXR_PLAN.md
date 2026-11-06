# Plan: microbenchmarks first, corpus patterns second, GFXReconstruct last

Written 2026-11-05 at the student's request. Three phases, strictly in this order; a phase
starts only when the previous one is done or its blocker is recorded. Profile `max` only;
timed work only through `./scripts/run_quiet_battery.sh` (never install, refresh or revoke
the helper; no rescue reruns; ≥ 10 valid runs per unit). Cross-generation work (RX 6800,
RX 9070 XT) is out of scope until the student reopens it.

## Phase 1 — fix and run the microbenchmarks

Starting state (2026-11-05): every timing is exploratory because no clocked twin is
qualified. MB-039's twin passes the untimed gates (bracket audit 8/8 ACO/LLVM × wave32/64 ×
serial/independent, loop identical to `CLOCK=0`, 32/32 extra-FMA faults caught;
`mb039qualify01`); calibration and timing were never run.
`CYCLE_COUNTER_INSTRUMENTATION.md` still says "no code instrumented" and is stale.

| Step | Work | Done when |
|---|---|---|
| 1.1 | MB-039 twin: empty-bracket calibration and one timed quiet unit | per-wave effective clock within 2% of the profile target; paired `CLOCK=1/CLOCK=0` inside the frozen equivalence margin; outputs exact; recorded in INCREMENTS; the plan document corrected |
| 1.2 | Twin rollout to every timed `mechanisms` ladder, then `pattern_attack`, `vopd_operands`, `fp32_vopd` (one owner at a time, no shared helper) | each ladder has `CLOCK` variants and a passing `bracket_audit`; a ladder that cannot be bracketed is listed with its reason |
| 1.3 | MB-062/063: the 23 queued throughput and latency-hiding units, with twins | full throughput and hiding tables with intervals |
| 1.4 | Ladders without timing: MB-044/045/046 (final-ISA dataflow audit), MB-047 (control-flow-aware audit of LLVM branch layouts) | audits pass and units timed, or the blocker recorded |
| 1.5 | Unresolved cells (MB-030.low R8, MB-027.low S64/S8, MB-030.full R0) | each re-measured only as a new, separately justified unit (MB-052-style discriminator), never as a rescue rerun; report stays a range otherwise |
| 1.5 status | 2026-11-06: MB-030.full R0 withdrawn (telemetry artifact; `qf01_diag_clock01/02` separate units hold the clock and pass the gates); MB-030.low R8 and MB-027.low S64 explained by power-of-two lane spacing (MB-052, `qf01_b18`), kept as ranges; MB-027.low S8 (block-order shift at the highest power) gets its discriminator from the clocked twin `MB-027.low_twin` (counted cycles separate clock/power from work), run in battery C. New: MB-065 FMA operand-source discriminator (wave32 `v_fma_f32` half rate), drafted, added after battery B | done when the twin and MB-065 are measured |
| 1.6 | Latency table re-read in counted cycles for the rows whose ladders got twins | table updated with a "counted" column; differences to time × clock explained |

## Phase 2 — corpus patterns and their microbenchmarks

Goal: find the instruction patterns that repeat most in the costliest shaders of the
major titles, know their composition, and measure each pattern's full time against the
cost model's simulated time.

| Step | Work | Done when |
|---|---|---|
| 2.1 | Titles: the best/worst-gain ends of the 22-title corpus (Elden Ring, SOTTR, Guardians of the Galaxy, Cyberpunk 2077, Control, AC6; adjust to coverage) | title list with representation coverage (repeat-aware `isa_repeat_audit.py`) |
| 2.2 | Pattern mining: loop bodies and straight-line windows normalized to opcode/dependency shape (registers renamed), counted by occurrence and weighted by cost-model cycles; reuse `isa_structure.py`, `isa_mix.py`, `costmodel.py` | a ranked pattern table per title: frequency, weighted cost share, instruction-class composition, dependency depth, waits/hints, VGPR/occupancy context |
| 2.3 | Coverage check: for each top pattern, every instruction has a measured latency row (and a twin-qualified ladder) | a coverage list; missing instructions become new MB-061-style rows |
| 2.4 | Pattern microbenchmarks: one ladder per top pattern reproducing its composition and dependency shape at the occupancies seen in the corpus (`pattern_attack` owner), with oracle, fault control, frozen work gate and twin | ladders statically audited and added to a full quiet battery |
| 2.5 | Run the pattern battery; compare measured time per pattern with the cost model's simulated time | a table measured vs simulated per pattern; model corrected where it misses, with the reason |

## Phase 3 — patch GFXReconstruct for vkd3d descriptor heaps

Only after phases 1–2. Blocker recorded on 2026-11-04
(`data/layer_validation/20261104_extraction_ac6/verdict.json`): dump-resources tracks
`VkWriteDescriptorSet` only, one type per binding, ignores `vkCopyDescriptorSets`, and
crashes on `MUTABLE_EXT` heaps.

| Step | Work | Done when |
|---|---|---|
| 3.1 | Patch the local GFXReconstruct (`build/gfxreconstruct-src`, existing tcc patch series): track descriptor copies and per-element types; replace assert-only lookups with checked ones | unit tests in the gfxrecon tree pass; the AC6 target dispatch dumps its resolved heap entries before and after |
| 3.2 | Standalone re-dispatch: rebuild the sparse mutable heaps at the same indices with the dumped resources and push constants | output equals the dumped "after" state exactly |
| 3.3 | Time the extracted dispatch in a quiet unit with its twin; compare with T5 amplification of the same pipeline | agreement or an explained difference |

## Records

Each phase keeps current: the affected `CONTEXT.md` files, INCREMENTS (one entry per
battery or tool result), `docs/TCC1_OUTLINE.md` §3–5, ONGOING, and this plan's status
table. pytest and `scripts/lint_repo.py` clean; one commit per completed step group; the
Codex session's uncommitted files are not committed.

## Status

| Phase | Status |
|---|---|
| 1 — microbenchmarks | in progress (2026-11-05): 1.1 done (MB-039 twin qualified at the latency geometry, not at full occupancy — evidenced); 1.2 kernels instrumented (48/48 timed mechanisms kernels; other owners: no timed path or frozen instrument, recorded), twin units restricted to low-occupancy cases; 1.3 done for 29/33 units (`phase1_tput01`, 290/290 valid: throughput and hiding tables; twins 43/60 cells qualified — 12 clock-band failures from the firmware running 2.0–2.3% above the reference at one-workgroup load, 3 SALU ratio failures, 2 short-dispatch cells), the four refused twins (rcp/dadd/lds/vmem) fixed and moved to battery B; 1.4 audits pass (LDS 150/150, MB-047 30/30), timing blocks lifted, timing pending; new finding to discriminate (1.5-style unit): wave32 `v_fma_f32` with two SGPR operands at half rate. **Blocked on disk**: 18.1 GB free against the 20 GB floor; batteries B/C need ~15 GB; archiving `data/microbench/mechanisms/runs` (38 GB, outside the lifecycle owner) or another cleanup needs the user | 2026-11-06: battery B as `phase1_lat02` (63 units) + one battery per unit with cache flush (`p1lat_*`, running); MB-062 twins 83/100 after twin_warmup 2 — 3 clock-band cells remain (+2.06–2.17%, firmware), recorded; asking the user how to treat them; counted latency (128 rows so far) agrees with the published table within 0.31 cycles. |
| 2 — corpus patterns | not started |
| 3 — GFXReconstruct | not started |

## Goal text

> Execute docs/plans/MICROBENCH_CORPUS_GFXR_PLAN.md in strict phase order. Phase 1: qualify
> MB-039's clocked twin (calibration plus one timed quiet unit), roll twins out to every timed
> microbenchmark ladder, run the 23 queued MB-062/063 units, finish the MB-044–047 audits and
> timing, and re-read the latency table in counted cycles. Phase 2: mine the costliest shaders of
> the major corpus titles for their most repeated instruction patterns and composition, check
> every pattern instruction has a measured, twin-qualified row, create pattern microbenchmarks
> where missing, run them in full quiet batteries and compare measured time with the cost
> model's simulated time. Phase 3, only after 1 and 2: patch GFXReconstruct to track descriptor
> copies and mutable heaps, extract the AC6 dispatch with exact output and compare with
> amplification. Use profile max only and run_quiet_battery.sh for every timed unit (no rescue
> reruns, ≥10 valid runs); keep the plan status, CONTEXT files, INCREMENTS, TCC1_OUTLINE and
> ONGOING current; pytest and lint clean; commit per step group. A step that cannot pass for a
> hardware, driver or tool reason is finished only with that reason evidenced in the plan.
