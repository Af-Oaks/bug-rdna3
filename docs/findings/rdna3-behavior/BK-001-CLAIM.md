# BK-001 — frozen FP32 ADD claim and oracle

2026-09-08 · DONE (recorded before implementation). Design is exploratory/uncommitted; no preregistered claim is made. Behavior ID: BH-001. Target gfx1101 / RX 7800 XT, vendor 0x1002, device 0x747e; compiler source pin remains Mesa 6e3d8057357e9375952343c6ed7bc4ef0237f5c7. Runtime tool/build identities are frozen separately after the instrument is built.

## Expected A

AMD R01 §7.6 specifies legal wave32 paired X/Y execution and operand restrictions. For this specimen, two independent FP32 addition recurrences must produce the following outputs; a kernel speedup is not part of that semantic claim.

For invocation i, initialize `(x,y,z,w) = (1+i%251, 3+(17*i)%251, 1+i%3, 1+(7*i)%5)` as FP32. Repeat `x=x+z; y=y+w` n times, then store `(x,y,z,w)`. The independent CPU oracle uses integer closed forms `(x0+n*z, y0+n*w, z, w)` converted to FP32; it does not replay the shader loop.

Require 1 <= count <= 65536, 1 <= n <= 1048576, and count*n <= 268435456. All positive integer intermediates are below 2^24 and therefore exactly representable as FP32; no denormals, overflow, cancellation or NaN input is involved. Compare all four output components bit-for-bit. All invocations and every dispatch readback must pass. Inputs and final raw outputs are saved with hashes; retained per-dispatch verdicts identify each checked repetition.

Controls: overwrite output with NaN before each dispatch; zero-work control skips dispatch; partial-write control leaves the last invocation unwritten; corrupt-output control changes one result before validation. All must fail the exact oracle. Ordinary malformed/zero-work-size arguments are rejected before Vulkan initialization.

## Observed B and falsifier

NOT RUN at freeze. A wrong output from verified legal paired ISA on the selected device is a candidate discrepancy only after independent oracle, resource binding, mode, execution and build-identity checks. First eliminate an instrument or compiler error; reproduce before alleging hardware/document inconsistency. A missing VOPD pair is a failed compiler effect control, not an AMD semantic failure.

## Compiler contrast and timing boundary

Compile the same specimen under stock-wave32 and stock-wave32-novopd. Require actual pipeline executable subgroup size 32, a legal intended paired ADD in the first, removal in the second, and identical useful work. Save driver executable properties/statistics and internal representations alongside command/build/profile identity. Relevant constraints: ACO schedule_vopd follows RA and precedes other scheduling/wait/hint passes; downstream differences can mediate the total pass effect.

A/A and B/C timing remain gated by clock access, correctness and instrument qualification. B/C reports a pass-effect ratio, not direct proof of internal parallelism or a universal 2x expectation. No discriminating internal cycle model is frozen: hardware-parallelism falsification by aggregate timing is explicitly unidentifiable here.

Initial qualification cases: count=65, n=7 (partial workgroup), then count=4096, n=100. Reserved input case: count=127, n=13; its oracle is fixed by the same formula before any output is seen. Validation mode records no timing. A later timing pilot must freeze the sample budget and work before confirmatory data.

Gate verdicts at claim freeze: identity/source PASS; effect/null NOT RUN; coverage N/A; correct execution/timing NOT RUN; interpretation boundary recorded, replication NOT RUN. Next: BK-002 qualifies the instrument. Sources: [R01/R04](../../BIBLIOGRAPHY.md), [behavior model](MODEL.md), [kickoff](../../plans/RDNA3_BEHAVIOR_KICKOFF.md).
