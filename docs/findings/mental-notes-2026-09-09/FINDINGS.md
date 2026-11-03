# Mental notes → a trustworthy RDNA3 microbenchmark foundation

2026-09-09 · **MN-001: literature review and implementation design.**

Start with **`src/microbench/fp32_vopd/`**, a self-contained experiment for two
independent FP32 addition chains. Establish exact correctness, inspected emitted
ISA and calibrated timing before investigating register operands or caches.
Confidence is high in this ordering and in the checked source constraints;
performance on a new implementation is **NOT RUN**. This review supplies a build
specification, not a newly implemented or GPU-qualified microbenchmark.

Your [mental notes](../../../mental_notes.txt) contain six distinct papers: four
named cache papers, the PPoPP instruction/SGEMM paper, and an unnamed ICCAD 2017
partitioning paper. All six now have scoped entries in the
[bibliography](../../BIBLIOGRAPHY.md), R15 and R20–R24. Your original notes are
unchanged. The request opens this bounded review alongside the existing blocked
BK-004 route; it does not establish a new hardware result.

## 1. What each paper contributes

| Source | Checked idea | How we can use it; transfer limit |
|---|---|---|
| R15, Zhang et al., PPoPP 2017 | Controlled assembly probes; dependency chains for latency, independent operations for throughput, varied register operands | Adopt this separation and inspect final instructions. Kepler mappings and control codes do not describe gfx1101 |
| R20, Jia et al., MRPB, HPCA 2014 | A hardware buffer reorders requests and selectively bypasses cache | Motivate later request-concurrency tests. Compiler reordering is not implementation of that hardware buffer; only abstract/record read |
| R21, Li et al., SC 2015 | PTX predicates vary which warps cache; threshold selection has overhead | Later compare policy and concurrency at fixed work. Their L2 streaming substitute is not literal bypass; seven tested devices are NVIDIA |
| R22, Xie et al., ICCAD 2013 | Profile load reuse/traffic, choose instruction-specific cache policies using optimization or a heuristic | Later build a reuse-controlled workload before proposing policy changes. Profiling is required; source code alone does not reveal actual addresses/reuse |
| R23, Xie et al., HPCA 2015 | Static load classification plus runtime thread-block policy, evaluated in GPGPU-Sim | Distinguish fixed hints from adaptive hardware. The runtime feedback machinery is not established as available on this bench |
| R24, Liang/Li/Xie, ICCAD 2017 | Partition ways among concurrent kernels, jointly considering bypass | Useful resource-allocation exercise; direct cache-way control for stock RADV has not been established |

