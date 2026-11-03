# MB-031 — volatile equal-load locality control

Question: does volatile access preserve four probe reads per four steps across
the indexed-locality ladder, including the one-offset case? Start from MB-030's
shader and probe; add only the volatile memory qualifier. Hold the 16 MiB
unique-valued probe, index formulas, four source reads, exact outputs, range
values 0/2/4/8, and ACO/LLVM wave32/64 slots fixed. Verify the SPIR-V volatile
decoration and retained ISA; volatile may also change cache policy, scheduling,
registers or encoding and is not necessarily an equivalent performance workload
to the unqualified version.

Use a 64-invocation × 256-step untimed qualification, so each lane traverses
all 256 source offsets in the largest range; still do not infer dynamic memory
traffic from source addresses. Each arm must pass both oracles and the normal
probe-free negative controls. The deliberately wrong `index ^ 1` shader must
fail both oracles for all 64 lanes in each backend/wave and range endpoint.
The signature goal is at least four probe loads in the loop, verified from the
final assembly, not merely a broad count which includes the initial input load.
Report cases that do not qualify; do not replace a missing instruction with a
zero or call a generic error an expected mismatch.

The GLSL 4.60 §4.10 and the [SPIR-V specification](https://registry.khronos.org/SPIR-V/specs/unified1/SPIRV.html)
describe volatile access semantics; the actual Vulkan implementation's
lowering and cache behavior require inspection rather than assumption. No
timing, physical bandwidth or cache-residency conclusion is in scope.
