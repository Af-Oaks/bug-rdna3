# `fp32_vopd/` — two independent FP32 add chains, and what VOPD does to them

> Human context. Read this before the code, not instead of it.
> **Update obligation:** any change in this folder updates this file in the same
> change. See REPOCONTEXT.md § "Folder CONTEXT.md protocol".

## The question

With identical useful additions and verified wave32:

1. what does VOPD scheduling actually change in the emitted code,
2. do both programs compute the expected result exactly, and
3. can a qualified instrument resolve their dispatch-time ratio?

That is the whole scope. This folder builds a trustworthy *specimen* and a
trustworthy *measurement process*. It is the foundation the later mechanism
folders stand on, and it is deliberately not itself an interesting result.

## What a number from here cannot mean

- **Not peak throughput.** Two additions per iteration are two additions, not
  two FMAs. `useful_additions = 2 * count * iterations` is a count of adds and
  nothing else; a VOPD encoding is not a FLOP denominator.
- **Not instruction latency,** and not evidence about any internal operand-bank
  penalty. Register-operand *throughput* is a separate question with separate
  controls, proposed as the `vopd_register_operands` folder.
- **Not a game's frame time.** A dispatch of a synthetic kernel says nothing
  about which pipeline mattered in a frame.
- **Not "VOPD is worth X%".** The measured dispatch includes initialization, the
  buffer load, the store and the scalar loop. Those are real costs inside the
  ratio and they dilute whatever the pairing pass did. A twofold kernel speedup
  is not an acceptance criterion, and its absence is not a refutation.

## The specimen, and why it can be compared bit-for-bit

For invocation `i`:

```
x0 = 1 + i mod 251        z = 1 + i mod 3
y0 = 3 + (17*i) mod 251   w = 1 + (7*i) mod 5
repeat n times:  x += z ;  y += w
write (x, y, z, w)
```

The two chains are independent by construction, which is what gives ACO a legal
dual-issue pairing opportunity to form under wave32.

The closed form is `(x0 + n*z, y0 + n*w, z, w)`. Every intermediate is a positive
integer bounded by `253 + 5 * 1048576 = 5,243,133`, comfortably below
`2^24 = 16,777,216` — the point above which float32 stops representing every
integer. So each FP32 addition is exact, and host and device must agree
**bitwise**. That is why `oracle.py` refuses any case outside its bounds instead
of documenting them: outside the bounds the comparison would silently become a
rounding tolerance.

Frozen cases live in `experiment.json`: `smoke` = (65, 7), `primary` = (4096, 100),
and `replication` = (127, 13) which is **reserved and refused by `run.py`** until
its designated replication step, so it cannot be spent as an exploratory case.

`smoke` is 65 invocations at local size 64 — two workgroups, so the shader's
`gid >= count` tail guard has to stop 63 invocations from writing anything. That
is the point of the case.

## Two independent oracles

`runner.cpp` evaluates the closed form in C++ and checks every readback in
process. `run.py` then re-reads the same `.output.bin` bytes and checks them
again with `oracle.py`, in Python, written separately. If the two ever disagree,
the dispatch is rejected and says so — a single oracle sharing code with the
thing it validates cannot detect a defect in the shared part.

Neither oracle runs the shader's loop. `test_oracle.py` runs the loop, in the
test, and asserts the closed form equals it: the loop is what licenses the
closed form, and it stays out of the shipped oracle so a defect in loop shape
cannot hide in both sides.

## The files

- `kernel.comp` — this benchmark's shader. `precise` keeps the compiler from
  contracting the adds into something the oracle no longer describes.
- `runner.cpp` — its Vulkan setup, readback and timestamp handling. Refuses any
  device but the target gfx1101 part under RADV; poisons the entire output buffer
  with NaN **before every dispatch**, so a dispatch that wrote nothing cannot
  pass on the previous repetition's leftovers; refuses to overwrite an existing
  artifact; bounded fence wait rather than an unbounded hang.
- `oracle.py` — the independent integer closed form and the case bounds.
- `analyze.py` — reads the retained final assembly and answers what was emitted:
  dual-issue pairs with their physical registers, destination parity and source
  banks, plus register pressure, spills, waits and delays. Also the whole-block
  bootstrap and the frozen verdict vocabulary.
- `run.py` — build, qualify, pilot, calibrate, time; the gates.
- `experiment.json` — bounds, cases, arms, controls, margin and decision rules,
  cross-checked against `oracle.py` on every command.
