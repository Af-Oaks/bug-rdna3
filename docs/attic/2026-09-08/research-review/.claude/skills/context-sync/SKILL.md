---
name: context-sync
description: Keep the mandatory CONTEXT.md, ONGOING.md and lint obligations satisfied after changing code in this repo. Use before finishing any change under src/ or shaderlab/, when the user asks to commit, or when checking whether the repo's own documentation rules are being met.
---

# Closing out a change

Three obligations in REPOCONTEXT.md are mandatory and none of them is enforced
by anything except this procedure and `scripts/lint_repo.py`.

## 1. The folder CONTEXT.md protocol

**A change under `src/<pkg>/` updates `src/<pkg>/CONTEXT.md` in the same
change.** A new folder is created *with* its CONTEXT.md and gains a row in
`src/CONTEXT.md`.

These are written for a human reading the code for the first time — the author
six months later, an advisor, an examiner. Not agent scaffolding, not an API
reference.

- **Intention over implementation.** Explain what the code is *for*, which
  decision it encodes, and what breaks if someone changes it. If a sentence
  would still be true after deleting the implementation, it belongs; if it
  restates a signature, cut it.
- **Every file ends with "Known problems, costs, and things I would flag"** —
  real defects, dead code, stale comments, costs that will bite at a stated
  scale, gaps between what a docstring claims and what the code does. And
  **self-notes**: where the approach was requested, complied with, and still
  carries a cost worth naming. Complying and staying quiet is the failure mode
  this section exists to prevent.
- **Delete an item when it is fixed.** Do not keep a changelog of resolved
  problems.

Check:

```
./build/venv/bin/python scripts/lint_repo.py --rule context-md
```

That only proves the file exists. Whether it is *current* is a judgement — read
the diff and ask whether any sentence in the CONTEXT.md is now false.

## 2. ONGOING.md

Written **for the human between sessions**. Update it before ending the turn:
bump the date and branch line; say what was done and what it proved, with the
numbers or paths that back it; give the single next command and the expected
result; keep "built vs missing" honest; **delete resolved open questions rather
than letting them rot**.

No invented results. If something was not run, say "not run". Distinguish
*implemented* from *tested on the GPU* from *committed*. Target is under 150
lines — delete, do not append. Durable facts graduate to `DOMAIN.md`
(mechanism), `TODO.md` (plan) or the folder's `CONTEXT.md`.

## 3. The checks

```
./build/venv/bin/python -m ruff check src tests scripts
./build/venv/bin/python -m pytest tests -q
./build/venv/bin/python scripts/lint_repo.py
```

`lint_repo.py` enforces the rules ruff cannot express: environment building has
one owner (`config.profile_env`), thesis-bound subprocesses go through
`provenance.run_recorded`, no stubs, user-facing errors subclass `TccError`, no
dead config keys, `.foz` selection has one owner, every `src/` package has a
CONTEXT.md, nothing cites `docs/attic/`, and every experiment arm declares a
`[bite]` assertion.

A violation is either a bug or a rule that needs rewriting. Do not add an
exemption to make it pass without saying why in the same change.

## What not to do

- Do not add a compatibility layer, shim or fallback. If data is malformed, fail
  loudly. Two things that look like compat and are **not**, and must not be
  deleted: the dual `.foz` layout handling, and `_classify_column`'s substring
  matching.
- Do not delete dead code you did not introduce — mention it.
- Do not describe something as working before it has run.
