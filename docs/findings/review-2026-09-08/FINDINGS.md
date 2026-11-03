# Review of the three research investigations

Reviewed 2026-09-08. **Keep the static characterization and source diagnoses; withdraw the validated timing/regression claim.** No new GPU or corpus replay was run. This review closes an audit, not the thesis's runtime question.

## Decisions

| Investigation | Supported result | Decision and remaining limit |
|---|---|---|
| P1: wave policy / VOPD | 410 emitted executable identities join across A/B/C; B contains 3,513 VOPD instructions in 328 executables; C removes them | Accept the corrected static table. This is emitted-population coverage, not complete replay of all requested pipelines |
| P1: compute timing | Four historical B/C and B/A ratios can be recomputed | Withdraw the validated null, regression and register-port causal explanation. Instrument qualification failed |
| P2: delay hints | Pinned ACO source explains hint construction and combination; 102,823 hint encodings are present in the inspected material | Accept source facts and descriptive counts with separate live-executable/archive-record denominators. No measured stall cost or cache saving |
| P3: LLVM coverage | Raw ACO 410 / LLVM 110; 300 missing executables correspond to 150 graphics pipelines | Accept the coverage restriction and source-supported filter diagnosis. Full-corpus backend ranking remains invalid |

These findings serve proposal objectives through ARM1's production-code characterization and ARM2's controlled mechanism tests. They do not establish a general RDNA3 hardware defect or explain a generational FPS gap. See [premise](../../PREMISE.md), [ARM1](../../ARM1_CORPUS.md) and [ARM2](../../ARM2_COMPILER.md).

## What failed and why

P1's A/A driver keyed both executions by the same profile name. The second execution replaced the first in memory and on disk; the reported ratio divided the retained result by itself. Six exact ratios of 1 are a software artifact. There were **92 recorded process calls, 86 distinct retained JSON outputs, 860 retained timed dispatch repetitions, and 86 retained final oracle readbacks**. These units cannot be interchanged.

The timing used automatic clocks despite the timing rule requiring controlled clocks. Alternating order does not replace that requirement. The lock covered individual child calls, not the full measurement interval. `ACO_DEBUG` was absent from all 92 recorded command environments, so the archived provenance does not establish the intended C intervention. The report's four GLSL/SPIR-V/C++/binary hashes do not match the files reviewed. These defects prevent a validated runtime or causal conclusion even though the four treatment-ratio calculations reproduce.

The canary oracle uses a numerical tolerance, not bit-exact comparison, and checks the final output once per process. Its JSON subgroup property is a device default, not evidence of the compiled pipeline's wave size. Earlier canary variants had different VOPD counts; their positive controls cannot be silently transferred to the timed variant. See [corrected P1](../current-research/FINDINGS.md).

P2's mnemonic filter omitted instruction families such as image/global/flat/LDS/export. The corrected encoded-instruction denominator is **1,286,298**, versus the reported 1,247,775. Five live files contain five final programs; 60 archive records contain 780 encoded program endings, selected partly for high counts and mixed with compiler IR. They are not 65 independent randomly sampled shaders. The old CSV also lacks the claimed per-file SHA-256 column. See [corrected P2](../delay-hints/FINDINGS.md).

P3 correctly identified limited LLVM coverage, but equal raw/tidy row counts did not prove identity preservation: `83430875235e9742` became `inf` in two executable rows. All arms can suffer the same corruption and still join. Also, 1,818−256=1,562 whereas 140+1,425=1,565; those log counters cannot be presented as a disjoint partition. Of 150 missing pipelines, 118 match explicit filter messages; the remaining 32 match the count of invalid-create-info messages. That residual arithmetic alone does not prove each pipeline's cause. See [corrected P3](../llvm-coverage/FINDINGS.md).

## Tools: retain, repair, or defer