- `explore.py`, `explore.json` — the exploratory, unpinned path (below). It has its
  own definition and never edits or reads verdicts from `experiment.json`.
- `kernel_unroll.comp` — the exploratory unroll ladder: `kernel.comp`'s additions
  with the loop body written out U ∈ {1, 2, 4, 8, 16, 32} times by the
  preprocessor. Same oracle; built per U by `explore.unroll_spv()` into
  `data/microbench/fp32_vopd/explore/spv/<source digest>/`. Not part of the build
  identity, so the frozen specimen is untouched by it.
- `kernel_mix.comp` — the exploratory opcode ladder (`--mix 1..4`: FMA, mul+add,
  integer add+and, mul+exp2). Each variant takes 32 dependent steps per
  iteration and reduces exactly to `sum += zw`, through 1.0, 0.0 and all-ones
  operands built from bits the compiler cannot know. Earlier builds were folded:
  NIR merged FMAs that shared a multiplicand, and hoisted a loop-invariant exp2.
  Check the VOPD and VALU counts in `static.csv` before reading a mix result.
  `--mix 5` is Armored Core VI's VALU-dense class mix (83% FP32, 8.3% `v_exp`,
  8.3% integer; decoy chains enter the output as `* 0` and `& 0`), with 8 steps
  per iteration (MB-011). `--mix 6 --wset L` adds AC6's memory share: two
  scattered probe loads per step from a 16 << L byte VRAM buffer (needs
  `--memory vram`; MB-012). The code digest hashes machine encodings when present,
  because the perf build's disassembler spells 16-bit operands differently.
- `kernel_wset.comp`, `cache_sweep.py` — the working-set sweep (`--mode
  cache-sweep`). It is cache behavior read from time, because no cache-hit
  counter passes its known-answer test on gfx1101:
  - dependent loads through a zero-filled probe buffer of 4 KB–512 MB in VRAM
    (`runner --probe-bytes`, binding 2, present only when requested);
  - read at 8 waves (latency) and 1,920 waves (throughput);
  - every repetition carries clock, activity, memory-controller (UMC) activity
    and power;
  - the loaded +0.0 keeps the unchanged oracle exact.
- `report.py` — `--mode report --label a,b,...`: the whole-run telemetry ledger of
  any recorded explore or cache-sweep run, from its artifacts alone. Per run and
  per slot it gives:
  - window time and engine-active cycles (clock × graphics activity);
  - DRAM bytes (UMC above the run's own idle baseline × 624 GB/s);
  - requested bytes (known exactly for every specimen);
  - the on-chip hit share (VRAM placement only);
  - energy.

  Finding (2026-10-25): in serialized batches every dispatch re-fetches its
  buffers from DRAM, so the barrier between dispatches writes back and
  invalidates the caches.
- `tests/` — the CPU regressions, collected via `pyproject.toml` `testpaths`.

## Three gates, in order

| stage | what must hold | on failure |
|---|---|---|
| CPU/build | oracle bounds exact, partial-workgroup case, malformed input refused, distinct A/A slots, overwrite refusal, shader validated by `glslangValidator` + `spirv-val`, runner compiled with `-Wall -Wextra -Werror` | fix this folder; no GPU claim |
| untimed GPU | every dispatch readback exact under **both** oracles; zero-work, partial-write and corrupt-output all rejected; device identity and final ISA retained; actual `subgroupSize == 32`; the legal pair present under B and absent under C | record the failed gate; no timing |
| timing | a passing `tcc gpu env` preflight (E1-E8) run by this code, not by hand; verified clock lease/pin/restore; resolution/overhead pilot; an independently executed A/A calibration inside `[0.98, 1.02]`; then the frozen balanced B/C blocks | no runtime conclusion |

B is `stock-wave32`; C is `stock-wave32-novopd`, same SPIR-V. The reason the
baseline is B and not `stock`: under the driver's default wave64 policy no VOPD
is emitted at all, so `stock` versus `stock-novopd` is a null that cannot fail
and means nothing. Wave size is held constant and only the pairing pass toggled.

The effect gate reads emitted code, not the profile name. A flag *requests* a
change. `analyze.compare_arms` fails in both directions: no pair in B means the
intervention had nothing to act on, and a pair still in C means the flag did not
take effect on this shader.

## How to run it

For an untimed comparison across independent compiler profiles, use
`tcc microbench fp32-vopd --session <id> --mode compare-backends --case smoke
--profiles stock,stock-llvm --label <fresh-label>`. It compiles the same SPIR-V,
checks exact outputs and three negative controls per profile, and rejects changed
driver, effective environment, device, subgroup or code within an arm. It
records profile hashes and each raw run; a changed subgroup across arms is
reported rather than assumed away. It recognizes retained ACO/LLVM IR and
requires a text `Assembly` representation. ACO-only statistics are missing for
LLVM/unknown backends. This path does not time and cannot qualify other
benchmarks or unsupported driver representations.

```
tcc session new --game microbench --scene fp32_vopd
tcc microbench fp32-vopd --session <id> --mode build
tcc microbench fp32-vopd --session <id> --mode validate --label smoke0 --case smoke
tcc microbench fp32-vopd --session <id> --mode qualify  --label qual0
# timing, only after the clock write grant is in place (tcc gpu clock setup --print):
tcc microbench fp32-vopd --session <id> --mode pilot     --label pilot0
tcc microbench fp32-vopd --session <id> --mode calibrate --label aa0 --blocks 20 \
    --qualification data/microbench/fp32_vopd/summaries/qual0.json
tcc microbench fp32-vopd --session <id> --mode time      --label bc0 --blocks 20 \
    --qualification data/microbench/fp32_vopd/summaries/qual0.json \
    --calibration   data/microbench/fp32_vopd/summaries/aa0.json
```

Artifacts: `data/microbench/fp32_vopd/build/<source-digest>/` for the binary and
SPIR-V, `runs/<label>/` for each immutable run, `summaries/<label>.json` for the
orchestration result. Labels are single-use; every path refuses to overwrite.

## The exploratory path (added 2026-10-24, user direction)

`--mode explore` times every profile in `explore.json` across an occupancy sweep
without a clock pin. What makes its numbers readable:

- **Telemetry.** `core/gputelemetry.py` samples gpu_metrics (~400 reads/s) for
  the whole run. Each timed repetition's host window (`reps_host_ns`, a runner
  field added for this path) is joined to the samples inside it, so every duration
  carries the clock it ran at, its spread, a cycle estimate, and engine and memory
  activity.
