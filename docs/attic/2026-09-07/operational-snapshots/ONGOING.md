# ONGOING — live checkup

Summary of the last few sessions. **Where we are, what runs next, what to expect.**
Details live in the linked docs — this file stays short on purpose.

- **Updated:** 2026-09-04 · **Branch:** `main` · Phases 0-3 implemented, uncommitted
- **Mechanism:** [DOMAIN.md](DOMAIN.md) · **queue:** [TODO.md](TODO.md) · **code:** [src/CONTEXT.md](src/CONTEXT.md)
- **The two arms:** [ARM1_CORPUS](docs/ARM1_CORPUS.md) · [ARM2_COMPILER](docs/ARM2_COMPILER.md)
- **Master Dossier:** [docs/COMPREHENSIVE_RESEARCH_DOSSIER.md](docs/COMPREHENSIVE_RESEARCH_DOSSIER.md)
- **Gap analysis + plan:** [docs/RESEARCH_CONTINUATION.md](docs/RESEARCH_CONTINUATION.md) · **decisions to review:** [docs/DECISIONS_PENDING_REVIEW.md](docs/DECISIONS_PENDING_REVIEW.md)
- **Research layer:** [PREMISE](docs/PREMISE.md) · [METHODOLOGY](docs/METHODOLOGY.md) ·
  [STATE_OF_THE_ART](docs/STATE_OF_THE_ART.md) · [SYNTHESIS](docs/RESEARCH_SYNTHESIS_AND_REFUTATION.md) ·
  [GLOSSARY](docs/GLOSSARY.md) · [BIBLIOGRAPHY](docs/BIBLIOGRAPHY.md) · [RESEARCH_GUIDELINES](docs/RESEARCH_GUIDELINES.md) ·
  [CACHE_AVOIDANCE](docs/COMPILE_TIME_CACHE_AVOIDANCE.md)
- **Pre-project:** [docs/preprojeto/](docs/preprojeto/) (`PRE_PROJETO_v5.tex` compiled, 4 pages) · **retired docs:** [docs/attic/](docs/attic/README.md) — do not cite

---

## The direction

Two mutually reinforcing arms feeding one unified ledger:
- **Arm 1 (.foz / game corpus):** M1 static, M2 in-game frame rate, M3 isolated shaderbench.
- **Arm 2 (microbench / compiler architecture):** synthetic kernels isolating latency/stall curves,
  VOPD 4-bank collision penalties, occupancy cliff stepping, and ACO vs LLVM AMDGPU pass analysis.

## 2026-09-02 (later) — the experiment layer exists; first result inside the chain

Phases 0-3 of [RESEARCH_CONTINUATION.md](docs/RESEARCH_CONTINUATION.md) are
implemented. **Every decision taken without asking is listed in
[docs/DECISIONS_PENDING_REVIEW.md](docs/DECISIONS_PENDING_REVIEW.md)** — read
§1.5 and §4.1 first, they are the two that could produce a wrong sentence.

**Built.**
- `src/experiment/` — `registry` (pre-registered definitions + `[bite]` specs),
  `runner` (six gates), `results` (append-only long-format store, versioned).
  `tcc experiment list|show|run`, `tcc profile audit`.
- `config/experiments/{E2.2,E2.6,A1.1}.toml` — hypothesis, arms, primary metric
  and acceptance criteria written **before** any run.
- `analysis/pairing.py` + `tcc isa pairing` — the counterfactual pairing
  analyzer, re-implementing ACO's legality test over real disassembly.
- `shader_extractor/generator.py` + `tcc corpus api-detect` — fills `api` from
  each game's SPIR-V generator, and refuses to guess when it cannot tell.
- `stats.run_profile()` — replay under ANY profile. `tcc stats run` could only
  ever reach `baseline`/`stock`/`custom`, which is why the ablation profiles
  existed with no command able to use them, and why the solcesto numbers were
  typed as raw shell.
