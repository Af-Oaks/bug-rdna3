# MB-036 follow-up — compressed assembly repeats

The initial 10-case MB-036 comparison gave one broad-signature failure because
the retained RADV assembly uses `(then repeated 1 times)` after an instruction.
Offline review also found that the mechanisms owner's prior code digest ignored
repeat annotations, allowing instruction sequences with different repetition
counts to have the same digest. Earlier records remain preserved; their digest
is not sufficient to distinguish such cases.

Change the mechanisms owner alone to expand valid repeat annotations before
signature, mnemonic and encoding-based digest computation; reject malformed,
orphaned and excessive annotations. Re-run the same five profile slots, two
source modes, 256-step untimed output comparison and 64-step extra-add fault
matrix under fresh labels. The amended broad signature is expected to pass all
10 cases; the separate work-loop audit must still count eight scalar FP32 add
operations, interpreting dual-issue slots and repeats. Verify code identities
within each new arm and record any mismatch or regression. No timing or
retroactive qualification of earlier records follows.

`pattern_attack` has a separately owned digest with the same apparent omission;
it requires its own fix and qualification. `fp32_vopd` retains repeat markers
in its digest, while `vopd_operands` expands them. This source-level diagnosis
does not establish that any historical comparison was wrong or that other
parsers are immune.
