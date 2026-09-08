---
name: preproject-build
description: Produce the next numbered revision of the TCC pre-project (PRE_PROJETO_v<N>.tex/.pdf) from evidence that has already been verified. Use when the user asks to update, write, revise, compile or submit the pré-projeto, when an increment changed what the proposal may claim, or when the PREMISE correction list needs to reach the document.
---

# Building the next pre-project revision

## The two rules that are never bent

**A new numbered file, every time.** `docs/preprojeto/PRE_PROJETO_v<N>.tex`,
never an in-place edit of an existing revision. The user reviews vN, asks for
changes, and expects v(N+1) to appear beside it. Earlier work is never lost.
The previous revision moves to `docs/attic/preprojeto/` with a manifest entry.

**Nothing enters carrying an unverified claim.** v5 shipped a fabricated
reference with a ✅ beside it. Run skill `claim-audit` on every citation and every
source-anchored sentence *before* it is typeset, not after.

## Identity — copy exactly

| Field | Value |
|---|---|
| Aluno | Adjailson Freire de Sá Filho, matrícula 20223002120 |
| Orientador | Andrei Rimsa Álvares |
| Instituição | CEFET-MG, Engenharia de Computação |
| Tema (Termo de Compromisso, signed) | *Caracterização de desempenho da arquitetura AMD RDNA3* |

The title must stay compatible with the registered tema. Do not silently narrow
it to VOPD because the current increment is about VOPD.

## The punch list for v6

`docs/PREMISE.md` § *Corrections for the next proposal revision* is the
authoritative to-do list: it names each v5 passage and the replacement obligation.
Work it row by row. The largest are the launch-versus-review percentages, the
CuAssembler/arXiv reference mix-up, the Huerta area comparison, the fixed 24-VGPR
occupancy cliff, and the absolute-novelty claim in §1.2.

Also honour `PREMISE` § *Scope boundary* — a static shader characteristic is not a
bottleneck, a compiler model is not measured time, a captured pipeline is not
evidence it contributed to a frame, and a null does not prove optimality.

## The procedure

### 1 — Establish what changed since the last revision

```bash
sed -n '/^## Increment log/,$p' docs/WORKFLOW.md
```

Only closed increments may change a claim. An `OPEN` one has no standing. If no
increment has closed since vN, say so — a revision that only rewords is usually
not worth a new number, though correcting a *false* claim always is.

### 2 — Start from the accepted structure

v5 is the accepted format: `\documentclass[10pt,a4paper]{article}`, single
self-contained `.tex`, Overleaf-compilable.

```bash
cp docs/attic/preprojeto/PRE_PROJETO_v5.tex docs/preprojeto/PRE_PROJETO_v6.tex
```

Required sections, per the course instructions: identificação do aluno e
orientador, tema, relevância, objetivos, resultados esperados, metodologia,
infraestrutura, cronograma, bibliografia, plus the advisor's rubrica on the cover.

> The reference document `pre_projeto_LucasAndradeBrandao.pdf` and the course
> instructions PDF are **not currently in the working tree**. If a structural
> question arises that v5 cannot answer, ask the user for them rather than
> inventing a layout.

### 3 — Write only what the evidence licenses

Every number needs its run id and its denominator. Measured, derived, cited and
hypothesis are different classes with different evidence requirements
(`docs/METHODOLOGY.md` § *Claim and maintenance rules*). A modelled ACO cost is
not a speedup. The 2,990 VOPD / 14.08% figures are a **historical pilot on a
different input** and may not appear as current measured gains.

### 4 — Compile locally and check the artefact

TeX Live 2023 **is** installed (`pdflatex`, `latexmk`; `abntex2.cls` available,
though v5 uses `article`). Compile in place, then verify:

```bash
cd docs/preprojeto && latexmk -pdf PRE_PROJETO_v6.tex
pdfinfo PRE_PROJETO_v6.pdf | grep -iE 'pages|date'
pdftotext -layout PRE_PROJETO_v6.pdf - | head -60
```

Read the extracted text. Check every reference resolves, no `??` cross-reference
survived, and the page count is plausible for the course limit. `pandoc` is not
installed; do not route through it.

### 5 — Archive the predecessor and record the revision

Move vN into `docs/attic/preprojeto/`, add its `.tex`/`.pdf` to
`docs/attic/2026-09-07/preservation-manifest.json` (or a new dated manifest) with
sha256 and bytes, then note the revision in `ONGOING.md`.

Compiling regenerates a `.pdf` byte-for-byte differently from an earlier build of
the same source — pdfTeX stamps `CreationDate`. That is why the manifest records
the `.tex` hash as the authority; say so rather than claiming byte preservation of
a PDF you rebuilt.

## What not to do

- Do not edit an archived revision in place, including to "just fix a typo".
- Do not cite a source that `claim-audit` has not cleared, even a famous one.
- Do not promote an exploratory run to evidence because the deadline is close.
- Do not claim the study is the first of its kind. `PREMISE` states the bounded
  positioning; use that wording.
- Do not commit LaTeX intermediates — `.gitignore` excludes them under the attic.
