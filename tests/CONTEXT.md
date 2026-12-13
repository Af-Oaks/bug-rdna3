# Tests — CPU regression checks

The MB-046 NIR audit fixtures accept the intended lane mapping and reject a
wrong neighbor address, a missing barrier and a load disconnected from output.
They validate the audit logic, not final machine-code behavior.
MB-047 census fixtures reject missing FMA slots and ambiguous backward edges;
they do not prove a machine-code branch's full control-flow semantics.
The MB-039 register-map fixture rejects broken aliases, changed constants and
unsupported register ranges; it does not validate block boundary values.
The MB-039 bracket census fixture checks missing counter reads and reports an
in-bracket realtime read; its counts do not prove register dependencies.
The CLOCK=4 trace fixture rejects unrelated threshold values and missing FMAs;
the text pattern does not model execution masks or all control-flow paths.
The CLOCK=4 precheck fixture rejects a missing accumulator or mask dependency;
the restricted instruction model is not a GPU control-flow proof.
The `test_mb039_bracket67.py` fixture separates VGPR and SGPR loop renames and
checks `CLOCK=6` (`r0 < c0 < loop < c1 < r1`) and `CLOCK=7` (`r0 < loop < c0 < c1 < r1`)
explicit-exit `s_cbranch_execz` bracket ordering and post-`c1` stores.

The suite protects data identity, intervention environment isolation, paired timing arithmetic and rule routing. It does not qualify a GPU instrument. Shared testing/validity requirements live in [`.rules/`](../.rules/README.md).

Clock-control proof tests use temporary lease files, so they do not contend
with a real GPU run for the production device lease.

| Coverage | Failure it detects |
|---|---|
| Profile environment and recorded child environment | Missing cache controls, ambient RADV leakage and absent ACO provenance |
| Raw statistics and tidy reloads | Hashes parsed as infinity or stripped of leading zeros; column shadowing |
| Pairing legality | Selected instruction-legality mistakes; not a globally feasible allocator |
| Canary helpers | A/A self-comparison, slot/file collisions, invalid or incomplete repetitions, invalid bootstrap inputs, timing without the pinned entry point, timing without or with changed qualification evidence, B/C without an independent A/A calibration, out-of-bound work; with a source-identified build present, the C++ self-test and malformed-SPIR-V rejection |
| ISA denominator | Omitted memory/LDS/export instruction families and compiler IR counted as ISA |
| Shared rules | Line-budget overflow, broken agent aliases, nested archive citations and unknown lint selectors |
| GPU clock control | Wrong or ambiguous device, inert pin (level accepted, sclk unchanged), missing restore on failure, unwritable control as an unrecorded pass, self-contending lease |
| Benchmark environment preflight | A missing write grant read as ready, a grant with no udev rule (works today, silently cannot pin after reboot), a device left pinned by a crashed run, a foreign GPU client treated as harmless, a busy or hot card, an unreadable utilization counter passing silently, a lease check that keeps the lease, and a pin that is accepted but wanders off peak during the dwell |
| Proposal tool | Mis-ordered revisions, overwrite of an existing revision, unresolved `??`/undefined references reported as a good build |
| Result usage review (2026-10-05 definition) | A failed bite/null/join/sweep gate accepted by friendly feedback, a negative withdrawn without a reason or a named entry, feedback rewriting earlier lines, old-schema manifests failing to load, a definition identity that omits an arm's profile |
| Session ids | Two sessions created in the same second sharing a directory, so the second silently overwrites the first's recorded steps |
| Stats replayer | A stats replay falling back to the stock replayer that drops descriptor-buffer pipelines, a patched binary that no longer matches its build record, a missing patched replayer reported without the build command, the D24 remap switched on for a binary built without patch 0006 |
| Replay coverage | Hash-only whitelist entries or the `Total size` trailer counted as replayable pipelines, coverage computed on rows instead of distinct pipelines, a below-floor title passing, provenance looked up under the sweep's `corpus` session name or missed on a padded hash, ray-tracing executables of one stage discarded as duplicates |
| Device eligibility (fozgraph) | A linked pipeline kept eligible without its library or with a hash-only one, a D24 library not blocking the pipelines that link it, a render pass judged without the device's formats, a self-referencing chain hanging the walk, a stale eligibility cache reused for another device, a missing RADV device read as "nothing unsupported", an NV-only shader module not blocking its pipelines and the ones linking them, an unjudged capability treated as blocking, a varint SPIR-V capability section misread, a remapped D24 pipeline left ineligible or unflagged, a subset that drops a dependency or rewrites an entry; the gate dividing by raw payload or letting ineligible hits lift eligible coverage |
| Cache provenance | Steam's download inside `steamapprun_*/` called run-recorded, a top-level `steamapp_pipeline_cache.foz` called precache, an archived flat name changing a file's class, a reindex that re-merges or touches the merged database, a reindex over changed sources; a post-hoc coverage report that edits the manifest |
| Resumable runs | A resumed run replaying finished titles, duplicating observation rows, merging a killed replay's fragments, resuming across a different replayer/Mesa/session or a finished run or unfinished gates, a crash inside an append left in the data |
| D24 remap proof | A remap check that passes with a differing statistic, with a D24 member compiled while the remap is off, or with a D24 member missing |
| Run progress | Pipelines double-counted across children or counted from non-pipeline entries, a fragment being written crashing the count, compile time summed per executable instead of per pipeline, idle cores or dispatch waste not flagged |
| Iteration sets | A cover that merges executables sharing a code hash across stages, a water-fill cap that over- or under-spends, a non-deterministic sample, a whitelist missing a parent or carrying payloads, a stale set used for a rebuilt corpus, iteration mode running without a set, replay argv not reflecting mode/whitelist/module cache |
| Instruction mix | Shares that are means of ratios instead of ratios of sums, the two weightings mixed up, f32 VALU confused with integer/transcendental/conversion/move work, encoding suffixes defeating the classifier, a RADV asm dump split at the wrong shader boundary |
| Shader structure | A forward branch counted as a loop, an exec read counted as an exec write, the load-to-use window running past the first vmcnt wait, a title whose shaders never hit a counter missing that column |
| Run lifecycle | A one-title re-run displacing a full census, a non-identical run collapsed as a duplicate, a dry run that changes files, a session shared with a kept run being reduced, bulk removed before a verified archive exists, an archive overwritten, the disk guard not stopping a run below the floor |
| Drive backup | A small file left out of every bundle or in two, a big file bundled instead of mirrored, one new run directory re-bundling its neighbours, an unchanged unit rebuilt, a bundle of a deleted directory kept, staging allowed below the 20 GB floor, the GPU lease missed or taken while checked, `.git`/`.venv`/`build` reaching the mirror |
| GPU telemetry (`core/gputelemetry.py`) | A gpu_metrics table of another version misread at v1.3 offsets, firmware-unset fields read as values, a ramping clock averaged instead of weighted by time held, a window with no sample reported as measured |
| Review labels (uplift dissection) | A Phoronix card paired with another card's value, a "fewer is better" chart flipping the ratio, the RX 6800 confused with the RX 6800 XT, a ComputerBase chart without the RX 7800 XT or an RDNA2 card emitted as a label, a GameGPU upscaled entry (`+ FSR`) paired as if native |
| Sweep aggregation | The incremental numpy summary or the per-game join disagreeing with the full-frame `group_summary` / join they replaced |
| Chart payload | Integral metrics emitted as floats, a missing text cell reaching the page as invalid JSON `NaN` |

