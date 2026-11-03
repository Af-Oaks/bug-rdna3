# RDNA3 Gain-Variability Thesis Workflow

Measures how wave-size policy, VOPD formation and resource use condition the
execution-time effect of compiler scheduling interventions on RDNA3. Real game
pipelines provide the corpus; controlled compute workloads test selected mechanisms.
Start with [docs/currentResearch.md](docs/currentResearch.md).
Target: AMD Radeon RX 7800 XT — Navi 32 — ISA target **`gfx1101`** (not gfx1100, which is Navi 31).
Stack: Ubuntu 24.04, Steam/Proton, Vulkan, Mesa RADV/ACO, with a stock and a custom local Mesa build.

## Start here

| file | what it holds |
|---|---|
| **[ONGOING.md](ONGOING.md)** | **live context — read first.** Where the work stopped, the next command, what result is expected, open questions |
| [TODO.md](TODO.md) | phase tracker: done vs left, human-only tasks, standing facts |
| [AGENTS.md](AGENTS.md) | working rules and hard-won constraints for anyone (human or agent) touching this repo |
| [DOMAIN.md](DOMAIN.md) | the mechanism end to end: what a `.foz` is, why replay recompiles, the three metrics, the ledger, and the microarchitectural background (`s_delay_alu`, VOPD dual-issue, occupancy) |

### The research layer

The files above describe the mechanism. These carry the thesis argument, and
anything written for the dissertation goes through them.

| file | purpose |
|---|---|
| [docs/currentResearch.md](docs/currentResearch.md) | one active question, reading and next experiment |
| [docs/ARM1_CORPUS.md](docs/ARM1_CORPUS.md) | characterize production pipelines with the three-profile comparison |
| [docs/ARM2_COMPILER.md](docs/ARM2_COMPILER.md) | validate controlled compute timing, then investigate one mechanism |
| [docs/PREMISE.md](docs/PREMISE.md) | thesis motivation, limits and corrections for a future proposal revision |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | protocol, evidence rules, correctness and statistics |
| [docs/METRICS.md](docs/METRICS.md) | definitions, units, denominators and instrument limits |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | vocabulary and explanations, with Portuguese equivalents |
| [docs/BIBLIOGRAPHY.md](docs/BIBLIOGRAPHY.md) | sources supporting active work, with verification scope |
| [docs/corpusToResearch.md](docs/corpusToResearch.md) | ARM1, ARM2 and related research routes with reopening conditions |
| [docs/AGENT_RESEARCH_PLANS.md](docs/AGENT_RESEARCH_PLANS.md) | delegation packets for the current study and gated arm extensions; findings/tool-report contract |
| [docs/PARALLEL_RESEARCH.md](docs/PARALLEL_RESEARCH.md) | current three-agent campaign: current study, delay hints, LLVM coverage; independent incremental work |
| [docs/AGENT_LAUNCH_PROMPTS.md](docs/AGENT_LAUNCH_PROMPTS.md) | one persistent `/goal` launch prompt per plan and completion rules |
| [docs/attic/2026-09-07/](docs/attic/2026-09-07/) | preserved originals, proposal v5, source audit and integrity manifest |

## The three metrics

1. **Static compiler efficiency** — replay a captured `.foz` through stock and custom RADV with
   `fossilize-replay --enable-pipeline-stats`; diff per-stage VGPRs, occupancy, spills, VOPD,
   instruction mix. Game-free, deterministic, minutes.
2. **Runtime impact** — run the game's built-in benchmark under MangoHud for real FPS and
   frametime percentiles. The oracle, but noisy and slow.
3. **Shaderbench** — execute compute pipelines from the `.foz` under defined synthetic
   inputs and measure them with GPU timestamps. Noise and output correctness must
   be validated; the current harness does not execute graphics pipelines.

All three feed a **ledger** keyed by (workload × compiler revision), so a compiler change can be
followed from "the compiler emitted better code" to "the shader got faster" to "the frame got
faster" — or shown not to survive that chain.

## Layout

```
src/
├── cli.py             CLI entry point (`tcc`)
├── core/              config, paths, session, provenance, util, toolchain, schemas/
├── shader_extractor/  foz.py — snapshot / delta / prune / extract from Steam caches
├── analysis/          stats.py, mine.py        (later compare.py, isa.py, hazards.py)
├── benchmark/         game_bench.py            (later shaderbench.py, ledger.py)
└── launcher/          arm.py, steam.py — the armed-profile launch path

config/             tracked TOML: tcc.toml, games/*.toml, profiles/*.toml
bin/tcc-launch.sh   Steam %command% wrapper (reads ~/.tcc/armed.env)
shaderlab/          C++ Vulkan compute harness; authored experiment path still needed
scripts/            setup_env.sh, build_custom_aco.sh
custom_mesa_layer/  the ACO experiment overlay
docs/               ten active research documents; currentResearch.md is the entry point
                    for the question, WORKFLOW.md for how the work advances
  attic/2026-09-07/  preserved originals, proposal revisions and audit
mapas/              PT-BR mind maps: Premissa, Metodologia, Board (hand-edited)
pdf_context/        AMD RDNA2 and RDNA3 ISA reference guides — the primary sources
data/               gitignored: sessions, corpus, ledger, foz caches
build/, lib/        gitignored: local Mesa + Fossilize builds and vendored sources
```

## Quick start

```bash
./build/venv/bin/pip install -e .
./build/venv/bin/tcc doctor                      # verify toolchain, ICDs, game caches
./build/venv/bin/tcc session new --game control --scene central-executive-atrium
./build/venv/bin/tcc bench run --game control --profile bench-mangohud
```

Steam launch options are set **once per game** to `<repo>/bin/tcc-launch.sh %command%`; every
experiment after that is `tcc arm --profile <name>` followed by a normal launch. Profiles swap
the driver ICD, RADV flags, capture layers and MangoHud settings — Steam is never edited again.

## License

See [LICENSE](LICENSE).
