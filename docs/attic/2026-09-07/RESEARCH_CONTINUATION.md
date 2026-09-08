# Research continuation — gap analysis, source-verified findings, and the refactor plan

> Working document. Opened 2026-09-02 to answer one question — *what is
> structurally missing in this repo to actually run Arm 1 and Arm 2* — and to
> absorb the open questions parked in `mental_notes.txt` so they stop living in
> a scratch file.
>
> **Companion reading:** [COMPREHENSIVE_RESEARCH_DOSSIER.md](COMPREHENSIVE_RESEARCH_DOSSIER.md)
> (the compiled theory) · [ARM1_CORPUS.md](ARM1_CORPUS.md) · [ARM2_COMPILER.md](ARM2_COMPILER.md)
> (the two arms) · [../REPOCONTEXT.md](../REPOCONTEXT.md) (the rules) ·
> [../ONGOING.md](../ONGOING.md) (live status).
>
> **Claim classes** as defined in [RESEARCH_GUIDELINES.md](RESEARCH_GUIDELINES.md):
> 🟩 verified at source in this pass · 🟨 located but not read at source ·
> 🟥 derived or inferred here, not measured.
>
> **Nothing in this file is a measurement.** Everything marked 🟩 was read in
> `lib/mesa` at commit `6e3d8057357` or in this repo's own tree on 2026-09-02.
> Where I say "expect X", that is a prediction to be falsified, not a result.

---

## 0. How to read this

Six parts, in dependency order:

| Part | Answers |
|---|---|
| **I** | What is missing in the code to run Arm 1 and Arm 2 — the direct answer to the question asked |
| **II** | Eight things I verified in the Mesa source while looking, four of which change existing documents |
| **III** | Every open question from `mental_notes.txt`, one at a time, with what is settled and what is a study to run |
| **III-B** | Eight sources added 2026-09-02 — what each was verified to say, and what it licenses this thesis to claim |
| **III-C** | The wave-size policy read at source: the five-level decision, the occupancy arithmetic that explains the Wave64 default, and what forcing Wave32 corpus-wide would cost |
| **IV** | The refactor plan: what to build, in what order, and what each step buys |
| **V** | Data-integrity rules — how to make "do not poison the data" mechanical instead of aspirational |
| **VI** | The skills and linters that enforce Part V without a human remembering to |

Parts I–III are research. Parts IV–VI are engineering. They are in one file
because the engineering exists only to make the research defensible, and reading
either half alone produces the wrong priorities.

---

# Part I — What is structurally missing to run Arm 1 and Arm 2

## 1.1 The honest summary

**The repo has instruments. It does not have an experiment.**

Every measurement path is built and null-tested — M1 across 17,725 stages at
exactly zero delta, M3 at −0.008%, the corpus at 30.02 GB sha256-verified across
18 titles. That is genuinely more than most theses have at this stage. But
against that, the whole project holds:

- **one row** in `data/ledger/ledger.csv`, dated 2026-08-03, from a null test;
- **one real ablation result** (*Sol Cesto*, 300 stages, 2026-08-21);
- **zero** corpus-wide numbers, on a corpus that has been complete for a month.

And the one real result has a problem that is worth stating plainly, because it
is the cleanest illustration of the actual gap:

> 🟩 The *Sol Cesto* ablation in [ARM2_COMPILER.md](ARM2_COMPILER.md) §5 was
> produced by three hand-typed `fossilize-replay` invocations, documented as
> such in that file's own method block. It did not go through `tcc`, so it went
> through **no session, no `run_recorded()` environment snapshot, no artifact
> registry, no sha256, and no ledger row.**

[../REPOCONTEXT.md](../REPOCONTEXT.md) § "Measurement rules" says every
subprocess whose output could reach the thesis goes through
`provenance.run_recorded()`. The project's single most important number to date
is the one that did not. That is not sloppiness by the person who ran it — it is
the tooling telling you what it is missing. There was no command to run. Typing
the shell by hand was the only available path.

**So the gap is not "more instruments". The gap is that nothing composes the
instruments into a sweep, and nothing forces a sweep through the evidence
chain.** Everything below is a specific instance of that.

## 1.2 Arm 1 — what blocks each queued analysis

| Queued | Needs | Exists today | Missing |
|---|---|---|---|
| **A1.1** corpus-wide wave census | 18 games × ≥3 profiles, joined, grouped by `cohort`/`api` | `tcc stats run` — **one** session, **one** driver, one `.foz` | a sweep runner; a corpus-scoped (not session-scoped) results table; **`api`/`cohort` are unfilled in 9+ game TOMLs** |
| **A1.2** cost-not-count regression | wait density (M1/ISA) regressed against M3 GPU ns | both columns collected | no statistics layer at all — no regression, no CI, no FDR, no clustered inference despite METHODOLOGY promising them |
| **A1.3** forced-wave32 intervention | M1 + M3 under `stock` vs `stock-wave32` | both profiles exist and `stock-wave32` is proven to bite | nothing runs M1 and M3 as one paired experiment; `tcc bench shaders` and `tcc stats run` do not share a definition of "the same run" |
| **A1.4** occupancy limiter per stage | attribute VGPR / LDS / scratch as the binding limiter | `max_waves` collected | no limiter attribution; and see **F2** below — the statistic is not what the docs assume |
| **A1.5** feed Arm 2 the ablation | same as A1.1 with `ACO_DEBUG` profiles | profiles exist | same missing sweep runner |

Three structural holes, in order of how much they cost:

**1. There is no N-way, multi-game comparison.** `compare.py` joins exactly two
tables on `(pipeline_hash, stage)` inside one session. A1.1 needs 18 games × 5
profiles and a group-by. That is not a bigger `compare` — it is a different
shape: a **long-format result table keyed by `(game, profile, pipeline_hash,
stage, metric)`**, appended to across runs, queried afterwards. The current
wide-format per-session CSV cannot express it.

**2. Results are not versioned.** 🟩 `.gitignore` excludes `data/` entirely.
Sessions, stats tables, ISA dumps, the ledger — none of it is in git. The only
durable record of any number is prose in a Markdown file, typed by hand. A number
can therefore change between two readings with nothing detecting it, which is
the exact failure mode the provenance layer was built to prevent, defeated one
layer up.

**3. The grouping variables are empty.** 🟩 `api = "unknown"` in at least nine
`config/games/*.toml`; `cohort = "unclassified"` in most. A1.1's headline is
"group by cohort and api". `api` is cheaply recoverable — the SPIR-V generator
magic word in the `.foz` modules identifies vkd3d-proton vs DXVK vs a native
Vulkan compiler — and until it is filled, the corpus census cannot be
stratified, which is the whole point of having 18 games instead of 2.

## 1.3 Arm 2 — what blocks each experiment

| Experiment | Needs | Missing |
|---|---|---|
| **E2.0** fix/validate profiles | — | ✅ done; three profiles (`custom`, `capture-rdc`, `bench-mangohud`) still unaudited |
| **E2.1** VOPD pairing horizon | authored GLSL, parameterised by N, compiled and stat-read | **the entire authored-shader path.** `shaderlab/experiments/` is empty |
| **E2.2** corpus-wide ablation | the Arm 1 sweep runner | same missing runner as A1.1 |
| **E2.3** bank-conflict cost | forced register placement, or measurement of conflicts as they occur | see below — this is the important one |
| **E2.4** `s_delay_alu` distance curve | authored shaders + M3 timing | authored-shader path |
| **E2.5** occupancy staircase | authored shaders with stepped VGPR demand | authored-shader path; and **F2** changes what it is validating against |
| **E2.6** ACO vs LLVM | `RADV_DEBUG=llvm` profile | 🟩 **nothing.** The local Mesa build has `amd-use-llvm = True`. One TOML file |

Four structural holes:

**1. No authored-shader path exists.** Four of six experiments need "write a
GLSL kernel parameterised by N, compile it, read its statistics, time it". The
repo can only consume `.foz` databases recorded by games. There is no
GLSL→SPIR-V step, no pipeline-creation-from-source step, no sweep concept, and
`shaderlab/experiments/` is an empty directory. 🟥 The cheapest design is
almost certainly *not* a new harness: author the kernels, build them into a
synthetic `.foz` once, and then **every existing instrument — `stats`, `isa`,
`compare`, `mine`, `bench shaders`, the ledger — works on them unchanged.**
Microbenchmarks become just another corpus entry. That reuses six modules
instead of writing a seventh.

**2. Nothing can count a bank conflict.** This is the most valuable missing
instrument in the project, and it is easy to miss because it looks like it
already exists. `isa.py` parses Final Assembly and counts *mnemonics*. To
support Arm 2's central claim you need to count *lost pairs*: for each adjacent
pair of independent VALU instructions in the final assembly, decide whether it
was VOPD-legal and, if it was not, **why** — destination parity, source bank
collision, opcode-slot asymmetry, or literal conflict. That is a static analysis
of text this repo already produces, and it needs no compiler patch. Call it the
**counterfactual pairing analyzer**. Without it, §2.1 of ARM2 stays what its own
"Known problems" section admits it is: a structural argument with no magnitude.

**3. There is no compiler-patch workflow.** 🟩 `custom_mesa_layer/` is a
verbatim copy of ACO with no modifications; `scripts/build_custom_aco.sh`
exists; `ledger.compiler_rev()` hashes the folder's git log. What is missing is
everything between: no patch series, no way to assert "this build differs from
stock in exactly these lines", and — the mirror image of the standing
"prove-a-profile-bites" rule — **no gate that a custom build actually differs
when it is supposed to.** The null test proves stock == custom. Nothing will
ever prove custom != stock, so a build that silently failed to apply a patch
will read as "the patch had no effect".

**4. Two horizons are conflated.** See **F8**. ARM2 §2.2 names the 16-node
post-RA window as *the* compiler horizon. 🟩 There is a second, much larger,
occupancy-dependent pre-RA window, and E2.1's prediction depends on which one
is binding.

## 1.4 The cross-cutting gaps — these block both arms

1. **No test suite.** 🟩 `find . -name "test_*.py"` outside `lib/` and `build/`
   returns nothing, while AGENTS.md §6 instructs running the suite as a
   baseline. Two functions can corrupt results silently rather than crash:
   `config.profile_env()` (drop `nocache` and every A/B compares warm against
   cold) and `stats._classify_column()` (correctness depends on branch order and
   it has already produced one wrong-column bug).
2. **Ruff is a declared dependency with no configuration and no gate.** 🟩
   `pyproject.toml` requires `ruff>=0.16.1`; there is no `[tool.ruff]` section
   and nothing runs it. `.ruff_cache/` exists, so it has been run by hand.
3. **No CI.** 🟩 `.github/` contains only an unrelated vendored `modernize`
   directory, and 🟩 `.gitignore` excludes `.github/` — so even if a workflow
   were written it would not be committed.
4. **No experiment registry.** Experiments are named in prose (E2.1…E2.6,
   A1.1…A1.5, SB-0) with no machine-readable definition, no pre-registered
   hypothesis, no acceptance criteria, and no link from a result back to the
   experiment that produced it. The ledger has a `notes` free-text column doing
   that job.