| Tool | Review and action |
|---|---|
| Shared CSV parser and consumers | Repaired string identity handling, including scientific-notation-looking and leading-zero hashes, through raw loading and tidy reloads in analysis/experiment consumers |
| Recorded environment | Added `ACO_` to provenance and prevented ambient driver controls from leaking into an explicitly supplied profile environment |
| Python canary driver | Repaired A/A slot identity and filenames; rejects overwrite, invalid timing samples and incomplete repetitions. CPU regression tests exercise the failures |
| Vulkan canary runner | Retain as a prototype, not a qualified instrument. Requires checked Vulkan errors, bounded execution/device selection, timestamp support checks, host readback synchronization review, oracle tamper controls, and integrated clock/lease/provenance handling |
| Delay decoder and sample analyzer | Repaired encoded instruction coverage and strict single-final-assembly input; require valid delay opcodes. Analyzer now reports only the five explicit live files with hashes and refuses replacement output |
| P2 proposed ISA patch | Rejected for integration: added fields were not populated and decoding was not connected to output. The narrower instruction-denominator repair is integrated instead |
| P3 denominator script | Useful one-run diagnostic, not a general coverage auditor: it contains fixed counts and inferred causes. Do not promote its classifications to measured per-pipeline causes |
| P3 hash patch | Correct direction but incomplete alone; the integrated fix also covers downstream CSV reloads and all-digit identifiers |

The original four canary tests did not validate the C++ oracle or GPU behavior. A passing Python suite cannot certify those properties. The C++ binary and shader assets were preserved without rebuilding, so this review does not create a new executable identity.

## Rules and metrics alignment

The canonical rules now live in [`.rules/`](../../../.rules/README.md), with one shared source for repository agents and eight research skills. All files under that folder together must stay at or below 1,500 lines; the checker enforces the budget and entry-point resolution. Root instructions route there. Research questions/results remain in `docs/`; state remains in `ONGOING.md` and per-plan logs.

Five validity gates retain stable meanings: identity, intervention/null, coverage, correct controlled timing, and interpretation. The former run manifest's six execution steps were not six scientific gates. A completed written increment may report failed gates; completion does not mean its scientific hypothesis was answered. M3 now explicitly distinguishes batch averages from canary dispatch timestamps; process calls, retained artifacts and readbacks are separate counts.

## Evidence and verification

[Offline reproduction](reproduce.py) reads raw CSVs, retained timing outputs, source/binary identities and saved assembly. [evidence.json](evidence.json) records the derived counts and SHA-256 identities of 107 inputs. Its recorded execution is in [the review session](../../../data/sessions/research-review/20260908-083151_research-review_agent-findings-2026-09-08/session.json). The script is CPU-only; its archive read checks what the superseded report claimed, not scientific support for a result.