- Guardrails: ruff configured and clean, 11 tripwire tests, `scripts/lint_repo.py`
  (9 repo rules ruff cannot express), `data/results/` + `bin/tcc-launch.sh` +
  `.claude/skills/` un-ignored, `data_dir` double-owner removed.
- Five skills in `.claude/skills/`: foz-capture, run-experiment, profile-audit,
  claim-audit, context-sync.

**✅ First result produced inside the evidence chain — E2.6, ACO vs LLVM.**
`data/results/E2.6/20260902-215918/`. bite **pass** (code_size differs 100%),
null **pass** (410 rows, zero movement), sweep 2/2, join **fail at 26.8%**.
- 🔴 **LLVM produced stats for only 110 of 410 stages** (300 missing: exactly 150
  fragment + 150 vertex). Failure or replayer drop is **unknown — establish this
  first**. No mean over the 110 is a property of the game.
- On the joined subset: LLVM code is **larger** (median 264 -> 304 bytes) with
  **fewer** VGPRs (24 -> 16). `max_waves` identical on 110/110 — the register
  saving bought no occupancy.
- ⚠️ `sgprs` 108 -> 24 is almost certainly a units mismatch (108 is the GFX10+
  allocation granularity), not a compiler difference. Check before quoting.
- 🟩 `subgroup_size` = 64 on both arms, 110/110 — wave size is driver policy, not
  a backend choice, now confirmed by measurement as well as at source.

**🟩 The pairing analyzer already found two ceilings on the bank-conflict story.**
On one solcesto wave32 shader pair (276 instructions, 29 VOPD formed):
- 6 consecutive `v_fmamk_f32` were ineligible because **an instruction may not
  use both an SGPR and a literal** (`aco_scheduler_ilp.cpp:211-212`). Multiplying
  a uniform by a constant is everywhere in shader code.
- 16 `v_mul_f32_e64` were ineligible because they read **two** SGPRs, forcing
  VOP3 encoding, and ACO only considers VOP1/VOP2.
Neither is a compiler failure and **no bank-aware allocator could recover
either** — so they lower the ceiling on ARM2 §2.1 before any patch is written.
That was the point of building this before Phase 5.

**Literature added and verified** (RESEARCH_CONTINUATION §III-B): PresCount
(CGO'24, bank-conflict-aware RA, 43%/28% reductions); Intel's production
bank-aware allocator (CGO'18) — so "no production GPU compiler does this" is
false; **Shobaki et al. CGO'24 read at the PDF — AMD-targeted, gfx906/rocPRIM,
up to 74% over AMD's own production scheduler, with an AMD co-author** (the
current BIBLIOGRAPHY entry describes its background, not its result); Shobaki,
Kerbow & **Mekhanoshin** CGO'20 — the VOPD3 LLVM author has published on
occupancy-vs-ILP; RDNA4 `s_alloc_vgpr` dynamic VGPR allocation (🟨). Novelty
re-checked and holding.

## 2026-09-02 — gap analysis; eight source findings; two documents need correcting

No code ran, no GPU work. One deliverable:
**[docs/RESEARCH_CONTINUATION.md](docs/RESEARCH_CONTINUATION.md)** — what is
structurally missing to run Arm 1 and Arm 2, the `mental_notes.txt` questions
answered or turned into studies, a six-phase refactor plan, ten data-integrity
rules, and six skills/linters. Read its Part I first.

**The gap, in one line:** the repo has instruments and no experiment. Nothing
composes a sweep, so the *Sol Cesto* result was hand-typed shell — outside the
session, outside `run_recorded()`, outside the ledger. That is the tooling
telling us what it lacks, not carelessness.

**🔴 Two documents now carry a claim that is wrong or incomplete:**
- **`max_waves` / occupancy** — resolved above; ARM2 §5's open discrepancy is
  closed and STATE_OF_THE_ART §4 item 5 needs the normalisation noted.
- **`Inverse Throughput` is already wave-size-normalised**
  (`aco_statistics.cpp:615`, `wave64_per_cycle = waves_per_cycle * wave_size/64`).
  ARM2 §5 says A-vs-B is invalid because wave32 needs 2× the waves — that factor
  is inside the metric. The real fragility is `parallelism = program->num_waves`
  plus ACO's own comment that the model *"exaggerates the effectiveness of
  parallelism"*. Read straight, the model says forced wave32 is a **~49% net loss**
  on Sol Cesto despite winning 2,990 VOPD. M3 must arbitrate. 🟥 arithmetic, not
  measurement — check it before it changes a conclusion.

**🟩 Other findings worth carrying forward:**
- Wave64 default is **RADV policy**, above both backends — not ACO's, not LLVM's
  (`radv_shader.c` sets wave size before `radv_use_llvm_for_stage` is consulted).
- `radv_shader.c` gives compute `wave_size = 32` whenever `local_size <= 32`,
  regardless of policy — 🟥 probably the whole explanation for Remnant II's 248
  wave32 stages, which would make that population *small-workgroup compute*, not a
  random sample. One CSV query settles it; do it before writing about wave32.
- **ACO's RA already has an affinity mechanism** (`get_affinities()` at
  `aco_register_allocation.cpp:3971`). The claim is no longer "the allocator
  cannot do bank-aware placement" — it is "the hook exists and nothing hangs on
  it". That defines the smallest useful compiler patch this thesis could make.
