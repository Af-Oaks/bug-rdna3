# `src/` — the map

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/` updates this file in the same
> commit. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## What lives here

One Python source root, split into packages named after the *concept* they own.
There is no umbrella `tcc` package — it was removed on 2026-07-28 because every
import read `tcc.tcc.something` and told you nothing about what the module did.

| folder | owns | read |
|---|---|---|
| `core/` | plumbing: where files go, what environment a run gets, what happened | [core/CONTEXT.md](core/CONTEXT.md) |
| `shader_extractor/` | getting shaders out of games without instrumenting them | [shader_extractor/CONTEXT.md](shader_extractor/CONTEXT.md) |
| `analysis/` | compiler metrics, hash-indexed compiled-batch ingestion and separate replay instruction inventories (Metric 1) | [analysis/CONTEXT.md](analysis/CONTEXT.md) |
| `benchmark/` | game timing and compute orchestration (Metrics 2/3); BK-001 canary build/qualify/time owner | [benchmark/CONTEXT.md](benchmark/CONTEXT.md) |
| `launcher/` | forcing a chosen driver into a game you do not control | [launcher/CONTEXT.md](launcher/CONTEXT.md) |
| `experiment/` | a run you decided on **before** you saw the numbers: definition, gates, results store | [experiment/CONTEXT.md](experiment/CONTEXT.md) |
| `microbench/` | one folder per mechanism, deliberately duplicated rather than shared; `pattern_attack/` owns the 32-case corpus-pattern generator and `vopd_operands/` owns A1 literal/pressure kernels and `fma_operand/` owns the incomplete MB-065 discriminator | [microbench/CONTEXT.md](microbench/CONTEXT.md) |
| `../shaderlab/harness/` | the Metric 3 C++ executor (outside `src/`, built by `build.sh`) | [../shaderlab/CONTEXT.md](../shaderlab/CONTEXT.md) |
| `core/schemas/` | the written-down shape of files that outlive a session | [core/schemas/CONTEXT.md](core/schemas/CONTEXT.md) |
| `../tests/` | tripwires on the functions whose failure produces plausible wrong numbers | [../tests/CONTEXT.md](../tests/CONTEXT.md) |

A new module goes in the package that owns its concept. If it does not fit any
of them, that is a signal the concept is new — argue for a new package rather
than dropping it in `core/`.

## `cli.py` — the only entry point

`tcc` is one binary, installed from `pyproject.toml` as `cli:main`, run in
practice as `./build/venv/bin/tcc`.

The intention behind its shape is worth stating, because it looks odd:

**Every subcommand from the approved plan exists as a real parser today**, even
the ones nobody has written yet. `tcc lab run --help` works and shows the exact
flags it will accept; the handler prints `not implemented yet (Phase 5)` and
exits 2. The reasoning was that the command surface is a design decision made
once, and scripts or notes written against the final surface should not need
rewriting when the implementation lands.

Handlers are deliberately thin — parse arguments, call one module function,
print. No logic lives in `cli.py`. If a handler starts making decisions, those
decisions belong in the package that owns the concept.

Failure handling is centralised: `main()` wraps the dispatch in one `try` and
converts **`TccError`** — the base class every user-facing error subclasses —
into `error: <message>` on stderr with exit 1. It used to catch an explicit
tuple of seven types, which went stale twice: `CompareError` and `CollectError`
both reached users as tracebacks. Programming errors deliberately do *not*
subclass `TccError` — those should crash with a traceback, because they are bugs
rather than messages.

`isa inventory-ingest` reads already compiled, qualified Fossilize batches into
static multiset snapshots. `capture instruction-inventory` reads an existing ISA
scene replay; new `capture drawtime --isa` runs also feed that separate CSV automatically.
`isa inventory-build` runs bounded, resumable Fossilize compilation and ingestion;
`corpus build` starts one batch by default (`--inventory-batches 0` queues only).
The existing corpora have not been completely processed through this path.

## How a normal session flows

```
tcc doctor                      # is the toolchain real?
tcc collect --check             # would I lose anything by uninstalling?
tcc corpus build --game X       # merge every collected .foz into one database
tcc session new --game X ...    # everything below lands under this session
tcc bench run --game X ...      # arm → launch → play → foz delta → FPS summary
tcc stats run --driver stock    # replay the captured pipelines, get compiler stats
tcc stats run --driver custom
tcc compare --a stock --b custom
```

And the sweep, which is what an ablation actually needs:

```
tcc corpus api-detect --write   # fill `api` from each game's SPIR-V generator
tcc profile audit <profile>     # prove a knob changes the emitted code
tcc experiment list             # what is pre-registered
tcc experiment run E2.2         # bite -> null -> sweep -> join -> report
tcc isa pairing --dir <isa>     # why each VOPD-eligible pair did not form
```

`core` underlies every step; `launcher` owns the third; `shader_extractor`
feeds the fourth; `analysis` owns the last two.

Microbenchmarks are a separate path with their own gates, not a step in that flow:

```
tcc gpu env --check                                       # is the machine fit to time on?
tcc microbench fp32-vopd --session <id> --mode build      # source-addressed build
tcc microbench fp32-vopd --session <id> --mode qualify    # untimed: outputs, controls, emitted pair
tcc microbench fp32-vopd --session <id> --mode calibrate  # independent A/A, clock pinned
tcc microbench fp32-vopd --session <id> --mode time       # the frozen B/C contrast
tcc microbench pattern-attack --session <id> --mode qualify --label <fresh> --manifest <file>  # compile-only final-ISA gate
tcc microbench vopd-operands --session <id> --mode qualify --label <fresh> --manifest <file>  # actual A1 wave32 code
tcc microbench vopd-operands --session <id> --mode bank-probe --label <fresh> --profiles stock-wave32@32,stock-wave32-novopd@32,stock-llvm@32  # untimed VOPD bank-conflict + bank-nudge remedy matrix
tcc microbench mechanisms --session <id> --mode address-fault --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-028 fault control
tcc microbench mechanisms --session <id> --mode address-observe --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-029 cancellation control
tcc microbench mechanisms --session <id> --mode probe-fault --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-030 indexed-probe control
tcc microbench mechanisms --session <id> --mode scalar-density-fault --label <fresh> --profiles stock@64,stock-wave32@32  # MB-050's separate checked address-fault control
tcc microbench mechanisms --session <id> --mode scalar-density-impulse --ladder MB-051 --label <fresh> --profiles stock@64,stock-wave32@32  # unchanged MB-050 or MB-051, untimed single-address impulses
tcc isa repeat-audit --session <id> --label <fresh> --stats <recorded.csv> --sample-size 1000 --seed 0 [--corpus <frozen.foz>]  # bounded recorded assembly replay
tcc microbench mechanisms --session <id> --mode compare-backends --ladder MB-031 --validation-iterations 256 --label <fresh> --profiles stock@32,stock-llvm@32  # untimed full offset cycle
tcc microbench mechanisms --session <id> --mode pointer-fault --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-032 address control
tcc microbench mechanisms --session <id> --mode permutation-fault --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-033 address control
tcc microbench mechanisms --session <id> --mode integer-fault --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-034 multiplier control
tcc microbench mechanisms --session <id> --mode nonlinear-fault --label <fresh> --profiles stock@32,stock-llvm@32  # untimed MB-035 wrong-shift control
tcc microbench mechanisms --session <id> --mode fp32-chain-fault --label <fresh> --profiles stock-wave32@32,stock-llvm@32  # untimed MB-036 extra-add control
tcc microbench mechanisms --session <id> --mode fp16-chain-fault --label <fresh> --profiles stock-wave32@32,stock-llvm@32  # untimed MB-037 extra-add control
tcc microbench mechanisms --session <id> --mode fma-chain-fault --label <fresh> --profiles stock-wave32@32,stock-llvm@32  # untimed MB-039 extra-FMA control
```

## Known problems, costs, and things I would flag

1. ~~`bin/tcc-launch.sh` is gitignored.~~ **Fixed 2026-09-02**: `.gitignore` now
   excludes `bin/*` and re-includes the wrapper, so the half of the
   armed-profile contract that runs inside pressure-vessel is versioned with the
   half that does not. `.claude/skills/` and `data/results/` were un-ignored in
   the same change, for the same reason.
2. **CPU regression coverage is scoped.** Hash parsing/reloads, effective recorded environments, ISA denominators, canary pairing and shared rules are checked. See [tests](../tests/CONTEXT.md); Vulkan output validation is GPU-qualified only for the BK-001 specimen, and timing is not. `microbench/fp32_vopd/` adds 90 of its own CPU regressions and is output-qualified on the device (MB-001, 2026-09-09); its timing stage is blocked on the clock grant and no duration exists.
4. **Three Vulkan compute runners now exist by design.** `shaderlab/harness/canary_runner.cpp`, `src/microbench/fp32_vopd/runner.cpp` and `src/microbench/mechanisms/runner.cpp` (2026-10-25, adds `--subgroup-size`) are near-copies, and fixes do not propagate between them. See [microbench/CONTEXT.md](microbench/CONTEXT.md) for why duplication was chosen over a shared runner.
3. **`--help` is honest now, but the planned surface lives only in prose.**
   Deleting the stub parsers removed the lie that `tcc` could do six things it
   could not; the cost is that the intended command surface is now discoverable
   only by reading `docs/`. That was the trade, and it is the right one, but it
   is a trade.

## September 8 review

Shared rules and research skills now resolve through [`.rules/README.md`](../.rules/README.md). The [findings review](../docs/findings/review-2026-09-08/FINDINGS.md) distinguishes integrated parser/provenance/helper repairs from the C++ canary, which the later [BK-002 increment](../docs/findings/rdna3-behavior/INCREMENTS.md) qualified for outputs but not for timing.