Primary sources: [R15 paper, §§3.2–3.3](https://fruitfly1026.github.io/static/files/p31-zhang.pdf),
[R20 Princeton abstract](https://collaborate.princeton.edu/en/publications/mrpb-memory-request-prioritization-for-massively-parallel-process/),
[R21 §4/Table 2](https://cfaed.tu-dresden.de/files/user/akumar/publications/SC-2015-camera-ready-a17-li.pdf),
[R22 introduction/framework](https://ceca.pku.edu.cn/media/lw/02ee38ae5900ec45084ec2ee89d99284.pdf),
[R23 §3/§6](https://ceca.pku.edu.cn/media/lw/22089ff9d4bb07771ff42d6afdf3d87e.pdf),
[R24 §III-B/Algorithm 1](https://ceca.pku.edu.cn/media/lw/5ec6e0651ab71d868f9ab0b933dbb46d.pdf).
No published speedup is imported as a predicted AMD improvement.

### How the instruction paper probes behavior

The authors assemble kernels, unroll within an instruction-cache budget, read a
device clock, and repeat measurements. For latency they use dependent operations
and one 32-thread block; for throughput they use independent work and enough
threads. Their operand experiments hold an issue mode while varying registers.
The [artifact](https://github.com/PAA-NCIC/PPoPP2017_artifact) contains an assembler,
solver and SGEMM code; its README was inspected, not its executable behavior.
[R15 §3.3](https://fruitfly1026.github.io/static/files/p31-zhang.pdf).

Your opcode-solver observation is reasonable for our first experiment: AMD's
published ISA plus the open compiler let us trace the emitted instruction. They do
not expose every timing property or guarantee that shader variable names become
chosen physical registers. We still need disassembly and controlled observations.
Do not build a binary-encoding solver as the first prerequisite.

### Three different meanings of “bank conflict”

1. **VOPD legality:** restrictions on simultaneous operand reads and destination
   parity. AMD §7.6 documents four banks, operand-specific ports and wave32-only
   execution. A pair violating these rules is invalid; it is not a legitimate
   deliberately slow control.
2. **Register operand throughput:** the time cost of a *legal* instruction stream
   with different register choices/reuse. This needs separate controls on
   dependencies, issue encoding, register allocation, occupancy and hints.
3. **LDS bank conflict:** multiple lanes address shared-memory banks. It involves
   addresses and access patterns, not the VOPD destination-parity rule.

[AMD ISA §7.6 and LDS chapter](../../../pdf_context/rdna3-shader-instruction-set-architecture-feb-2023_0.pdf)
anchor these distinctions. Do not transplant the Kepler bank-index table or turn
ACO's `port * 4 + bank` bitset into evidence for an undocumented physical structure.

Pinned Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, clean at inspection:
`get_vopd_info` uses source masks `{0x3,0x3,0x1}`;
`is_vopd_compatible` checks destination parity and can try a commutative swap.
`schedule_vopd` follows register allocation/lowering and precedes later scheduling,
waits and delay insertion. Inspect the final code after all those stages.
[Scheduler](../../../lib/mesa/src/amd/compiler/aco_scheduler_ilp.cpp),
[pass order](../../../lib/mesa/src/amd/compiler/aco_interface.cpp).

## 2. Understand your static cache-partitioning algorithm

The unnamed PDF is **R24**, *Exploring Cache Bypassing and Partitioning for
Multi-Tasking on GPUs*, ICCAD 2017, pp. 9–16. It is separate from R23.
Its objective sums each concurrent kernel's IPC normalized by its alone/full-cache
IPC. A bypass candidate performs at least as well bypassing as with one way.
For each candidate subset, remaining ways go to the kernel with the greatest
**next-way gain**, not the greatest current IPC. Single-program profiles approximate
co-running behavior; L2/interconnect contention is omitted in that approximation.
[R24 §III-B](https://ceca.pku.edu.cn/media/lw/5ec6e0651ab71d868f9ab0b933dbb46d.pdf).

The following explains the pseudocode you supplied and develops our own example;
it is not a translation or reproduction of the full paper.

| Symbol in your notes | Meaning |
|---|---|
| `K`, `N` | Kernel set and number of kernels |
| `W` | Total ways available in each partitioned cache set; not bytes, waves or workgroups |
| `C[i]` | Ways allocated to kernel i; zero represents bypass in this model |
| `M` | Number of kernels considered as bypass candidates |
| `2^M` | All subsets of those candidates; the copied text lost the superscript |
| `STP[i][c]` | Marginal normalized throughput gain from c to c+1 ways |
| `STP_K(C)` | Total score of the complete allocation, distinct from a marginal gain |

Read the outer loop as trying binary switches: “this candidate bypasses” or “this
candidate gets cache.” Then fill the cache budget one way at a time. **Static**
means the chosen allocation stays fixed during execution, even though profiling
was needed to choose it.

### Worked example — invented inputs, not GPU measurements

Suppose W=4 and these are normalized utilities relative to each kernel running
alone with all four ways:

| Assigned ways | Kernel A | Kernel B |
|---|---:|---:|
| 0 (bypass) | 0.30 | 0.90 |
| 1 | 0.60 | 0.50 |
| 2 | 0.85 | 0.75 |
| 3 | 0.95 | 0.90 |
| 4 | 1.00 | 1.00 |

Only B qualifies as a bypass candidate, so M=1 and there are two subsets.
With both caching, start at `(1,1)`. The next gains are 0.25 for either;
choose A on the tie, obtaining `(2,1)`. Now B's 0.25 exceeds A's 0.10,
so choose B: `(2,2)`, total **1.60**. With B bypassing, A gets all four ways:
`(4,0)`, total **1.90**. That second model score wins. Neither number is FPS,
a speedup measured here, nor a prediction for RX 7800 XT.

### Why not paste the pseudocode straight into an experiment

Our inspection of the supplied pseudocode, checked against the page image,
identifies implementation obligations:

- Assign one way to **every** non-bypassing kernel, including non-candidates;
  the displayed initialization only explicitly covers candidates.
- Map candidate index j to its kernel identity; the candidate list need not be K.
- Index the utility table over cache allocations, not just kernel count;
  its second dimension must support the relevant values through W.
- Reject allocations needing more than W ways; handle an empty caching set.
- Check remaining capacity **before** allocating: the printed `repeat ... until`
  can over-allocate when initialization already consumed W.
- Start the incumbent from a feasible evaluated state rather than silently treating
  an arbitrary all-zero vector as a valid best allocation.

These are a proposed executable interpretation, not a claim that the authors'
implementation contains the printed pseudocode's ambiguities.

The greedy rule needs diminishing marginal returns for an optimality argument.
Monotonic total utility alone is insufficient. As an exercise, after initial
allocations give A next gains `[0.1,0.9]`, B `[0.5,0.1]`, and two remaining ways:
greedy gains 0.6, whereas assigning both to A gains 1.0. This original counterexample
explains why measured utility curves need checking. A simple scan over N kernels
per allocation has an additional N factor; do not silently promise an O(W×2^M)
implementation without specifying how maxima are maintained.

For this project, simulate such tiny tables on the CPU for learning. A real
multi-kernel experiment first needs a demonstrated way-control mechanism,
co-residency, per-kernel measurement and interference characterization.

## 3. Cache and GEMM: useful later, with explicit mechanisms

Cache bypassing decides which requests use a cache; partitioning decides who can
occupy which capacity. A retention hint may change replacement behavior without
bypassing a level. Cache capacity, register-file banks and LDS are separate resources.

On this pinned GFX11 source, `ACCESS_NON_TEMPORAL` sets SLC for non-SMEM accesses;
SLC describes GL1/GL2 non-temporal behavior, and DLC concerns MALL. This is not
“turn on DLC to bypass AMD L1.” Read the GFX11 branch of
[`ac_get_hw_cache_flags`](../../../lib/mesa/src/amd/common/ac_shader_util.c).
The older [memory architecture note](../../rdna3-architeture/analysis/03_memory_cache_hierarchy.md)
contains conflicting flag descriptions and speculative thrashing claims; it is
not supporting evidence for this review. Its original is left intact.

A burst's logical byte count does not establish eviction of a particular cache
line: mapping, coalescing, reuse and concurrent requests matter. A value already
returned into a VGPR is not erased by eviction of its original cache line.
Before a retention experiment, verify the actual emitted modifier and keep
memory type, address pattern, bytes requested and arithmetic work fixed.
A null result can mean the selected workload lacks a retention bottleneck.

For GEMM, understand `C = beta*C + alpha*A*B`, then explicit two-level reuse:
workgroups stage tiles in LDS and invocations keep accumulators/operands in VGPRs.
For an **illustrative**, FP32 `bm × bn × bk` tile, input staging requires
`4*bk*(bm+bn)` bytes and performs `2*bm*bn*bk` FLOPs, ignoring output traffic,
edges and synchronization. Double buffering doubles the staged input footprint;
per-invocation output tiles add VGPR demand. This is useful arithmetic for a later
checkable workload, not a cache-avoidance guarantee. SGEMM adds enough interacting
variables that it should follow the arithmetic foundation.

## 4. First microbenchmark: `fp32_vopd`

**Question:** with identical useful additions and verified wave32, what code does
VOPD scheduling change, do both programs compute the expected result, and can a
qualified instrument resolve their dispatch-time ratio?

The foundation establishes a reliable specimen and measurement process. It does
not claim peak TFLOPS, instruction latency, an internal bank penalty or a game's
performance. The initial loop has scalar/dependency overhead; a twofold kernel
speedup is not an acceptance criterion.

### Independent directory ownership

Proposed layout; these files are **not implemented in this review**:

```text
src/microbench/fp32_vopd/
    CONTEXT.md             question, limits, build/run instructions
    kernel.comp            only this benchmark's shader
    runner.cpp             its Vulkan setup, readback and timestamp handling
    run.py                 its build, qualification and paired-run orchestration
    oracle.py              independent integer closed form
    analyze.py             local ISA checks and block-level statistics
    experiment.json        bounds, cases, profiles and decision rules
    tests/                 this benchmark's fixtures and regression tests
    artifacts/<run-id>/     its immutable build/data/logs/manifests
```

No sibling imports, common microbenchmark library, symlinks or automatic propagation
of fixes. Copying reviewed code is acceptable; thereafter each copy owns its
implementation and qualification. The test suite must explicitly collect nested
microbenchmark tests: current `pyproject.toml` only discovers `tests/` and enumerates
packages, so adding a folder alone does not integrate it.

The repository's recording/profile/device-lease/clock services remain operational
owners; they contain no benchmark-specific shader or oracle. Their hashes must be
recorded too: a shared operational change can invalidate qualification. Duplication
isolates benchmark edits, but cannot isolate the driver, GPU or environment.
This boundary is recorded in [.rules/PROJECT.md](../../../.rules/PROJECT.md).

### Exact useful work and oracle

Use the already investigated mathematical specimen as the first independent copy:
for invocation i, initialize

```text
x0 = 1 + i mod 251        z = 1 + i mod 3
y0 = 3 + (17*i) mod 251   w = 1 + (7*i) mod 5
repeat n times: x += z; y += w
output: (x, y, z, w)
CPU oracle: (x0 + n*z, y0 + n*w, z, w)
```

The CPU computes the closed form with integers and converts once to FP32;
it does not reproduce the shader loop. With `1 ≤ n ≤ 1,048,576`, all intermediate
positive integers are below 2^24, so this case permits bitwise equality.
Use `1 ≤ count ≤ 65,536`, `count*n ≤ 268,435,456`, local size 64 and a tail guard.
Start with `(count,n)=(65,7)` and `(4096,100)`. Keep the existing reserved `(127,13)`
case unexecuted until its designated replication step.

Useful arithmetic is **`2*count*n` additions per dispatch**. Two additions are
not two FMAs; a VOPD encoding is not itself a FLOP denominator. Initialization,
loads, stores and scalar loop work are present in dispatch time and must be reported.
For a later independent-chain or unroll sweep, hold total useful arithmetic fixed
or label the changed budget; qualify each changed shader separately.

### Three acceptance stages

| Stage | Required evidence | Failure action |
|---|---|---|
| CPU/build | Exact oracle bounds, partial-workgroup cases, malformed input rejection, distinct A/A slots, overwrite refusal, shader validation and runner build with warnings checked | Fix this directory; no GPU claim |
| Untimed GPU qualification | Every dispatch readback exact; zero-work, partial-write and corrupt-output controls rejected; device identity and final ISA retained; actual wave32; intended legal pair in B and removed in C | Record failed gate; no timing |
| Timing qualification | Verified clock lease/pin/restore; overhead/resolution pilot; independently executed A/A calibration; then frozen B/C blocks | No runtime conclusion unless all gates pass |

B=`stock-wave32`; C=`stock-wave32-novopd`, same SPIR-V. Check actual physical
registers, instruction sequence, resources, spills, waits and delays, not just
VOPD count. A compiler flag requests a change; emitted code establishes its effect.
For A/A use independent executions in distinct x/y paths even with identical
profile names. Qualify with complete Vulkan status checks, bounded waits,
shader-to-host visibility, and poisoned outputs before **each** dispatch.

Retain source/dirty-tree identity, local dependencies, compiler commands/versions,
SPIR-V, runner, ICD/library, effective profile including `ACO_DEBUG`, device,
raw inputs/outputs, executable statistics/ISA, all samples and every failed case.
Build identity must select a unique output path under this benchmark's artifacts;
a changed build cannot silently replace another case's baseline.

Use the existing [timing methodology](../../../.rules/METHODOLOGY.md): pilot first,
then at least 20 independent balanced A/A blocks with a whole-block bootstrap
95% interval inside `[0.98,1.02]`, followed by the frozen balanced B/C comparison.
Report median within-block `t_B/t_C`, interval, actual sample count and untrimmed
samples. A/A agreement alone does not identify a mechanism or eliminate drift.
Clock permission remains an unmet prerequisite; no grant was applied here.

### What exists today, and what still needs building

The existing `tcc bench canary` implementation lives in
[`src/benchmark/canary.py`](../../../src/benchmark/canary.py) and
[`shaderlab/harness/canary_runner.cpp`](../../../shaderlab/harness/canary_runner.cpp).
Retain it as the historical owner. Its supported modes are build, compile,
validate, qualify and time; inputs include profiles/count/iterations and outputs
include build manifests, raw records, readbacks and executable representations.
A future new CLI should only route to the independent folder; do not make it call
this old benchmark's logic. Command name and packaging are implementation work,
not a command advertised as already available.

The CPU-only [re-audit](BK-002-REAUDIT.json) of the original BK-002 retained bytes
passes: **10 process records, 16 dispatches, 18 readbacks, zero timed dispatches**.
The legal pair is `v5=v5+v7 :: v4=v4+v6`; opposite destination parity and different
same-position source banks are confirmed. All three negative-control kinds remain
detectable. This supports the starting specimen, not qualification of a new copy.
[Original qualification and code identity](../rdna3-behavior/INCREMENTS.md#bk-002--instrument-qualification).

## 5. One mechanism per later folder

These are proposals, not created folders or an open campaign.

| Order / proposed context | Question and controlled change | Reopening condition |
|---|---|---|
| 1 `fp32_vopd` | Exact two-chain specimen and B/C pass effect | Implement independently; pass correctness and timing gates |
| 2 `fp32_dependency` | Dependent versus independent chains at a stated fixed work budget | Foundation qualified; final ISA must preserve the intended dependencies |
| 3 `vopd_register_operands` | Legal pairing opportunities, operand swaps and register choices | Verify physical allocation control; separate legal-pair formation from throughput; no invalid ISA dispatch |
| 4 `lds_bank_access` | LDS address-stride effects at fixed accesses | Independent LDS oracle and synchronization; hold allocation and occupancy constant |
| 5 `cache_reuse_policy` | Hot reused region plus streaming region; sweep footprint and verified policy | Device-local memory, measurable reuse effect, emitted modifier verified, concurrency controlled |
| 6 `gemm_tiles` | Tile reuse versus VGPR/LDS pressure | Correct GEMM oracle and separate register/LDS/traffic accounting |
| Later `cache_multikernel` | Capacity allocation and interference across kernels | Actual controllable partition mechanism plus per-kernel concurrent measurement |

Each folder duplicates what it needs. Improvements to one folder are manually
reviewed before being copied elsewhere. None of these workloads can by itself
attribute the historical RDNA3 launch/review gap to a compiler choice.

## 6. What to study, with small exercises

Use [GLOSSARY](../../GLOSSARY.md) for Portuguese equivalents. Read enough to do the
next exercise; finishing the whole bibliography is not a prerequisite.

| Step | Read / concept | Check that you understand it |
|---|---|---|
| 1 | Glossary: invocation, lane, wave, workgroup, VGPR/SGPR; AMD ISA overview | Explain why 65 invocations with local size 64 creates two workgroups and needs a tail guard |
| 2 | BK-001 claim: FP32, exact integers, oracle | Compute i=2,n=7 by hand: `(24,72,3,5)`; explain why a shared shader/CPU loop could share a defect |
| 3 | AMD §7.6 and ACO `get_vopd_info` / `is_vopd_compatible` | For `v5,v5,v7 :: v4,v4,v6`, obtain src0 banks 1/0, src1 3/2, destinations odd/even; distinguish legality from latency |
| 4 | R15 §3.3; dependency DAG, latency, throughput, ILP/TLP | Draw two separate accumulation chains; explain why enough independent work is needed before calling something a throughput test |
| 5 | GPUOpen [Occupancy explained](https://gpuopen.com/learn/occupancy-explained/) and repository metrics | Explain how more accumulators may expose ILP while increasing VGPR demand; capacity is not achieved occupancy |
| 6 | Methodology: paired blocks, independent A/A, interval and equivalence | Explain why comparing one overwritten file with itself always passes a meaningless null; interpret `[0.99,1.01]` versus `[0.97,1.01]` |
| 7 | R21 §4; cache sets/ways, locality, coalescing, MSHRs | Describe a reusable hot region and a stream; explain why non-temporal does not universally mean cache bypass |
| 8 | R22/R23: profiling and control granularity; R24 Algorithm 1 | Solve the four-way example; separate instruction, warp, block and kernel decisions; distinguish integer linear programming from instruction-level parallelism |
| 9 | R15 SGEMM discussion; tiling and arithmetic intensity | For bm=bn=16,bk=8, derive 1,024 staged input bytes and 4,096 FLOPs; explain what this excludes |

R20 is contextual reading for the distinction between a hardware queue and a
compiler schedule. R24's dynamic hardware design can wait until the static example
is clear. Study scheduling and correctness first, then memory optimization.

## 7. Review record and limits

**MN-001 — DONE (recorded, documentation/source review).** New microbenchmark
implementation and all new GPU measurements are **NOT RUN**. No model constraint
changes: BH-001/BH-002 retain their scoped semantic/static evidence; timing and
physical operand-throughput behavior remain untested.

| Validity gate | Review verdict |
|---|---|
| 1 Identity/input | PASS for notes, pinned source and retained audit inputs; hashes in review-provenance.json. New binary/driver execution identity NOT RUN |
| 2 Effect/null | PASS for the historical emitted-pair check; independent new A/A NOT RUN |
| 3 Coverage/joins | Six notes sources mapped; historical audit retained 10/10 records. No corpus population/join claim |
| 4 Correct execution/timing | Historical final-output/record checks pass offline; no new dispatch, timing, clock grant or clock verification |
| 5 Interpretation/replication | Source, illustrative arithmetic and proposal separated; new runtime replication NOT RUN |

[review-provenance.json](review-provenance.json) records the exact CPU audit command,
session and source hashes; [source-records.json](source-records.json) records paper
retrievals and primary DOI metadata. R21's direct download timed out, but its
institutional PDF passages were read through the browser. Publisher/DOI browser
fetches were intermittently unavailable; Crossref resolved R23/R24 metadata.
R24 Algorithm 1 was also visually checked from a local rendering after browser
screenshot retrieval failed. AMD text extraction emitted PDF color warnings but
completed; the relevant §7.6 text is intact. No paper's entire evaluation is
represented as independently reproduced.

Pre-edit documents have a [preservation manifest](../../attic/2026-09-09/mental-notes-review/preservation-manifest.json)
for history, not scientific evidence. Repository checks are recorded in
[checks.json](checks.json). Existing unrelated work is preserved.

**Next action:** implement and CPU-test only `src/microbench/fp32_vopd/` with its
own build/artifact identity, then qualify its exact outputs and emitted pair.
Timing follows the existing clock-control gate and independent calibration.

---

## Appended 2026-09-09 — the implementation this review called NOT RUN now exists

This review's body is left intact; it was correct when written. Its "**Next
action:** implement and CPU-test only `src/microbench/fp32_vopd/` with its own
build/artifact identity, then qualify its exact outputs and emitted pair" was
carried out the same day and is recorded as
[MB-001](../rdna3-behavior/INCREMENTS.md). Summary of what changed relative to
statements above:

- "these files are **not implemented in this review**" — they are implemented now.
  The layout is as proposed, with one recorded deviation: artifacts live under
  `data/microbench/fp32_vopd/` rather than `artifacts/<run-id>/` inside the source
  folder, because `scripts/lint_repo.py` requires a `CONTEXT.md` in every
  directory under `src/` holding `.py` or `.json`, which a program cannot create
  per run.
- "performance on a new implementation is **NOT RUN**" — still true. No duration
  has been recorded. All four timing gates were exercised and each refused; the
  clock pin still fails on `power_dpm_force_performance_level`.
- The untimed GPU qualification stage, listed here as a requirement, **passed**:
  10 dispatches, 18 bit-exact readbacks under two independent oracles, wave 32 in
  every record, four negative controls rejected per arm, and the predicted pair
  `v_dual_add_f32 v5, v5, v7 :: v_dual_add_f32 v4, v4, v6` present under B and
  absent under C, with destinations odd/even and same-position source banks 1/0
  and 3/2 as this review anticipated.
- The reserved `(127, 13)` case is enforced as reserved: `run.py` refuses it by
  name until its designated replication step.
- Sections 1–3 and 5–6 (the papers, the R24 partitioning algorithm, the later
  folder proposals and the study path) are unchanged and remain proposals, not
  open work.
