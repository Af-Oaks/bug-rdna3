# Metrics — definitions, units and limits

Use these definitions in both arms. [Methodology](METHODOLOGY.md) owns acceptance and statistics; results and their validity status live in `docs/findings/`, never here.

## Primary measurement table

| Quantity | Definition / unit | What it tells us |
|---|---|---|
| Coverage | Requested, replayed, emitted and paired counts, with failures/duplicates by stage/profile | Whether the population changed; preserve each denominator |
| Subgroup transition | Actual `subgroup_size` in A and B | Whether the wave preference changed this executable |
| VOPD presence | `count(D > 0) / count(valid stages)` | Stage prevalence; report per actual wave size |
| VOPD encoded fraction | `D / V`, where D is VOPD instructions and V is ACO's VALU instruction count including VOPD | Share of encoded VALU instructions that contain a dual operation; not pair capture efficiency |
| Paired-operation fraction | `2D / (V + D)` for the supported counting model | Fraction of elementary vector operations represented by dual instructions; not FP32 utilization |
| GPU-time ratio | `t_treatment / t_control` at identical useful work | Primary runtime effect; lower is faster |
| Time reduction | `100 × (1 − t_treatment/t_control)` percent | Reduction relative to control time |
| Speedup | `t_control / t_treatment` | Do not confuse a 10% time reduction with a 10% speedup |

If a denominator is zero or a counter is unsupported, report missing/not applicable. A wave64 zero VOPD count is structurally expected. The participation formulas count operations, not FLOPs: different vector opcodes do different work.