5. **`data_dir` has two owners.** 🟩 `session.py` uses `paths.data_dir()`
   (hardcoded `repo_root()/data`); `collect.py` and `corpus.py` use
   `cfg.paths.data_dir` from TOML. Point the TOML elsewhere and artifacts split
   across two roots silently.
6. **`bin/tcc-launch.sh` is gitignored**, and so is `.claude/`. Both hold
   hand-written, acceptance-tested procedure that is one `rm` from gone. Any
   skill written under `.claude/skills/` inherits the same fate.
7. **`data/archive/` is 2.4 GB of untracked legacy logs** sitting in the way of
   every `du`, listed as an open question since August.

---

# Part II — Findings verified at source in this pass (2026-09-02)

Read in `lib/mesa` at `6e3d8057357` and in this repo. Four of these change
existing documents; two of them resolve open questions that were blocking
hypotheses.

## F1 — 🟩 The Wave64 default is **driver policy**, not a compiler-backend choice

*Answers `mental_notes.txt` line 52–54 directly.*

`radv_shader.c` sets the wave size for every stage from `pdev->cs_wave_size` /
`ps_wave_size` / `ge_wave_size` / `rt_wave_size` — the values initialised to 64
in `radv_physical_device.c:2506-2509` — and it does so in
`radv_shader_spirv_to_nir`-time setup, **before** any backend is selected.
🟩 `radv_use_llvm_for_stage()` (`radv_physical_device.h:280-283`) simply returns
`pdev->use_llvm`, and is consulted much later, at
`radv_pipeline.c:266,324,345,428`.

**Consequence:** the Wave64 default applies identically whether ACO or the LLVM
AMDGPU backend compiles the shader. It is not "the AMD compiler's policy" and
not "ACO's policy" — it is RADV's, one level above both. Any sentence in the
thesis attributing wave-size selection to a compiler is wrong.

## F1b — 🟩 There is a wave32 escape hatch nobody has accounted for

Also in `radv_shader.c`, in the compute path:

```c
/* Use wave32 for small workgroups. */
if (local_size <= 32)
   wave_size = 32;
else if (require_full_subgroups)
   wave_size = 64;
else
   wave_size = default_wave_size;
```

🟥 **This is very likely the entire explanation for Remnant II's 248 wave32
stages (1.40%)** — they are compute shaders whose workgroup is ≤ 32 invocations,
which get wave32 regardless of driver policy. If so, the "1.4% of shaders are
wave32" population is not a random sample of shaders: it is *small-workgroup
compute*, systematically different in register pressure and memory behaviour
from everything else.

**Why it matters:** ARM1 §A1.1's finding is currently phrased as "wave32 stages
carry VOPD at 98.4%". If the wave32 stages are all small-workgroup compute, that
statistic is confounded by workload class, and the comparison "wave32 shaders
have more VOPD than wave64 shaders" is between two populations that differ in
more than wave size. The *forced*-wave32 comparison (profile `stock-wave32`)
does not have this problem and is the one to lean on.

**Test (cheap, no new code):** in the existing Remnant II stats table, check
whether the 248 wave32 stages are compute-only and whether their workgroup size
is ≤ 32. One query against a CSV already on disk.

## F2 — 🟩 The "Subgroups per SIMD = 32 vs max 16" discrepancy is **resolved**

This was blocking H3 and E2.5, and was listed as a must-resolve in ONGOING,
TODO and ARM2. `radv_shader.c:2826-2868`, `radv_get_max_waves()`, final line:

```c
return gfx_level >= GFX10 ? max_simd_waves * (wave_size / 32) : max_simd_waves;
```

🟩 `max_waves_per_simd = 16` for GFX10_3+ (`ac_gpu_info.c:244-246`). For a
wave64 shader, `wave_size / 32 == 2`, so a shader that fits 16 physical
wavefronts per SIMD is **reported as 32**.

**Both numbers were right.** The driver's `Subgroups per SIMD` statistic is
normalised to *wave32-equivalent* slots, not physical wavefronts. Neither
STATE_OF_THE_ART §4 item 5 nor the driver is wrong; the statistic is scaled and
no document said so.

Three things follow, and two of them are corrections:

1. 🟥 **`max_waves` is not comparable across wave sizes as "occupancy".** It is
   comparable as "wave32-equivalent work slots". Latency hiding depends on the
   *physical* wave count, which is `max_waves / (wave_size/32)`. `compare.py`
   diffs `max_waves` directly and the ledger carries `d_max_waves_mean`; in any
   comparison where wave size moves (which is exactly A1.3 and E2.2's B-vs-A
   column) **that column currently compares two different units.**
2. 🟩 The rest of the same function independently confirms the occupancy
   arithmetic the dossier derived from the ISA PDF: `physical_vgprs =
   num_physical_wave64_vgprs_per_simd * (64 / wave_size)` — 🟩 768 for NAVI32
   (`ac_gpu_info.c:287-289`), so 1536 in wave32 — and for GFX10_3+ the demand is
   aligned to `real_vgpr_gran * (wave32 ? 2 : 1)` = **24**. The dossier's
   staircase table is now confirmed from two independent sources.
3. E2.5 changes character. It is no longer "validate a derived table against the
   driver"; the driver's formula *is* the table. E2.5 becomes the more
   interesting experiment: **does measured GPU time actually step at the 24-VGPR
   boundaries the formula predicts?**

## F3 — 🟩 `Inverse Throughput` is already wave-size-normalised

`aco_statistics.cpp:609-624`:

```c
double parallelism = program->num_waves;                     // occupancy enters here
for (...) parallelism = MIN2(parallelism, latency / usage[i]);
double waves_per_cycle  = 1.0 / latency * parallelism;
double wave64_per_cycle = waves_per_cycle * (program->wave_size / 64.0);
wave64_per_cycle *= max_utilization;
program->statistics.invthroughput = round(1.0 / wave64_per_cycle);
```

🟩 The metric is *cycles per wave64-equivalent of work*. The `wave_size / 64`
factor means the "wave32 needs twice as many waves" objection stated in ARM2 §5
("A vs B is not apples to apples") is **already handled inside the metric**.

That does not make A-vs-B valid — it makes the *reason* it is fragile different,
and sharper:

- 🟩 `parallelism` is seeded from `program->num_waves`, i.e. the occupancy the
  compiler thinks it achieved. Forcing wave32 moved median VGPRs 36 → 48, so
  `num_waves` moved, so the A and B columns differ in occupancy assumption as
  well as in code.
- 🟩 ACO's own comment, immediately above, admits the model's direction of
  error: *"This likely exaggerates the effectiveness of parallelism because it
  ignores instruction ordering. It can assume there might be SALU/VALU/etc work
  to from other waves while one is idle but that might not be the case…"*

🟥 **And this reframes the Sol Cesto result in a way worth taking seriously.**
On a wave64-normalised metric, the three columns read: default 20,365 · wave32
30,405 · wave32-no-VOPD 35,386. Lower is better. **ACO's own cost model says
forcing wave32 is a ~49% net loss on this title, even with 2,990 VOPD
instructions won.** The B-vs-C comparison (VOPD is worth 14.08% *given* wave32)
is correct and is what the doc claims. But the headline that has been forming —
"wave32 unlocks VOPD, therefore wave32" — is not supported by the compiler's own
model, and the model's bias (exaggerating parallelism) runs in the direction
that would make wave32 look *better* than it is, not worse.

**This is the highest-value M3 run available.** It is a real, falsifiable
disagreement between a static model and measured time, on a title M3 can cover.

## F4 — 🟩 The VOPD bank rule, exactly as implemented

`aco_scheduler_ilp.cpp:186-197`:

```c
static const unsigned bank_mask[3] = {0x3, 0x3, 0x1};
...
info.src_banks |= 1 << (port * 4 + (op.physReg().reg() & bank_mask[port]));
```

🟩 `src0` and `src1` are masked to 4 banks (`reg & 3`); `src2` to 2 (`reg & 1`,
the even/odd parity rule). `src_banks` is a 10-bit set — bits 0–3 for src0, 4–7
for src1, 8–9 for src2 — and 🟩 `are_src_banks_compatible` reduces the whole
legality question to `(a_src_banks & b_src_banks) == 0`, i.e. **disjoint port ×
bank occupancy**. `is_dst_odd` carries the destination-parity rule separately.

This confirms the dossier §2.3 against the compiler rather than the PDF, and —
more usefully — it means the legality test is a ~15-line pure function over
physical register numbers. **Anything that can read register numbers out of
disassembly can reimplement it exactly**, which is what makes the
counterfactual pairing analyzer of §1.3 a weekend of work rather than a project.

## F5 — 🟩 ACO's register allocator already has the mechanism it would need

This upgrades Arm 2's central claim and is the most important finding in this
pass.

🟩 `aco_register_allocation.cpp` contains zero occurrences of `vopd` — confirmed
again. But it is **not** a naive allocator with no way to express placement
preferences:

- 🟩 `struct assignment` carries `uint32_t affinity` and a
  `precolor_affinity` bit with `set_precolor_affinity()` (`:59-84`);
- 🟩 `get_reg_affinity()` (`:1992`) tries an affinity register first and falls
  back cleanly if it is taken;
- 🟩 `get_affinities(ctx)` is called at `:3971`, as the **first** step of
  `register_allocation()`, and seeds affinities from phis, parallel copies and
  vector operands.

**So the claim gets stronger and more precise.** It is not "ACO cannot do
bank-aware allocation". It is:

> 🟥 ACO already has a general affinity mechanism, seeded once at the top of
> register allocation, that biases physical placement without constraining
> correctness. It is seeded from SSA-structural sources only. **No source of
> affinity in the compiler expresses "these two instructions might dual-issue,
> so keep their operands in different banks and their destinations at opposite
> parity."** The hook exists; nothing hangs on it.

That converts the Maxas analogy from rhetorical to actionable, and it defines
the smallest possible compiler patch this thesis could make: **a pre-RA pass
that identifies VOPD-pairable candidates and seeds bank-disjoint affinities,
inserted at `aco_register_allocation.cpp:3971` next to `get_affinities()`.**
That is a bounded, reviewable change to an open compiler — see §4.5 and Q5.

## F6 — 🟩 E2.6 (ACO vs LLVM) is runnable today, with no new code

🟩 `build/mesa/meson-info/intro-buildoptions.json` reports
`amd-use-llvm = True`, `llvm = enabled`, and llvm-config 18.1.3 was found at
configure time. 🟩 `RADV_DEBUG=llvm` is a real token (`radv_instance.c:50`), and
🟩 `radv_use_llvm_for_stage()` applies it to every stage with no gating.

The comparison ARM2 §4 calls "two independent teams solving one ISA constraint"
costs **one profile TOML** and a replay. It is now, by a distance, the cheapest
unrun experiment in the project — cheaper than E2.2, which needs a sweep runner.

