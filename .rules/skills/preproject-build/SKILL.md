---
name: preproject-build
description: Write or compile an explicitly requested numbered proposal revision using reviewed research claims.
---

Use the claim-audit skill, `.rules/REPORTING.md`, and `docs/PREMISE.md` § corrections as
the punch list. Preserve the registered thesis scope and accepted course structure; take
identity and format from the current local proposal, never from memory.
The executable owner is `scripts/preprojeto.py` over gitignored `docs/faculdade/preprojeto/`:
`status` lists revisions with hashes; `new` copies the highest revision to the next number
and refuses to overwrite; `build --rev N` runs latexmk with fixed non-interactive flags,
then validates pages, unresolved `??`, undefined references/citations and errors, and writes
`PRE_PROJETO_vN.validation.json` with source/PDF hashes. A failed validation is the result:
fix the source, do not relax the check. Never edit an accepted revision in place; record new
hashes in the preservation manifest. Do not start a revision merely because a report exists.
