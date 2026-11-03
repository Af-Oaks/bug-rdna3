# Current research — Track A weak spots, with replays independent

> **Current user scope, 2026-11-01:** The active task is the
> [microbenchmark-only suite goal](plans/RDNA3_MICROBENCH_SUITE_GOAL.md).
> The prior two-track material below is preserved as history and is not the
> current work queue. The [suite inventory](findings/rdna3-behavior/MICROBENCH_SUITE_INVENTORY.md)
> maps existing cases and gaps.
> **Assembly identity correction (2026-11-02):** LLVM assembly digests identify
> the driver-reported representation, not independently captured uploaded
> bytes. Symbolic branch encodings demonstrate the limitation; output checks
> remain separate evidence. [Correction](findings/rdna3-behavior/INCREMENTS.md#correction--reported-llvm-assembly-versus-uploaded-code-2026-11-02).
> **MB-047 (2026-11-02):** Predicate-observable branch/select pilots pass all
> 30 output cases and ten alternating-predicate fault cases. A pilot-informed
> structural census passes 24/30; LLVM branch layouts need a control-flow-aware
> audit. Timing is blocked. [Record](findings/rdna3-behavior/INCREMENTS.md#mb-047--predicate-observable-branchselect-pilot-2026-11-02).
> **MB-046 (2026-11-02):** The cross-lane stride sweep now holds reported LDS
> allocation at 16 KiB in 35/35 cases, passes output and loop checks, and
> detects five stride-1 wrong-neighbor controls. Added entry work and changed
> code remain confounders; NIR address/dataflow checks pass all 35 cases,
> while final-ISA dataflow and timing are open. [Record](findings/rdna3-behavior/INCREMENTS.md#mb-046--fixed-allocation-cross-lane-lds-control-2026-11-02).
> **MB-045 (2026-11-02):** A synchronized cross-lane LDS exchange passes
> 35/35 stride/profile work and output checks; a same-count wrong-neighbor
> fault is caught on all 65 active outputs in five partial-workgroup tests.
> Timing and a complete emitted dataflow audit remain open. [Record](findings/rdna3-behavior/INCREMENTS.md#mb-045--synchronized-cross-lane-lds-control-2026-11-02).
> **MB-044 (2026-11-02):** 70/70 ordered per-lane LDS stride/profile cases
> pass static-work and exact-output checks; ten stride-1 cases also pass a
> 65-invocation tail and fault controls. Emitted barriers and waits differ by
> compiler/wave size; no timing was run. The prior MB-015b barrier-cost claim
> is withdrawn because its barrier-off neighbor reads are unsynchronized.
> [Correction and evidence](findings/rdna3-behavior/INCREMENTS.md#mb-015b-correction--unsynchronized-neighbor-access-2026-11-02).
> **MB-040 (2026-11-02):** 12/12 grouped/interleaved compiler cases passed the
> eight-exp/48-FMA loop gate and exact output; all 12 extra-step faults were
> caught. Static wait counts are in [INCREMENTS](findings/rdna3-behavior/INCREMENTS.md#mb-040--same-work-transuse-placement).
> MB-042 now has same-profile close/wait and long/no-wait LLVM wave64 cases,
> with matched output and FMA counts but different VGPRs, code size and filler
> dependencies. See [MB-042](findings/rdna3-behavior/INCREMENTS.md#mb-042--post-consumer-marker-for-transuse-spacing).
> MB-041's interleaved LLVM case has eight vector instructions and no wait
> on every exp path, while ACO remains close/wait. Its grouped LLVM case has one
> long path, so its same-profile all-close control failed. See
> [MB-041](findings/rdna3-behavior/INCREMENTS.md#mb-041--longer-same-count-transuse-spacing).
> Timing awaits E3/E4.
> The independent shader-cache repairs are CPU-tested and GPU-qualified. The fp32-vopd owner now provides an untimed
> backend comparison, demonstrated on ACO/LLVM and enabled/disabled VOPD. The
> separate mechanisms owner now supports untimed comparisons, with all 20
> existing ladders checked under ACO and LLVM. Four LLVM MB-023b signatures
> failed. New MB-026 checks distinct inputs at both wave sizes; a GPU-injected
> inverted predicate now fails both oracles in all eight combinations. Pattern
> and operand owners now also compare ACO/LLVM independently. MB-027 and
> MB-028 add lane-spacing ladders; both passed 28 untimed backend/wave output
> and broad-signature cases, and MB-028 rejected a wrong-address fault in all
> eight tested combinations. MB-029 caught a swapped-address fault missed by
> an aggregate-residual control in all eight tested combinations; repeated input
> values still hide some address errors. MB-030 uses an address-unique probe
> and detected its wrong-address control in eight combinations. The compilers
> reduced four source reads to one in its one-offset case, so matched emitted
> memory operations and address-work controls remain open. MB-031's volatile
> form retains four probe loads in ACO but only one in LLVM for range 0; the
> NIR/LLVM IR contrast is a static lowering lead needing an observable-value
> discriminator, not a demonstrated correctness failure. MB-032 adds matched
> source-level dependent versus independent index reads at two probe sizes;
> emitted scheduling and checking work remain confounders.
> MB-033 adds stored full-cycle permutation pointers and an independent-address
> control across three probe sizes; qualification is untimed, and the LCG is
> deterministic rather than a uniformly randomized permutation.
> MB-034's serial affine chain was folded to one composite update under both
> compilers and both wave sizes, so its matched-work mechanism gate failed and
> timing is explicitly blocked. Matched integer-chain timing remains open.
> MB-035 now provides a nonlinear, host-checked integer-chain candidate with
> matching audited multiply/shift/XOR counts in eight compiler/wave/mode cases;
> an enforced pre-timing ISA gate and timing protocol are still open.
> MB-036 adds FP32 serial/independent chains and found compressed-repeat
> undercounting in the mechanisms parser; its fix is requalified. A confirmed
> analogous digest collision in `pattern_attack` is now repaired separately;
> its 44-case ACO/LLVM manifest passed fresh untimed qualification and outputs.

Updated 2026-10-26. The earlier ordering is preserved in
`docs/attic/2026-10-26/pattern-attack-start/docs/currentResearch.md`.
The [active goal](plans/REPLAY_MICROBENCH_GOAL.md) runs two tracks and joins them only after both mature.

## Now: A1 VOPD for and against code

**Question:** when do operand bank/parity/literal constraints and register allocation stop an
otherwise useful wave32 VOPD pair, and can one source or ACO change recover it without raising
register pressure enough to lose capacity? Start with compile-only and exact-output cases. Do not
claim a performance loss or gain until the pinned-clock A/A timing gate passes.

**Input:** [MB-021's pattern spec and generator](findings/rdna3-behavior/INCREMENTS.md#mb-021--corpus-pattern-generator-and-register-capacity-ladder-static-only),
[AMD ISA](BIBLIOGRAPHY.md), pinned Mesa/ACO, the existing `fp32_vopd` qualified canary. Elden Ring
and SOTTR remain separate pattern sources; Cyberpunk is a control. The saved sample CSVs lack a
corpus-source hash and describe static shaders, not hot draws. The distance column means VMEM
load→next `vmcnt` wait.

**Open increment (MB-022):** six source-level bank/parity/literal fixtures are frozen in
`src/microbench/vopd_operands/`; eleven actual shaders per arm now compile and pass exact-output
checks. Ten per arm pass their static signatures. Equal 257 literals form one extra VOPD pair versus 257/259 at the same 24 VGPR capacity.
The eleventh SGPR-plus-literal probe compiled to a VGPR-plus-literal `v_fmaak_f32`, so its targeted
signature failed under both profiles. A useful-work shared-source probe paired after ACO swapped
operands; its corrected-output version passed both exact oracles. An actual parity/bank-blocked
emitted case remains open. Next, materialize those constraints in actual emitted code;
then try one operand-allocation or source change. A failed signature stays a failed case, not a
zero cost. Timing and a remediation result remain goal requirements after E7 qualification.

## State and gates

| Track | Current evidence | Next gate |
|---|---|---|
| A — synthetic weak spots | MB-013…020 mechanism ladders; MB-021: 32/32 kernels per wave size exact-output validated. MB-022: 11/11 A1 kernels per profile exact-output validated, 10/11 targeted static signatures; equal-literal VOPD effect materialized, SGPR signature failed. A separate exact-output shared-source probe paired through operand swapping. No new cost measured. | Finish MB-022 parity/bank/SGPR probes and remedy; then A2 hazards, A3 cache, A4 timed occupancy, A5 one improvement per found loss. |
| B — real frames | AC6 three combo scenes replayed; per-frame timing and named pipeline effects are the pilot. No per-draw SQTT decoder. | Three gameplay combo scenes each for Elden Ring offline/EAC-off, SOTTR and Cyberpunk as available, with fidelity and same-frame profile checks. |
| Join | Not yet eligible. | Freeze named-pipeline predictions from mature Track A, then check on Track B frames. |

`tcc gpu env --check` on 2026-10-26 failed clock write access (E3), persistent udev grant
(E4), and exclusive access (E6). The user must review and run
`sudo bash scripts/install_gpuclock_grant.sh` and close the listed clients before any E7-gated
timing; agents never perform that root step. Confirmatory timing also needs the recorded pin-hold
proof, resolution pilot and balanced A/A. Disk had 21 GB free, just above the 20 GB floor; check
it again before runs or captures. Limits: ≤15 threads, no replay input in Track A.

Use [WORKFLOW](../.rules/WORKFLOW.md), [METHODOLOGY](../.rules/METHODOLOGY.md),
[METRICS](../.rules/METRICS.md), [INCREMENTS](findings/rdna3-behavior/INCREMENTS.md), and
[MODEL](findings/rdna3-behavior/MODEL.md). Previous A1.2/A1.3 population work remains recorded
there; it is not the next selected increment under the 2026-10-26 user decision.