Check representative disassembly and [ACO statistics](../lib/mesa/src/amd/compiler/aco_statistics.cpp) at Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`. If disabling pairing changes other instructions, `VALU(C) − VALU(B) = VOPD(B)` need not hold exactly. Use it as a diagnostic identity under otherwise unchanged operation counts, not a universal gate on the hardware rule.

## Resources and occupancy

| Field | Meaning and treatment |
|---|---|
| `vgprs` | Driver-reported register use; derive physical allocation with mode-specific rounding |
| `max_waves` | In this RADV revision, wave32-equivalent capacity slots: `physical_waves × subgroup_size/32` |
| Physical-wave capacity | `max_waves / (subgroup_size/32)`; upper bound under the driver model |
| Lane capacity | `physical_wave_capacity × subgroup_size`; potential lane slots, not active lanes or work completed per cycle |
| `sgprs` | Informational on RDNA; fixed allocation means SGPR use does not independently limit this driver's RDNA occupancy model |
| `lds` | Shared-memory allocation; interpret alongside workgroup size, stage and CU/WGP mode |
| `scratch`, spills | Memory/resource pressure indicators; not interchangeable with a direct per-SIMD occupancy cap |

Source: [radv_get_max_waves](../lib/mesa/src/amd/vulkan/radv_shader.c), [ac_gpu_info](../lib/mesa/src/amd/common/ac_gpu_info.c). Do not compare `max_waves = 32` to a physical limit of 16 without undoing its normalization. The raw field uses a common wave32-equivalent unit across modes; it is meaningful in that unit, not as a physical-wave count.

For the **Navi 32 VGPR-only illustration**, let R be per-thread VGPR demand, W the actual wave size, P the physical wave64 register count, and g the physical allocation granularity. Assuming P=768, the verified source constants give:

```text
W = 32: g = 24; physical register capacity = 1536
W = 64: g = 12; physical register capacity = 768
allocated = g × ceil(R/g)
VGPR-only wave capacity = min(16, floor(physical register capacity / allocated))
```

The implementation first rounds to 8/4 architectural units then to 24/12 physical units; those steps give the same result here because the latter granularities are multiples of the former. R=0 needs separate handling. Kernel-reported capacity takes precedence over hardcoded fallback values; record actual device properties before a quantitative occupancy claim. LDS/workgroup constraints can lower these maxima.

| Actual mode | VGPR demand interval | Rounded allocation | VGPR-only physical waves/SIMD |
|---|---:|---:|---:|
| wave32 | 1–96 | 24–96 | 16 |
| wave32 | 97–120 | 120 | 12 |
| wave32 | 121–144 | 144 | 10 |
| wave32 | 145–168 | 168 | 9 |
| wave32 | 169–192 | 192 | 8 |
| wave32 | 193–216 | 216 | 7 |
| wave32 | 217–240 | 240 | 6 |
| wave32 | 241–256 | 264 | 5 |
| wave64 | 1–48 | 12–48 | 16 |
| wave64 | 49–60 | 60 | 12 |

This is derived capacity arithmetic, not a measured timing staircase. Crossing every 24-register allocation boundary does not necessarily reduce waves: wave32 remains capped at 16 through 96 VGPRs. There is no universal “145 VGPRs makes wave32 faster” threshold; allocation staircases are discrete, both modes can have different demand, and execution bottlenecks are not fixed by lane count.

For headroom, report **register reduction needed to reach a higher capacity**, and only when VGPRs bind. Record tied limiters instead of forcing a single winner. APRP in Shobaki et al. is an occupancy-aware scheduling cost concept; adapting it requires gfx1101 limits, not copying their gfx906 thresholds.

## Descriptive static metrics

| Metric | Definition / caveat |
|---|---|
| Code size | Bytes emitted; not runtime |
| `instructions`, VALU/SALU/VMEM/SMEM, branches/copies | Static compiler counts; not execution frequencies, traffic bytes, or stall cycles |
| `inverse_throughput` | ACO model of cycles per wave64-equivalent work, already wave-size normalized; depends on modeled parallelism/latencies |
| `latency` | ACO modeled latency, not a GPU timestamp |
| `S_DELAY_ALU` density | Hint instruction count divided by a named final-assembly instruction denominator; keep memory waits and NOPs separate |
| Hint dependency fields | Decode `INSTID0`, `INSTSKIP`, `INSTID1`; classify dependencies, not fixed total stall time |
| Adjacent pairing candidates | Diagnostic occurrences under a partial legality model; overlapping candidates are not simultaneously achievable pairs |
| Compile duration | Time to compile under controlled CPU/threads/cache conditions; not steady-state GPU execution or automatically in-game stutter |

Do not sum `inverse_throughput` over pipelines into a game-runtime estimate: there are no dynamic execution weights. Its parallelism approximation can be wrong; the direction of comparative error is not established by its comment about overestimating parallelism. Cross-backend ACO-only counters are missing under LLVM, even if the parser stores zero.

`S_DELAY_ALU` packs `INSTID0` in bits 3:0, skip in 6:4 and `INSTID1` in 10:7. Dependency codes identify preceding issued instructions or specific SALU delays. Counting fields or summing dependency distances cannot reconstruct elapsed stalled cycles. It may have zero issue overhead and can enable other waves to run. Consult RDNA3 §§5.7/16.5 when decoding reserved values; the manual contains wording inconsistencies. It is forbidden inside VALU clauses, not categorically inside every clause.

## Measured GPU and frame timing

M3 uses GPU timestamps, with recorded timestamp period and enough work to exceed resolution/overhead. The Fossilize executor brackets a batch, divides elapsed time by iterations, and stores per-repetition averages; the canary prototype timestamps individual dispatches. Name which instrument and unit produced the data. Retain untrimmed repetitions and use balanced repeated runs; default one-sided trimming is a secondary statistic only.

Report failure/timeout coverage, input validation, actual invocation budget, workgroup size, warmup, repetitions, order and drift. Native Vulkan compute is the current candidate scope; graphics and arbitrary D3D12 heap-based shaders are not covered by the existing path.

For M2, report scene-specific average FPS and raw frametime percentiles. Name `1000/p99(frametime)` accurately. Keep >200 ms frames available for stutter analysis because the current parser's automatic exclusion can remove genuine events. Hardware counters/SQTT may explain a result later, but trace availability does not imply every cache-hit/stall metric is available on this device/tool version.

## Counting units

Count process calls, retained artifacts, timed dispatches and oracle readbacks
separately; repeated dispatches followed by one readback are one oracle check.
The delay-hint combined-skip fraction describes final encoding structure, not
the share of original hints removed or any instruction-cache saving.
