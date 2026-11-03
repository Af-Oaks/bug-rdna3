# MB-043 — per-invocation LDS barrier control

Question: can the same per-invocation LDS atomic work and exact output be
qualified with and without workgroup barriers, without relying on another
invocation's writes? This is an untimed control for MB-015b's unsynchronized
neighbor access; it does not replace a cross-lane communication benchmark.

The [Turing microbenchmark report](https://arxiv.org/pdf/1903.07486), §3.6 and
figure 3.11 (PDF pages 33–35), varies a thread-index stride when studying shared
memory contention and uses a synchronized pointer chase for bandwidth. Its CUDA
instructions, bank geometry and reported timings are not transferred to RDNA3.
This design uses independently written GLSL; no paper code is copied.

The [GLSL shared-variable specification](https://docs.vulkan.org/glsl/latest/chapters/variables.html#shared-variables)
states that unsynchronized accesses by different invocations to the same shared
location are unordered. The [GLSL 4.60 specification](https://registry.khronos.org/OpenGL/specs/gl/GLSLangSpec.4.60.html)
§8.17 describes an invocation observing its own prior writes. Each of 64 lanes
therefore owns `lid * stride` (stride 1–64, array 4096 words), a unique index;
all lanes including tail lanes execute every workgroup barrier. Initial writes
are followed by a common barrier. Each step atomically exchanges zero into its
own slot, optionally performs a barrier, atomically reads via OR-zero, adds the
read zero and the same two useful input increments, then optionally performs a
second barrier. Shared atomics are used because core GLSL does not permit the
`volatile` qualifier on `shared` variables; atomic access keeps an observable
LDS operation but adds atomic semantics and cannot stand in for ordinary LDS
load/store cost.

Freeze: four steps per loop pass, `BARRIER=0/1` with `STRIDE=1` for the
barrier contrast, plus `STRIDE=1,2,4,8,16,32,64` with barriers enabled for
an access-spacing ladder. Compile actual wave32 and wave64 for ACO and LLVM,
and the supported ACO no-scheduler profile. Each variant must retain LDS
operations in final ISA, produce exact output through both oracles, and catch
an extra-add fault on all valid invocations. Count the emitted LDS and barrier
instructions in the work loop; reject a purported matched comparison if work
counts differ other than barrier and their required waits. Distinct bank
mapping, scheduler and resource effects remain to be inspected, not assumed.

Timing is blocked until the final-ISA operation gate is frozen and passes,
the requested clock grant and device isolation gates pass, and A/A calibration
is recorded. A dispatch timestamp measures the complete kernel, including
initialization, loop control and atomic semantics; it cannot directly yield a
single barrier's latency or prove an LDS bank topology.

## Post-pilot gate freeze

The initial five-profile pilot retained no LDS instruction in any barrier-off
case and retained LDS in all barrier-on cases. Barrier-on final ISA used four
`ds_store_b32`, four `ds_load_b32` and 16 scalar FP32 add slots in the work
loop for each of the seven tested strides. Source-level atomic operations
became ordinary LDS loads/stores in those final encodings. Freeze these three
counts as a diagnostic work-loop gate **after** observing the pilot; re-run
qualification and the extra-add fault with a fresh label. This confirms the
gate on the recorded compiler builds but is not held-out validation. The
barrier-off case is expected to fail the LDS gate and must not be timed as a
matched pair.