Run `rtk proxy ./build/venv/bin/python -m pytest -q tests docs/findings/delay-hints/test_delay_decoder.py` for the package and standalone decoder regressions. Profile tests intentionally read shipped TOMLs; other tests use fixtures and temporary outputs. The provenance test launches only a CPU Python child. Decoder tests also read a saved assembly fixture; there is no GPU or corpus replay.

The C++ canary's exact oracle, Vulkan error handling, synchronization and actual pipeline intervention were qualified on the device in BK-002 (`docs/findings/rdna3-behavior/INCREMENTS.md`), and the independent `fp32_vopd` instrument in MB-001; clock control and timing resolution were not. A passing Python suite never licenses a timing claim, historical or new.

`test_gpuenv.py` reuses `test_gpuclock.py`'s fake-sysfs builder by plain module import (`tests/` has no `__init__.py`, so pytest puts the directory on `sys.path`). That reuse is deliberate: two fake cards drifting apart would hide a real device-discovery bug. Its gate thresholds and desktop-baseline process list are documented judgments, so a test that only asserted "the preflight passes here" would be worthless -- the tests that matter are the ones proving each gate can fail.

| `test_capture.py` | The RGP overlay uses the container-safe driver and clears a stale trigger; the GFXR overlay starts on F10 and disables vkd3d descriptor buffers; `stock` profiles get the perf ICD and `custom` is refused; marks outside the window and malformed lines are skipped; screenshot comparison reports identity and the share of changed pixels; the mark script creates the trigger and ignores an expired armed profile; the combo overlay records frames with an RGP burst inside them; links pair RGP files with requests and the recording start (replay frames 41..161, offset -2), and a second press starts a second burst; the default mark creates both triggers; replays default to the capture driver configuration (perf ICD for stock, RGP tracer armed, no capture requested); the wrapper check reads each account's launch options; `bench run` preflight refuses a missing wrapper and an excluded anti-cheat title; capture policies parse; games status counts scenes and only clean replays |
| `test_gpuguard.py` | A restricted dmesg falls back to the journal and still sees a gfx ring reset; an unreadable kernel log is unknown (None), never clean |
| `test_mb040_dataflow_audit.py` | The static exp-use trace counts one VOPD encoding as one vector instruction, records an intervening wait, and rejects an overwritten exp destination |

## Instruction inventory pipeline regressions (2026-11-09)

`test_compiled_instruction_inventory.py` checks hash-bound batch ingestion, leading
zeroes, percentages, repeated/overlapping selections, epoch replacement, retained
evidence tampering and marked-only cleanup. `test_foz_instruction_worker.py` checks
bounded resume, complete eligible denominators, failed/missing/reset/disk refusal,
preserved attempts and the automatic corpus-build trigger. Replay tests cover
separate snapshots and the `drawtime --isa` hook. A CPU child-process provenance
test verifies explicit temporary logs leave normal session logs untouched.

## Known problems, costs, and things I would flag

These fixtures do not certify full-corpus coverage. Actual validation is recorded
separately: SOTTR one pipeline/two bodies and a no-compilation repeat, plus offline
AC6 processing of retained 203-pipeline/391-listing scene data. The CPU baseline's
cost-model test still fails because historical static ISA fixtures are missing.
