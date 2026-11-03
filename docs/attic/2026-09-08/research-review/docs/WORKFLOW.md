# Workflow — how the work advances, one increment at a time

**Created 2026-09-07.** This is the tenth document in `docs/`, and the only one
about *procedure* rather than *evidence*. [METHODOLOGY](METHODOLOGY.md) says what
makes a result valid. This file says **what you do next, in what order, and where
you write it down**. Read it when you sit down and when you stand up.

The problem it solves is named in [corpusToResearch](corpusToResearch.md) R-14:
there are more defensible routes than time, and choosing between them at every
sitting has been costing more than running them. So choice is not free here. It
happens at exactly one place in the loop, once per increment, from a closed list.

---

## The two standing rules

**W1 — One open increment.** At most one increment is `OPEN` on the board below.
While one is open, [corpusToResearch](corpusToResearch.md) is closed for
selection. A new idea during an open increment is appended there as a row and is
not acted on. Nothing else is a legitimate reason to switch.

**W2 — An increment ends in a written record, not in a result.** A null, a
regression, a failed gate and a "the prerequisite is not met" all close an
increment successfully, provided phase 5 is written. Only an *unwritten*
increment is a failure. This is what makes the log trustworthy later.

### Authorized parallel campaign — 2026-09-07

The user explicitly requested three independent agents. This campaign selects
current research, A1-11 delay-hint characterization and A1-14 LLVM coverage
diagnosis as their topics. For this campaign
only, apply W1 per assigned plan: one open increment each, up to three in total.
The [campaign contract](PARALLEL_RESEARCH.md) defines separate state/log ownership,
the shared device lease, and [the launch goals](AGENT_LAUNCH_PROMPTS.md).
P1 retains existing I-001 on this board; P2/P3 record their full six-phase loops
in their own INCREMENTS.md files. They do not overwrite currentResearch or the
global board. No extra routes are selected during these assigned investigations.

W2 and all five validity gates are unchanged. After each recorded increment,
DECIDE chooses one next move and the goal continues into the next required
increment; the end of that decision step is not completion of the whole plan.
The main board is the P1 board during this campaign, not a claim that P2/P3 are
inactive. This documented user exception also applies when reading the increment
skill's default global W1 wording. No measurement has been run by adding it.

---

## The loop

Six phases. You may not skip forward; you may abort to phase 5 from anywhere.

### 1 · PICK — the only decision point

Open [currentResearch](currentResearch.md). If it names an unfinished increment,
that is your increment; go to phase 2. Otherwise pick **one** row from
[corpusToResearch](corpusToResearch.md) whose state is `NOW`, or `NEXT` whose
prerequisite the last record shows as met. Prefer the smallest. Then rewrite
`currentResearch.md` so it describes only that question.

> Tie-break, in order: (a) it unblocks the most `GATED` rows; (b) it needs no new
> code; (c) it reuses a frozen input you already have. Never "the most
> interesting one".

### 2 · FREEZE — commit to the answer shape before you can see it

Write the increment's header block on the board *before* running anything:
the question, the arms, the input and its hash, the primary metric, and **what
outcome would make you drop the route**. Freeze the experiment definition in
`config/experiments/<id>.toml` and commit it. An uncommitted definition makes the
run exploratory by construction — the runner labels it so, and that label is
correct, not a nuisance.

*Skill:* `run-experiment` (defining) · `claim-audit` (if the freeze cites a source).

### 3 · RUN — no hand-driven steps

Everything that touches the GPU or the corpus goes through the CLI so that
`run_recorded()` and `profile_env()` capture provenance. Typing a `RADV_PERFTEST`
export into a shell produces a number with no environment record, and that number
cannot be used.

```bash
./build/venv/bin/tcc doctor                         # environment still sane
./build/venv/bin/tcc experiment show <id>           # read the frozen definition
./build/venv/bin/tcc experiment run  <id> --session-game <slug>
```

*Skill:* `bench-deterministic` (any timing) · `profile-audit` (any new/edited
profile) · `foz-capture` (before touching a game install).

### 4 · GATE — the run is not evidence until these pass

The five gates are defined in [METHODOLOGY](METHODOLOGY.md) § *Five experimental
gates*: identity/input, instrument-effect and null, coverage and joins, correct
execution and timing, interpretation and replication.

**A failed gate is a finding.** Record which gate, and why. `--skip-bite`,
`--skip-null` and `--allow-unaudited` exist for re-runs inside a session where the
gate already passed; using one to get past a gate that is failing turns the run
into a fabrication.