- RDNA4 already relaxes bank rules for *shared* operands
  (`are_src_banks_compatible`, GFX12 branches) — so the trajectory argument no
  longer needs the unverified VOPD3 "same source VGPR" claim.
- `ACO_DEBUG` has **14** tokens, not 6: `perfinfo`, `force-waitdeps`, `liveinfo`
  and four validators are missing from the profile matrix.
- Two scheduling horizons, not one: post-RA `num_nodes = 16` *and* a pre-RA
  window of `1024 - occupancy_factor*64`. E2.1 needs a `nosched` arm or it may
  measure nothing.

## 2026-08-21 — ACO read at the source; two dead profiles; first Arm 2 result *(compressed 2026-09-02)*

Full detail in [ARM2_COMPILER.md](docs/ARM2_COMPILER.md) §2 and §5. What must
not be lost:

- 🔴 **`schedule_vopd` runs post-RA and `aco_register_allocation.cpp` contains
  zero references to VOPD.** Every pair lost to a bank conflict is lost by
  accident of allocation. Arm 2's central claim. (2026-09-02: the allocator does
  have an affinity mechanism, `get_affinities()` at `:3971` — the hook exists and
  nothing hangs on it.)
- Pairing horizon is 16 instructions (`aco_scheduler_ilp.cpp:27`). But there is a
  *second*, much larger pre-RA window; E2.1 needs a `nosched` arm or it may
  measure nothing.
- 🔴 **Two profiles were silently inert.** `RADV_DEBUG=novopd` names a token that
  exists nowhere in Mesa; `RADV_THREAD_TRACE_TRIGGER` is gone (SQTT is
  `MESA_VK_TRACE=rgp`). `parse_debug_string` ignores unknown tokens without a
  warning. **Standing rule: prove a profile bites before trusting a null from
  it** — now mechanical, as `[bite]` blocks checked by the experiment runner.
- ✅ **Sol Cesto ablation, 300 stages.** Default: 300/300 wave64, VOPD = 0. Forced
  wave32: 278/300 stages carry VOPD, 2990 instructions. VALU falls by exactly
  2990 → each VOPD absorbs one VALU, 13.9% of the VALU stream. B-vs-C (wave size
  held): modeled Inverse Throughput −14.08%, median −9.92%, **8 fragment stages
  ~2% worse**. ⚠️ ACO's static cost model, not measured time. ⚠️ Produced by
  hand-typed shell, outside the session and the ledger — and it used **one** .foz
  holding 158 graphics pipelines against **1,818** in the merged corpus.
