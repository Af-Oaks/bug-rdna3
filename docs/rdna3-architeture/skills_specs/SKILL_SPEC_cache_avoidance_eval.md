---
name: cache-avoidance-eval
description: "Profile and evaluate compile-time cache thrashing mitigation (SLC/DLC non-temporal tagging and clause pacing) on RDNA3 hardware using rocprofv2 hardware performance counters."
---

# Skill Specification: `cache-avoidance-eval`

## Purpose & Scope
This skill evaluates the impact of compiler-directed cache management (non-temporal memory tagging, clause budget capping, and LDS software pipelining) on GPU compute kernels and matrix multiplications.

## Hardware Profiling Configuration
Utilize the installed system profiler (`/usr/bin/rocprofv2`) to capture low-level RDNA3 hardware performance counters on `gfx1101`:
- `GL2C_HIT` / `GL2C_MISS`: L2 cache vector request hit and miss rates.
- `L2CacheHit`: Aggregate L2 hit percentage.
- `FETCH_SIZE`: Total kilobyte volume requested from the memory controller.
- `SQC_LDS_BANK_CONFLICT`: LDS memory bank conflict stalls.
- `VALUBusy`: Vector ALU utilization percentage.

## Operational Procedure

### Step 1: Baseline Hardware Counter Capture
Run the unmodified kernel under `rocprofv2`:
```bash
rocprofv2 -i config/counters.txt -d data/results/profiling/baseline/ ./shaderlab/harness/tcc-canary
```
Record baseline `GL2C_MISS` count and overall execution latency.

### Step 2: Apply Compiler Intervention
Compile the kernel under the experimental cache-mitigation profile:
1. **Intervention A (Non-temporal streaming):** Tag writeback buffers with `ACCESS_NON_TEMPORAL` (`SLC = 1`).
2. **Intervention B (Paced clauses):** Constrain `s_clause` aggregation in `aco_form_hard_clauses.cpp` to $\le 4$ loads.
3. **Intervention C (LDS Staging):** Route global memory tile loads through LDS buffers.

### Step 3: Comparative Profiling
Execute the modified kernel under identical clock locks and workload parameters:
```bash
rocprofv2 -i config/counters.txt -d data/results/profiling/treated/ ./shaderlab/harness/tcc-canary
```

### Step 4: Metric Evaluation
Compute the following performance metrics:
1. **Cache Miss Reduction:** $\Delta \text{Miss} = \frac{\text{GL2C\_MISS}_{\text{base}} - \text{GL2C\_MISS}_{\text{treat}}}{\text{GL2C\_MISS}_{\text{base}}}$.
2. **Bandwidth Savings:** Reduction in `FETCH_SIZE`.
3. **Execution Latency Ratio:** $\frac{t_{\text{treated}}}{t_{\text{baseline}}}$.
Verify that cache miss reduction translates to arithmetic throughput gain without register spill regressions.
