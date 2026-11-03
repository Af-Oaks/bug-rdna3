# Microbenchmark battery: initial inventory and source audit

Review date: 2026-11-01. Scope: existing synthetic Vulkan compute benchmarks,
not game execution. This is a source and documentation inventory, not a fresh
audit of every historical measurement or proof that every proposed contrast
has passed the suite's gates. See [goal](../../plans/RDNA3_MICROBENCH_SUITE_GOAL.md).

| Family | Existing independent owner / lead | Missing before suite acceptance |
|---|---|---|
| Instrument | `fp32_vopd`: canary, exact outputs, timing pilot and calibration design | Verify timestamp resolution and overhead for each runner/device; confirm timing gates |
| ALU latency / throughput | `fp32_vopd` opcode/unroll ladders; `mechanisms` MB-013b, MB-016, MB-034..039 (`work_loop_gate` enforced) | Held-clock timing protocol and post-loop reduction/resource confounder isolation |
| Dual issue | `fp32_vopd`, `vopd_operands` (`--mode bank-probe`: `bank0_blocked`/`bank1_blocked` vs `bank2_remedy`), MB-022 | Held-clock measurement and preheader/post-loop confounder isolation |
| Scalar and wave size | `pattern_attack` scalar and wait generators | Isolate per-wave scalar work from changed code, wave size and capacity; portable validation |
| Registers | `pattern_attack` `register_ilp` and slack profile, MB-021 | Fine-grained dependency evidence and qualification across actual compiler variants |
| Scheduler/hazards | `mechanisms` MB-016, MB-023/023b/023c, MB-024/024b, MB-040/041/042 | MB-042 qualifies same-profile all-close/all-long static paths under LLVM wave64. Changed filler dependencies, VGPRs and code size remain confounders; timing is not run |
| Control flow/divergence | `mechanisms` MB-014/047 and `pattern_attack` rotated loops | MB-047 outputs/faults pass; 6 LLVM branch layouts need control-flow-aware path audit; marker and code differ; timing blocked |
| Memory latency/locality | `fp32_vopd` working-set ladder, `mechanisms` MB-013a/c, MB-017 | Control index/locality and independently validate which memory levels are reached |
| Memory throughput | `mechanisms` MB-020, `fp32_vopd` working sets | Matched coalescing/read/write cases and explicit useful-byte accounting; MB-020 qualifier is a null for its intended cache-bit contrast |
| Descriptor/scalar cache | `mechanisms` MB-025/025b/025c; `pattern_attack` LICM | Index-arithmetic and descriptor-fetch controls; equivalent two-pass prefetch if expressible |
| LDS/barrier | `mechanisms` MB-044 per-lane, MB-045/046 cross-lane controls | MB-015b barrier cost withdrawn; MB-046 fixes reported allocation; audit address/dataflow and qualify held-clock timing |
| Instruction delivery | `mechanisms` MB-018 | Separate code-size, register, branch and instruction-encoding changes |
| Subgroup | `mechanisms` MB-019 | Semantically matched subgroup comparisons and per-backend feature gates |
| Mixed | `fp32_vopd` mixed-op kernels, `pattern_attack` pattern kernels | Freeze controls and interaction predictions independently of game-time interpretation |

All existing source contexts own separate runner/build/oracle code. The
`mechanisms` runner selects vendor `0x1002` and device `0x747e` in
`runner.cpp` and requires `VK_KHR_pipeline_executable_properties`; thus it is
not yet a general other-GPU runner. Its static signatures and statistics are
RADV/ACO-oriented. An alternative compiler may lack the extension or use
different statistics and mnemonics, so unsupported evidence must remain missing.
The local ICD directory lists Mesa Radeon, not evidence of an installed AMD
proprietary compiler or of another compiler being usable on this device.

## Literature passages inspected