⚠️ Before trusting it, the standing rule applies: prove the knob bites. Replay
one shader under `stock` and under the new profile and confirm the disassembly
actually changed (`ACO` and LLVM produce visibly different code; the ISA text
will not be ambiguous).

## F7 — 🟩 The `ACO_DEBUG` token list, complete

`aco_ir.cpp:24-39`. The dossier and ARM2 list six tokens; there are **fourteen**,
and four of the omitted ones are experimentally useful:

| Token | Effect | Why it matters here |
|---|---|---|
| `validateir` `validatera` `validate-livevars` `validateopt` | enable IR / RA / liveness / optimiser validators | **the safety net for a custom ACO patch.** A bank-aware RA change runs under `validatera` or it does not run |
| `novalidate` | disable the debug-build defaults | |
| `force-waitcnt` | force conservative `s_waitcnt` | a memory-side ablation — the counterpart to `nosched-*` on the ALU side |
| `force-waitdeps` | force conservative dependency waits | 🟥 plausibly the closest thing to "disable `s_delay_alu` optimisation"; **read `aco_insert_delay_alu.cpp` to confirm what it gates before using it** |
| `novn` `noopt` `nosched` `nosched-ilp` `nosched-vopd` | as documented | |
| `perfinfo` | dumps `num_waves`, `latency`, `wave64_per_cycle`, per-resource usage | **this is how to see inside the F3 cost model** rather than inferring it |
| `liveinfo` | live-range info | feeds any register-pressure analysis |

`perfinfo` and `force-waitdeps` should be in the profile matrix. `validatera` is
a prerequisite for Part IV phase 5.

## F8 — 🟩 There are **two** scheduling horizons, not one

ARM2 §2.2 names `num_nodes = 16` as the compiler's pairing horizon. That is the
**post-RA** window. 🟩 The pre-RA scheduler (`aco_scheduler.cpp:15-26`) is far
larger and *occupancy-dependent*:

```c
#define SMEM_WINDOW_SIZE (256  - ctx.occupancy_factor * 16)
#define VMEM_WINDOW_SIZE (1024 - ctx.occupancy_factor * 64)
#define LDS_WINDOW_SIZE  64
#define SMEM_MAX_MOVES   (128  - ctx.occupancy_factor * 8)
#define VMEM_MAX_MOVES   (256  - ctx.occupancy_factor * 16)
```

🟩 `ctx.occupancy_factor = target_waves / wave_factor` (`:1348`).

Two consequences:

1. 🟥 **ACO schedules *less* aggressively as target occupancy rises** — at high
   occupancy the VMEM window shrinks toward zero. That is a deliberate
   register-pressure trade and it is a directly measurable relationship: window
   size is a known function of a number the driver reports.
2. 🟥 **E2.1's prediction is under-specified.** The pre-RA scheduler can move
   instructions hundreds apart; the post-RA VOPD pass sees 16. If the pre-RA
   scheduler has already clustered pairable ALU work, the 16-node window may
   never bind, and E2.1 will measure nothing. The experiment must therefore
   include an `ACO_DEBUG=nosched` arm — with pre-RA scheduling off, the
   16-instruction step should appear cleanly, and its *absence* in the stock arm
   then becomes the finding rather than a null.

---

# Part III — The open questions from `mental_notes.txt`

Each question restated, then: what is already settled, and what study answers
the rest. Nothing here is answered from memory; where I could not verify, I say
so and name the file that would.

## Q1 — How aware are NVIDIA and AMD of register-bank conflicts, and did RDNA4 change anything?

**Settled — RDNA4 changed something specific, and I read it.** 🟩
`are_src_banks_compatible()` carries two GFX12-only relaxations that do not
exist for GFX11:

```c
if (gfx_level >= GFX12 && a.op == v_dual_mov_b32 && b.op == v_dual_mov_b32)
   return true;   /* OPY uses src2, so no compatibility issue */
...
if (gfx_level >= GFX12) {
   if (a_port_vgprs[0] == b.port_vgprs[0] && ...) a_src_banks &= ~0xf;
   if (a_port_vgprs[1] == b.port_vgprs[1] && ...) a_src_banks &= ~0xf0;
}
```

🟩 The second one is the significant one: **on GFX12, if X and Y read the *same*
VGPR on the same port, that port stops counting as a conflict.** Reading the
same register is free because it is one read, not two.

🟥 This is exactly the capability that secondary reporting attributes to
gfx1250/VOPD3 — and it is already present, for a narrower case, in RDNA4. So the
trajectory argument in ARM2 §3.1 can be made **without** citing the unverified
VOPD3 "same source VGPR" claim: RDNA3 has hard 4-bank disjointness; RDNA4
relaxes it for shared operands and for dual-`mov`; RDNA5 adds a third encoding.
The Mesa tree supports the first two steps at source. That is a much safer
citation basis than a Tom's Hardware paraphrase.

**Not settled — the "awareness" half.** Whether AMD's *own* compiler (LLVM
AMDGPU) is more bank-aware than ACO is unknown to this repo, and it is the
single most interesting comparison available. 🟨 The files to read are
`llvm/lib/Target/AMDGPU/GCNCreateVOPD.cpp` and `GCNVOPDUtils.cpp`, plus whatever
scheduler DAG mutation registers VOPD candidates in `GCNSchedStrategy.cpp` /
`AMDGPUTargetMachine.cpp`. 🟩 **They are not on this machine** — only LLVM
libraries and headers are installed, no AMDGPU backend source. The specific
question to answer when the source is fetched:

> Does LLVM form VOPD candidates **before** register allocation (a scheduler
> mutation that clusters pairable instructions, so RA sees them adjacent), or
> **after** (a post-RA pass, as ACO does)?

🟥 If LLVM does it pre-RA, then ACO's post-RA choice is a *design difference*
between two teams on the same ISA, F6's E2.6 becomes a direct measurement of the
cost of that difference, and the thesis has a genuinely novel comparative result.
If both are post-RA, the finding is that neither vendor solved it — weaker, but
still publishable, and it makes the F5 patch more clearly novel.

**Partly settled since — see L4.** 🟩 AMD's compiler team *has* published on the
occupancy-versus-ILP trade-off: Shobaki, **Kerbow (AMD)** & **Mekhanoshin** (CGO
2020), and Mekhanoshin is the author of the gfx1250 VOPD3 LLVM PR this repo
cites. So "AMD has not noticed" is not defensible. 🟩 And L2 shows a *production*
GPU compiler — Intel's, CGO 2018 — that does bank-conflict-aware allocation.
The gap is therefore comparative and specific, not an absolute vendor blind spot.

**Study to run:** fetch `llvm-project` at the release matching the local build
(18.1.3), read those three files, then run E2.6 on the corpus. Budget: one day
reading, one hour running.

## Q2 — How active are register and instruction scheduling in RDNA3 compared to RDNA2?

**Partly settled, and the framing in `mental_notes` can be tightened.** "How
active" splits into three measurable things, and Mesa answers all three:

1. 🟩 **A whole pass exists only on GFX11+.** `insert_delay_alu` and
   `combine_delay_alu` are gated `gfx_level >= GFX11` in `aco_interface.cpp`.
   On RDNA2 they do not run. That is the cleanest possible statement of "the
   compiler took on work the hardware used to do".
2. 🟩 **The delay model has a hard expressive ceiling.**
   `aco_insert_delay_alu.cpp:31-52`: `valu_nop = 5`, `trans_nop = 4` — a
   dependency further back than 4 VALU or 3 transcendental instructions is *not
   representable*, and the wait silently degenerates to a no-op. So there is a
   dependency distance beyond which RDNA3's mechanism simply has nothing to say.
   E2.4 should be designed to walk straight through that cliff (distance 1→8).
3. 🟩 **VOPD pairing exists only on GFX11+** and is post-RA (F5).

🟥 What "how active" cannot mean here: this bench has no RDNA2 card. Any RDNA2
comparison is a *compile-time* comparison — compile the same SPIR-V for gfx1030
and gfx1101 and diff the instruction streams — never a performance comparison.
That is worth doing (`RADV_FORCE_FAMILY` is 🟨 the likely mechanism, unverified;
`fossilize-replay` on a forced family may or may not work), and it must be
labelled as a code-generation comparison, not a generational one. See
[ARM1_CORPUS.md](ARM1_CORPUS.md) § "Never".

**Study to run:** `s_delay_alu` density per shader, plotted against dependency
distance histograms extracted from Final Assembly — how often does ACO hit the
`valu_nop = 5` ceiling on real game shaders? 🟥 If it hits it often, RDNA3's
mechanism is under-expressive for production code, which is a finding about the
ISA rather than about ACO, and nobody has published it.

## Q3 — RDNA5 / VOPD3 preview

**Status unchanged and it should stay that way.** 🟩 The only verified fact is
that LLVM PR #147826 adds MC and disassembler tests for `gfx1250_asm_vopd3.s`.
🟨 The "X and Y may read identical source VGPRs" capability is secondary
reporting and is *not* verified. Per REPOCONTEXT's standing rule, it cannot be
cited.

**The good news from Q1:** you no longer need it. RDNA4's shared-operand
relaxation is verifiable in Mesa today and makes the same trajectory argument.
Use RDNA4 as the evidence and mention gfx1250 as 🟨 forward-looking context in
one sentence, flagged.

**To promote it to 🟩:** read `AMDGPU/VOPDInstructions.td` (or the gfx1250
equivalent) in llvm-project and check whether the VOPD3 encoding's operand
constraints drop the bank-disjointness requirement. Same fetch as Q1.

## Q4 — Cache-friendly ISA reordering, matmul, and "wrong ordering as overhead"

This is the CuAsmRL / Maxas thread, and it needs one correction and one
reframing before it becomes an experiment.

**Correction.** 🟩 Per ARM2 §3, CuAsmRL's action space is **memory load/store
reordering only** (`LDG`/`LDGSTS`/`STG` swapped with adjacent instructions). Its
9% mean / 26% max is *not* evidence that ALU scheduling leaves 9% on the table.
The `mental_notes` intuition — "maybe wrong ordering is one of the problems" —
is right in spirit but the citation does not support the ALU claim, and this
repo has already had to retract one over-credited citation.

**Reframing — and this is where the thesis has something the NVIDIA work does
not.** On NVIDIA, reordering studies are done against a closed compiler, so the
only method is to mutate the output and measure. Here you have both the output
*and* the compiler. So the equivalent question is not "can we beat ACO by
reordering" (an assembly-rewriting project, out of scope) but:

> **How much VOPD pairing does ACO leave on the table, and why, on real game
> shaders?** For every adjacent independent VALU pair in the final assembly,
> classify the pairing outcome: paired / unpairable-by-opcode / lost to
> destination parity / lost to source bank collision / lost to literal conflict
> / lost to the 16-instruction window.

That is the counterfactual pairing analyzer (§1.3, F4). It produces a histogram
of *causes*, on production code, with no compiler modification and no assembly
rewriting. 🟥 It is the direct RDNA3 analogue of what Maxas demonstrated by
construction on Maxwell, and it is measurable rather than anecdotal.