Primary source checks used the local Mesa tree at `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` (`26.1.0-devel`), the supplied AMD manual, and the official [Vulkan subgroup properties](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceSubgroupProperties.html), [Vulkan synchronization examples](https://docs.vulkan.org/guide/latest/synchronization_examples.html), and [AMDGPU power controls](https://docs.kernel.org/gpu/amdgpu/thermal.html). They support API/source semantics, not the withdrawn performance explanation. Manual cover date is August 15, 2023; a filename containing February is not its publication date.

Original documents, rules, tools and relevant artifacts were preserved with hashes in the [preservation manifest](../../attic/2026-09-08/research-review/preservation-manifest.json). This is archive navigation for review history, not a scientific citation. Historical increment logs remain closed and carry explicit correction entries. Final checks are recorded in [validation.json](validation.json).

**Confidence:** high in the reproduced static counts and identified software/control failures; moderate in source-supported replay-cause attribution; unresolved for any runtime effect or physical explanation. Next: qualify one canary through A/A and effect controls before collecting another B/C timing result.

## Second review — independent re-verification (Claude, 2026-09-08)

Method: re-ran [reproduce.py](reproduce.py) (output byte-identical to the committed [evidence.json](evidence.json)); recomputed the P3 residual and the archive population directly; read the cited Mesa lines, `canary_runner.cpp`, `provenance.py`, `stats.py` and the new tests; hash-verified both preservation manifests; ran the CPU suites, repository lint and a link check. Results are in [validation.json](validation.json). No GPU run.

**Status key:** ACCEPTED = reproduced or read at source here · PROVISIONAL = consistent but not independently established · REJECTED = withdrawn; do not cite.

| # | Claim | Status | Independent check |
|---|---|---|---|
| 1 | P1: 410 executables in each of A/B/C, 410 joined, no duplicate keys | ACCEPTED | reproduce.py; runner `join_report` 410/410 |
| 2 | P1: B emits 3,513 VOPD in 328 executables (155 v / 169 f / 4 c); A and C emit 0 | ACCEPTED | raw sums = runner `summary.vopd.csv` |
| 3 | P1: `VALU(C)−VALU(B)=VOPD(B)` in 410/410; B/C VGPRs identical; B−A +2,604 VGPRs over 217 executables (+12 each) | ACCEPTED | evidence `identity_holds`, `vgpr_*` |
| 4 | P1: totals table (VALU, instructions, code size, model latency/throughput) | ACCEPTED | every runner summary matches the raw sum |
| 5 | P1: 410/410 is emitted coverage; the archive holds 1,818 graphics + 9 compute | ACCEPTED, provenance corrected | `fossilize-list corpus.foz` tags 6/7 = 1,818/9. The E2.2 logs never print those totals; the number is the archive's, not "the replay's" |
| 6 | **New:** stock replays play back 211 graphics + 4 compute (identical in E2.2 and E2.6) but only 203 graphics pipelines carry stats rows | PROVISIONAL | 8 played-back pipelines produced no executable statistics; cause not established. Link-only/library pipelines are a hypothesis consistent with P3, unverified |
| 7 | P1: tidy CSV turned `83430875235e9742` into `inf` in 2 rows | ACCEPTED | evidence; regression test covers this value, leading zeros and `…e1` |
| 8 | P1: no preregistered ≥50 % VOPD threshold | ACCEPTED | run manifest acceptance text contains none and disclaims 80 % |
| 9 | P1 timing: the four B/C, B/A ratios reproduce | ACCEPTED as arithmetic only | recomputed to 6 decimals |
| 10 | P1 timing: A/A divided an overwritten value by itself | ACCEPTED | 6 output paths written twice, `same_profile_key=true`, ratio exactly 1.0; driver fix has a test for this exact failure |
| 11 | P1 timing: 92 process calls / 86 artifacts / 860 dispatches / 86 oracle checks; `ACO_DEBUG` in 0/92 env snapshots; report hashes ≠ files | ACCEPTED | evidence; `provenance.py` now snapshots `ACO_` and strips ambient driver vars (read) |
| 12 | P1 timing: clocks automatic, lease per child | ACCEPTED | no clock controller exists anywhere in `src/`, `bin/`, `config/` |
| 13 | P1 timing: validated null / regression / register-port explanation | REJECTED | agree with withdrawal; instrument gates 1, 2 and 4 failed |
| 14 | Canary runner is an unqualified prototype | ACCEPTED | read: `vkQueueSubmit`/`vkQueueWaitIdle`/`vkGetQueryPoolResults` results unchecked (ll. 364–393); abs/rel tolerance oracle checked once after all repetitions; subgroup size from device properties; no `timestampValidBits` check |
| 15 | P2: pinned Mesa is 26.1.0-devel | ACCEPTED | `lib/mesa/VERSION` |
| 16 | P2: trans-use hazard is gated `gfx_level < GFX11_5` with ≤1 trans / ≤5 VALU distance | ACCEPTED | `aco_insert_NOPs.cpp:1462–1475` emits `s_waitcnt_depctr 0x0fff` |
| 17 | P2: corrected denominator 1,286,298 encoded lines / 102,823 hints / 785 program ends; original undercounted by 38,523 | ACCEPTED | evidence cohorts; original CSV has no hash column |
| 18 | P2: "65 independent randomly sampled shaders" | REJECTED | 5 live executables + 60 mixed archive records with 780 program ends, top-N selected |
| 19 | P2: measured stall cost, cache saving, ready-to-apply optimization | REJECTED | never measured; no runtime instrument qualified |
| 20 | P2: proposed ISA patch not integrable as written | PROVISIONAL | decision taken from the first review; patch content not re-inspected here |
| 21 | P3: ACO 410 / LLVM 110 / joined 26.83 %; 300 missing = 150 pipelines (150 v + 150 f) | ACCEPTED | reproduced twice (also 2026-09-07) |
| 22 | P3: 118 of 150 match filter messages; the remaining 32 equal the invalid-create-info count | ACCEPTED, count coincidence only | not per-identity evidence |
| 23 | **New:** the LLVM log lists 171 unsupported ids: 118 in the ACO set, 0 in the LLVM set, 53 in neither; stock ACO itself logs 45 | ACCEPTED | the LLVM-specific confound acts inside the emitted population; the 53 never emitted under either backend |
| 24 | P3: pipeline-library support is gated on `!use_llvm` | ACCEPTED | `radv_physical_device.c:679, 785` |
| 25 | P3: 1,818−256 ≠ 140+1,425; log counters are not a disjoint partition | ACCEPTED | arithmetic |
| 26 | P3: denominator script is a one-run aid, not a general auditor | ACCEPTED | hardcodes 150/256/224/53/171/32/203 in its report strings |
| 27 | Tools: hash-preserving parser and reloads; canary driver slot identity/overwrite/rep-count guards; delay decoder coverage; provenance capture | ACCEPTED | diffs read; 30 repository tests + 12 findings-tool tests pass |
| 28 | Rules: `.rules/` is the single owner, entry points route there, skills are symlinks | ACCEPTED | 16 alias directories resolve to `.rules/skills/`; budget 560/1,500 |
| 29 | First review: "final checks recorded in validation.json"; "tests and lint pass" | REJECTED at handoff, corrected | the file did not exist and lint failed (`CLAUDE.md` did not route to `.rules/README.md`) |
| 30 | First review: originals preserved with hashes | ACCEPTED for the 79 manifest entries; REJECTED for the proposal history, corrected | 19 PRE_PROJETO files were moved to gitignored `docs/faculdade/preprojeto/` with no manifest entry; all 19 hash-verified intact and now recorded in the 2026-09-07 manifest |

Rule alignment: every reviewed failure has a corresponding requirement in `.rules/METHODOLOGY.md` (gate 1 `ACO_DEBUG`, gate 2 distinct A/A slots, key-string preservation, instruction-family denominators, archive-record separation, clock/lease/oracle prerequisites). Two edits were made to the rules for cohesion, not content: `.rules/METRICS.md` lost a result statement from its header and a section that restated METHODOLOGY. The non-deterministic parts of two skills became code with CPU tests: `src/core/gpuclock.py` (device discovery by vendor id, run-wide lease, pin/verify/restore with recorded steps; `tcc bench canary`, `tcc gpu clock status|check|setup`) and `scripts/preprojeto.py` (revision discovery, allocation, fixed-flag build, artifact validation, hash record). The skills now only name those owners. On this machine `tcc gpu clock status` reports the control file unwritable, so gate 4 is recorded as unmet until the printed one-time grant is applied with approval; nothing was run on the GPU.

**Confidence:** high in rows marked ACCEPTED; the timing question remains unanswered, as the first review concluded. Next action is unchanged: qualify one canary under the shared lease and controlled clocks before any further B/C result.

## Correction appended 2026-09-08 (after BK-002)

Rows 14 and 27 and the tool table described the canary as an unqualified prototype at review time. The later [BK-002 increment](../rdna3-behavior/INCREMENTS.md#bk-002--instrument-qualification) replaced the runner (checked results, bounded fence, vendor/device selection, `timestampValidBits` check, per-dispatch exact oracle, tamper controls) and qualified it for outputs and the compiler-effect control on the device; `BK-002-AUDIT.json` rechecks the retained bytes. The timing verdict is unchanged: clock control remains unmet and no A/A calibration exists.