- 🔴 `aco_opt_vopd.cpp` **does not exist**; it is cited in METHODOLOGY, SYNTHESIS
  and PRE_PROJETO_v4. The .tex still carries it → v5.
- ⚠️ Join on `(Pipeline hash, Executable name)`, never on `Hash` — 287 of 300
  stages lost otherwise.

## 2026-08-20 / 08-17 — research layer built, then pruned *(compressed 2026-09-02)*

Durable content graduated to [STATE_OF_THE_ART](docs/STATE_OF_THE_ART.md),
[BIBLIOGRAPHY](docs/BIBLIOGRAPHY.md) and the
[dossier](docs/COMPREHENSIVE_RESEARCH_DOSSIER.md). What must not be forgotten:

- **A fabricated reference shipped with a ✅** — DIAS & PEREIRA, TOPLAS 38(4) 2016
  (DOI 404s), and it was the *only* source satisfying the Brazilian-literature
  requirement. Replaced by Sampaio et al. TOPLAS 2013 + SBLP 2012. Rau & Fisher's
  DOI was also wrong (`BF01205181`, not `…182`). **Resolve a DOI before marking ✅.**
- Three documents retired to [docs/attic/](docs/attic/README.md) for carrying the
  wrong `S_DELAY_ALU` bitfield, wrong dependency code 8, a 6-opcode VOPD list and
  a bogus occupancy formula — one while wearing a "✅ Verified" matrix. **Nothing
  in the attic may be cited.**
- Corrected at source: SQTT is `MESA_VK_TRACE=rgp`; VGPR granularity on a
  1536-VGPR SIMD is **24/12**, not 16/8; SGPRs can never limit occupancy on RDNA;
  hardware interlocks were **not** removed in RDNA3 — the frontend wave-switch
  policy on an ALU stall is what changed.

## 2026-08-03 — corpus merge, Metric 3, ISA analysis

Merged `.foz` per game (re6 52%, remnant2 50%, helldivers2 42%). M1 null verdict
passed (17,725 rows, zero delta). M3 null verdict passed (6 shaders, −0.008%).
M3 covers native Vulkan; D3D12/vkd3d titles stay on M1+M2.

## Next step

1. **Run E2.2 on solcesto, then widen.** One command, and nothing new needs to
   be built:
   ```
   git add config/experiments && git commit   # else results are stamped exploratory
   ./build/venv/bin/tcc experiment run E2.2 --session-game solcesto
   ```
   Expect: bite passes on all four arms, null passes, `stock` shows ~0% of stages
   with VOPD and `stock-wave32` >80%. Then edit `games = ["all"]` and re-run.
2. **E2.6 — ACO vs LLVM.** One profile TOML: the local Mesa build has
   `amd-use-llvm = True`, so `RADV_DEBUG=llvm` works. Cheapest unrun experiment
   in the project; nobody has published the comparison.
3. **Run M3** on the native-Vulkan subset under `stock` vs `stock-wave32`: turn
   ACO's modeled −14.08% into measured GPU time, or refute it.
4. **`tcc collect`** on the 10 games holding unsaved data (`tcc collect --check`).
5. **PRE_PROJETO_v5.tex** — v4 cites the non-existent `aco_opt_vopd.cpp`.

## Built vs missing

