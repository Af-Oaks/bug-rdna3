# Tests — CPU regression checks

The suite protects data identity, intervention environment isolation, paired timing arithmetic and rule routing. It does not qualify a GPU instrument. Shared testing/validity requirements live in [`.rules/`](../.rules/README.md).

| Coverage | Failure it detects |
|---|---|
| Profile environment and recorded child environment | Missing cache controls, ambient RADV leakage and absent ACO provenance |
| Raw statistics and tidy reloads | Hashes parsed as infinity or stripped of leading zeros; column shadowing |
| Pairing legality | Selected instruction-legality mistakes; not a globally feasible allocator |
| Canary helpers | A/A self-comparison, slot/file collisions, invalid or incomplete repetitions, invalid bootstrap inputs |
| ISA denominator | Omitted memory/LDS/export instruction families and compiler IR counted as ISA |
| Shared rules | Line-budget overflow, broken agent aliases, nested archive citations and unknown lint selectors |
| GPU clock control | Wrong or ambiguous device, inert pin (level accepted, sclk unchanged), missing restore on failure, unwritable control as an unrecorded pass, self-contending lease |
| Proposal tool | Mis-ordered revisions, overwrite of an existing revision, unresolved `??`/undefined references reported as a good build |

Run `rtk proxy ./build/venv/bin/python -m pytest -q tests docs/findings/delay-hints/test_delay_decoder.py` for the package and standalone decoder regressions. Profile tests intentionally read shipped TOMLs; other tests use fixtures and temporary outputs. The provenance test launches only a CPU Python child. Decoder tests also read a saved assembly fixture; there is no GPU or corpus replay.

The C++ canary's numerical oracle, Vulkan error handling, synchronization, clock control and actual pipeline intervention require separate qualification. A passing Python suite never licenses its historical timing claims.