**On matmul specifically:** a matmul microbenchmark is a good E2 kernel *because*
it is register-dense and pairing-rich, not because it is a cache study. Cache
behaviour on RDNA3 is Hardwall 2 territory and needs SQTT, which is now correctly
wired (`MESA_VK_TRACE=rgp`) but never used. 🟥 Keep matmul as an Arm 2 kernel;
keep cache reordering as an explicitly out-of-scope note, or it will eat the
schedule.

## Q5 — Can we adapt the compiler to be bank-aware and win more VOPD?

**This is the most promising question in the file, and F5 makes it concrete.**

The honest answer has three levels, and the first two are prerequisites for the
third:

**Level 1 — measure the headroom before writing any patch.** Run the
counterfactual pairing analyzer on the corpus. It answers: *of all adjacent
independent VALU pairs that were legal on every dimension except source banks,
how many were there?* 🟥 If that number is small, the whole line of work is dead
and you found out in a week instead of a semester. If it is large, you have both
the motivation and the target for Level 3, and you have the number as a result
in its own right — no patch required.

**Level 2 — cost the conflict.** E2.3, with authored kernels: identical pairable
instructions, deliberately placed into conflicting vs non-conflicting banks,
timed under M3. Gives ns per lost pair. Level 1 × Level 2 = an upper bound on
what a bank-aware allocator could buy, computed **before** committing to build one.

**Level 3 — the patch.** 🟥 Design, smallest version:

- a pre-RA analysis that walks each block and marks pairs of independent VALU
  instructions that are VOPD-legal on opcode, that are within the post-RA
  window's reach, and whose only obstacle is placement;
- for each marked pair, seed the existing `assignment::affinity` machinery
  (F5) so the two destinations get opposite parity and the source operands land
  in disjoint `(port, bank)` slots;
- hook it beside `get_affinities(ctx)` at `aco_register_allocation.cpp:3971`;
- affinities are *hints* — `get_reg_affinity()` falls back cleanly — so
  correctness is not at risk, only placement.

**Why this is a realistic thesis contribution rather than a fantasy:**
it is a hint-seeding pass, not a new allocator; it reuses machinery already in
the file; the failure mode is "no improvement", not "broken shaders"; and 🟩
`ACO_DEBUG=validatera` exists to catch it if that is wrong.

**Risks to state up front (Hardwall 3, Shobaki):** biasing placement for pairing
will sometimes force a worse assignment elsewhere and push a shader across a
24-VGPR cliff, costing more occupancy than the pairing wins. 🟥 That is not a
reason not to try; it is the result to measure, and it is *precisely* the ILP-vs-RP
tension Shobaki et al. prove is NP-hard. A negative result here is a real
finding with a citation behind it.

**Ordering discipline:** do not start Level 3 before Level 1 has a number. The
repo's whole failure mode so far has been building instruments ahead of
measurements.

## Q6 — The reading list: Sampaio (TOPLAS 2013 / SBLP 2012), Shobaki (CGO 2024)

These are already in [BIBLIOGRAPHY.md](BIBLIOGRAPHY.md) with verification status,
so the task is not "find them" but "extract the specific thing each one licenses
you to say". What to look for in each:

**Sampaio, Souza, Collange & Pereira — *Divergence Analysis* (TOPLAS 35(4), 2013).**
Extract: the formal argument that lane activity is not statically decidable.
That is the theoretical anchor for Hardwall 1 and for ACO's own admission in
`aco_insert_delay_alu.cpp:19-29`. **The pairing to make in the thesis:** a
2013 formal proof and a 2026 compiler comment saying the same thing, one
theoretical and one from an implementer, about the same phenomenon on different
hardware. That is a strong paragraph. Also — this is the Brazilian-literature
requirement and it is UFMG, so it is doing double duty.

**Sampaio, Gedeon, Pereira & Collange — *Spill Code Placement for SIMD Machines*
(SBLP 2012).** Extract: that divergence-aware placement beats divergence-blind
placement measurably. **The parallel to draw:** this is the same shape as F5 —
an allocator making placement decisions without information that is available
and relevant. Spill placement lacked divergence information; ACO's allocator
lacks pairing information. Prior art for the *form* of the argument.

**Shobaki et al. — *Instruction Scheduling for the GPU on the GPU* (CGO 2024).**
Extract: the NP-hardness of joint ILP+RP optimisation, and the specific
heuristics compilers fall back on. **What it licenses:** it is the citation that
makes ACO's greedy post-RA pairing a *reasonable engineering choice* rather than
an oversight — which is the intellectually honest framing and, incidentally, a
much stronger position to defend than "the compiler is bad". It also predicts
the Level-3 risk in Q5, which means a negative result there is *expected by the
literature*, not a failure of the work.

✅ **Shobaki caveat resolved 2026-09-02 by reading the paper — see L3.** Target
is **AMD** (Radeon VII / gfx906, ROCm 5.4.1, rocPRIM), the baseline is **AMD's own
production scheduler**, "on the GPU" means the *scheduler itself* runs on a GPU,
and a co-author is on AMD's GPU-Compute Compiler team. The headline is **up to
74% execution speedup over AMD's production scheduler** — the bibliography entry
currently records the paper's background instead of its result and must be
rewritten. It also supplies **APRP**, a named occupancy-aware pressure cost
function H3 should adopt rather than reinvent.

## Q7 — Is the Wave64 default an AMD-LLVM thing rather than an ACO thing?

Answered at F1: **neither — it is RADV's, above both backends.** 🟩 It applies
identically to ACO and to the LLVM backend, and 🟩 it is overridable per stage
with `RADV_PERFTEST=cswave32,pswave32,gewave32`, which is what
`config/profiles/stock-wave32.toml` does. F1b adds the wrinkle: small-workgroup
compute gets wave32 regardless.

## Q8 — Study the `ACO_DEBUG` flags more

Answered at F7 — the full fourteen-token list, with `perfinfo`, `force-waitdeps`,
`liveinfo` and the four validators identified as the ones missing from the
current profile matrix.

---

# Part III-B — Literature added 2026-09-02, and what each one licenses

Eight sources, found and checked in this pass. Bibliographic details were read
from the publisher record or the paper itself; where I read only an abstract or
a search record, it says so. **Two of them change what this thesis can claim,
and one corrects a fact in the dossier.**

Per the standing rule added 2026-08-20 — *a ✅ is a claim like any other* — each
entry states exactly what was verified and what was not.

## L1 — 🟩 PresCount: bank-conflict-aware register allocation is live research