- **Batches.** `--batch N` serializes N dispatches inside one timed repetition. A
  repetition then lasts about 100 ms, long enough to hold dozens of samples. The
  serialization is a compute→compute barrier, the same in every profile.
- **A/A twin.** The reference runs twice per block, in separate processes.
- **Rotation.** Slot order rotates every block.
- **Null controls.** A profile whose instruction digest *and* subgroup size equal
  the reference's is labeled a null control, not an effect. The digest alone is
  not enough: the wave64 and wave32 builds of this loop print the same
  instruction lines (run x1).
- **Counters.** With `build/install_perf` (`scripts/build_mesa_perf.sh`), one
  `--mode counters` dispatch per profile and case reads every
  `VK_KHR_performance_query` counter. It is used only if the code is identical
  to stock and the wave counter equals the launched wave count. On gfx1101
  (2026-10-25), the SQ, TCP-L0 and VRAM counters read 0, so no pass is usable
  yet (MB-006).

- **Unroll ladder** (`--unroll U`, 2026-10-25). Run x1 showed the loop is 6
  instructions with one VALU, so it times loop control. The ladder runs the same
  additions with less loop control per addition. Batches are re-sized by one
  probe per case (`_size_batch`) to keep repetitions near 100 ms.
- **Counter known-answer check** (`counter_check`, `counter_verdicts`). Once per
  run, with buffers in VRAM (`runner --memory vram`, resizable BAR), five
  configurations test each counter:
  - GPU active cycles must be linear in iterations;
  - waves must be exact;
  - VRAM write bytes must track write-backs (on gfx1101 they read exactly 1.5 ×
    the bytes, recorded as a unit factor);
  - VRAM read bytes must be at least the input;
  - a cache hit ratio must rise by 10 points on a warm L2 re-read.

  A counter is reported only if its own check passed and the code matches stock.
  The cache hit ratios are tested *inside one dispatch* with `kernel_wset.comp`:
  a working set that fits the level must hit ≥ 90%, and one beyond it must hit
  near capacity / working set.

  On gfx1101 (2026-10-25) L0, L1 and L2 pass (99.8% inside the level; 44%, 23%
  and 23% beyond it, against 50%, 25% and 25% predicted). So do active cycles
  (as relative work) and VRAM writes. VRAM reads and every SQ counter fail.

  The first version tested a warm re-read across serialized dispatches. It
  failed every cache counter wrongly, because the barriers between those
  dispatches invalidate the caches.
