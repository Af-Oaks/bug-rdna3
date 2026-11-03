# MB-044 — per-invocation LDS with shared-memory ordering

MB-043's barrier-off shader passed exact output but all five compiler/wave
cases emitted no LDS work. Test whether explicitly ordering shared memory can
retain the same per-invocation LDS instructions without a workgroup control
barrier. This is an untimed source-level candidate, not a performance claim.

Copy MB-043's unique per-lane slot, uniform initialization barrier, four steps,
stride bounds and exact output. Add `memoryBarrierShared()` after each exchange
and after each OR-zero in **both** `BARRIER=0` and `BARRIER=1` variants; retain
the optional workgroup barriers at the same points. Every invocation accesses
only its own slot, so inter-invocation synchronization is not needed for
correctness. GLSL defines `memoryBarrierShared()` as ordering shared-memory
transactions issued by one invocation, and `barrier()` additionally controls
workgroup execution; see the [GLSL specification](https://registry.khronos.org/OpenGL/specs/gl/GLSLangSpec.4.60.html).
The memory barriers themselves are additional common work and may be lowered
or optimized differently in the two variants.

Freeze the same pilot-informed gate as MB-043: four `ds_load_b32`, four
`ds_store_b32` and 16 scalar FP32 add slots in the work loop. Compare both
barrier values at stride 1 across stock ACO wave32/wave64, ACO wave32 with the
scheduler disabled, and RADV LLVM wave32/wave64. Inspect the exact barrier and
wait encodings and resource use. An absent or changed LDS operation fails the
matched-work gate; matching opcode counts alone do not prove equal scheduling
or isolate barrier cost. Both output oracles and the extra-add negative fault
are required. Timing remains blocked until these gates and the separate clock,
isolation and A/A requirements pass.

## Stride extension frozen before qualification

Run the same source with strides 1, 2, 4, 8, 16, 32 and 64 in each barrier
mode across the same five profile/wave slots. Since `lid` is in 0–63, every
`lid * stride` is distinct and at most 4032; the 4096-word array covers all
addresses. Require the existing four-load/four-store/16-add loop gate and
exact outputs per case. This varies address spacing and allocated shared
memory, so register use, LDS capacity, wait scheduling and bank mapping must be
reported separately; source stride is not evidence of measured bank conflicts.
Faults at stride 1 and partial-workgroup coverage are checked separately.
