# `mechanisms/` — controlled microbenchmark ladders

Current correction (2026-11-10): CLOCK=8 completes REALTIME starts before the
cycle pairs. Raw readers now retain equal empty endpoints as unresolved
quantized data, while rejecting reversed/poisoned fields. Timing analysis needs
both an independent frequency interval and a resolution bound; it carries d±q
uncertainty through wrap, effective-clock and dispatch-span checks. Frequency
fitting alone leaves q unestablished. The recorded quiet-fit owner now retains
absolute endpoints and derives a GCD upper bound under a frozen uniform-step
counter model, verifying host order, counter epoch and raw provenance. Fresh
quiet battery `mb039e_twin01` completed 10/10 valid runs for both same-dispatch
CLOCK=8 candidates (`MB-039e-s0.twin_low`, `MB-039e-s1.twin_low`), fitting
`REALTIME` to `99.911–99.933 MHz` with `resolution_bound_ticks = 1`,
`empty_overhead_cycles = 8.0`, and `50.55`/`50.16` (`s0`) and `59.05`/`59.05`
(`s1`) counted cycles/pass (`stock@64`/`stock-wave32@32`), while CLOCK=8 adds
`+2.45%` to `+5.05%` dispatch time at `iterations = 4096` (`practical_regression`
against the 2% perturbation gate). Generic `_twin` batteries `p1rem_b13`–`p1rem_b18`
completed all remaining eligible generic twins (`150/164` complete with 10 valid
runs; `14/164` deterministically refused by `bracket_audit_generic` in recorded
`plan.json` files). Earlier paragraphs below describe their recorded dates and
are superseded where this correction applies.

## Clocked twins (2026-11-05, plan MICROBENCH_CORPUS_GFXR_PLAN step 1.2)

- **Kernels.** 48 kernels carry a `TWIN_*` block (every timed kernel except
  `kernel_fma_multiplicand.comp`, which keeps its own CLOCK 0..7 scheme and the `MB-039t-s0/s1`
  ladders). `CLOCK=0` compiles to byte-identical SPIR-V (checked for all 419 ladder variants
  against the previous sources). `CLOCK=1`: realtime and cycle reads before the measured loop,
  end reads after an unfoldable test of the value about to be stored (`TWIN_END`/`TWIN_CHECK4`),
  stamps after the output store. `CLOCK=2` (empty twin): realtime before the loop, the two cycle
  reads back to back after the test (a back-to-back realtime pair does not advance the 100 MHz
  counter, which the runner rejects). Twins need SPIR-V >= 1.3 (`subgroupElect`): every arm of a
  twin unit compiles with `explore.twin_env` (vulkan1.1 unless the ladder asks for more).
- **Runner.** `--clock` works in time mode (stamps poisoned before / saved and checked after each
  repetition, outside the timestamps), and together with `--probe-bytes` (bindings 0/1, 2 = probe
  or heap array, 3 = stamps; without `--clock` the layout is unchanged).
