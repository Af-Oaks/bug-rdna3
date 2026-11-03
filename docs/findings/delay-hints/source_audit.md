# Delay-hint source audit — scoped corrections

Reviewed 2026-09-08 against Mesa `6e3d8057357e9375952343c6ed7bc4ef0237f5c7`, version `26.1.0-devel`. This replaces the broader original claims; [reviewed findings](FINDINGS.md) distinguish source facts from observations.

| Claim cleared for use | Primary source and boundary |
|---|---|
| Delay hints are optional scheduling information; they are not a replacement for every correctness-critical wait | [ACO delay pass](../../../lib/mesa/src/amd/compiler/aco_insert_delay_alu.cpp), opening comment and dependency tracking; supplied AMD RDNA3 manual §§5.7/16.5 |
| Wait insertion and NOP handling precede delay insertion; clause formation precedes delay combination | [ACO interface](../../../lib/mesa/src/amd/compiler/aco_interface.cpp), compilation pass sequence |
| The inspected emission path prioritizes trans, then VALU, then SALU when only two conditions fit | [emit_delay_alu](../../../lib/mesa/src/amd/compiler/aco_insert_delay_alu.cpp); not a claim that every architectural dependency code is generated |
| Ordinary eligible SALU instructions can leave one modeled cycle to encode | [get_perf_info](../../../lib/mesa/src/amd/compiler/aco_statistics.cpp) plus delay update/emission; opcode and architecture exceptions prevent universal SALU latency claims |
| A narrow trans-use hazard can cause a prior dependency wait and change later delay tracking | [VALUTransUseHazard](../../../lib/mesa/src/amd/compiler/aco_insert_NOPs.cpp), explicit `gfx_level < GFX11_5`, trans/VALU-distance and use checks; absence in a sample is not proof of the cause |
| Final hints can combine dependency information under distance/basic-block constraints | [combine_delay_alu](../../../lib/mesa/src/amd/compiler/aco_insert_delay_alu.cpp); final combined fraction is not a before/after optimization gain |

The supplied manual has an August 15, 2023 cover despite a February filename. Its reserved-code labels are not entirely consistent between sections. Keep code 8's interpretation marked ambiguous; do not call this a verified vendor erratum or use non-observation to resolve it.

Hints may permit other ready-wave issue and can overlap issue of another instruction. That does not establish zero total performance effect, a fixed penalty per hint, or a measured concurrency loss when removed. Preserving required waits and validating execution remains necessary for any future hint ablation.