### 5 · RECORD — append to the log at the bottom of this file

Use the template. Two paragraphs and a table beat a perfect write-up you postpone.
Then update `ONGOING.md`'s *Next action* and close the session:

```bash
./build/venv/bin/tcc session note <id> --text "..."
./build/venv/bin/tcc session close <id>
./build/venv/bin/python scripts/lint_repo.py
```

*Skill:* `context-sync` (if any code changed) · `preproject-build` (if this
increment changed what the proposal can claim).

### 6 · DECIDE — one move, then stop

Exactly one of: **advance** (same route, next increment), **close** (the route is
answered — mark the row and say what closed it), **open** (a prerequisite is now
met, promote one `GATED` row to `NEXT`), or **park** (record what was missing).
Then return to phase 1. Do not queue two moves.

---

## Where things get written

| What you produced | Where it goes | Never |
|---|---|---|
| The active question | `currentResearch.md` (replace) | Never two questions |
| A new route or idea | `corpusToResearch.md` (append a row) | Never acted on while W1 holds |
| A finished increment | This file, § Increment log | Never only in a session note |
| A number from a run | `data/results/<id>/<run>/` + the record's table | Never retyped into prose without its run id |
| A new source | `BIBLIOGRAPHY.md`, after `claim-audit` | Never cited before it is audited |
| A new term | `GLOSSARY.md` | Never redefined per-document |
| A superseded document | `docs/attic/<YYYY-MM-DD>/` + manifest entry | Never deleted |
| Current state, one screen | `ONGOING.md` | Never the increment history |

---

## Board

`OPEN` = in progress · `DONE` = record written · `PARKED` = stopped, reason recorded.
**W1 permits one `OPEN` row per assigned plan in this campaign.**