| | |
|---|---|
| session/config/doctor/provenance, foz snapshot+delta, arm/steam/wrapper, game bench | ✅ works |
| **experiment layer** — pre-registration, bite/null/join gates, versioned results store | ✅ E2.6 ran end to end |
| **`analysis/pairing.py`** — why each VOPD-eligible pair did not form | ✅ runs; adjacent pairs only (lower bound) |
| **`corpus api-detect`** — `api` from the SPIR-V generator | ✅ runs; resolves vkd3d + Slang, refuses to guess on generator 0 |
| guardrails: ruff gate, 11 tripwire tests, `scripts/lint_repo.py`, results in git | ✅ all clean |
| `collect` + corpus (30.02 GB, 18 games, 100% current, sha256-verified) | ✅ |
| `stats`/`mine`/`compare`/`chart`/`isa` — M1, null verdict passed | ✅ |
| `bench shaders` + `ledger` — M3, null verdict passed, native-Vulkan only | ✅ |
| research layer: premise, methodology, state of the art, synthesis, glossary, bib, guidelines | ✅ complete |
| pre-project `.docx` (phase 2) | ❌ not started |
| `hazards.py`, occupancy model (H3), workload taxonomy, statistics layer (FDR, clustering) | ❌ not started |
| authored-shader path (`shaderlab/experiments/`) → E2.1, E2.3, E2.4, E2.5 | ❌ not started |
| compiler patch: VOPD-aware affinity seeding beside `get_affinities()` | ❌ not started, and gated on a headroom number |
| `rga.py`, `renderdoc_ctl.py`, `report.py` | ❌ not started |

## Open questions

- **Which GPU?** Target is RX 7800 XT = Navi 32 = **gfx1101**.
- **Does the custom compiler actually differ?** Still byte-identical — and there is
  still no gate that would *prove* a future patched build differs from stock. The
  null test proves sameness; nothing proves difference.
- **`bin/` and `.claude/` are gitignored.** `bin/tcc-launch.sh` and any skill written
  under `.claude/skills/` are hand-written procedure, untracked, one `rm` from gone.
- **`data/` is gitignored in full**, so no result is under version control. See
  RESEARCH_CONTINUATION §R7 — `data/results/` should not be.
- **`data/archive/` — 2.4 GB** untracked legacy logs: `rm -rf data/archive`?
- 🔴 **Bibliography line corrected 2026-09-02.** This slot previously read
  *"Brazilian reference resolved via Prof. Fernando Pereira (UFMG, TOPLAS 2016)"* —
  **2016 is the fabricated DIAS & PEREIRA entry that was retracted on 2026-08-20.**
  The real references are SAMPAIO, SOUZA, COLLANGE & PEREIRA, *Divergence analysis*,
  TOPLAS **35(4), 2013** (DOI 10.1145/2523815) and SAMPAIO, GEDEON, PEREIRA &
  COLLANGE, SBLP 2012 (DOI 10.1007/978-3-642-33182-4_3).
- **Is LLVM's VOPD formation pre-RA or post-RA?** Unanswerable here — no AMDGPU
  backend source on this machine. Decides whether ACO's post-RA choice is a
  vendor-independent limit or a design difference between two teams.
- **Are Remnant II's 248 wave32 stages all small-workgroup compute?** If yes, the
  wave32-vs-wave64 VOPD contrast is confounded by workload class. One CSV query.
- **Why did LLVM produce stats for only 110 of 410 stages in E2.6?** Compile
  failure or replayer drop? Nothing downstream of that run means anything until
  this is answered.
- **Is `Unknown(30017)` really vkd3d-proton's SPIR-V generator?** Asserted from
  remnant2's independently-known API; not confirmed against vkd3d source.
- **Should `max_waves` be divided by `subgroup_size/32` before comparison?**
  See DECISIONS_PENDING_REVIEW §1.5 — the likeliest source of a wrong sentence.
- **ONGOING.md is 251 lines against its own 150-line limit.** Four sections were
  compressed on 2026-09-02. The two 2026-09-02 entries are live; trim them once
  E2.2 has run and their content graduates to ARM1/ARM2.

## Waiting on a human

- [ ] Steam launch options → `<repo>/bin/tcc-launch.sh %command%` for **control,
      cs2, re-requiem, remnant2** (metro-ee done); clear Remnant II's old GFXRECON options
- [ ] CS2: subscribe to workshop map `3240880604`
- [ ] `sudo apt install renderdoc vkmark`; RGA tarball → `tools/rga/`; GravityMark → `tools/`
- [ ] Wukong **Benchmark Tool** appid **3132990** (2358720 = base game, not the bench)
- [ ] Pre-project cover: full student name and advisor name (placeholders for now)
