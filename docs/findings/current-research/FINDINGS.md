# P1 — reviewed wave-policy and VOPD findings

**2026-09-08 correction: static findings accepted with corrected totals; runtime conclusion withdrawn.** Original increments are historical completed work, not a validated answer to the timing question. [Independent review](../review-2026-09-08/FINDINGS.md) · [machine-readable evidence](../review-2026-09-08/evidence.json).

## Static evidence

Input: Sol Cesto E2.2 [manifest](../../../data/results/E2.2/20260908-023034/manifest.json), raw CSVs under `data/sessions/solcesto/20260907-233034_solcesto_experiment-e2-2/stats/`.
A = stock; B = wave32 preference; C = B with `nosched-vopd`.

All three raw tables contain 410 executables: 203 vertex, 203 fragment and four compute, belonging to 207 pipelines. Their raw input identities join without duplicates. This is 410/410 **emitted-executable** coverage; the replay requested 1,818 graphics and nine compute pipelines, many of which were not emitted. It is not complete corpus coverage.

| Raw statistic (sum over emitted executables) | A | B | C |
|---|---:|---:|---:|
| VOPD | 0 | 3,513 | 0 |
| VALU | 26,590 | 22,844 | 26,357 |
| Instructions | 46,375 | 42,699 | 45,693 |
| VGPRs | 11,940 | 14,544 | 14,544 |
| Code size, bytes | 271,776 | 269,488 | 268,116 |
| Modeled latency | 253,940 | 252,646 | 248,964 |
| Modeled inverse throughput | 26,470 | 38,733 | 43,992 |

Sums reproduce report arithmetic; VGPR/model sums are not simultaneously allocated resources or game-runtime estimates. Definitions: [metrics](../../../.rules/METRICS.md).

A reports wave64 throughout, B/C wave32 throughout. B has VOPD in 328/410 executables (155 vertex, 169 fragment, four compute). `VALU(C)−VALU(B)=VOPD(B)` holds in all 410. B/C VGPRs are identical. B−A VGPR demand rises by 12 in 217 executables: +2,604 total, +6.3512 averaged over all 410, **+12 averaged over affected executables**. Physical-wave capacity remains 16→16 in 408 and increases 12→16 in two.

B versus C has 2,994 fewer instructions but 1,372 more code bytes and 3,682 more modeled latency units. Its modeled inverse-throughput sum is 5,259 lower. These are different statistics; no ISA attribution of the differences to padding, delay hints or bank pressure was established. The review found no preregistered ≥50% VOPD threshold in the run manifest; do not add one retrospectively.

The old tidy table corrupted one input hash into `inf` in two rows. Use the raw string-preserving reproduction for this table; equal row counts and successful joins did not detect that corruption. The parser/reload owners are now repaired; historical CSVs remain unchanged for reproducibility.

## Historical timing: arithmetic only

| Contrast | Work budget | Median treatment/control | Recorded 95% bootstrap interval |
|---|---|---:|---|
| B/C | 4,096 × 100 | 1.086420 | [1.083077, 1.089368] |
| B/C | 8,192 × 200 | 1.102151 | [1.098566, 1.110714] |
| B/A | 4,096 × 100 | 1.060241 | [1.057067, 1.063253] |
| B/A | 8,192 × 200 | 1.067826 | [1.064348, 1.071556] |

The four ratios reproduce from retained outputs in `data/sessions/canary/20260907-234013_canary_p1-004-timing/`. They are **not validated regression estimates**. A/A overwrote both executions under the same key/path and divided the second by itself. Its exact 1.0 interval is invalid. The six overwritten files leave 86 distinct artifacts from 92 process calls, with 860 retained timed dispatches and 86 final oracle checks.

Clocks were automatic; order balance does not satisfy the required clock control. The lock was per child, not the full timing interval. No call recorded `ACO_DEBUG`; the report's GLSL, SPIR-V, C++ and binary hashes differ from reviewed files. The oracle is tolerance-based, not bit-exact. Device `subgroup_size` is not the pipeline's wave size. These failures invalidate causal interpretation before confidence intervals matter.

## Tool and qualification decision

The Python driver's slot collision, overwriting and sample validation are repaired and CPU-tested. The Vulkan runner remains a prototype: its API/error paths, synchronization, timeout/device selection, actual wave/VOPD effect control and deliberately failing oracle controls are not qualified. There is no integrated `tcc bench canary` or `tcc report` command.

The earlier canary variants emitted zero, two and one VOPD instructions in separate recorded compilations. A positive control from one variant does not certify the timed shader. Production candidates lacked independently reconstructible inputs/oracles; retain this selection limitation without claiming no production shader could ever be tested.

**Gate assessment:** historical timing identity incomplete; A/A failed; artifact retention incomplete; clock/correctness instrument qualification failed; causal interpretation unsupported. Static emitted-code comparisons remain usable within the raw population and pinned compiler. No hypothesis about universal acceleration, bank contention or hardware defect was falsified by this timing run.

**Next bounded result:** one qualified canary A/A calibration and documented A/B/C final-ISA effect check, after the runner's safety/correctness gaps are addressed. Only then reopen B/C timing. See [current research](../../currentResearch.md).

## Correction appended 2026-09-08 (after BK-002)

The tool statement above ("no integrated `tcc bench canary`", "the Vulkan runner remains a prototype") described the state at review time. Later the same day, [BK-002](../rdna3-behavior/INCREMENTS.md#bk-002--instrument-qualification) integrated `tcc bench canary` and `core/gpuclock.py` and qualified the rewritten runner for exact outputs, deliberate-failure controls, actual wave size and the B/C VOPD effect on the BK-001 specimen. Clock control was refused (gate 4 unmet), so the timing conclusions of this record are unchanged: no qualified duration exists.