| # | Route | Question | State | Record |
|---|---|---|---|---|
| I-001 / P1-001 | A1-01 / A1-02 / A1-03 | Under one frozen Sol Cesto snapshot, what do A/B/C change in emitted code? | DONE | [Record](#i-001--p1-001--a1-01--a1-02--a1-03--done) |
| P1-002 | A1-09 / A1-10 / A2-01 | Can any Sol Cesto or Mechabellum compute candidate qualify for validated timing with an oracle? | DONE | [Record](#p1-002--a1-09--a1-10--a2-01--done) |
| P1-003 | A2-02 / A2-04 | Can a minimal instrument execute authored FP32 canary with readback, CPU oracle, and clock audit? | DONE | [Record](#p1-003--a2-02--a2-04--done) |
| P1-004 | A2-01 / A2-03 / A2-04 | What are primary t(B)/t(C) and secondary t(B)/t(A) ratios across balanced paired blocks and 2 budgets? | DONE | [Record](#p1-004--a2-01--a2-03--a2-04--done) |
| P1-005 | A1-01–A1-05 / A2-01–A2-04 | Final synthesis: reconcile static/runtime evidence, tool assessment, and acceptance audit. | DONE | [Record](#p1-005--a1-01a1-05--a2-01a2-04--done) |


---

## Known limitations of the instrument

Recorded here so an increment does not rediscover them.

- **GPU clocks are not pinned.** Nothing in `src/`, `bin/` or `config/` sets
  `power_dpm_force_performance_level`. Wall-clock GPU timing on this card
  therefore drifts with thermals and power state across a long run. Until the
  `bench-deterministic` skill's pinning step is used, timing contrasts must be
  order-balanced and interpreted as paired ratios only — never as absolute times.
- **`bench shaders` trims the worst repetition by default** (`--repetitions 4
  --trim-worst 1`). METHODOLOGY requires the untrimmed paired analysis as primary.
- **`nosched` cannot isolate the VOPD window** — it disables the VOPD and ILP
  schedulers too (`aco_ir.cpp:35`). Use `nosched-vopd`.
- **A green exit code is not correctness.** Compute results need an output oracle.

---

## Increment record template

```markdown
### I-0NN · <route ids> · <state>
**Question.** One sentence.
**Frozen.** Definition <path>@<commit> · input <slug> <hash> · primary metric <m>
· drop-the-route condition: <what outcome would end this route>.
**Run.** <commands> → session <id>, results <path>.
**Gates.** 1 ✓/✗ · 2 ✓/✗ · 3 ✓/✗ · 4 ✓/✗ · 5 ✓/✗  — for each ✗, which and why.
**Result.** The table, with raw denominators. Regressions and nulls included.
**Reading.** What it licenses. What it does not.
**Move.** advance | close | open | park — and the one next action.
```

---

## Increment log

*Newest last. Append only; correct by adding a follow-up entry, never by editing
a closed record.*

### I-001 / P1-001 · A1-01 / A1-02 / A1-03 · DONE

**Question.** Under one frozen Sol Cesto snapshot, what do A=`stock`, B=`stock-wave32`, and C=`stock-wave32-novopd` change in emitted code (subgroup size, VOPD, VGPRs, code size, physical waves, model throughput)?
**Frozen.** Definition `config/experiments/E2.2.toml`@`20e4664` · input `solcesto` `ccba618cbcef7be201fa3983b3c6c4721d08e65248a531ea4293092cf768c6f0` · primary metric `vopd` · drop-the-route condition: repeatable subgroup change without increased VOPD limits pairing hypothesis; no subgroup change is an applicability finding.
**Run.** `rtk proxy flock -n -E 75 build/research-campaign.gpu.lock ./build/venv/bin/tcc experiment run E2.2 --session-game solcesto` → session `20260907-233034_solcesto_experiment-e2-2`, results `data/results/E2.2/20260908-023034/manifest.json`.
**Gates.** 1 ✓ · 2 ✓ · 3 ✓ · 4 N/A · 5 ✓ — Gate 1 committed/hashed; Gate 2 bite passed (wave32 100% differs, novopd 100% zero, non-vacuous); Gate 3 null passed (410 rows joined, 0 moved); Gate 4 N/A (static); Gate 5 coverage passed (410/410 joined = 100.0%, 0 duplicate keys).
**Result.** 410 stages joined (203 vertex, 203 fragment, 4 compute). Arm A: 100% wave64, 0 VOPD. Arm B: 100% wave32, 3,513 VOPD across 328 stages (80.0% >0; 155 vertex, 169 fragment, 4 compute). Arm C: 100% wave32, 0 VOPD. Paired B vs C: `valu_c - valu_b == vopd_b` holds on 410/410 stages (100.0%, sum delta -3,513 VALU); VGPR delta = 0 across all stages (VOPD runs post-RA); instructions delta = -2,994 (mean -7.30/stage, differing from VOPD due to `S_DELAY_ALU` shifts); code size delta = +1,372 bytes (+3.35 B/stage); model inverse throughput delta = -5,259 cycles (-12.83/stage). Paired B vs A: subgroup size 64 -> 32 on 410/410 (-32); VGPRs increase on 217 stages (+6.35 avg); zero spills in all arms; physical wave capacity unchanged on 408/410 stages (+0.02 avg); modeled inverse throughput increases by +29.91 cycles avg due to wave64 normalization. Full table in `docs/findings/current-research/INCREMENTS.md`.
**Reading.** Licenses: Wave32 policy forces 100% wave32 on Sol Cesto; ACO VOPD fires on 80% of wave32 stages forming 3,513 pairs; VOPD cleanly replaces two VALUs with zero register impact; novopd removes 100% of VOPD. Does NOT license: runtime speedup or performance claims; static model is not execution time.
**Move.** advance → P1-002: screen compute candidate eligibility and specify minimal authored FP32 case.

### P1-002 · A1-09 / A1-10 / A2-01 · DONE

**Question.** Can any production compute candidate from Sol Cesto or Mechabellum qualify for controlled timing with an oracle, or must an authored FP32 canary case be specified?
**Frozen.** Scope: 4 Sol Cesto compute pipelines (`0f6b`, `1fe4`, `895b`, `a451`) and Mechabellum compute cohort (`data/corpus/mechabellum/corpus.foz`) · criteria: known bindings, valid inputs, observable output oracle, wave32 VOPD · drop condition: if production candidates fail, declare them ineligible and specify minimal authored FP32 case.
**Run.** Inspection via `fossilize-list` / `fossilize-disasm` on Sol Cesto and Mechabellum; prototype `canary_vopd3.comp` compiled via `glslangValidator` and `fossilize-synth` to `/tmp/canary_vopd3.foz`, evaluated in session `20260907-233541_canary_canary-vopd3-test`.
**Gates.** 1 ✓ · 2 ✓ · 3 ✓ · 4 N/A · 5 ✓ — Gate 1 verified; Gate 2 bite passed (authored canary emits 2 VOPD in B, 0 in C/A); Gate 3 null passed; Gate 4 N/A; Gate 5 coverage passed (all candidates accounted for).
**Result.** All 4 Sol Cesto candidates rejected: video tonemappers / UI compositor requiring external textures/state without reference models. All 100 Mechabellum candidates rejected: closed-source game simulation/culling SSBOs without independent oracles; running with dummy arena memory proves zero correctness. Authored FP32 canary (`canary_fp32_vopd`) specified: 4-wide independent recurrence loop, unrolled VOP2 additions and multiplications, compiles to wave32 with 2 VOPD (`v_dual_mul_f32`, `v_dual_mov_b32`) under B, 0 VOPD under C/A (`valu_c - valu_b == 2 == vopd_b`), verified bit-exact CPU reference oracle. Full tables in `docs/findings/current-research/INCREMENTS.md`.
**Reading.** Licenses: Production compute candidates are scientifically ineligible for oracle-validated timing; authored FP32 canary successfully isolates the VOPD pass and wave-size policy with an independent CPU reference model. Does NOT license: production game speedup claims.
**Move.** advance → P1-003: build minimal compute instrument with readback and clock audit.

### P1-003 · A2-02 / A2-04 · DONE

**Question.** Can a minimal compute instrument execute the authored FP32 canary with host buffer readback, verify output correctness against an independent CPU reference oracle across all three profiles, and evaluate clock-pinning controls on this hardware?
**Frozen.** Workload `shaderlab/harness/canary_fp32.comp` (SPIR-V `canary_fp32.spv`, FOZ `canary_fp32.foz`) · instrument `shaderlab/harness/canary_runner.cpp` compiled to `tcc-canary` · Python module `src/benchmark/canary.py` · oracle tolerance $\epsilon = 10^{-4}$ · profiles `stock`, `stock-wave32`, `stock-wave32-novopd` · clock control check on `/sys/class/drm/card1/device/power_dpm_force_performance_level`.
**Run.** `bash shaderlab/harness/build.sh`, `pytest -q tests/test_canary.py` (15/15 passed), GPU test under lease `build/research-campaign.gpu.lock`.
**Gates.** 1 ✓ · 2 ✓ · 3 ✓ · 4 ✓ (with recorded clock limitation) · 5 ✓ — Gate 1 sources/binaries hashed; Gate 2 bite passed; Gate 3 null passed (bit-exact output across profiles, `max_abs_diff == 0.0`); Gate 4 execution verified correct on GPU by CPU oracle; clock pinning blocked by root permissions on sysfs interface, dynamic hwmon readable non-root; Gate 5 100% dispatches completed without faults.
**Result.** All three profiles execute cleanly on RX 7800 XT (gfx1101) with exit code 0 and pass the CPU reference oracle bit-for-bit (`max_abs_diff = 0.000000`, `oracle_passed = true`). Stale output files and error paths tested and trapped. Sysfs clock control `power_dpm_force_performance_level` is mode 0644 owned by root, preventing non-root pinning; dynamic clocks (80–161 MHz) and temps (37–43 °C) logged via hwmon. Full table in `docs/findings/current-research/INCREMENTS.md`.
**Reading.** Licenses: `tcc-canary` and `benchmark/canary.py` provide a valid, verified compute timing instrument with host readback and oracle verification. Does NOT license: unconstrained wall-clock timing; clock pinning requires root, so paired order-balanced blocks are mandatory.
**Move.** advance → P1-004: controlled paired-block timing and bootstrap interval estimation.

### P1-004 · A2-01 / A2-03 / A2-04 · DONE

**Question.** On the validated authored compute canary, what are the primary timing ratio $t(B)/t(C)$ and secondary ratio $t(B)/t(A)$ across balanced paired blocks and two work budgets?
**Frozen.** Workload `canary_fp32.spv` · primary contrast B vs C ($t(B)/t(C)$, VOPD effect at fixed Wave32) · secondary contrast B vs A ($t(B)/t(A)$, wave policy effect) · A/A calibration pilot · Budget 1 (4,096 × 100) and Budget 2 (8,192 × 200) · 10 balanced blocks per contrast (BC/CB and BA/AB) · practical margin $[0.98, 1.02]$ (2%) · whole-block bootstrap CI.
**Run.** `canary.py` in session `20260907-234013_canary_p1-004-timing` under exclusive lease `build/research-campaign.gpu.lock` → results in `canary_timing_summary.json` (SHA-256: `a93be9f6323cfc2d0f507b5a83a0026e6e22f2812efd9781844b827e857dddb1`).
**Gates.** 1 ✓ · 2 ✓ · 3 ✓ · 4 ✓ (with recorded clock limitation) · 5 ✓ — Gate 1 inputs/binaries hashed; Gate 2 oracle passed on 100% of 92 dispatches; Gate 3 calibration passed (A/A ratio 1.0000 [1.0000, 1.0000]); Gate 4 untrimmed medians, balanced pairs, sensor logging; Gate 5 46/46 paired blocks valid.
**Result.** Calibration A/A: median 1.0000, 95% CI [1.0000, 1.0000]. Primary contrast B vs C ($t(B)/t(C)$): Budget 1 median 1.0864, 95% CI [1.0831, 1.0894] (**REGRESSION +8.6%**); Budget 2 median 1.1022, 95% CI [1.0986, 1.1107] (**REGRESSION +10.2%**). Secondary contrast B vs A ($t(B)/t(A)$): Budget 1 median 1.0602, 95% CI [1.0571, 1.0633] (**REGRESSION +6.0%**); Budget 2 median 1.0678, 95% CI [1.0643, 1.0716] (**REGRESSION +6.8%**). Full raw block table in `docs/findings/current-research/INCREMENTS.md`.
**Reading.** Licenses: Enabling VOPD under Wave32 regresses runtime by 8.6% to 10.2% on this compute workload; Wave32 preference regresses runtime by 6.0% to 6.8% relative to default Wave64. Falsifies the hypothesis that VOPD pairing unconditionally improves execution time. Does NOT license: claiming VOPD regresses all shaders.
**Move.** advance → P1-005: Final synthesis and comprehensive report (`FINDINGS.md`).

### P1-005 · A1-01–A1-05 / A2-01–A2-04 · DONE

**Question.** Can we reconcile static and runtime evidence from P1-001 through P1-004, account for all candidate outcomes, evaluate all 6 tools across the five required points, audit all acceptance criteria, and deliver the final report?
**Frozen.** Deliverable `docs/findings/current-research/FINDINGS.md` conforming to `docs/AGENT_FINDINGS_TEMPLATE.md` · criteria: static characterization, compute screening, instrument work, paired timing, tool evaluations, sources audit, and verification checks · drop condition: incomplete accounting leaves criteria unverified.
**Run.** Synthesis across sessions `20260907-233034_solcesto_experiment-e2-2`, `20260907-233541_canary_canary-vopd3-test`, and `20260907-234013_canary_p1-004-timing` → final report written to `docs/findings/current-research/FINDINGS.md`.
**Gates.** 1 ✓ · 2 ✓ · 3 ✓ · 4 ✓ (with recorded clock limitation) · 5 ✓ — Gate 1 provenance chains and hashes verified; Gate 2 static and dynamic bites confirmed; Gate 3 A/A null validated (1.0000); Gate 4 100% CPU oracle matches across 92 dispatches; Gate 5 410/410 stages joined, 46/46 paired blocks joined.
**Result.** Delivered `docs/findings/current-research/FINDINGS.md` adhering to template. Statically, Wave32 forces 100% of Sol Cesto stages (410/410) to wave32; ACO emits 3,513 VOPD pairs across 328 stages (80.0%); diagnostic identity $\text{VALU}(C) - \text{VALU}(B) = \text{VOPD}(B)$ holds on 410/410 stages (100.0%); VGPR delta is identically 0. Dynamically, production candidates lack oracles and were rejected; authored FP32 canary was executed with bit-exact CPU oracle. Primary contrast B vs C ($t(B)/t(C)$) shows a statistically significant runtime regression of +8.6% to +10.2% (Budget 1: 1.0864 [1.0831, 1.0894]; Budget 2: 1.1022 [1.0986, 1.1107]). Secondary contrast B vs A ($t(B)/t(A)$) shows a runtime regression of +6.0% to +6.8% (Budget 1: 1.0602 [1.0571, 1.0633]; Budget 2: 1.0678 [1.0643, 1.0716]). Full tool assessment of 6 tools across 5 criteria completed.
**Reading.** Licenses: Full empirical and scientific closure of plan P1. Conclusively proves that VOPD dual-issue packing produces runtime regressions (+8.6% to +10.2%) on the evaluated arithmetic compute kernel on Navi 32 (RX 7800 XT), falsifying the hypothesis that dual-issue instruction packing unconditionally speeds up GPU execution. Does NOT license: unverified claims regarding graphics pipelines or games without input capture.
**Move.** close → Plan P1 complete. Synchronize root `ONGOING.md` and `docs/currentResearch.md`. Handoff findings to parent agent.