- **Buffer placement** (`--memory host|vram`). The qualified runner places its
  buffers in system RAM (memory type 2, heap 0), reached over PCIe. A probe on
  2026-10-25 timed the U=32 shader at w1920 at 118 µs per dispatch in host
  memory and 72 µs in VRAM. Full-occupancy timings in host memory therefore
  include PCIe traffic, and occupancy claims need the VRAM runs.
- **Run totals** (`totals`): for the whole run,
  - GPU time, window time and estimated cycles;
  - energy (power × window);
  - engine-active cycles (clock × graphics activity, summed over windows);
  - estimated DRAM bytes (UMC activity × 624 GB/s, the published peak);
  - time-weighted clock, activity, UMC and power.

  `cache_sweep.on_chip_hit_fraction` turns UMC activity into a hit rate
  (1 − DRAM line fills per load). On c1 it matches the 64 MB capacity model in
  both regimes, e.g. at 128 MB: 56% / 54% measured against 50% predicted.

Batch, counters, another shader, VRAM placement and a driver override are refused
outside `exploratory_timing()`.
The qualified untimed and pinned behavior is unchanged: without `--batch`, the
runner's validate and compile output has its earlier shape. The runner source
changed, though, so it has a new build digest, and the pinned path needs a fresh
qualification before it can time.

## Current status

**Stage 1 (CPU/build) passes.** 90 CPU regressions, the runner compiles with
warnings as errors, `glslangValidator` and `spirv-val` accept the shader, and the
runner's own `--self-test` passes — including the exactness bound actually
exercised at `n = 1,048,576`.

**Stage 2 (untimed GPU) passes.** Recorded 2026-09-09 as
[MB-001](../../../docs/findings/rdna3-behavior/INCREMENTS.md#mb-001--fp32_vopd-independent-instrument-implemented-cpu-tested-and-output-qualified):
10 dispatches, 18 readbacks, `subgroupSize == 32` in every record, all four
controls rejected per arm by both oracles, and the pair
`v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6` present under B and
absent under C. `kernel.spv` hashes identically to the BK-002 canary's SPIR-V, so
this independent copy compiles to the same specimen rather than merely a similar
one.

**Stage 3 (timing) is blocked** behind the environment preflight, which this
folder's timing path runs itself and which currently fails on E3 (write grant),
E4 (no udev rule, so the grant would not survive a reboot) and E6 (eight avoidable
processes holding a `/dev/dri` node). `experiment.json` declares
`environment_preflight: true` and setting it false is refused, so there is no way
to time without it. All four earlier timing gates
were exercised and each refused: the pilot stops at the clock pin, a B/C without
a calibration is refused before the device is touched, a qualification recorded
under different orchestration hashes is refused, and fewer than 20 blocks is
refused. **No duration has been recorded.**

## Known problems, costs, and things I would flag

1. **`runner.cpp` is a near-copy of the BK-001 canary runner.** That is the
   package rule, and it means a Vulkan usage bug now lives in two files. Neither
   copy inherits the other's fixes.
2. **`analyze.inspect_isa` parses text.** It reads RADV's final assembly as
   printed, keying on `::` for dual issue and `v<N>` for registers. A RADV output
   format change breaks it, and it breaks *loudly* only for the dual-pair case —
   an opcode rename would silently drop an instruction count instead. The
   counted-prefix list is a fixed tuple for that reason: it is auditable.
3. **`bank = register % 4` is the documented four-bank operand model** from AMD
   ISA §7.6, used to describe legality. It is not evidence about an undocumented
   physical structure, and a legal pair's *cost* cannot be read off it.
4. **The pilot's resolution rule is a judgment, not a derivation.**
   `resolution_ok` requires the shortest sample to exceed 1000 timestamp periods.
   That threshold was chosen to be obviously safe rather than measured; a case
   that fails it is too short to time, but passing it does not prove the
   measurement is dominated by the kernel rather than by launch overhead.
5. **`max_intermediate` scans every invocation** to prove the exactness bound,
   which makes `validate_case` O(count) — about 65k iterations at the maximum.
   It is cheap enough at these bounds and it checks the real quantity rather
   than a hand-derived formula, which is the trade.
6. **The `precise` qualifier is trusted, not verified here.** Nothing in this
   folder asserts that the emitted code contains two separate additions rather
   than a contracted form; `analyze.py` reports what is there, and reading that
   report is a human step in the untimed gate.
