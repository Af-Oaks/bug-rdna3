---
name: context-sync
description: Update human code context and live state after repository changes; check shared-rule and verification obligations.
---

Read `.rules/PROJECT.md` context/verification requirements.
Update the changed package CONTEXT and source map where needed; state real purpose,
limitations and implemented/CPU-tested/GPU-tested distinctions. Update root ONGOING
below 150 lines, except delegated owners use their assigned STATE/INCREMENTS.
Run relevant tests, `rtk proxy ./build/venv/bin/python -m ruff check src tests scripts`
and `rtk proxy ./build/venv/bin/python scripts/lint_repo.py`.
Do not rewrite closed results or claim scientific validity merely because checks pass.
