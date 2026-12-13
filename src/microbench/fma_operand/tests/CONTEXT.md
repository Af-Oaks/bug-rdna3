# MB-065 CPU checks

These tests cover the independent oracle, exact source-class/chain static ISA
gate against hashed simulated Navi31 compiler listings, SPIR-V compilation and
validation, the source-addressed runner and shader builds including tampering, compile orchestration, positive/negative validation with simulated process output,
and independent extended-stamp/clock-path checks on a different simulated specimen and retained MB-065 compiler listings before/after the input guard. Whole-loop tests reject extra control work, changed operands and inconsistent mappings, preserve comparison hashes, and check the retained paired/fault compiler listings. Recorded-pair calibration tests (`test_calibration.py`) check `calibration.py` frequency fitting, conservative GCD resolution bounds, epoch reversal/aliasing rejection, and 13 fault modes against retained target ISA fixtures. They do
not execute a GPU shader or establish timing, target-device ISA, fault rejection
on hardware, or clock-twin qualification.

## Known problems, costs, and things I would flag

SPIR-V tests skip when compiler tools are unavailable; the runner build test
skips without g++. Simulation is not target hardware evidence.