> GUAN, X.; ZHOU, H.; BAO, G.; LI, H.; ZHU, L.; YAO, J. **PresCount: Effective
> Register Allocation for Bank Conflict Reduction.** In: IEEE/ACM International
> Symposium on Code Generation and Optimization (CGO '24), Edinburgh, 2024.
> p. 170–181. DOI: 10.1109/CGO57630.2024.10444841.
> *(Shanghai Jiao Tong University; Shanghai Enflame Technology.)*

**Verified:** authors, venue, pages, DOI, and the headline result — bank
conflicts reduced by **43.28%** and **27.76%** on platforms with rich register
banks and with limited register budgets respectively (SPECfp, CNN-KERNEL).
**Not verified:** the algorithm's internals; the PDF was not read end to end.

**What it licenses.** Directly, Q5. Until now the "make the allocator
bank-aware" idea rested on Maxas — a 2014 hand-written assembler, not a
compiler pass. PresCount is a 2024 CGO paper doing the same thing *inside a
register allocator*, with a measured conflict-reduction figure. That moves the
proposal in §4.5 from "reverse-engineering folklore" to "an established
technique not yet applied to this target".

🟥 **And it sharpens what would be novel here.** PresCount reduces bank
conflicts on *operand fetch*. The RDNA3 problem is different in kind: bank
disjointness is not a performance penalty to be minimised but a **legality
precondition for dual-issue** — a conflict does not slow the pair down, it
prevents the pair from existing. Framing the contribution as "PresCount's
problem, but where the conflict costs an instruction slot rather than a cycle"
is both accurate and defensible.

## L2 — 🟩 A production GPU compiler already does bank-aware allocation — Intel's

> CHEN, W.-Y.; LUEH, G.-Y.; ASHAR, P.; CHEN, K.; CHENG, B. **Register Allocation
> for Intel Processor Graphics.** In: International Symposium on Code Generation
> and Optimization (CGO '18), Vienna, 2018. p. 352–364. DOI: 10.1145/3168806.

**Verified:** authors, venue, pages, DOI (DBLP + ACM record). The paper presents
the register allocator in the production compiler for Intel HD/Iris Graphics; the
register file is banked and **the allocator's stated job includes reducing
register bank conflicts and anti-dependencies**, using different assignment
policies to trade minimum register usage against conflict avoidance.
**Not verified:** the paper body; the ACM PDF returned 403.

**What it licenses — and this is the important one.** It removes the last
defensive answer to Arm 2's central claim. "No production GPU compiler does
bank-aware allocation, so ACO is not behind" is **false**: Intel's has since
2018, in shipping code, and says so in a peer-reviewed paper. The claim in
[ARM2_COMPILER.md](ARM2_COMPILER.md) §2.1 can therefore be stated as a
*comparative* gap rather than an absolute one, which is much harder to dismiss:

> 🟥 Bank-conflict-aware register assignment is an established production
> technique (Intel, CGO'18) and an active research target (PresCount, CGO'24).
> ACO allocates registers with no knowledge of the constraint that decides
> whether RDNA3's dual-issue path can be used at all.

## L3 — 🟩 AMD's own production scheduler leaves up to 74% on the table

> SHOBAKI, G.; MUYAN-ÖZÇELIK, P.; HUTTON, J.; LINCK, B.; MALYSHENKO, V.;
> KERBOW, A.; RAMIREZ-ORTEGA, R.; GORDON, V. S. **Instruction Scheduling for the
> GPU on the GPU.** In: IEEE/ACM International Symposium on Code Generation and
> Optimization (CGO '24), 2024.
> *(California State University Sacramento; **Austin Kerbow — GPU-Compute
> Compiler Team, Advanced Micro Devices**.)*

**Verified by reading the paper PDF**, not a summary. This corrects the entry
currently in [BIBLIOGRAPHY.md](BIBLIOGRAPHY.md), which describes the paper as
establishing that joint ILP+RP optimisation is NP-hard. That is the *background*
of the paper, not its result. The result is:

- Target: **AMD Radeon VII (gfx906), ROCm 5.4.1**, rocPRIM benchmark kernels.
- Baseline: **AMD's production scheduler** — "a greedy algorithm that is built on
  the LLVM generic scheduling algorithm… well tuned for ROCm. Therefore, it is a
  state-of-the-art scheduler for the AMD GPU."
- Result, verbatim from the abstract: *"ACO-based scheduling improves the
  execution-speed of the compiled benchmarks by **up to 74%** relative to AMD's
  production scheduler."* Parallel ACO runs up to 27× faster than sequential ACO
  and cuts total rocPRIM compile time by 21%.
- Verbatim on the tension this thesis calls Hardwall 3: *"Balancing ILP and RP is
  a challenging problem, because executing more independent instructions in
  parallel (maximizing ILP) tends to increase the demand for registers."*
- Verbatim on why it matters on a GPU specifically: *"Maximizing ILP is important
  on a GPU target, because a GPU does not reorder instructions within a thread."*

**What it licenses.** This is the AMD-side counterpart to CuAsmRL's 9%/26% on
NVIDIA, and it is **stronger evidence for this thesis's premise than CuAsmRL is**,
for three reasons: the target is an AMD GPU rather than an NVIDIA one; the
baseline is AMD's own production scheduler rather than `ptxas`; and an AMD
compiler engineer is a co-author, so it cannot be dismissed as an outsider's
misunderstanding of the compiler. 🟥 It also pre-answers the "is the headroom
real?" objection at the level of *scheduling in general* — leaving this thesis
free to measure the narrower, unstudied question of **VOPD pairing and
`s_delay_alu` on RDNA3**.

⚠️ Scope discipline: gfx906 is **CDNA-lineage GCN, not RDNA3**. It has no VOPD
and no `s_delay_alu`. Cite it for the magnitude of scheduling headroom on AMD
hardware and for the ILP-vs-RP formulation — never as an RDNA3 result.

**Bonus finding — a named cost function this thesis should reuse.** The paper
uses **APRP (adjusted peak register pressure)**: since many register counts map
to the same occupancy, APRP maps a pressure value to the maximum pressure giving
the same occupancy. Verbatim: *"on the AMD GPU used in this work, a PRP of 24
vector general-purpose registers (VGPRs) or less gives the maximum occupancy of
10, while PRP values in the range [25–28] give an occupancy of 9."* 🟥 That is
precisely the staircase logic of §F2 and the dossier §2.4, already formalised and
named in the literature. **H3 should adopt APRP rather than inventing a term**,
and E2.5 becomes "does measured time step where APRP says occupancy steps?"

## L4 — 🟩 AMD published on occupancy-vs-ILP scheduling, with the VOPD3 author

> SHOBAKI, G.; KERBOW, A.; MEKHANOSHIN, S. **Optimizing Occupancy and ILP on the
> GPU Using a Combinatorial Approach.** In: IEEE/ACM International Symposium on
> Code Generation and Optimization (CGO '20), San Diego, 2020.
> DOI: 10.1145/3368826.3377918.

**Verified:** authors, venue, DOI, and that it presents a two-pass
Branch-and-Bound algorithm treating **occupancy as the primary objective and ILP
as secondary**. **Not verified:** the paper body.

**What it licenses — the answer to Q1's "how aware is AMD?"** Very aware, and on
the record. 🟩 **Stanislav Mekhanoshin is the author of LLVM PR #147826**, the
gfx1250 VOPD3 commit this repo already cites. The same AMD engineer who is
adding the third VOPD encoding to LLVM co-authored a CGO paper on the exact
occupancy-versus-ILP trade-off that Hardwall 3 describes.

🟥 So the thesis should stop framing this as "a gap the vendor has not noticed".
The defensible framing is narrower, better evidenced, and more interesting:

> AMD's compiler team has published on the ILP-versus-occupancy trade-off and is
> actively extending the dual-issue encoding. The open question is not awareness
> but **placement**: on RDNA3, VOPD legality is decided by register banks, and
> neither open compiler for this target considers pairing when assigning them.

## L5 — 🟩 Phase ordering is a named, surveyed problem, not an ACO quirk

> CASTAÑEDA LOZANO, R.; SCHULTE, C. **Survey on Combinatorial Register Allocation
> and Instruction Scheduling.** arXiv:1409.7628 [cs.PL], v3, 7 Jun. 2019.

**Verified:** title, authors, arXiv id, v3 date, from the arXiv record.
🟨 It is widely reported as having appeared in *ACM Computing Surveys* — **not
verified; do not cite the journal version without checking.** Cite the arXiv
record.

**What it licenses.** That ACO runs `schedule_vopd` after register allocation is
an instance of the classical **phase-ordering problem**: schedule-then-allocate
minimises schedule length but raises pressure; allocate-then-schedule constrains
reordering with assignments already fixed. Naming it correctly matters —
it turns "ACO does it in the wrong order" (a value judgement, easily challenged)
into "ACO resolves a known phase-ordering trade-off in the direction that
happens to be adverse for VOPD on RDNA3" (a description, hard to challenge, and
it invites the measurement instead of the argument).

## L6 — 🟨 RDNA4 introduces *dynamic* VGPR allocation

> CHIPS AND CHEESE (LAM, C.). **Dynamic Register Allocation on AMD's RDNA 4 GPU
> Architecture.** 5 Apr. 2025.

**Verified:** the article, its author and date, and these statements read from
it: RDNA 3 uses static allocation where *"a thread's register allocation remains
static throughout its lifetime"*; RDNA 4 adds an **`s_alloc_vgpr`** instruction —
*"When the thread needs more registers, it requests a new VGPR count using a
`s_alloc_vgpr` instruction"* — which allocates or frees; and a chip-wide
**`SQ_DYN_VGPR`** register *"directly sets active thread count per SIMD, or
occupancy, rather than having that inferred from shader VGPR usage."*

🟨 **This is industry analysis, not a vendor manual or a compiler source.**
🟩 I checked: `s_alloc_vgpr` and `SQ_DYN_VGPR` appear **nowhere** in the pinned
Mesa tree (`6e3d8057357`). What *is* there is 🟩 `sendmsg_dealloc_vgprs`, gated
`gfx11+` (`aco_builder_h.py:97`, emitted in `aco_insert_waitcnt.cpp:938`) — RDNA3
can *release* its registers early but never grow them. **To promote L6 to 🟩:**
read the RDNA4 ISA guide §on `S_ALLOC_VGPR`, or a newer Mesa/LLVM tree.

**What it licenses — the thesis's closing argument.** 🟥 Read alongside the
GFX12 branches in `are_src_banks_compatible` (Q1), AMD's next generation
addresses **two of this thesis's three hardwalls** directly:

| Hardwall | RDNA3 (measured here) | RDNA4 | RDNA5 |
|---|---|---|---|
| 3 — register pressure vs occupancy cliffs | static allocation, 24-VGPR blocks, hard cliffs | 🟨 `s_alloc_vgpr`, occupancy set by `SQ_DYN_VGPR` | — |
| 3 — bank conflicts blocking pairs | strict 4-bank disjointness | 🟩 relaxed when X and Y share an operand; dual-`mov` exempt | 🟨 VOPD3 |
| 1 — divergence / static delay imprecision | `s_delay_alu`, `valu_nop = 5` ceiling | 🟩 retained, plus `s_wait_alu` | — |

That table is the thesis's strongest structural claim, and two of its six cells
are now verified in Mesa rather than borrowed from press coverage. **RDNA3 is the
generation where the cost was highest** — which is exactly the generation being
measured.

## L7 — 🟨 The register file has a *cache*, and it explains ACO's bit layout

> CHIPS AND CHEESE. **Microbenchmarking AMD's RDNA 3 Graphics Architecture.**
> 7 Jan. 2023. *(Already in the bibliography; this refines the entry.)*

🟨 Read from the article: *"RDNA 3 has four single ported register file banks,
and a register cache based on operand position. Each bank actually has a register
cache with three read ports, each of which is tied to an operand position."*

**This corrects [COMPREHENSIVE_RESEARCH_DOSSIER.md](COMPREHENSIVE_RESEARCH_DOSSIER.md)
§2.3 item 2**, which states that each bank "possesses exactly 3 physical read
ports (dedicated to SRC0, SRC1, SRC2)". Per this source the **banks are
single-ported**; the three ports belong to a per-bank *register cache*, and each
port is tied to an **operand position**.

🟩 **And ACO's implementation independently corroborates the refinement.**
`aco_scheduler_ilp.cpp:195` builds the conflict set as

```c
info.src_banks |= 1 << (port * 4 + (op.physReg().reg() & bank_mask[port]));
```

— the bit index is `port × 4 + bank`, i.e. the resource being contended is a
**(port, bank) pair**, not a bank. If banks simply had three ports, a single
4-bit bank mask would suffice and the port factor would be unnecessary. The
compiler is modelling exactly the structure the microbenchmark describes.

🟥 Consequence for E2.3: the experiment should not be framed as "bank conflict
penalty" but as **operand-position × bank contention**, and the measurable
question becomes whether reading the *same* register on the same port is free —
which is precisely what 🟩 GFX12 relaxes and RDNA3 does not.

## L8 — 🟩 Novelty re-check, 2026-09-02: the gap holds

A dated search for peer-reviewed work on RDNA3 VOPD or `s_delay_alu` returned
industry analysis (Chips and Cheese), a Phoronix report that ACO's VOPD scheduler
merged for **Mesa 24.1-devel**, and vendor documentation — **no peer-reviewed
paper measuring VOPD emission or `s_delay_alu` behaviour**.

The nearest recent work, checked and cleared as **not competing**: 🟩 ABRAHAM, O.;
OKOLIL, O., *Toward a Universal GPU Instruction Set Architecture*
(arXiv:2603.28793, 22 Mar. 2026) covers RDNA 1–4 and CDNA 1–4 at the **ISA
level**, does not analyse VOPD or `s_delay_alu`, and does not examine compiler
behaviour at all.

🟥 The novelty claim survives, now with a competitor explicitly checked rather
than an absence asserted.

## What these eight change, in one table

| Document | Line | Change |
|---|---|---|
| BIBLIOGRAPHY | Shobaki CGO'24 entry | Rewrite: AMD-targeted, gfx906/rocPRIM, **up to 74% over AMD's production scheduler**, Kerbow is AMD. Current entry describes the background, not the result |
| BIBLIOGRAPHY | — | Add L1, L2, L4, L5, L6, and the L8 novelty re-check |
| ARM2_COMPILER §2.1 | "the allocator is VOPD-blind" | Restate as a **comparative** gap (L2: Intel ships bank-aware allocation; L1: CGO'24 research target), and name the **phase-ordering** problem (L5) |
| ARM2_COMPILER §3.1 | RDNA4/RDNA5 trajectory | Add L6's dynamic VGPR allocation; the trajectory now covers two hardwalls, not one |
| DOSSIER §2.3 item 2 | "each bank possesses exactly 3 read ports" | Correct per L7: banks are single-ported; the 3 ports belong to a per-bank register cache and are tied to operand positions — corroborated by `aco_scheduler_ilp.cpp:195` |
| DOSSIER §2.4 / METHODOLOGY H3 | occupancy staircase | Adopt **APRP** (L3) as the named cost function instead of an ad-hoc term |
| RESEARCH_CONTINUATION §Q1 | "how aware is AMD?" | Answered: L4 — AMD published on it, with the VOPD3 author as co-author |



---

# Part III-C — The wave-size policy, and what forcing Wave32 actually costs

> Added 2026-09-02 in answer to: *what is this driver policy, and what are the
> impacts and consequences of forcing wave32 on every game?*
>
> Read at source in `lib/mesa` at `6e3d8057357`. This section is the evidence
> base for H2 and for A1.3, and it materially qualifies the "refutation of the
> pairing-failure hypothesis" in [ARM2_COMPILER.md](ARM2_COMPILER.md) §5.

## 1. What the policy actually is

It is **not** one switch. It is a five-level decision made per shader, in
`radv_shader_choose_subgroup_size()` (`radv_shader.c:371-450`), and the
`RADV_PERFTEST` flags sit at the *bottom* of it.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ WAVE SIZE DECISION ORDER (radv_shader.c:371-450) — first match wins          │
├───┬──────────────────────────────────────────────────────────────────────────┤
│ 1 │ App pinned it.  min_subgroup_size == max_subgroup_size                   │
│   │   → wave_size = that.  VK_EXT_subgroup_size_control /                    │
│   │   requiredSubgroupSize / SPIR-V execution mode. THE DRIVER DOES NOT      │
│   │   OVERRIDE THIS, and neither does RADV_PERFTEST.                         │
├───┼──────────────────────────────────────────────────────────────────────────┤
│ 2 │ Workgroup stages (compute / task / mesh):                                │
│   │   a. local_size <= 32                    → wave32, ALWAYS, no flag needed│
│   │   b. require_full_subgroups              → wave64, overriding cswave32   │
│   │   c. otherwise                           → pdev->cs_wave_size            │
├───┼──────────────────────────────────────────────────────────────────────────┤
│ 3 │ Legacy GS on GFX10–10.3                  → wave64 (hardware limit)       │
├───┼──────────────────────────────────────────────────────────────────────────┤
│ 4 │ Fragment  → pdev->ps_wave_size   (ray_queries → rt_wave_size)            │
│   │ RT stages → pdev->rt_wave_size                                           │
│   │ everything else (VS/TCS/TES/GS/NGG) → pdev->ge_wave_size                 │
├───┼──────────────────────────────────────────────────────────────────────────┤
│ 5 │ The device defaults, radv_physical_device.c:2506-2529                    │
│   │   cs = ps = ge = 64        rt = 32 on GFX10+                             │
│   │   RADV_PERFTEST={cswave32,pswave32,gewave32} flips 64 → 32               │
└───┴──────────────────────────────────────────────────────────────────────────┘
```

Four things follow that are not in any of this project's documents yet.

**🟩 1a. RT is already wave32 by default**, and the comment says why:

> *"Default to 32 on RDNA as that gives better perf due to less issues with
> divergence. On GFX12+, wave32 will also be required for a future dynamic VGPR
> allocation implementation."*

So the "RADV defaults to wave64" statement is true for CS/PS/GE and **false for
ray tracing**. And the second sentence is a load-bearing find for the trajectory
argument in §L6: **RDNA4's dynamic VGPR allocation requires wave32.** AMD's fix
for Hardwall 3 only works in the mode where VOPD is legal.

**🟩 1b. Level 1 outranks everything.** A game that pins its subgroup size wins
over `RADV_PERFTEST`. So "forcing wave32" is not force — it is *changing a
default that some shaders ignore*. A1.1 must therefore report, per title, how
many stages moved 64 → 32 under `stock-wave32`, because a stage that did not
move is a stage where the app, not the driver, chose.

**🟩 1c. Small compute is already wave32**, with no flag: `local_size <= 32`.
This is very likely the whole explanation for Remnant II's 248 wave32 stages
(1.40%) and it means that population is *small-workgroup compute*, not a random
sample — the confounder recorded at §F1b, now with the branch that causes it.

**🟩 1d. The safety net covers compute only.** `require_full_subgroups` lives
inside the workgroup branch. Fragment and geometry take `pdev->ps_wave_size` /
`ge_wave_size` **with no guard of any kind**. `pswave32` and `gewave32` are
therefore strictly more dangerous than `cswave32`, which is the opposite of the
intuition that pixel shaders are the safe, embarrassingly-parallel case.

## 2. Why wave64 is the default: the occupancy arithmetic

The intuitive story — *wave32 halves the register cost per wave, so occupancy
doubles, so wave32 should win* — is **wrong on gfx1101**, and the driver's own
formula says so.

Computed from `radv_get_max_waves()` (`radv_shader.c:2826-2868`) with
`max_waves_per_simd = 16` and `num_physical_wave64_vgprs_per_simd = 768`
(`ac_gpu_info.c:244-246, 287-289`). "VGPRs" is each mode's own basis; "lanes"
is `physical_waves × wave_size`:

| VGPRs | w64 alloc | w64 waves | w32 alloc | w32 waves | lanes w64 | lanes w32 | more work in flight |
|---:|---:|---:|---:|---:|---:|---:|:---|
| 24 | 24 | **16** | 24 | **16** | 1024 | 512 | wave64, 2× |
| 36 | 36 | **16** | 48 | **16** | 1024 | 512 | wave64, 2× |
| 48 | 48 | **16** | 48 | **16** | 1024 | 512 | wave64, 2× |
| 49 | 60 | 12 | 72 | **16** | 768 | 512 | wave64 |
| 64 | 72 | 10 | 72 | **16** | 640 | 512 | wave64 |
| 84 | 84 | 9 | 96 | **16** | 576 | 512 | wave64 |
| 96 | 96 | 8 | 96 | **16** | 512 | 512 | tie |
| 120 | 120 | 6 | 120 | 12 | 384 | 384 | tie |
| 145 | 156 | 4 | 168 | 9 | 256 | 288 | **wave32** |
| 256 | 264 | 2 | 264 | 5 | 128 | 160 | **wave32** |

Three numbers to take from this:

- 🟥 **Occupancy is capped at 16 waves per SIMD regardless of wave size.** So at
  low register pressure both modes hit the same wave count, and wave64 does
  **twice the work per wave**. Wave32 is not "the same occupancy at half the
  registers" — it is *half the work in flight* until registers bind.
- 🟥 **wave64 stays at full occupancy up to 48 VGPRs; wave32 up to 96.** That is
  the window where wave32's register advantage is worth nothing at all.
- 🟥 **Wave32 does not have more work in flight than wave64 until ~145 VGPRs.**
  Below that the driver default is not conservatism, it is arithmetic.

**Sol Cesto sits squarely in the losing region.** Measured 2026-08-21: median
VGPRs 36 → 48 under forced wave32. Both are 16 waves/SIMD, so the intervention
bought 2,990 VOPD instructions and paid with **half the lanes in flight**. That
is why ACO's own cost model puts the wave32 arm ~49% worse (§F3), and the two
facts are the same fact seen from two angles.

## 3. The consequences of forcing wave32 corpus-wide

### 3.1 Correctness — this is not a tuning flag

`RADV_PERFTEST` is the *experimental* namespace, and the driver carries a
workaround for exactly this, verbatim at `radv_shader.c:406-408`:

> *"Games don't always request full subgroups when they should, which can cause
> bugs if cswave32 is enabled. Furthermore, if cooperative matrices or subgroup
> info are used, we can't transparently change the subgroup size."*

The mechanism: 🟩 RADV advertises the legacy Vulkan 1.1
`VkPhysicalDeviceSubgroupProperties::subgroupSize` as **64, unconditionally**
(`RADV_SUBGROUP_SIZE`, `radv_constants.h:84`, used at
`radv_physical_device.c:1774`) while `minSubgroupSize = 32` /
`maxSubgroupSize = 64` (`:1858-1859`). A shader that read the legacy property
and hardcoded a 64-lane ballot, or assumed its 64-invocation workgroup is
exactly one subgroup, is silently wrong when compiled at wave32.

RADV's guard catches part of that — but only when **all three** hold: the shader
uses wide subgroup intrinsics (or cooperative matrices), it is a workgroup
stage, and `local_size % 64 == 0`. A shader that derives lane indices
arithmetically, without a recognised intrinsic, is not caught. And 🟩 fragment
and geometry stages have **no guard at all**.

There is also a shipped per-app escape hatch for a related failure:
`radv_no_implicit_varying_subgroup_size` — *"Do not assume
VK_PIPELINE_SHADER_STAGE_CREATE_ALLOW_VARYING_SUBGROUP_SIZE for SPIR-V 1.6"*
(`driconf.h:813`). Its existence is evidence that real applications break when
the driver varies subgroup size.

🟥 **Consequence for methodology:** a corpus-wide `stock-wave32` sweep is a
*static* replay — `fossilize-replay` recompiles, it does not execute — so
miscompilation risk does not corrupt M1. But **M2 and M3 under forced wave32 can
produce wrong pixels or wrong results, silently**, and a frame-rate number from a
visually broken run is not a measurement. Any wave32 M2 run needs a visual check
recorded alongside it.

### 3.2 Performance — the honest expectation

🟥 Splitting the corpus by the table in §2, on measured register pressure:

- **Register-light stages (< ~96 VGPRs)** — the large majority of game shaders.
  Wave32 gains VOPD and loses half the work in flight. Expect **net loss**, which
  is what ACO's model says on Sol Cesto and what the wave64 default encodes.
- **Register-heavy stages (> ~145 VGPRs)** — the offenders `mine.py` ranks.
  Wave32 gains *both* VOPD and occupancy. This is the population where forcing
  wave32 should win, and it is a small fraction of any corpus.
- **Divergent control flow** — wave64 executes as two 32-lane passes and wastes
  the inactive one. The RT default comment names this as the reason RT is
  already wave32. Divergence is not visible in the stats table at all, so this
  effect is invisible to M1 by construction.

🟥 **This reframes A1.3 into a better experiment.** "Force wave32 and measure"
pools three populations with opposite expected signs and will average to
something near zero with large variance. The experiment worth running is
**stratified**: split by wave64-basis VGPR count at the 48 / 96 / 145 boundaries
and test whether the measured M3 delta changes sign across them. A sign change at
a boundary the driver's own formula predicts would be a genuinely strong result;
a pooled mean would hide it.

### 3.3 What it does *not* change

🟩 Wave size is chosen before the backend, so ACO and LLVM get the same wave
size — confirmed by measurement on 2026-09-02: `subgroup_size` was 64 on 110/110
joined stages across both arms of E2.6. Forcing wave32 is not a compiler
intervention; it is a driver one, and it applies to both compilers equally.

## 4. What this does to the H2 claim

The current phrasing in [ARM2_COMPILER.md](ARM2_COMPILER.md) §5 is:

> *"VOPD availability on RDNA3 is decided **entirely** by wave-size policy, not
> by the compiler failing to find pairs."*

🟩 The first half survives and is now better evidenced — the decision order in
§1 shows five levels, none of which is the pairing pass. But 🟥 "entirely" is
too strong in two directions, and both are worth stating because they are what
an examiner will push on:

1. **Wave size is not purely policy.** Levels 1–3 are the app's choice, the
   workgroup shape and a hardware limit. Only levels 4–5 are policy. A1.1 should
   report how many stages the `stock-wave32` profile actually *moved*.
2. **Pairing failure is a separate question that has not been answered.**
   "Wave64 forbids VOPD" explains why VOPD is absent, and says nothing about how
   well ACO pairs *once wave32 is on*. Sol Cesto's 92.7% is a stage-level count,
   not a pairing rate. `analysis/pairing.py` measures the pairing rate, and its
   first run already found two ceilings — the SGPR-plus-literal exclusion and
   VOP3-encoded two-SGPR arithmetic — that no bank-aware allocator could lift.

🟥 **The strongest defensible sentence available today:**

> On RDNA3, VOPD is legal only in Wave32, and RADV compiles CS/PS/GE at Wave64
> by default — so in shipped games dual-issue is absent for a reason that has
> nothing to do with the compiler's pairing heuristics. The default is not
> conservatism: at the register pressures typical of game shaders, Wave64 keeps
> twice the work in flight for the same occupancy, and only above roughly 145
> VGPRs does Wave32 overtake it. Whether the dual-issue gain can outweigh that on
> real shaders is what Metric 3 must decide, stratified by register pressure.

---

# Part IV — The refactor plan

Ordered so that each phase is only started once the thing it depends on works.
The ordering principle is deliberate and it is the opposite of what the repo has
been doing: **guardrails, then the cheapest result, then instruments, then the
compiler.** Every phase states what it buys, so any of them can be cut.

## Phase 0 — Guardrails (no research value, blocks everything after it)

Two days. It exists because Phase 1 will run tens of thousands of pipelines and
a silent parser bug in the middle of that costs a week.

1. **Configure and gate ruff.** Add `[tool.ruff]` to `pyproject.toml` with the
   rule sets the code already implicitly follows. It is a declared dependency
   with no configuration today.
2. **A test suite with exactly four tests to start.** Not coverage —
   *tripwires*, on the two functions whose failure corrupts results silently:
   - `profile_env()` appends `nocache` and an isolated `MESA_SHADER_CACHE_DIR`
     when `force_nocache=True`; and does *not* when it is False;
   - `profile_env()` for `stock-wave32` yields the three real perftest tokens;
   - `_classify_column()` maps `Driver pipeline hash` and `Pre-Sched VGPRs` to
     the right columns (both are the known-bug branch-order cases);
   - a session round-trip validates against both enforced schemas.
3. **Fix the `data_dir` double owner.** Pick `paths.data_dir()` or the TOML key
   and delete the other. Per REPOCONTEXT: one owner per decision.
4. **Track what must not be lost.** Un-ignore `bin/tcc-launch.sh` and
   `.claude/skills/`. Both are hand-written procedure currently one `rm` from
   gone, and Phase 6 adds more of the same.

**Buys:** the ability to run a long sweep and believe the output.

## Phase 1 — The sweep runner and the results store

This is the missing abstraction. One week, and it unblocks A1.1, A1.5, E2.2 and
E2.6 simultaneously.

**The concept:** an *experiment* is a declared, named object — games, profiles,
metrics, hypothesis, acceptance criteria — that a runner executes, writing into
a results store. Today all four of those live in prose.

1. **`config/experiments/*.toml`** — one file per experiment, mirroring the
   existing `profiles/` and `games/` pattern so it needs no new concept:
   experiment id (`E2.2`), the hypothesis in one sentence, the games, the
   profiles, the metrics, the join key, and the **acceptance criteria written
   before the run**. Pre-registration; see Part V.
2. **A sweep runner** that takes an experiment file and executes the full
   cross-product through `provenance.run_recorded()` — every replay inside a
   session, with an env snapshot, sha256 and an artifact record. The *Sol Cesto*
   run reproduced through this path, matching its numbers, is the acceptance
   test.
3. **A long-format results store**, `data/results/<experiment>/<run_id>.parquet`
   (or CSV), keyed `(experiment, run_id, game, profile, pipeline_hash, stage,
   metric, value)`. Long format because A1.1 groups by `cohort` × `api` × stage
   × profile and wide-format per-session CSVs cannot express that.
4. **Corpus-scoped comparison** — the N-way generalisation of `compare.py`,
   grouping by any column, joining on `(pipeline_hash, executable_name)` per
   REPOCONTEXT's standing rule.
5. **Fill `api` in every game TOML.** Cheapest via the SPIR-V generator magic in
   the corpus modules; `cohort` stays `unclassified` until measured, which is
   correct and should not be guessed.

**Buys:** A1.1, A1.5, E2.2 and E2.6 all become one command each. The project's
first corpus-wide numbers.

## Phase 2 — Run the cheap results

No new code. In cost order:

1. **E2.6 — ACO vs LLVM.** One profile TOML (F6). Prove the knob bites, then
   replay. Highest novelty per hour in the entire project.
2. **E2.2 / A1.1 — the corpus sweep.** 18 games × {`stock`, `stock-wave32`,
   `stock-novopd`, `stock-nosched-ilp`, `stock-nosched`}, grouped by `cohort`
   and `api`.
3. **F1b's confounder check.** Are Remnant II's 248 wave32 stages all
   small-workgroup compute? One query against a CSV already on disk. Do this
   *before* writing anything about the wave32 population.
4. **M3 under `stock` vs `stock-wave32`** on the native-Vulkan subset — the F3
   disagreement. ACO's model says wave32 is a ~49% net loss on Sol Cesto. Ask
   the GPU.

**Buys:** the thesis stops being tooling. Any one of these is a defensible
results chapter.

## Phase 3 — The counterfactual pairing analyzer

The instrument Arm 2's central claim needs. One week.

Extend `analysis/isa.py` — or better, a sibling module, since `isa.py` counts
mnemonics and this reads operands — to parse physical register numbers out of
Final Assembly, then reimplement F4's legality test (`bank_mask = {3,3,1}`,
disjoint `src_banks`, opposite `is_dst_odd`) over adjacent independent VALU
pairs. Output: a per-shader histogram of **why each candidate pair did not
pair**.

**Acceptance test that makes it trustworthy:** run it on the Sol Cesto wave32
disassembly and confirm it agrees with the driver — it should find the 2,990
pairs ACO actually formed, and it should find zero "should have paired" cases
among them.

**Buys:** turns "the allocator is VOPD-blind" from a structural argument into a
measured magnitude, on production shaders, with no compiler modification. 🟥 This
is probably the single most publishable thing in the project.

## Phase 4 — The authored-shader path (Arm 2's other half)

`shaderlab/experiments/` is empty and four experiments depend on it.

The design decision that saves the most work: 🟥 **author GLSL, compile to
SPIR-V, and package the results into a synthetic `.foz`.** Then `stats`, `mine`,
`compare`, `isa`, the pairing analyzer, `bench shaders` and the ledger all work
on microbenchmarks unchanged. The alternative — a second harness taking SPIR-V
directly — duplicates six modules.

- a sweep-parameterised kernel generator (templated GLSL, N as a parameter);
- E2.1 (pairing horizon, **with a `nosched` arm** per F8), E2.3 (bank-conflict
  cost), E2.4 (`s_delay_alu` distance curve, walked through the `valu_nop = 5`
  cliff per Q2), E2.5 (24-VGPR occupancy staircase against measured time per F2);
- graphics-pipeline support in the harness is *not* required for these, which is
  a good reason to do this before harness Stage 2.

**Buys:** causality. Arm 1 gives correlation; these give attribution.

## Phase 5 — The compiler intervention

Only after Phase 3 has produced a headroom number and Phase 4 a cost per
conflict. The Q5 Level-3 patch: a VOPD-aware affinity seeder beside
`get_affinities()` at `aco_register_allocation.cpp:3971`.

Requirements before the first line is written:
- a patch-series workflow in `custom_mesa_layer/` — a real diff against a pinned
  Mesa commit, not a copied tree;
- 🟩 `ACO_DEBUG=validatera,validateir` on every build;
- **a differs-from-stock gate**: the mirror of the null test. A custom build must
  be *proven* to produce different code before its results are believed —
  otherwise a patch that silently failed to apply reads as "no effect";
- the occupancy regression check (24-VGPR cliffs) as a first-class outcome, not
  an afterthought.

**Buys:** the strong claim — that the gap is recoverable — or a well-grounded
negative result predicted by Shobaki. Both are publishable. This is the phase to
cut if the schedule slips; Phases 2–4 stand alone.

## Phase 6 — Statistics and reporting

METHODOLOGY promises Benjamini-Hochberg FDR control and clustered inference for
shaders nested in titles. Neither exists in code. With 18 metrics across 18
games, uncorrected p-values will produce false findings *by construction*.
Needed: effect sizes with confidence intervals, FDR across the metric family,
clustering by title, and a report generator that emits the same numbers into the
thesis rather than having them retyped.

---

# Part V — Rules against poisoning the data

The repo already has these rules in prose in [../REPOCONTEXT.md](../REPOCONTEXT.md).
Every one of them has been violated at least once, by a careful person, because
prose rules require remembering. **This part is about making them mechanical.**

Each rule below states the failure that motivated it, and how it becomes
automatic instead of remembered.

### R1 — Prove the knob bites (existing; make it a gate)

*Motivating failure:* `RADV_DEBUG=novopd` did not exist; the profile was inert;
its null would have read as "VOPD does not matter".

**Mechanical form:** every profile TOML carries a `[bite]` block declaring an
observable that must change relative to `stock` — e.g. `stock-wave32` →
`subgroup_size` changes on ≥ 99% of stages; `stock-novopd` → `vopd` becomes 0.
The sweep runner verifies the assertion on a small pilot **before** running the
full sweep, and refuses to write results if it fails. An unaudited profile
cannot be used at all.

### R2 — Join key discipline

*Motivating failure:* joining an ablation on `Hash` kept 13 of 300 stages —
exactly the stages the ablation did not affect. A 96% silent sample loss that
looks like a clean result.

**Mechanical form:** the join key is declared in the experiment file, defaults
to `(pipeline_hash, executable_name)`, and the runner refuses a join whose match
rate falls below a declared floor (95%). A low match rate is an error, never a
smaller sample.

### R3 — Null first, always

*Motivating failure:* none — this one has been honoured, and it is why the
existing instruments are trustworthy.

**Mechanical form:** an experiment file names its null control. The runner
executes the null arm first and aborts the sweep if it is non-zero. Encodes what
was already done by hand for M1 and M3.

### R4 — The denominator never shrinks

*Motivating failure:* prevented, not suffered — `shaderbench.py` already gives
every requested hash a status, because a silently shrinking corpus looks exactly
like an improvement.

**Mechanical form:** every result row carries `n_requested`, `n_ok`, and per-status
counts. A comparison whose two sides have different denominators is flagged in
the output, not averaged over.

### R5 — Wave-size and unit hygiene *(new, from F2 and F3)*

*Motivating failure:* found in this pass. `max_waves` is wave32-normalised
(F2); `invthroughput` is wave64-normalised (F3). Neither document said so, and
`compare.py` diffs both directly across profiles that change wave size.

**Mechanical form:** columns carry a declared unit and normalisation basis. Any
comparison across arms where `subgroup_size` differs prints a per-column warning
naming the basis, and normalisation-sensitive columns (`max_waves`,
`invthroughput`, `vopd_ratio`) are marked in the schema. 🟥 Until that exists,
treat every wave32-vs-wave64 delta in existing documents as provisional.

### R6 — Provenance is not optional

*Motivating failure:* the Sol Cesto result, produced outside the evidence chain
because no command existed (§1.1).

**Mechanical form:** the sweep runner is the *only* supported path, and a lint
rule rejects `subprocess.run` / `os.environ` mutation outside `provenance.py`
and `config.py`. If a number cannot be produced by `tcc`, that is a missing
feature, not an invitation to type shell.

### R7 — Results are immutable and versioned *(new, from §1.2)*

*Motivating failure:* latent. `data/` is entirely gitignored, so no result is
under version control and any number can change with nothing detecting it.

**Mechanical form:** `data/results/` is *not* gitignored. Result files are
append-only and committed with the run that produced them, carrying the env
snapshot hash and `compiler_rev`. Re-running an experiment writes a new
`run_id`; it never overwrites. (`data/foz/` and `data/sessions/` stay ignored —
they are bulk, not evidence-of-record.)

### R8 — Pre-registration, i.e. strict incremental change

*Motivating failure:* latent, and the one most likely to bite a thesis. With 18
metrics × 18 games × 5 profiles there are thousands of possible comparisons.
Choosing which to report *after* seeing the data is how honest people produce
false findings.

**Mechanical form:** the experiment TOML declares the hypothesis, the primary
metric, and the acceptance criteria **before the run**, and it is committed
before the results are. Anything discovered afterwards is labelled
**exploratory** in the results store and may generate a *new* pre-registered
experiment — it may never be reported as confirmatory. One experiment per
commit; results committed with their definition.

### R9 — Claim classes are checkable

*Motivating failure:* a fabricated citation carrying a ✅, which was the sole
source satisfying the Brazilian-literature requirement.

**Mechanical form:** a docs linter (Part VI) that finds every 🟩 claim citing a
file:line and verifies the file and line exist in the pinned Mesa tree; finds
every bibliography entry marked verified and checks its DOI resolves; and fails
on any citation of `docs/attic/`.

### R10 — Pin the compiler tree

*Motivating failure:* latent, flagged in ARM2's own known-problems: ACO pass
order is not ABI, and a Mesa bump can move `schedule_vopd` relative to RA and
silently invalidate the central claim.

**Mechanical form:** the Mesa commit (`6e3d8057357`) is recorded in every result
row, and a doctor check warns when the working tree has moved off it.

---

# Part VI — Skills, procedures, and linters

The repo already thinks in procedures — REPOCONTEXT's "measurement rules" and
"folder CONTEXT.md protocol" are procedures written for a human. These are the
same procedures written so they execute.

⚠️ 🟩 `.claude/` is currently gitignored, so anything written there is untracked.
Fix that first (Phase 0.4) or these are lost with the next clean checkout.

## 6.1 `foz-capture` — the automatic `.foz` capture skill (asked for directly)

**The problem it solves:** shader caches live on the game's own drive, Steam
wipes them without warning, and uninstalling a game destroys data that cannot be
regenerated except by reinstalling and replaying the same scenes. 🟩 As of the
last check, 10 of 18 games held data that was not yet saved.

**Procedure the skill runs:**

1. `tcc collect --check` — six states per game; three are unsafe.
2. For every unsafe game, `tcc collect`, with sha256 verification.
3. `tcc corpus build` for any game whose collection changed.
4. Report what moved, what is still at risk, and what is now safe to uninstall.
5. Refuse to report "safe" on a size-only comparison before a bulk uninstall —
   require `--deep`.

**When it should fire:** after any gameplay session, before any uninstall, and
before any corpus-wide analysis (analysing before collecting means re-running).

**Why a skill rather than a cron job:** it needs judgement at step 4 — "stale"
can mean the cache legitimately grew, and the response differs.

## 6.2 `run-experiment` — execute a pre-registered experiment

Takes an experiment id, verifies its definition is committed (R8), runs R1's
bite check, runs the R3 null arm, executes the sweep through `run_recorded`,
verifies the R2 join rate, writes to the results store, appends the ledger row,
and reports against the pre-registered acceptance criteria — including when they
were not met.

## 6.3 `profile-audit` — prove a knob bites

Given a profile: resolve every environment variable it sets against the Mesa
tree (does the token exist in `radv_debug_options[]`, `aco_debug_options[]`,
`radv_perftest_options[]`?), then replay one pipeline under `stock` and under it
and diff the emitted statistics. Writes the `[bite]` assertion into the profile.
🟩 Three profiles (`custom`, `capture-rdc`, `bench-mangohud`) are still unaudited.

## 6.4 `claim-audit` — the docs linter for R9

Walks the docs, extracts every 🟩 claim with a `file:line` citation, checks it
against the pinned Mesa tree, and reports drift. Also checks that no document
cites `docs/attic/`, and that every ✅ bibliography entry has a resolving DOI.
🟥 Run it once now: several dossier citations were written against a Mesa
checkout that has since been described but not re-verified, and F2/F3/F7 already
show three documented facts that needed correction.

## 6.5 `context-sync` — enforce the CONTEXT.md update obligation

REPOCONTEXT makes it mandatory that a change under `src/<pkg>/` updates
`src/<pkg>/CONTEXT.md` in the same change. Nothing enforces it. A pre-commit
check that fails when a package's sources changed and its CONTEXT.md did not
makes the rule real. 🟥 Note it already has drift: `analysis/CONTEXT.md`
contains `chart.py` and `isa.py` sections **twice**, near-duplicated with
different wording — a merge artefact that a linter would have caught.

## 6.6 The repo-rule linter

An AST-level check for the rules REPOCONTEXT states in prose:

| Rule | Check |
|---|---|
| Every Vulkan env comes from `profile_env()` | no `os.environ` mutation or `env=` construction outside `config.py` |
| Every thesis-bound subprocess is recorded | no `subprocess.run`/`Popen` outside `provenance.py`, `toolchain.py`, `gpuguard.py` |
| No stubs | no `NotImplementedError`, no `TODO`/`FIXME` in `src/` |
| User errors subclass `TccError` | every `raise` of a locally-defined exception resolves to a `TccError` subclass |
| No dead config keys | every key in `config/*.toml` is read somewhere in `src/` |
| Foz selection has one owner | `resolve_foz()` is the only path to a `.foz`; no `glob("*.foz")` elsewhere |

🟩 The last one has precedent: two functions once answered the foz-selection
question independently and one picked by mtime, so the same session could be
analysed against different databases by two commands.

---

# Part VII — Sequenced roadmap

```
Phase 0  guardrails ────────────────┐
                                    ├──> Phase 1  sweep runner + results store
                                    │         │
                                    │         ├──> Phase 2  E2.6, E2.2/A1.1, F1b check, M3 wave32
                                    │         │         │
Phase 3  pairing analyzer ──────────┘         │         └──> first results chapter
    │                                         │
    └──> headroom number ─────┐               │
                              ├──> Phase 5  compiler patch (only if headroom is real)
Phase 4  authored shaders ────┘
    └──> E2.1 E2.3 E2.4 E2.5 ──> cost per conflict

Phase 6  statistics + report  ──> runs across everything above
```

**The single next command**, once Phase 1 exists — and the one the whole repo
has been one abstraction away from for a month:

```
tcc experiment run E2.2 --games all
```

Until then, the next thing to do that produces a result rather than a tool is
**E2.6**: write one profile TOML setting `RADV_DEBUG=llvm`, prove it bites, and
replay Sol Cesto's 158 pipelines through it. 🟩 The build supports it. It is an
afternoon, and no one has published the comparison.

---

# Part VIII — What I could not verify, and what would settle it

| Open | Why unverified | What settles it |
|---|---|---|
| Is LLVM's VOPD formation pre-RA or post-RA? (**Q1**) | 🟩 no AMDGPU backend source on this machine — only LLVM 18.1.3 libraries | fetch `llvm-project`, read `GCNCreateVOPD.cpp`, `GCNVOPDUtils.cpp`, and any VOPD DAG mutation in `GCNSchedStrategy.cpp` |
| Does VOPD3 drop bank disjointness? (**Q3**) | same | read the gfx1250 VOPD instruction definitions in the same tree |
| What exactly does `ACO_DEBUG=force-waitdeps` gate? (**F7**) | 🟨 token read in `aco_ir.cpp`; the pass it affects not traced | grep `DEBUG_FORCE_WAITDEPS` through `aco_insert_waitcnt.cpp` / `aco_insert_delay_alu.cpp` |
| Are Remnant II's 248 wave32 stages all small-workgroup compute? (**F1b**) | 🟥 predicted from `radv_shader.c`, not checked against data | one query against the existing stats CSV |
| Is Shobaki et al. AMD- or NVIDIA-targeted? (**Q6**) | bibliography entry is short | read the paper |
| Can `RADV_FORCE_FAMILY` cross-compile for gfx1030 to diff RDNA2 codegen? (**Q2**) | 🟨 mechanism assumed, not verified in Mesa | grep `RADV_FORCE_FAMILY` in `radv_physical_device.c`; then try one replay |

---

## Known problems, costs, and things I would flag

1. **This document proposes more engineering than the schedule may hold.** If
   only one phase happens, it should be Phase 1 — without a sweep runner nothing
   scales past a single hand-typed replay, and that is the actual bottleneck.
   Phase 3 is second. Phase 5 is the one to cut.
2. **F3's reading of the Sol Cesto columns is 🟥 and consequential.** I am
   asserting that `invthroughput`'s wave-size normalisation makes the A-vs-B
   comparison interpretable in a direction the existing document says it is not,
   and that ACO's model therefore calls forced wave32 a net loss. That is read
   from `aco_statistics.cpp:609-624` and is arithmetic, not measurement. It
   should be checked by someone else against the same lines before it changes a
   conclusion — and M3 outranks both readings.
3. **Part V is more process than a one-person thesis usually carries.** The
   justification is that four of its ten rules exist because the failure already
   happened here. But R7 (versioned results) and R8 (pre-registration) are the
   two that pay for themselves; the rest can be adopted lazily.
4. **The counterfactual pairing analyzer will disagree with the driver at first,
   and that is the hard part.** Reimplementing `is_vopd_compatible` from
   disassembly means re-deriving instruction independence without ACO's IR. If
   the acceptance test against Sol Cesto's 2,990 known pairs does not pass,
   the analyzer's "lost pair" counts mean nothing. Budget for that failing twice.
5. **I did not read the pre-project `.tex`.** 🟩 `docs/preprojeto/` is
   gitignored and out of this pass's scope, so where this document's framing
   diverges from PRE_PROJETO_v4/v5 — particularly F1 (wave-size policy is the
   driver's, not the compiler's) and F2 (occupancy statistic scaling) — the
   `.tex` has not been checked and may still carry the older phrasing. Per the
   project's rule, a correction there is a **new numbered file**, not an edit.
6. **Everything in Part II is one Mesa checkout at one commit** (`6e3d8057357`,
   dated 2026-03-07). Same caveat ARM2 already carries, now applying to eight
   more claims. R10 exists for this reason.
