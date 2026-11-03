# MB-032 — dependent and independent indexed reads

Question: do two source variants with the same expected address sequence and
useful additions compile into distinct dependent versus independent read
patterns? The address-unique probe from MB-030 supplies word `k ^ 0xa5a5a5a5`.
For each invocation, element index starts at `(gid * 64) & mask` and advances
by 67 modulo the power-of-two element count. A dependent mode reconstructs the
next index from the loaded word; an independent control calculates each index
from the loop counter. Both compare every loaded word against the expected
index and propagate mismatches into the existing exact output. Four source
reads and four vector additions occur per loop group.

Use 4,096-element (64 KiB) and 1,048,576-element (16 MiB) probes; the probe
size is a chosen footprint, not evidence of cache residency. Four source reads
represent 16 logical bytes per invocation per four steps if emitted and
executed. Source-level equality does not guarantee the same instruction count,
waits, work overlap, or compiler scheduling. Checker and index computations
are confounders. The dependent chain reconstructs the current index from a
unique-value word and applies arithmetic: it is not a stored pointer array.

For both probe sizes run dependent and independent modes under stock ACO and
LLVM at wave32/64, with 64 invocations and 256 steps. Require output and three
baseline fault controls, compare exact final-code identities between compile
and validation, inspect loop load/wait/dataflow, and flag any missing target
signature. A deliberate wrong-address control at 16 MiB must fail both
oracles in all eight mode/backend/wave combinations while normal cases pass.
No timing, single-load latency, cache-level attribution or physical traffic
claim is planned. A separate future controlled timing study would require the
environment and clock gates plus an appropriate overhead control.

Research basis: Abdelkhalik et al., [Ampere study](https://arxiv.org/html/2208.11174),
§IV-B uses dependent memory reads, on-device clocks and NVIDIA cache controls.
This adapts the dependency contrast only: it uses Vulkan compute, different
probe data, dispatch-level tooling, and does not copy PTX or infer NVIDIA
cache behavior on RDNA 3. Inspect emitted ISA for each claim as their §IV does.