- [Abdelkhalik et al., Ampere](https://arxiv.org/html/2208.11174), §IV and
  figures 1–2: PTX is translated to SASS, so the paper checks the emitted
  instruction mapping; its examples use in-kernel clocks and dependent loads.
  Adaptation: inspect Vulkan pipeline executables and report dispatch timestamp
  measurements as such; do not claim individual instruction cycle latency from
  a batch or assume CUDA clock instrumentation exists in Vulkan.
- [van Stigt et al.](https://research.spec.org/icpe_proceedings/2022/proceedings/p77.pdf),
  §§4.1–4.3 and 6.1: vary parallelism when isolating features, and distinguish
  individual-access instrumentation and contention within versus between blocks.
  Adaptation: vary launch geometry and resource pressure while stating that
  Vulkan dispatch timestamps do not identify individual waves or placement.
  The paper's CUDA/PTX details are not drop-in RDNA implementations.

Other papers in the goal remain initial leads; their relevant full sections,
implementation availability, and licenses require review before adapting them.
No external benchmark code was copied in this increment.

## Comparison and cache findings

Before the current change, `mechanisms/run.py:variant_spv` keyed the shader
directory on source hash and the filename on defines. The requested target and
shader tools were not part of the key, and cache reuse checked the SPIR-V hash
but not the stored target. This could return a valid old artifact for a new
target/toolchain. The corrected owner keys source, defines, target and resolved
tool executable hashes; it checks the identity and artifact hash on reuse.
Historical artifacts are preserved. This is CPU-tested build provenance, not a
retroactive invalidation or qualification of any particular recorded result.

`pattern_attack/run.py` and `vopd_operands/run.py` have separately owned copies
of the same source-only cache strategy. They remain to be repaired and separately
qualified; do not use a cross-toolchain cache comparison through those owners
until then. The executable hash does not identify linked libraries or every
environment influence. A test must not call two shader toolchains identical
solely because their requested names match.

## Next increment

Fix and test the other affected independent shader build owners, then establish
a same-SPIR-V stock versus modified-driver comparison with distinct retained
qualification and correctness records. Record unavailable device access and
clock gates separately; a successful CPU test does not establish GPU results.

### Update 2026-11-01 — independent caches and second compiler lead

The `pattern_attack` and `vopd_operands` owners now separately key and verify
shader source, defines, target and shader-tool executable hashes. Their
validation paths check SPIR-V and emitted code against their qualifications;
their exploration paths check SPIR-V before sizing. Details and fresh GPU
qualification are appended to [INCREMENTS](INCREMENTS.md#suite-cache-qualification--2026-11-01).
The older cache diagnosis above describes the pre-fix state.

`config/profiles/stock-llvm.toml` requests the Mesa RADV LLVM backend. Its
existence does not establish that LLVM is available or active for these
compute workloads. The benchmark VOPD gate assumes ACO-specific statistics;
do not treat zeros from an unsupported counter as evidence. Next audit actual
backend selection, executable representations, statistic availability and
comparability before making it a suite comparison.

**Update:** The subsequent [LLVM smoke probe](INCREMENTS.md#suite-driver-identity-and-llvm-smoke-probe--2026-11-01)
demonstrated ACO and LLVM IR and different assembly for the same SPIR-V at
wave64, with valid outputs and rejected negative controls under each backend.
Broader case coverage and a backend-neutral comparison owner remain to build.

**Update:** The mechanisms owner now also has an independent untimed backend
comparison, run on selected values in 16 ladders. See the
[qualification record](INCREMENTS.md#mechanism-ladder-backend-qualification--2026-11-01):
76 output-valid profile/value rows, 74 signatures passed and two LLVM MB-023b
signature failures. Full value coverage and backend support for the other
independent owners remain open.

**Full matrix update:** All values of the 20 existing mechanisms ladders have
now been checked under ACO and LLVM: 182 output-valid rows and 178 passing
signatures, with all four failures in LLVM MB-023b. See the
[full matrix record](INCREMENTS.md#full-existing-mechanism-matrix--2026-11-01).
That shader's equal runtime select inputs cannot establish correctness for a
distinct-input alternative, which remains the next instrument gap.

**MB-026 update:** A distinct-input conditional/bitwise select shader is now
output-qualified under ACO and LLVM at wave32 and wave64; see its
[increment](INCREMENTS.md#mb-026--distinct-input-select-control-2026-11-01).
Its consistently inverted predicate has only been checked in a CPU model, and
aggregated output can mask balanced errors. GPU fault injection remains open;
MB-023b's original four failed LLVM signatures have not been changed.

**GPU fault update:** A one-line inverted-predicate mutant was executed under
both backends and both wave sizes for both MB-026 source modes. Both oracles
rejected all 64 invocations in each of the eight combinations; see the
[fault record](INCREMENTS.md#mb-026-gpu-injected-predicate-fault--2026-11-01).
Balanced individual errors can still cancel in the aggregated output.

**Independent owner update:** Pattern and operand manifests now have untimed
ACO/LLVM comparison paths. The tested pattern manifest qualified 44/44 cases
per backend; the operand manifest validated 13/13 outputs per backend while
its static signatures passed 12/13 under ACO and 3/13 under LLVM. See the
[comparison record](INCREMENTS.md#pattern-and-operand-backend-comparisons--2026-11-01).

**Lane-spacing update:** MB-027 uses a fixed zero probe and MB-028 uses
address-dependent nonzero input. Each passed 28 untimed ACO/LLVM wave32/64
output and broad-signature cases. MB-028 detected a constant-address mutant in
eight combinations, but repeats in its data and aggregated results still permit
some undetected errors; its extra checking arithmetic affects any future timing.
See [MB-027](INCREMENTS.md#mb-027--lane-stride-memory-ladder-2026-11-01) and
[MB-028](INCREMENTS.md#mb-028--address-sensitive-lane-stride-control-2026-11-01).
Neither establishes bandwidth, physical traffic, or a compiler speed ranking.

**Per-read check update:** MB-029's mismatch flag detected a swap fault in eight
backend/wave/stride combinations where the aggregate-residual version passed.
Its 28 normal backend/wave/stride cases passed untimed output and broad ISA
checks. Repeated input values still create undetectable address aliases; extra
checking instructions prevent a standalone bandwidth interpretation. See the
[record](INCREMENTS.md#mb-029--per-read-mismatch-observability-2026-11-01).

**Unique-probe update:** MB-030 gives each probe word a distinct deterministic
value and passed 16 untimed backend/wave/locality cases; an injected neighbor
address was detected in eight. In the one-offset case both compilers reduced
four source reads to one static probe load, so equal-load-count locality
measurement remains open. See the [record](INCREMENTS.md#mb-030--unique-probe-and-locality-ladder-2026-11-01).

**Volatile update:** MB-031 adds a qualifier-controlled variant and validates
all 256 source offsets. ACO retains four probe loads in all eight cases; LLVM
does so in six of eight and retains one at range 0. The latter NIR contains four
volatile accesses but retained LLVM IR contains one load call. The probe is
unchanged during dispatch, so this is not a demonstrated correctness failure.
See the [record](INCREMENTS.md#mb-031--volatile-locality-control-2026-11-01).

**Dependency update:** MB-032 adds reconstructed-index dependent reads and a
counter-derived independent control with 64 KiB and 16 MiB unique probes. All
16 backend/wave/size/mode cases passed untimed outputs and broad signatures;
eight wrong-address controls were rejected. Inspected final code supports the
dependency contrast, with different independent-load scheduling by backend.
See the [record](INCREMENTS.md#mb-032--dependent-versus-independent-indexed-reads-2026-11-01).

**Stored-pointer update:** MB-033 adds a full-cycle deterministic LCG next
pointer and tag, with a reference-address control, at three probe sizes. All
24 backend/wave/size/mode cases passed untimed output and broad signatures;
eight wrong-address controls were rejected. The LCG is not a uniform shuffle,
and the reference work affects any future timing. See the
[record](INCREMENTS.md#mb-033--stored-permutation-pointer-chain-2026-11-01).

**Integer-chain update:** MB-034's outputs and multiplier-fault controls pass,
but its serial affine updates collapsed from four to one emitted update in
both compilers; the independently updated arm retains four. The broad signature
alone missed this failure and the ladder is blocked from timing. See the
[record](INCREMENTS.md#mb-034--integer-chain-optimization-control-2026-11-01).

**Nonlinear integer update:** MB-035 writes raw uint32 states to independently
checked host oracles. Eight untimed mode/backend/wave cases passed, and its
offline audit found four multiply, shift and XOR operations in each work loop.
The static count is not a timing or whole-dataflow proof; an enforced work-loop
gate remains necessary. See the
[record](INCREMENTS.md#mb-035--host-checked-nonlinear-integer-chains-2026-11-01).

**FP32 and repeat update:** MB-036's serial and independent source chains have
eight scalar FP32 adds per audited work loop in ten requalified slots. The
mechanisms parser now expands compressed repeats for counts and code digests;
old summaries are preserved and independently audited for within-summary
collisions. The analogous `pattern_attack` omission was subsequently repaired
and its 44-case ACO/LLVM manifest requalified. See [MB-036](INCREMENTS.md#mb-036--fp32-chains-and-repeat-aware-isa-2026-11-01)
and the pattern repeat-handling increment.

**FP16 and enforced work-loop gate update:** `explore.py` and
`backend_compare.py` now evaluate and enforce `work_loop_gate` over backward-branch
loop blocks (expanding repeat markers and splitting VOPD slots). MB-037
(`kernel_fp16_chains.comp`) bounds exact binary16 integer sums below `2^11 =
2048` and passed 10/10 normal and 10/10 extra-add fault cases across
ACO/novopd/LLVM at wave32/64, with four `v_pk_add_f16` instructions (eight
scalar FP16 additions) in every work loop. Entry/exit FP32↔FP16 packing differs
across ACO wave32 (True16 high-half `v_cvt_f16_f32_e32` encodings `0x7f...`,
printed as `(invalid instruction)` by RADV's text disassembler), ACO wave64
([`v_fma_mixlo_f16`/`v_fma_mixhi_f16`]) and LLVM (`v_pack_b32_f16`). See
[MB-037](INCREMENTS.md#mb-037--fp16-chains-and-enforced-work-loop-gate-2026-11-01).

**FP32 FMA chains update:** MB-038 (`kernel_fma_chains.comp`, addend-accumulated
`fma(zw, one, acc)`) passed `work_loop_gate` in all five independent slots (`4 x
v_dual_fmac_f32` under `stock-wave32@32`, `8 x v_fmac_f32_e32` otherwise), but
failed in all five serial slots (`2 != 8` scalar FMAs) and in the extra-FMA
fault arm because `glslangValidator` omits `NoContraction` on `OpExtInst ...
Fma` and `nir_opt_algebraic.py:240` factors sequential addend-accumulated
`ffma` instructions. MB-039 (`kernel_fma_multiplicand.comp`, multiplicand-accumulated
`fma(acc, one, zw)`) passed 10/10 normal and 10/10 extra-FMA fault cases across
ACO/novopd/LLVM at wave32/64 with eight scalar VOP3 `v_fma_f32` loop
instructions (`10` in the fault arm). See
[MB-038 and MB-039](INCREMENTS.md#mb-038-and-mb-039--fp32-fma-chains-and-nir-no-contraction-gap-2026-11-01).

**VOPD bank-conflict and bank-nudge remedy update:** `vopd_operands/probe_bank.py`
(`--mode bank-probe`) qualified four exact-output shared-source bank variants
and one extra-add fault variant across `stock-wave32@32`,
`stock-wave32-novopd@32` and `stock-llvm@32`. In `aco_scheduler_ilp.cpp`
(`are_src_banks_compatible`), two commutative additions `v4 = v4 + v_step`
(bank 0) and `v5 = v5 + v_step` (bank 1) sharing `v_step` in bank `b = reg & 3`
can be paired by swapping one operand if and only if `b` is neither `0` nor `1`.
Placing `step_z` in `v0` (`bank0_blocked`) or `v1` (`bank1_blocked`) blocked all
eight loop VOPD pairs under `stock-wave32@32` (`loop_vopd = 0`,
`loop_bank_conflict = 11`, `16` scalar `v_add_f32` loop instructions, and
byte-identical machine code to `stock-wave32-novopd@32`), whereas keeping `gid`
(`v0`) and `gid << 4` (`v1`) live across the loop (`bank2_remedy`) nudged
`step_z` into `v2` (bank 2) and restored all eight `v_dual_add_f32` loop pairs
(`loop_vopd = 8`, `loop_bank_conflict = 0`, `16` scalar loop additions). See
[VOPD bank conflict](INCREMENTS.md#vopd-bank-conflict-and-bank-nudge-remedy--2026-11-01).
