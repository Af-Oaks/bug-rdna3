---
name: claim-audit
description: Verify the citations and source-anchored claims in docs/ before anything is written into the thesis or pre-project. Use when adding a reference, marking a claim verified, writing a new PRE_PROJETO version, or when the user asks whether a citation, a line number, or a documented fact still holds.
---

# Auditing a claim

## Why this is a standing procedure

This project shipped a **fabricated reference carrying a ✅**:

> DIAS, B. C.; PEREIRA. *Divergence-Aware Register Allocation for GPUs*,
> TOPLAS 38(4), 2016, DOI 10.1145/2940293

The DOI 404s. The paper does not exist. It was the *only* source satisfying the
Brazilian-literature requirement, and it was marked verified. Rau & Fisher's DOI
was wrong in the same pass (`BF01205181`, not `…182`). A stale line in
ONGOING.md was still asserting the 2016 entry as resolved in September 2026,
weeks after the retraction.

**A ✅ is a claim like any other.**

## Claim classes (RESEARCH_GUIDELINES)

- 🟩 verified at source — the file and line were read, or the DOI resolved
- 🟨 located, not read at source — secondary reporting, press, a search result
- 🟥 derived or inferred here — reasoning, not measurement

Every claim in `docs/` carries one. A claim with no class is a defect.

## The procedure

**1. Mechanical pass.**

```
./build/venv/bin/python scripts/lint_repo.py --rule no-attic-citations
```

Nothing in `docs/attic/` may be cited: those claims were checked and found
wrong. Referring to the attic to say *what was retired* is correct use.

**2. Source-anchored claims.** Any 🟩 claim citing `file:line` must be re-read
in the pinned tree. The Mesa checkout is `lib/mesa` at `6e3d8057357`, and ACO
pass order is **not** ABI — a Mesa bump can move `schedule_vopd` relative to
register allocation and silently invalidate the structural claim the whole of
Arm 2 rests on. Check the commit before trusting a line number:

```
git -C lib/mesa rev-parse HEAD
```

**3. Bibliographic claims.** Resolve the DOI, or find the record in DBLP or the
publisher. Confirm authors, venue, year and pages against the record — not
against a summary. If only an abstract was read, the entry is 🟨 and says so.

**4. Numeric claims.** A quoted number must come from a recorded run. Since
2026-09-02 that means a `data/results/<experiment>/<run_id>/` directory whose
manifest carries the Mesa commit and the compiler revision. A number in prose
with no run behind it is an anecdote.

## Known corrections to keep straight

| Claim | Status |
|---|---|
| DIAS & PEREIRA, TOPLAS 2016 | **fabricated**, retracted 2026-08-20. Replace with SAMPAIO, SOUZA, COLLANGE & PEREIRA, TOPLAS 35(4) 2013, DOI 10.1145/2523815, and SAMPAIO, GEDEON, PEREIRA & COLLANGE, SBLP 2012 |
| Shobaki et al. CGO 2024 | entry describes the *background*, not the result. It is AMD-targeted (Radeon VII / gfx906, rocPRIM), the baseline is AMD's production scheduler, and the headline is **up to 74% execution speedup**. Kerbow is AMD |
| `aco_opt_vopd.cpp` | **does not exist**. Cited in METHODOLOGY, SYNTHESIS and PRE_PROJETO_v4 |
| "each VGPR bank has 3 read ports" | banks are single-ported; the three ports belong to a per-bank register cache and are tied to operand positions (🟨 Chips and Cheese 2023, corroborated by the `port * 4 + bank` layout at `aco_scheduler_ilp.cpp:195`) |
| "max 16 waves/SIMD" vs driver's 32 | both right — `radv_get_max_waves()` returns `max_simd_waves * (wave_size / 32)`, i.e. wave32-equivalent slots |
| VOPD3 "reads the same source VGPRs" | 🟨 secondary reporting only. **Not citable.** RDNA4's shared-operand relaxation *is* verifiable, in `are_src_banks_compatible`'s GFX12 branches |

## The pre-project rule

Every revision is a **new numbered file** in `docs/preprojeto/`. Never edit a
version in place — the compiled PDF of an earlier version is a record of what was
claimed at that date.
