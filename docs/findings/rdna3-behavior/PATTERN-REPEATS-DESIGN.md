# Pattern repeat handling requalification

The pattern owner's digest and feature extraction ignored RADV's compressed
instruction-repeat annotations. Expand valid bounded repeats within this owner
before hashing, feature extraction and loop-pointer counting, rejecting orphaned,
malformed and excessive markers. Test compressed/expanded equality, distinct
repetition counts, load-to-wait distances and loop-load counts.

Re-run the existing `ilp-bracket-v2` manifest with stock ACO and LLVM wave32,
using distinct compile/validation records, normal exact outputs and the existing
negative controls. Retain failed signatures. Compare the historical and updated
outputs without rewriting prior artifacts. This is untimed qualification; it
does not retroactively validate old comparisons, establish dynamic instruction
counts or change the hardware model.
