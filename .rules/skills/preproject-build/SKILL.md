---
name: preproject-build
description: Write or compile an explicitly requested numbered proposal revision using reviewed research claims.
---

Use the claim-audit skill, `tcc-writing-ptbr` skill (pt-BR prose clarity + `scripts/lint_tcc_ptbr.py`), `.rules/REPORTING.md`, and `docs/PREMISE.md` § corrections as
the punch list. Preserve the registered thesis scope and accepted course structure; take
identity and format from the current local proposal, never from memory.
The executable owner is `scripts/preprojeto.py` over gitignored `docs/faculdade/preprojeto/`
(and `docs/faculdade/tcc1/` for `TCC1_v<N>`):
`status` lists revisions with hashes; `new` copies the highest revision to the next number
and refuses to overwrite; `build --rev N` runs latexmk with fixed non-interactive flags,
then validates pages, unresolved `??`, undefined references/citations and errors, and writes
`<PREFIX>_vN.validation.json` with source/PDF hashes. A failed validation is the result:
fix the source, do not relax the check. Never edit an accepted revision in place; record new
hashes in the preservation manifest. Every new TCC revision must reflect the latest project
methodology (microbenchmark latency/throughput regression formula, clocked twins, 6-column
RDNA3 audit matrix, and GFXReconstruct/RGP per-draw correlation), frame the work around broad
RDNA3 architectural characterization and weakness/workaround discovery rather than narrowly
forcing `wave32` vs `wave64`. TCC 1 may present the measured latency table with conditions;
compiler-fix findings remain investigative directions for TCC 2.
