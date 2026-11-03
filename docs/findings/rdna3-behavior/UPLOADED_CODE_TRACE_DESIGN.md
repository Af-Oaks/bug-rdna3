# Synthetic trace probe for relocated shader bytes

Question: can the existing Mesa RADV per-submit RGP trace capture the relocated
code object for one headless, untimed MB-047 synthetic dispatch? This is a
trace-instrumented compiler profile, not a claim that it is identical to an
untraced workload. Mesa commit `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`
copies the relocated shader into `shader->code` (`radv_shader.c:2619–2642`),
and `radv_sqtt_layer.c:1472–1489` supplies those bytes to the code-object
record. Its shared Vulkan runtime reads `MESA_VK_TRACE_PER_SUBMIT` and the
SQTT layer handles individual submissions. This source inspection motivates a
test; it does not prove a trace was captured or that tracing leaves generated
code unchanged.

Use the existing independent mechanisms owner, device lease and deterministic
input/oracles. Compile MB-047 `MODE=0,PATTERN=1,FAULT=0`, then perform one
64-invocation, 64-step validation with zero warmups and one readback under a
new explicit stock LLVM tracing profile. Retain the exact trace and session
environment, code-object ELF and hashes. Require a valid RGP code database,
one unambiguous compute code object, matching GPU and wave size, and exact
output; inspect executable `.text` with `llvm-objdump`. Never use traced runs
as timing or silently identify them with earlier untraced executions. The
driver writes its trace in `/tmp` using a second-resolution name; snapshot
before/after and refuse ambiguous or preexisting files. Preserve failed runs.
