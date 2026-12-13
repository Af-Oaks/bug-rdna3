# `src/microbench/` — one folder per mechanism, deliberately not a library

The separately owned mechanisms and pattern-attack ISA parsers now expand
RADV repeat annotations before hashing and counting. Historical records retain
their original digests and are not retroactively requalified. The mechanisms and
FMA-operand owners now independently require REALTIME start completion before
cycle starts; their old path approvals need fresh evidence.

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change under `src/microbench/` updates this file in
> the same change. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this package exists, and why it is not shared code

Every earlier benchmark in this repository grew by extension: one runner learned
a second mode, then a third, and by the end a change made for one question could
silently alter a number belonging to another. `src/benchmark/canary.py` is the
survivor of that shape, and it is fine — but it is the historical owner of the
BK-001 specimen and nothing else should be bolted onto it.

A microbenchmark here answers **one** question about the machine. It owns its own
shader, its own oracle, its own Vulkan runner, its own gates and its own
artifacts. The rule is uncomfortable on purpose:

**No sibling imports. No common microbenchmark library. No symlinks. No
automatic propagation of fixes.**

Copying reviewed code into a new folder is the approved way to start one. After
the copy, each folder owns its implementation *and its qualification*. If a bug
is found in one runner, fixing it in the other is a separate, reviewed decision —
because "we fixed it everywhere" is exactly how a shared change invalidates a
qualification that nobody re-ran.

What duplication buys: a benchmark's edits cannot reach another benchmark's
numbers. What it does **not** buy: isolation from the driver, the GPU, the
kernel or the machine. Those are shared whether we like it or not, which is why
each folder records the operational hashes too.

## What is shared, and why that is not a contradiction

The repository's operational services stay single-owner and are called, not
copied:

- `core.provenance.run_recorded` — every measurable subprocess, with its
  environment snapshot and logs.
- `core.config.profile_env` — the one place a Vulkan environment is computed.
- `core.gpuclock` — the device lease, and clock pin/verify/restore.
- `core.gpuguard` — GPU reset detection around untrusted work.
- `core.session` — where artifacts and steps are recorded.

None of these contain a shader, an oracle, or a decision rule. They are the
machinery that makes a measurement recorded rather than typed. A change to any
of them can still invalidate a qualification, so each benchmark hashes them into
its own identity record and refuses to time against a qualification taken under
different orchestration.

## What is here

| folder | question it answers | read |
|---|---|---|
| `fma_operand/` | MB-065: isolated FMA scalar/vector source comparison; CPU and simulated static work only, no GPU qualification | [fma_operand/CONTEXT.md](fma_operand/CONTEXT.md) |
| `fp32_vopd/` | With identical useful additions and verified wave32, what does VOPD scheduling change in the emitted code, and can a qualified instrument resolve the B/C dispatch-time ratio? Output-qualified 2026-09-09; timing blocked | [fp32_vopd/CONTEXT.md](fp32_vopd/CONTEXT.md) |
| `mechanisms/` | Controlled ladders for occupancy, arithmetic, control flow, memory and other mechanisms, including MB-027–033 memory layouts, MB-034/035 integer chains, MB-036 FP32 chains, MB-037 FP16 chains and MB-038/039 FP32 FMA chains. `work_loop_gate` is enforced before validation/timing; MB-034 and MB-038 fail it on serial folding, while MB-035/036/037/039 pass. Timing remains blocked. | [mechanisms/CONTEXT.md](mechanisms/CONTEXT.md) |
| `pattern_attack/` | MB-021: descriptive Elden Ring/SOTTR/Cyberpunk pattern freeze, 32 generated kernels, final-ISA `min_signature` and independent exact-output validation in wave32/wave64. Register-capacity ladder is static only; cost waits for E7 and A/A. It owns a copied runner and oracle | [pattern_attack/CONTEXT.md](pattern_attack/CONTEXT.md) |
| `vopd_operands/` | MB-022: six fixed-register fixtures, thirteen literal/order/pressure/SGPR/remedy kernels, and an exact-output shared-source bank conflict and bank-nudge remedy matrix (`bank0_blocked` `v0` and `bank1_blocked` `v1` block all 8 loop VOPD pairs past ACO's commutative swap; `bank2_remedy` nudges `step_z` into `v2` and restores all 8 `v_dual_add_f32` loop pairs; `bank1_fault` is rejected on all 65 lanes). Timing remains blocked | [vopd_operands/CONTEXT.md](vopd_operands/CONTEXT.md) |

The active `vopd_operands/` owner (MB-022) is starting with legal pairing
opportunities, operand bank/parity/literal constraints and register pressure.
Older candidate
names (`fp32_dependency`, `vopd_register_operands`, `lds_bank_access`,
`cache_reuse_policy`, `gemm_tiles`) remain in the
[MN-001 findings](../../docs/findings/mental-notes-2026-09-09/FINDINGS.md)
as historical proposals, not mandatory sequence gates.

## Adding one

1. Copy the nearest reviewed folder. Do not import from it.
2. Rewrite its `CONTEXT.md` first: the question, what the result cannot mean,
   and how to run it. If that document is hard to write, the question is not
   bounded yet.
3. Name its tests directory in `pyproject.toml`'s `testpaths`. Adding the folder
   is not enough — pytest will not find nested tests, and regressions that never
   run are worse than absent ones.
4. Add the package to `[tool.setuptools] packages` so a non-editable install
   still contains it.
5. Route it from `cli.py` under `tcc microbench <name>`. The router dispatches;
   it must never hold benchmark logic or call a sibling.

## Known problems, costs, and things I would flag

1. **Duplication is a real cost, and it is being paid deliberately.**
   `fp32_vopd/runner.cpp` is a near-copy of `shaderlab/harness/canary_runner.cpp`.
   A Vulkan usage bug now exists in two places. The alternative was a shared
   runner whose next edit silently re-defines every past measurement, which is
   worse for a thesis but better for a product. This is not a product.
2. **Artifacts live outside this tree.** The findings proposed
   `artifacts/<run-id>/` inside each benchmark folder. The repository lint
   requires every directory under `src/` that holds `.py` or `.json` to carry a
   `CONTEXT.md`, so a program cannot create per-run directories there. Artifacts
   are under `data/microbench/<name>/` instead: same isolation, different root.
   If that lint rule is ever scoped to source directories only, the layout could
   move back.
3. **Nothing enforces the no-sibling-imports rule mechanically.** It is prose
   here and a review obligation in `.rules/PROJECT.md`. A lint rule forbidding
   `from microbench.<other>` imports would be a small, honest addition the day a
   second folder exists.

- `gamecompute/` — recorded game compute pipelines extracted to SPIR-V and line manifests (extraction only; see its CONTEXT.md).