- **Battery.** Every twin-capable `(ladder, case)` also has a unit `<ladder>.<case>_twin`
  (`quiet.units`): slots `profile@N`, `profile@N#clk1`, `profile@N#clk2` per profile (N from a
  plain compile), full subgroups, `bracket_audit_generic` at plan time (refuses the unit on
  failure), and iterations cut so the longest dispatch is <= 2^18 cycles at 2.6 GHz (the 20-bit
  counter's wrap guard is 2^19 per wave).
- **Report.** `clock_twin.twin_report(label)`: per value and profile, paired #clk1/plain ratio,
  per-wave effective clock (2% of the reference), empty-twin overhead, counted cycles per pass
  (passes = iterations / `clock_twin.loop_stride(lad, value)`, read from the kernel's measured loop:
  the ladder `step` is the iteration multiple, not always the stride).
  `phase1_tput01` (MB-062 twins): 43/60 cells qualify; 12 fail only because single dispatches ran
  2.0–2.3% above the 2,275 MHz reference at one-workgroup load (firmware; cycles unaffected), 3
  pure-SALU cells (`s_sub_u32`) fail the paired ratio (the twin perturbs a SALU loop), 2 short
  `v_mul_lo_u32` cells fail both — INCREMENTS.
- **Cache flush per step** (`quiet.flush_caches`, `kernel_flush.comp`, battery `flush_bytes` 256 MiB; user
  decision 2026-11-06): before each quiet step, outside its timed windows and budget clock, one validated
  dispatch reads 512 MiB of a zero-filled VRAM buffer (8x the 64 MB Infinity Cache, 128x the 4 MB L2), so
  no unit starts on what the previous unit or run left in the caches (~0.3 s; result in each step JSON as
  `cache_flush`). Host page cache is not touched (needs root; GPU timestamps do not depend on it).
- **One battery per unit** (`scripts/run_quiet_units.py`, user decision 2026-11-06): each unit runs as its own
  `run_quiet_battery.sh --units <unit> --label <prefix>_<unit>` and reports before the next starts, so a stop
  loses at most one unit; units complete in `--done-labels` are skipped, a partial unit gets a fresh `_aN`
  label (never topped up). `phase1_lat02` was stopped after 63/123 complete units; the other 60 run this way.
- **Run retention** (`retention.py`, user decision 2026-11-05): keeps the newest battery that
  measured each unit plus every run directory an audit, document or tool names; the first apply
  deleted 15,509 superseded or unreferenced directories (11.9 GB; manifest in
  `data/microbench/mechanisms/retention/`).
- **Twin warmup** (`battery.json` `twin_warmup` 2, 2026-11-05): twin units run one more untimed
  repetition; in `phase1_tput01` 14 of the 19 waves above the clock band were in the first timed
  repetition after the host gap.
- **Timing blocks lifted** (`battery.json` overrides, 2026-11-05): MB-044/044b/044c/045/046 after the
  final-ISA LDS audit, MB-047a/047b after the control-flow audit; base MB-047 stays blocked.
  MB-039's qualification (`mb039twin01`): qualified at the latency geometry, not at full
  occupancy (firmware clock drop, epilogue cost) — INCREMENTS.


`clock_stamps.py` is a CPU-tested parser for the planned clocked twin's raw
per-wave rows. It checks missing stamps, subgroup, realtime ordering and the
20-bit wrap guard using caller-supplied calibration and empty-region samples.
It does not establish those inputs' provenance, enable clocks or qualify a
bracket. MB-039 has CLOCK=1 and empty CLOCK=2 shader variants that compile for
Vulkan 1.2; its default SPIR-V remained byte-identical to the previous source
for four SERIAL/FAULT combinations. The runner negotiates shader clock features,
binds poisoned stamp storage and saves each checked readback. Four untimed
wave32 cases passed output and stamp checks on the recorded GPU. A subsequent
result-conditioned end-read variant passed 16 untimed ACO/LLVM profile cases;
two reported listings show result comparisons and mask branches before the
read. A later input-dependent start passed 16 cases; two reported serial
listings place input wait and multiplier setup before the start read. Full
loop equality and all-profile bracket placement remain unqualified. A
same-target eight-pair audit finds matching outputs and FMA counts but no
identical reported loop words; ACO removes a loop wait, while LLVM has the
same mnemonic sequence but unverified operand/dataflow differences. Clock mode supports only untimed
single-dispatch compile/validate without probe or heap.
Clock dispatches now require an explicit wave32/64, full 64-invocation
workgroups and Vulkan full-subgroup support; partial workgroups are rejected
before build/dispatch. A fresh 24-case untimed device pilot passed with the
full-subgroup flag. Earlier pilots did not request that flag and remain local
evidence only, not proof of portable subgroup layout.
An independent 24-case join finds the full-subgroup runs match the previous
pilot's reported code digest and input/output hashes; this does not establish
uploaded LLVM bytes or qualify a full-subgroup unclocked timing comparison.
An explicit full-subgroup option now permits matching unclocked pipelines; a
fresh eight-pair comparison passes output and FMA counts but not strict loop
word identity. Both paths remain untimed and the overhead control remains failed.
The separate guarded baseline removes the prior per-block wait-count difference
in all eight profile/serial pairs, but their loop-word digests still differ;
one inspected ACO case changes the scalar loop-counter register. A descriptive
audit finds consistent register renamings within all eight blocks, including
VGPR permutations for LLVM independent chains; it does not validate boundary
values, physical register effects or uploaded code. The twin stays unqualified.
Manual ACO boundary inspection additionally shows the independent twin includes
accumulator initialization and reduction inside the counter interval.
LLVM independent twins initialize before the start but reduce before the end;
the wave32 unclocked and clocked reductions use different VOPD encodings.
The later per-chain end-read pilot passes 16 output/stamp cases; two inspected
listings place the reduction after the end read. Result checks remain inside
the interval and all eight strict reported loop-word comparisons still fail.
An eight-case textual census finds eight FMA encodings and two/eight compare
encodings between cycle reads, with no realtime read between them. It does not
prove control-flow reachability or dependencies and is not bracket qualification.
The CLOCK=3 completion-control pilot passes 24 untimed output/stamp cases, but
LLVM schedules checks before the first cycle read, and ACO's first read lacks
an established dependency on the preceding FMA results. It is not qualified
as an overhead subtraction; CLOCK=2 remains the adjacent-read candidate.
An interrupted pilot reported invalid LLVM wave64 CLOCK=3 stamps but did not
save the failing row. The runner now saves each stamp buffer before checking;
a fresh one-profile retry passed, which does not explain or erase the failure.
CLOCK=4 is a clock-dependent threshold feasibility candidate; a 32-case
full-profile pilot passed outputs/stamps, but the candidate adds different
instructions and is not a validated matched-overhead control. An eight-listing
text trace finds a clock-derived threshold and subsequent comparisons in each
CLOCK=4 case; it does not model EXEC masks or prove all runtime paths.
A separate restricted precheck trace follows FMA destinations through listed
copies and scalar ANDs into the first EXEC mask in all eight cases; it does not
prove that the mask predicates a scalar clock read or validate all paths.
The RDNA 3 ISA §3.2.2 explicitly says EXEC does not affect scalar execution or
branches. ACO's mask update therefore cannot alone establish a conditional
`s_getreg`; scalar ordering/completion remains an open bracket question.
`--mode clock-twin-fault` requires a recorded per-invocation mismatch from
both output oracles and retains raw stamp hashes; its 32-case GPU run caught
all injected extra-FMA faults. Fault-run stamp contents are not validated.
`CLOCK=5` adds explicit early returns (`if (!prevalid) return;` and
`if (!valid) return;`), emitting `s_cbranch_execz` before each scalar clock read
in all eight ACO/LLVM wave32/64 reported listings. In `mb039exit01`, 39/40 cases
passed and `mb039exit01_s1_c5_p3` failed `r1 > r0`: its preserved stamp row has
`dc = 46` cycles (`612048 -> 612094`) and `dr = 0` (`200061454386`), showing
that placing both `MSG_RTN_GET_REALTIME` reads after the loop can fall within
one 4-tick realtime quantum.
`CLOCK=6` (explicit-exit measured bracket with `r0, c0` before the loop and
`if (!valid) return; c1, r1` after the loop) and `CLOCK=7` (explicit-exit
post-loop completion control with loop-spanning `r0..r1`) passed 32/32 untimed
pilot cases (`mb039bracket67`, `dr = 44..84` ticks across all 96 wave rows of
`CLOCK=1,2,6,7`) and rejected 32/32 extra-FMA faults (`mb039fault67`). In all 8/8
`CLOCK=6` listings (`mb039-bracket67-20261102.json`), explicit `s_cbranch_execz`
precedes both `c0` and `c1`, reduction/output stores occur after `c1`, and the
backward-branch loop block matches `mb039fullbase01` in instruction count,
opcodes, and every VGPR operand (`zero_vgpr_renames = true` in 8/8; exact loop
words in `stock-llvm@32` `SERIAL=0,1` and SGPR-only loop-counter renames in the
other 6).
`clock_twin.py` now enforces `bracket_audit` between same-session unclocked
`CLOCK=0` (`GUARD=1`, `full_subgroups=True`) and `CLOCK=6` across all 8
profile/serial pairs (`mb039qualify01`, 8/8 `bracket_audit` pass + 32/32 clocked
stamp/output pass). Calibrated quiet-run timing remains not run.
`quiet.py` and `battery.json` define the quiet-run battery execution for this
owner (`scripts/run_quiet_battery.py`), with `plan` (outside quiet-run, sizing
batches and verifying 36s step budget), `step` (executed only under
`scripts/gpu_quiet_run.py`), `load` (10s saturating load for `--calibrate`),
and `report` (aggregating >=10 valid runs per unit with within-run A/A noise floor).
The report computes each value's A/A from its own independent runs; older pooled
across-value A/A floors in qf01 b01/b02 are superseded by separately retained
`report_aa_fix02` analyses. The paired contrast ratios themselves are unchanged.
Plan-refused units remain explicit in report coverage. The orchestrator fails the
batch on refusal and refuses resume requests with different units, clock profile or
run budget; new plans record the requested profile and budget.
The collector checks quiet-step status and clock, frozen plan/run/unit/block identity,
complete per-value/slot/repetition coverage, batch, reported code, subgroup and
positive finite durations before accepting a run. B01/B02 artifacts pass this
audit and reproduce the corrected reports; malformed input is listed as invalid.
The battery orchestrator performs root-visible, read-only preflight before any
session, calibration or plan rehearsal, and repeats the profile check after an
automatic calibration. The quiet-run owner still checks again before detaching.
MB-050 is a separate longer-loop scalar-density candidate. Its per-value work
gate is enforced in static, quiet planning and backend comparison and passed both
ACO wave sizes. An untimed, unchanged-shader impulse control observed all 60
individual probe-address contributions in a 64-iteration run on both wave sizes;
the nonzero probe uses host-visible device-local memory. MB-051 is a separately
audited 64-add-per-pass companion, covering lower static densities; its own 60
impulses pass. Their four-unit b15 protocol is frozen for exploratory timing;
clocked twins and confirmatory qualification remain open. A different checked
variant also detected 30 individually injected wrong-address faults but changes code.
The orchestrator associates failure diagnostics only with a result created by the
current invocation; reused pack labels cannot attribute an older abort to a new
preflight refusal. CPU regression coverage exists; this change awaits a GPU run.
Since 2026-11-02 (after quiet_battery01): the rotation is `max,max`; `plan` needs a
`max` reference (`reference()`) and sizes batches at that clock (`size_for_reference`:
rehearsal per-dispatch time × rehearsal sclk / reference sclk, because the rehearsal runs
at boost and 01's steps took 1.7x the plan); `step` samples telemetry into memory
(`Sampler(buffered=True)`) and joins it to rows after timing (`_attach_telemetry`).
After quiet_battery02: `step` and `load` write in-window clock evidence
(`clock_evidence` → `<run_dir>/stepNN.clock.json`), which gpu_quiet_run verifies instead
of hwmon averages; `step` accepts a comma-separated pack of units (reverse unit order on
odd blocks); `estimate_step_s`/`estimate_run_s` are the step-time model the orchestrator
uses for packs and ETA (fitted on 02, within ~1%); the load floor is 2 s / 3 repetitions.
`battery.json` may carry an explicit `units` selection (values/slots subsets with reasons;
`units()` validates it), but since quiet_core01_max (user decision 2026-11-02) it has none:
the battery is every eligible (ladder, case) with its full ladder, 59 units. One battery per
profile (`max`, `both6`). After quiet_core01_max: `step` and each planned unit record inside
`session.deferred_saves()` (one manifest save, not ~7 per dispatch); `run.dispatch` caches
the driver-library hash per process (65 ms per dispatch); `runner.cpp` copies the output
mapping once before the exact check (element-wise reads of uncached memory left 700 ms host
gaps per `vram` repetition, 56 ms per `host` one). The step model was refitted
(`COMBO_FIXED_S` 0.35 s, `HOST_S_PER_ELEMENT` 4e-7 s as an upper bound).
Corpus-derived ladders (2026-11-02, from the uplift best/worst contrast): MB-048/048b
(`kernel_scalar_density.comp`, uniform scalar loads per fixed vector work, with a hoistable
control) and MB-049 (`kernel_live_accumulators.comp`, 8–128 live vec2 accumulators up to
spills; `step` 128 so every case and the short validation run whole passes). MB-049v
(2026-11-03) reuses MB-049's kernel at LIVE 8/32/64 with a `stock-wave32-novopd` slot, so
the wave32-vs-novopd contrast changes only VOPD pairing (static audit: equal VGPRs and
subgroups per SIMD); it raised the eligible battery from 73 to 75 units. MB-037u
(`kernel_fp16_chains_unrolled.comp`, 2026-11-03) amortizes MB-037's loop with exact
`+= step; -= step` pairs on top of the 4 net adds per pass (frozen gate: 120 scalar FP16
add/sub per pass), and MB-036u (`kernel_fp32_chains_unrolled.comp`) does the same for
MB-036 with 32 vec2 adds per pass (gate: 64 FP32 adds); MB-052 (2026-11-03) reuses MB-028's checked kernel with paired power-of-two/odd lane
strides (16/17 ... 128/129) to separate set/channel alignment from line count; the
eligible battery is now 81 units.
The runner's `--preroll N` (2026-11-03) records N untimed dispatches before each timed batch
in the same command buffer, split by a BOTTOM_OF_PIPE stamp, and reports their time as
`preroll_ns`; the quiet plan sizes N from battery `preroll_ns` (`quiet.preroll_counts`, off by
default after qf01_diag_preroll02 measured the deep-sleep wake-up at <= ~0.2 ms per repetition).
MB-060 (2026-11-03): `kernel_latency.comp` runs one exact identity chain of DEPTH 16/32/64
instructions per pass through one family (OP 0-17; OP 7 unused, the f16 round trip folds) in
one 64-invocation workgroup (cases `lat`, `lat_mem`); each `MB-060-<family>` ladder freezes a
work-loop gate with the chain instruction count per DEPTH. `scripts/analyze_latency_table.py`
fits time per pass against those counts and writes the per-instruction latency table
(docs/findings/rdna3-behavior/LATENCY_TABLE.md). 17 families add 17 eligible units (98).
MB-061 (2026-11-03, latency table extension): `kernel_latency_ext.comp` (MB-060 stays
frozen) adds 88 families, OP 0-85, DEPTH any multiple of 8 up to 128 (helper and uncertain
rows use 8-128, seven points; the rest 16/32/64): FP32 min/max/maxmin/ldexp/cndmask/rounding,
rcp/sin/cos, FP16 and packed FP16, FP64, INT logic/shifts/min/max/bitfield/bit counts, 64- and
16-bit adds, single conversions (fixed point 0 with a free bit cast back), SALU ops, VGPR<->SGPR
transfers, DPP/permlane/bpermute, LDS variants and atomics, coherent and atomic buffer
accesses, and LCG pointer chases at 8 KiB/128 KiB/2 MiB/128 MiB (case `lat_ic`: 4,096 passes).
Each ladder freezes its gate plus `chain_per_step`, `target_per_step`, `latency_target`,
`latency_helpers` (measured rows subtracted from the step) and `cross_check` (other
constructions of the same instruction); `scripts/analyze_latency_ext.py` applies them.
Compiler traps found by the static audits: min/max/clamp chains with loop-invariant operands
are reassociated to one op per pass (fixed with the chain value through a helper as second
operand); `zs & ~zs` folds; `exp2(log2())` and `log2(exp2())` fold (no pair ladder); a uniform
chain start makes ACO use SALU (bit counts) or scalarize LDS chains (v_readfirstlane), so
those starts are divergent (`lid & 0`); signed findMSB expands to v_cls + fix-up; ACO emits
f32<->f16 conversions as v_fma_mix* in wave64 and v_cvt_* in wave32; subgroup families need
the `stock@64`/`stock@32` slots (RADV keeps subgroup shaders at wave64 under cswave32), and
wave64 subgroupShuffle lowers to 2 ds_bpermute + v_permlane64 (own ladder, MB-061-bperm64).
`coherent` buffer loads get `glc` only, and time as L2 hits (gfx11 `glc` bypasses L0 and GL1).
After `qf01_lat05`-`12`, 8 ladders were re-run at seven DEPTHs (`MB-061-*-d7`: DPP, permlanex16,
bpermute, s_lshl, s_bcnt1, the 2 MiB chases) and `MB-061-vglc1` (OP 86, one-address coherent
load) added; the analysis reports a long-chain slope (DEPTH >= 32) where small DEPTHs carry
loop overhead. 96 ladders add 96 eligible units (194).

`code_sha256` identifies words in the driver-reported assembly or normalized
text, not a captured uploaded executable. Mesa's LLVM RTLD path exposes a
separate disassembly section and relocates uploaded bytes; symbolic branch
words in MB-047 show why the distinction matters. New comparison rows and
fault summaries state that scope. See the representation correction in
`docs/findings/rdna3-behavior/INCREMENTS.md` before using old code identities.

MB-015b's barrier-off neighbor access is unsynchronized and blocked before
build/dispatch in `explore` and `compare-backends`; its historical barrier
costs are withdrawn. MB-043's barrier-off LDS work was optimized away. MB-044
adds ordering in both modes to preserve per-lane LDS operations, and qualifies
70 stride/profile/mode cases plus a 65-invocation tail and fault controls at
stride 1. Emitted waits and allocation differ; none of these cases is timed or
establishes a hardware bank mapping. See the MB-043/044 records in
`docs/findings/rdna3-behavior/INCREMENTS.md`.
MB-045 (`kernel_lds_exchange.comp`, `--mode lds-exchange-fault`) adds a
synchronized, nonzero cross-lane check: 35 stride/profile cases passed the
LDS-count and output gates; five 65-invocation cases caught a same-count
wrong-neighbor mutant and three runner controls. Timing is blocked. Its
changing LDS allocation and repeated values limit the permitted interpretation.
MB-046 (`kernel_lds_exchange_fixed.comp`, `--mode lds-fixed-fault`) adds an
observable high shared-array anchor and retains 16 KiB allocation in all 35
tested stride/profile cases. It passes the same output/loop and five partial
tail fault controls; added setup work changes the binary. No timing or bank
mapping follows from this qualification. A separate 35-case NIR audit checks
the lane-specific addresses, barrier order and load-to-output dataflow; it
does not establish the same relations formally in final machine code.
MB-047 (`kernel_branch_select.comp`, `--mode branch-select-fault`) pilots
branch versus select with an output-checked lane predicate. All 30 pilot outputs
and ten alternating-predicate tail faults passed; the retrospective block census
passes 24/30 and refuses six LLVM layouts. The generic work-loop gate checks
only one basic block and is not a multi-path verifier. Timing is blocked.

`--mode compare-backends --ladder MB-016 --profiles stock,stock-llvm --label
<fresh>` runs an untimed per-value comparison with this folder's runner and
oracles. Optional `--values` selects a subset; profile slots may request `@32`
or `@64`. Each arm retains compile and validation records and independently
rejects the three negative controls. Driver, profile, environment, device,
subgroup and code must agree within an arm; SPIR-V and device must agree across
arms. Signature failures remain explicit per case and do not erase successful
output checks. ACO-only statistics are null for LLVM or unknown backends.
This path requires a retained text Assembly representation and never times.

`kernel_transuse_samework.comp` (drafted for MB-040; design in
`docs/findings/rdna3-behavior/MB-040-DESIGN.md`, ladder/fault wiring and GPU run
pending next session) holds loop work constant at eight `v_exp_f32` instructions
and 48 scalar FP32 FMAs per pass while placing `sum` in the multiplicand slot
(`sum = fma(sum, vec2(t0), input_value.zw)`) to prevent `nir_opt_algebraic`
shared-multiplicand factoring across `ORDER = 0` and `ORDER = 1`.

MB-038 (`kernel_fma_chains.comp`) and MB-039 (`kernel_fma_multiplicand.comp`)
contrast serial and independent FP32 FMA chains using a runtime-opaque unit
multiplier (`one = vec2(uintBitsToFloat(0x3f800000u + (pc.iterations >> 31)))`).
In MB-038, placing the accumulator in the addend slot (`fma(zw, one, acc)`)
passed `work_loop_gate` in all five independent slots (`4 x v_dual_fmac_f32`
under `stock-wave32@32`, `8 x v_fmac_f32_e32` otherwise), but failed in all five
serial slots (`2 != 8` scalar FMAs) and in the extra-FMA fault arm because
`glslangValidator` omits `NoContraction` on `OpExtInst ... Fma` and
`nir_opt_algebraic.py:240` factors sequential addend-accumulated `ffma` ops.
MB-039 places the accumulator in the multiplicand slot (`fma(acc, one, zw)`),
preserving `8` scalar VOP3 `v_fma_f32` loop instructions across 10/10
ACO/novopd/LLVM wave32/64 cases and rejecting 10/10 extra-FMA fault cases
(`--mode fma-chain-fault`).

MB-037 (`kernel_fp16_chains.comp`) contrasts four serial `f16vec2` additions
with four independent `f16vec2` additions and an outside-loop reduction,
enforcing `max_exact_integer = 2048` so all binary16 sums remain exact integers.
`explore.work_loop_audit()` now enforces `work_loop_gate` in `explore()` and
records it in `backend_compare.compare()` and `fp32_chain_fault.check()`. All
ten ACO/novopd/LLVM wave32/64 cases emit four `v_pk_add_f16` loop instructions
(eight scalar FP16 additions) and pass exact output and extra-add fault checks
(`--mode fp16-chain-fault`). Preheader FP32-to-FP16 packing differs by backend
and wave size; ACO wave32 uses True16 `v_cvt_f16_f32_e32` high-half destination
encodings (`0x7f...`) that RADV's text disassembler prints as `(invalid
instruction)` before `; <hex>`. Timing remains blocked on clock gates and a
qualified protocol.

MB-036 (`kernel_fp32_chains.comp`) contrasts four serial vec2 additions with
four independent vec2 additions and an outside-loop reduction. A repeat-aware
offline audit counts eight scalar FP32 add operations in each of ten retained
ACO, VOPD-disabled ACO and LLVM wave/mode loops; wave32 register dataflow was
inspected separately. All ten normal outputs and extra-add fault controls
passed. The final reduction, resource use, VOPD and lowering remain confounders;
timing is blocked until an enforced work-loop gate and qualified protocol exist.

The mechanisms assembly parser now expands bounded RADV `(then repeated N
times)` lines before counts and machine-encoding digests. Older digests ignored
those annotations. An offline audit of 56 retained comparison summaries found
87/474 rows whose digest changes; it found no old-to-new collisions within one
summary at the same subgroup size. This does not audit cross-summary comparisons
or independently qualify prior timings. The separately owned `pattern_attack`
digest has a confirmed analogous collision and requires its own repair.

MB-035 (`kernel_integer_nonlinear.comp`) writes four raw uint32 state words;
independent C++ and Python host recurrences validate the serial and four-chain
modes, selected explicitly by recorded `oracle_mode`. The shader does not run
the checker. All eight ACO/LLVM wave/mode cases passed normal and mode-specific
negative controls; eight wrong-shift faults failed both oracles. An offline
audit counts four multiply/multiply-add, four shifts and four XOR instructions
in each retained work loop; manually inspected wave32 code shows the serial
and independent dataflow. The backends lower multiplication differently and
resource counts can differ. Host validation costs O(count × iterations) and
timing remains blocked pending an enforced ISA gate and qualified protocol.

MB-034 (`kernel_integer_chains.comp`) tries to contrast four affine uint32
updates on one chain against one update on each of four chains. All eight
ACO/LLVM wave/mode outputs and multiplier-fault checks passed, but the serial
work loop was folded to one composite update in every profile. Its broad
signature includes reference arithmetic and cannot establish matched work;
the recorded loop audit found four integer multiply instructions for the
independent arm and one for serial. The ladder has an explicit timing block
until a replacement passes an equivalent work-loop gate. Its reference
calculation itself differs between modes and remains a timing confounder.

MB-033 adds stored-successor pointer chains over a deterministic full-cycle
LCG permutation. Its opt-in `lcg` probe has a next-index x word and an
address-specific y tag; both are checked against an independently computed
reference. It is a reproducible pseudo-random-looking sequence, not a uniform
random shuffle. The dependent and reference-address variants qualified under
ACO/LLVM at wave32/64 for 64 KiB, 1 MiB and 16 MiB probes: 24 untimed output
and broad-signature cases passed, and eight large-probe wrong-address faults
were rejected. Inspected wave32 ACO and LLVM assembly follows loaded successor
words in dependent mode and issues independent loads in pairs in the control.
The checker/reference arithmetic and compiler scheduling remain timing
confounders; these runs establish neither cache residency nor latency.

MB-032 uses the indexed probe for a dependent reconstructed-index chain and an
independent counter-derived address control. In both, the expected sequence
advances by 67 and a per-read mismatch flag preserves the exact output contract.
The 64 KiB and 16 MiB versions each passed eight untimed ACO/LLVM wave32/64
output/signature cases; eight 16 MiB wrong-address controls were rejected.
Inspected ACO and LLVM dependent assembly uses each load result to form the next
address. Their independent schedules differ: one inspected ACO case issued all
four loads together, while an LLVM case waited after the first and then issued
three. Source operation counts, emitted schedules, checker work, resource usage
and cache residency must remain distinct when designing later timing.

MB-031 is MB-030 with a volatile probe qualifier. The backend comparison's
optional `--validation-iterations` allows a longer untimed check; this ladder
was checked at 256 steps so the largest source offset cycle is covered. All
16 outputs passed, but the five-load signature passed 14/16: ACO retained four
probe loads at every range, while LLVM retained one at range 0. An offline audit
found four volatile NIR loads and one LLVM IR buffer-load call in the latter
cases. This is a lowering lead, not proof of an observable correctness defect:
the probe is constant during dispatch. All inspected final probe loads have
`glc`, so do not equate this qualifier with the ordinary MB-030 memory behavior.
The volatile fault mode rejected the tested wrong address in eight combinations.

MB-030 (`kernel_indexed_locality.comp`) varies the number of distinct iteration
offsets while reading an address-unique 16 MiB `uvec4` probe. The runner's
opt-in `--probe-pattern index` initializes word k to `k ^ 0xa5a5a5a5` in
host-visible coherent device-local memory; it records the selected pattern and
memory type. Existing probes still default to device-local zero fill. The new
shader compares each returned word with its intended address and preserves an
OR mismatch flag. An `index ^ 1` GPU fault was rejected by both oracles for
all lanes in the eight tested profile/offset combinations. Equal values no
longer mask a different in-range word address in this pattern, but the flag
still does not prove arbitrary hardware or checking logic is error-free.

The 16 normal cases passed untimed output and broad load signatures. The
one-offset case emitted only one probe load for four source reads in every
tested profile, while the wider cases had four probe loads by the retained
signature counts; do not treat this as an equal-load-count locality contrast.
Checking instructions, host initialization, memory type, address overlap and
actual cache/physical traffic remain confounders. The 64-step qualification
does not cover every offset in the 256-offset case. After the runner change,
an MB-027 zero-probe subset passed eight untimed backend/wave/stride cases.

MB-029 (`kernel_lane_stride_observed.comp`) adds a persistent per-read
value-mismatch flag to the stride workload. `--mode address-observe` compares
this against an aggregate-residual mode with and without an `index ^ 1` fault.
For 64 invocations × 64 iterations, the fault is a permutation of input
indices: the aggregate mode passes while the flag rejects all 64 lanes in eight
ACO/LLVM, wave-size and stride combinations. All seven normal strides have
also passed the four-slot untimed backend comparison. The flag is stronger
than a sum for these wrong values, but repeated input values still conceal some
wrong addresses. It introduces comparison and flag instructions, so timings
would include checking overhead and cannot stand alone as bandwidth evidence.

MB-028 (`kernel_lane_stride_checked.comp`) is an address-sensitive companion
to MB-027. It reads the runner's deterministic nonzero input at a stride-varying
index, subtracts the expected value and includes the residual in the existing
exact output. Its 4,096- and 65,536-invocation geometries require power-of-two
counts; `definition()` rejects invalid sizes. The checks add address and
arithmetic instructions, so its time would not represent standalone peak memory
bandwidth. Small validation geometry aliases high strides. The repeated input
pattern and aggregate output allow some wrong addresses or balanced errors to
escape. All 28 ACO/LLVM and wave32/64 cases passed untimed output and broad
signature checks; the signature alone does not establish address dataflow.

`--mode address-fault` tests MB-028 with a one-line mutant reading element zero.
For strides 1 and 64 under both compilers and wave sizes, both oracles rejected
all 64 lanes of that mutant while the normal shader passed. It is an untimed
test of that fault, not proof that every incorrect address is detected.

MB-027 (`kernel_lane_stride.comp`) varies lane spacing from 1 to 64 vec4
elements over a 16 MiB zero-filled VRAM probe. Each four-step source group
issues four probe reads and performs the same useful output additions. Its
logical access payload is 8 bytes per invocation per step; spacing, wrapping,
cache lines and actual device traffic are separate quantities. Exact output
and an emitted-load signature do not prove that a particular address was
read, because every probe value is zero. The recorded ACO/LLVM sample retained
four 64-bit probe loads per loop group, but timing and nonzero address-sensitive
data are still needed for a stronger memory result.

MB-026 (`kernel_select_distinct.comp`) compares conditional and bitwise selects
where each alternative differs by one or two. Alternating predicates and a
lane-parity-dependent final correction preserve the existing closed-form oracle.
For the enforced iteration bound, even the largest temporary sum stays below
2^24. A CPU test checks both choices and rejects a consistently inverted
predicate. GPU checks cover the actual generated inputs, not arbitrary float
bit patterns; some balanced individual errors could cancel in the final sum.
The broad ISA signature is only a preliminary gate and requires dataflow review.

`--mode select-fault --profiles stock@32,stock-llvm@32 --label <fresh>` runs
the original MB-026 shader and its one-line inverted-predicate copy in both
source modes. It requires the original output to pass and every lane of the
fault to fail both oracles, checks compiler/device identity and final code, and
retains the expected-failure records. It is untimed and does not show that all
possible individual selection errors are detectable.

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change in this folder updates this file in the same
> change. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## Why this folder exists

The 2026-10-25 decision (docs/plans/REPLAY_MICROBENCH_GOAL.md) makes scene
replays the final target. A replay runs the game's own pipelines, but it cannot
change one mechanism while holding the rest. The Phase 1 inventory of Armored
Core VI's scenes also shows some mechanisms barely appear there:
- VGPR-only capacity is 16 for nearly every command;
- LDS is 0.8% of the instructions and barriers 0.1%;
- there are no atomics and little wave32 compute.

Each ladder here varies one thing, under the profiles that matter for it:

| Ladder | Kernel | Variable | Mechanism (reference: docs/rdna3-architeture/analysis/) |
|---|---|---|---|
| MB-013a/b | `kernel_occupancy.comp` | LDS bytes per workgroup | Occupancy at fixed code, for a DRAM-latency chain (a) and an FP32 chain (b) (04) |
| MB-014 | `kernel_diverge.comp` | Lane pattern | Branch divergence, including the lane-32 split only wave64 sees (04) |
| MB-015/b | `kernel_lds.comp` | Stride; barrier on/off | LDS bank conflicts and barrier cost (03) |
| MB-016 | `kernel_trans.comp` | Chain shape | Transcendental dependency; `force-waitdeps` versus ACO's minimal waits (02) |
| MB-017 | `kernel_clause.comp` | Loads per step | Load grouping before one wait; `force-waitcnt`, no scheduling (03) |
| MB-018 | `kernel_icache.comp` | Loop body size | Instruction-cache overflow; VOPD's denser encoding (03) |
| MB-019 | `kernel_subgroup.comp` | Operation | Subgroup reduction, scan, shuffle and broadcast, wave32 versus wave64 (01, 02) |
| MB-020 | `kernel_stream.comp` | GLSL qualifier | Store cache-policy bits for scattered streaming writes (03) |

## Why one folder, not eight

The isolation rule forbids sharing benchmark code across folders. `fp32_vopd`
already runs several ladders (unroll, opcode mix, working set) on one runner and
one oracle, and this folder does the same for MB-013..020.
- `runner.cpp`, `oracle.py` and `analyze.py` were copied from `fp32_vopd` on
  2026-10-25, with their identity strings renamed. They are owned and qualified
  here. A fix in either copy is a separate, reviewed decision.
- `run.py` is cut down: there is no frozen confirmatory path, so the pinned-clock
  gates stay with `fp32_vopd`.

## Output contracts

The original float-output ladders add the invocation's `zw` exactly once per step. The 1.0 and 0.0 operands are
built from `pc.iterations >> 31`, which is 0 at run time but unknown to the
compiler, and LDS, probe and subgroup values are all +0.0. Output is therefore
`(x0 + n·z, y0 + n·w, z, w)` for every ladder value. Both oracles, the runner's
C++ check and `oracle.py`, check every readback bit for bit. A kernel whose loop
takes `step` steps per pass needs `iterations` to be a multiple of `step`;
`definition()` enforces this.

MB-035 instead writes raw uint32 states, which are compared bitwise against
separately implemented host recurrences. It does not use the float closed form;
the runner records the selected oracle and useful-update count.

## What one run does (`tcc microbench mechanisms --ladder MB-0xx --label L`)

1. Builds this folder's runner (warnings are errors, self-test) and one SPIR-V
   per ladder value, each in a directory named by its source digest.
2. Compiles every value × profile once, keeping the final assembly: subgroup
   size, RADV statistics, code digest and the count of the ladder's signature
   instructions. **A value whose signature is missing is refused**, because the
   mechanism was compiled away. A profile with the reference's digest and wave
   is labeled a null control.
3. Rejects the three negative controls (zero work, partial write, corrupt
   output), always on one fixed probe-free kernel, because the runner refuses
   controls while a probe is bound. Then validates every value × profile × case
   exactly.
4. Sizes batches so a repetition lasts about 100 ms, refusing any dispatch longer
   than 0.5 s. Then times rotated blocks of every profile plus the reference's
   A/A twin, with gpu_metrics sampled every 2 ms.
5. Writes `data/microbench/mechanisms/explore/<label>/`: `static.json`, `rows.csv`
   (every repetition with its clock, activity, power and UMC), and
   `summary.{csv,json}`. The summary has ratios to the reference with the twin's
   floor, and ratios to the ladder's first value.

## What a number from here cannot mean

- Not a pinned-clock result: gate 4 is unmet without the root grant, and every
  number is exploratory.
- Not a game cost. A ladder says how the machine responds to one mechanism. The
  replay says whether the game's pipelines have that mechanism, and Phase 3 of
  the plan joins the two.
- MB-013 sets occupancy with LDS, not with registers. It shows what occupancy
  buys at fixed code, not what a register-allocation change would do to the
  code itself.

## Lane-mask hazard ladders (2026-10-26/27)

- MB-023, `kernel_execmask.comp`: MASKS compare-and-select pairs per step. Wave64 reuses
  `vcc` and pays `s_waitcnt_depctr` when a compare rewrites it after a `v_cndmask` read it
  (results in INCREMENTS). The signature is "cndmask" because wave32 emits
  `v_dual_cndmask_b32`.
- MB-023b, `kernel_execmask_bfi.comp`: the remedy. The same selects are built from bits
  (`b - 1u` mask, AND/OR or `v_bfi_b32`), with no compare and no lane mask. Values and order
  match MB-023, so the oracle is shared. Compare it with MB-023 at equal MASKS: that is a
  cross-run comparison, so read each against its own A/A twin.
- MB-023c: the MB-023 kernel under `stock`, `stock-maskvcc` (ACO patch
  `scripts/aco-patches/maskvcc/`: no VCC affinity for wave64 masks on GFX11) and `stock-wave32`,
  with stock wave64 as the paired reference.

## Transcendental-use distance ladders (2026-10-27)

- MB-040 adds grouped versus interleaved independent FMA work with an enforced
  eight-exp/48-FMA loop gate and `transuse-fault`. All six backend/wave slots
  passed both orders and the extra-step negative control. Static `va_vdst=0`
  counts are recorded in INCREMENTS; dependency attribution and timing remain open.
- MB-041 doubles filler work and enforces eight exp/80 FMA slots. LLVM retains
  eight vector instructions and no dependency wait on all interleaved paths;
  ACO does not. No profile has both all-close and all-long controls yet.
  `transuse-gap-fault` validates an extra output step under each profile.
- MB-042 adds a post-consumer marker to obtain all-close and all-long paths
  under LLVM wave64, with equal exp/FMA loop counts and exact outputs. VGPR,
  code size, and filler dependency differences remain confounders; no timing.
  `transuse-marker-fault` checks an extra output step under each profile.

- MB-024, `kernel_transuse.comp`: one dependent `exp2` chain plus GAP independent FMAs per
  step (one on each of GAP chains), written after the transcendental's first use (ORDER 0).
  The first version put the GAP FMAs on one chain (static `s1-mb-024*`): ACO then placed one
  FMA per gap and still waited, and that run's timing was stopped. It asks whether
  ACO moves that work into the gap so the TransUse `s_waitcnt_depctr va_vdst(0)` disappears.
  The AC6 join (`analysis.weakspot_join`) found these waits on 37.5% of recorded commands.
- MB-024b: the same kernel with ORDER 1, the FMAs written inside the gap. A GAP whose final
  digest matches MB-024 shows ACO already orders it that way. GAP 0 is the same code in both.

## Descriptor-heap ladders (2026-10-27)

- MB-025, `kernel_heap.comp`: two probe words per lane per pass read through `probe[h]`, a
  dynamically uniform index over HEAP descriptors (1 to 65,536; 16 B each in RADV). That is
  vkd3d-proton's bindless pattern: an `s_load` of the descriptor, then a `buffer_load`
  through it, every pass, which licm cannot hoist. The runner's `--heap H` (from the HEAP
  define, `explore._heap`) binds binding 2 as an array of H descriptors, all of the zero
  probe, and enables `shaderStorageBufferArrayDynamicIndexing`. Without `--heap` the layout
  is unchanged.
- MB-025b: the same loads software-pipelined (the next pass's words loaded at the end of
  this one), the remedy a compiler loop pipeliner would emit. MB-025c: the index fixed for
  the dispatch (control: footprint should not matter).

## Known problems, costs, and things I would flag

- Shader builds now use a new cache identity containing source hash, defines,
  target environment, and resolved `glslangValidator`/`spirv-val` paths and
  executable hashes. Existing source-only cache directories remain untouched.
  Matching metadata and SPIR-V bytes are checked before reuse. Tool executable
  hashes do not capture their dynamically linked libraries or environment.
  Other benchmark folders own separate implementations and are not fixed by this.
- The runner's per-invocation output contract (vec4 in, vec4 out, optional zero
  probe) shapes every kernel. A mechanism that needs other buffers needs a runner
  change, which means requalification.
- MB-020 relies on GLSL qualifiers reaching ACO's cache-policy bits. Read the
  static assembly before reading its times: if the bits do not change, the
  ladder is a null by construction.
- The divergence and LDS kernels guard their loops against out-of-range lanes
  differently (early return versus full-workgroup loop), because of the barriers.
  Keep that distinction if they are edited.

MB-062 / MB-063 (2026-11-04, join tooling T3): `kernel_throughput.comp` runs CHAINS = 1..16
independent identity chains of DEPTH 16 per pass (OP 0-9: fadd, ffma, isub, imul, rcp, dadd,
pk_add_f16, SALU sub, LDS load, L0 load; chains start at distinct values, else CSE merges them;
cases `lat` = one workgroup, `full`); `kernel_hiding.comp` runs one dependent chain per wave
(OP 0-4: fadd, rcp, LDS, L0 load, coherent L2 load) while LDS_BYTES per workgroup sets the
resident waves (the MB-013 mechanism; case `hide`). Gates froze CHAINS x DEPTH (+2 accumulator
adds for fadd) and DEPTH per pass, identical in both wave sizes. `scripts/analyze_throughput.py`
gives workgroup cycles per instruction, the marginal issue interval between the two largest chain
counts, and per-wave cycles per step with the LDS-limited occupancy. Smoke units
(`join_t3_smoke01`, 10/10 runs each): FP32 add issue 1.00 cycle/instruction (wave64) and 0.41
per program instruction for two wave32 waves (VOPD); L0-load hiding 91 -> 46 -> 23 -> 12.2
cycles per wave-step at 1/2/4/8 waves per SIMD (wave64), floor 12.2 (wave64) / 6.0 (wave32):
`max(latency / waves, floor)`. The full MB-062/063 campaign is queued, not run (T3 scope).

MB-064 (2026-11-04, join tooling T2 validation): `kernel_operand.comp` times a dependent
`v_add_f32` chain with an SGPR or a VGPR second operand, one chain or two interleaved, and MB-036u's
exact form (operands loaded from the input; the loop advances DEPTH per pass). Quiet smoke
`join_t2_mb064` (10/10 x 5): every pattern 4.99 cycles per step; the MB-036u form 5.24. Operand kind
and interleaving do not change the 5-cycle latency; MB-036u's ~7 cycles per pass-step came from the
per-pass loop overhead (~34-41 cycles, a taken back-edge), which the cost model now carries.

## Phase 1 report and calibration correction (2026-11-09)

`progress.audit()` and `scripts/audit_phase1_pending.py` count retained complete
unit reports separately from twin qualification; the audit is read-only apart from its
fresh output JSON. `clock_twin.summarize_slot()` requires independent per-session
REALTIME calibration and a real empty-twin sample. The present report paths estimate
frequency from `timestamp_period_ns` and provide no independent calibration, so their
qualification verdict now fails closed. Counted fits require empty stamps and remain
explicitly exploratory. `extension_diagnostic()` quantifies a conditional fixed-overhead
hypothesis under the existing dispatch-cycle budget; it is not a measured result.
[Correction and current count](../../../docs/findings/rdna3-behavior/INCREMENTS.md#phase-1-run-count-and-twin-calibration-correction-2026-11-09).

## Known problems, costs, and things I would flag

The realtime calibration owner, timed calibration experiment, perturbation fixes and
pending Phase 1 runs are not implemented or validated. Old twin reports are retained but
cannot establish their previous qualification. Reports depend on raw run directories;
retention must not remove evidence needed for reproducibility. MB-065 is not defined.

The twin bracket check now compares every natural-loop block, its edges and header,
not only the selected work block. CFG self-loops exclude preheaders and unreachable
blocks do not affect dominance. The retained MB-047 30-listing static audit still
passes after this correction. For MB-050/051 a restricted scalar register-reuse
comparison is diagnostic only: preheader live-in equality remains unproven and the
gate still refuses those units.

## Known problems, costs, and things I would flag

Historical twin bracket verdicts did not run the full-CFG gate and must be re-audited.
Calibration, perturbation and the remaining units still require the work noted above.

The retention planner explicitly protects MB-060/061 static ISA listings used by the
cost-model known-answer test's dynamically constructed glob. This protects any future
listings; already missing artifacts still need to be regenerated or recovered.

## Known problems, costs, and things I would flag

Clock calibration, affected twin fixes, pending runs and full retention recovery remain
open; the retention planner cannot restore previously deleted evidence.

`clock_stamps.fit_realtime_frequency()` performs only the CPU arithmetic for a future
independent calibration: a per-block linear fit with an intercept and whole-block
bootstrap. It explicitly does not validate the raw recorded source or enable the twin
gate. Synthetic tests distinguish shader frequency from Vulkan timestamp frequency and
reject nonlinear, under-replicated and too-short samples.

## Known problems, costs, and things I would flag

No recorded per-session calibration collector or gate integration exists yet. The
calculator must not be interpreted as a calibrated hardware result.

Twin loop comparisons expand scalar/vector register ranges before checking individual
register aliases; a mismatched scalar use of a range member is rejected. Historical
bracket outcomes predating this alias correction are not retroactively qualified.

## Known problems, costs, and things I would flag

A complete historical re-audit and independent REALTIME calibration are still pending.

`scripts/audit_historical_twins.py` rechecked the latest complete generic twin report
per unit: 1,084/1,084 retained static cells pass the current CFG/range/alias gate with
matching plan digests. This excludes special MB-039 clock-twin units and does not
establish calibration or timing equivalence.

## Known problems, costs, and things I would flag

The separate `scripts/audit_mb039_twins.py` audit checks all eight retained
MB-039 serial/unit/wave-size pairs against their recorded code digests and the
current special bracket gate; all pass the static gate.

Refused units and runtime clock calibration remain open. The MB-039 static audit
does not establish timing equivalence or independently calibrate REALTIME.

`scripts/audit_pending_quiet_runs.py` checks the existing quiet owner records for
pending units by individual plan and hashes available record and step evidence.
It does not combine attempts, decide whether a run may be resumed, or qualify
timing. The latest audit found two valid, one invalid and one incomplete MB-024b
run directory in `p1rem_b12`.

## Known problems, costs, and things I would flag

New calibration collection and actual GPU qualification remain unimplemented; the
pending-run audit relies on the quiet owner's existing integrity checks.

The quiet collector checks each required cache flush against the frozen plan's
two-pass byte count. Missing, short or non-integer flush records invalidate the
run. A recheck found 159/159 formerly completed report/plan combinations retain
their required valid-run count; this does not qualify the twins. The quiet owner
source changed, so old frozen plans cannot be used for new execution.

## Known problems, costs, and things I would flag

The flush record checks the recorded byte count, not an independent hardware
cache-state measurement. REALTIME calibration and twin perturbation remain open.

`realtime_calibration.py` now prepares a source-identified CLOCK=0/6 calibration
specimen, captures three levels with one wave and one dispatch per timestamp, and
checks the raw artifacts, two output oracles and frozen identity. Fresh max-profile
twin plans rehearse this work and steps capture it before the cache flush; the quiet
collector requires its evidence. The standalone `fit_realtime_calibration.py`
fits one fixed repetition per independent valid run. This is CPU-tested, not
GPU-tested, and the exploratory fit cannot enable twin qualification.

## Known problems, costs, and things I would flag

The calibration specimen's real timing range, linearity, overhead and resource
requirements need a GPU rehearsal. The fitter checks workload device/driver and
runner identity against the calibration evidence, but has not exercised this on
new GPU records and does not apply an uncertainty-aware twin gate. Older plans and
measurements do not gain a retrospective calibration. Adding calibration changes
the quiet owner and requires fresh plans; extra capture data and preparation cost
must be considered alongside the 20 GiB disk reserve.

Twin reports use available same-unit REALTIME fits and test both 95% frequency
bounds, including wrap and span checks. The stamp decoder validates all rows before
computing an overhead median. `scripts/report_clock_twins.py` writes fresh reports
without replacing the original report or the standard summary. Existing empty twins
measure a separate dispatch; the report cannot pass the required same-dispatch
empty-region gate until a new instrument and ISA audit establish it.

## Known problems, costs, and things I would flag

Calibration and interval checks are CPU-tested but lack a new hardware validation.
No existing twin supplies the required same-dispatch empty region. A bootstrap
interval does not account for unmodeled systematic calibration errors. The report
is not a confirmatory latency result and the 23 pending units and MB-065 remain.

The MB-039 shader has an experimental `CLOCK=8` form which records two extra raw
same-dispatch cycle endpoints in a marked, losslessly packed version of its existing
row. `clock_stamps.decode_same_dispatch` rejects unmarked rows and recovers the
ordinary measured row plus raw empty endpoints. `audit_same_dispatch_candidate`
checks read adjacency and the existing bracket only as a diagnostic: it always
refuses qualification until final-ISA dataflow to the packed store is proven.
GLSL/SPIR-V and CPU decoding tests pass; no new GPU compilation or dispatch ran.

## Known problems, costs, and things I would flag

At that prototype stage `CLOCK=8` was not yet a planned or qualified ladder. Final-ISA packing dataflow,
oracle/fault controls, perturbation, calibration and quiet-run validation remain.
The poison sentinel can reject a rare legitimate packed word. Disk availability
is below the 20 GiB reserve; do not start the GPU campaign until space is restored.

`clock_packing_audit.py` symbolically traces the supported scalar bit operations
and moves into two 16-byte stores. On a retained compile-only simulated Navi 31
fixture it matches all four cycle endpoints, both REALTIME values, subgroup size
and marker; negative fixtures fail closed. The shim device is not the project's
Navi 32 and did not execute a shader. The combined candidate audit still refuses
qualification even when this diagnostic matches.

## Known problems, costs, and things I would flag

That bit-flow diagnostic alone does not prove CFG reachability, store-address stability,
async completion, uploaded bytes, or the actual GPU's compiler output. Calibration,
perturbation, campaign runs and storage reserve remain open.

The experimental packed CLOCK=8 row is superseded by a versioned 64-byte row:
work and same-dispatch empty pairs each retain raw cycle and REALTIME endpoints.
`run.dispatch(clock=2)` binds the larger buffer, checks the variant manifest and
registers `record.json`; the runner and decoder reject malformed rows. The report
checks each pair's calibrated wrap bound and subtracts the empty median from its
own dispatch. Fresh MB-039e serial/independent low-occupancy plans gate on reported
ISA and an extra-FMA fault, and reports require session artifact hashes as well as
the usual independent calibration, clock and equivalence checks.

## Known problems, costs, and things I would flag

Only CPU tests, SPIR-V validation and a simulated Navi 31 compile have exercised
the extended format. No new actual-device plan, fault, calibration or timing has
run; the two new units are unmeasured. The 23 generic twins, MB-065 and drive-space
reserve remain open. A reported ISA audit does not establish uploaded bytes.

`clock_path_audit.py` checks, for a deliberately narrow supported ISA subset,
ordered clock-read dominance, no intermediate clock-register clobber, REALTIME
waits, adjacent relative stores and waited address loads. It reruns the packing
bit model scoped to the final packing block. The simulated Navi 31 fixture passes;
branch, wait, address and out-of-block negative fixtures fail. The combined audit
still returns not qualified, and plan identity hashes this audit code.

## Known problems, costs, and things I would flag

This proves properties only of a reported assembly listing under its restricted
model. Runtime descriptor binding, actual Navi 32 and uploaded code, GPU execution,
calibration and nonperturbation remain unverified. Actual serial wave64
execution exposed equal empty ticks; new raw checks retain them without assigning
a duration. Actual resolution/frequency calibration and quiet timing remain open. CLOCK=8
has no qualified timing result; the drive reserve has been restored.
