---
name: tcc-writing-ptbr
description: Exclusively for writing, editing, or revising this TCC in Brazilian Portuguese (LaTeX under docs/faculdade/tcc1/ and docs/faculdade/preprojeto/): prevents implicit/ambiguous prose and enforces the pt-BR spell and clarity linter.
---

Use this skill **exclusively for the TCC** (proposals, revisions, and chapters in pt-BR LaTeX under `docs/faculdade/tcc1/` and `docs/faculdade/preprojeto/`). Do not apply it to English code docs or research logs.

## Core rule: make every subject, comparator, and referent explicit

Advisor reviews (`TCC1_v7`, Prof. Andrei Rimsa Álvares) showed that the main obstacle to readability is **implicit context**—expecting the reader to reconstruct what a pronoun, comparator, or generic noun refers to.

### Cases to avoid (and how to write them instead)

1. **Ambiguous pronouns (`ela`, `ele`, `elas`, `isso`, `esta`)**
   - Avoid: `...quando o código gerado a aproveita e quando ela é o gargalo.` *(reader asks: "a placa?" or "a capacidade de pico"?)*
   - Write: `...quando o código gerado aproveita estas novas funcionalidades e quando a capacidade aritmética (FP32) é o gargalo.`
2. **Implicit comparators (`sobre a mesma placa`, `entre elas`)**
   - Avoid: `...mediu 35\% de ganho médio da RX~7900~XTX sobre a mesma placa... a diferença entre elas motiva...`
   - Write: `...mediu 35\% de ganho médio da RX~7900~XTX em relação à placa RX~6950~XT... a diferença entre essas duas placas motiva...`
3. **Unqualified vague nouns at clause end (`um componente`, `algum componente`)**
   - Avoid: `...embora não avalie perdas atribuíveis a algum componente.`
   - Write: `...embora não avalie perdas atribuíveis a algum componente específico.` (or name the component directly).
4. **Dense multi-clause sentences chained with semicolons**
   - Prefer **one sentence per line** in `.tex` files, breaking long chains into short Subject–Verb–Object sentences. This keeps diffs readable and exposes missing subjects before advisor review.
5. **Register, agreement, and spelling slips**
   - Keep **3rd-person / impersonal academic Portuguese** (never stray 2nd-person `"tu"` verbs like `aproveitas`).
   - Verify gender/number agreement across appositives (`Um único dispositivo, a Radeon RX~7800~XT (...), foi fixado`, not `foi fixada`).
   - Italicize English technical loanwords per ABNT (`\emph{shader}`, `\emph{pipeline}`, `\emph{wave}`, `\emph{draw}`) and keep metadata identical across cover, title block, and `\orientador{...}`.
6. **Orphaned includes and leftover review macros**
   - Never ship unresolved `\andrei{...}` / `\todo{...}` macros or comment out `\include{08-apendices}` while `Apêndice~\ref{...}` or `\mb{...}` remains referenced.

## Attached executable linter (mandatory before building PDF)

Run the pt-BR spell and academic-clarity linter (`scripts/lint_tcc_ptbr.py`, backed by VERO `pt_BR` Hunspell + `scripts/tcc_ptbr_wordlist.txt`) on the target TCC revision folder before compiling with `scripts/preprojeto.py`:

```bash
python3 scripts/lint_tcc_ptbr.py docs/faculdade/tcc1/TCC1_v<N> --strict
python3 scripts/preprojeto.py --target tcc1 build --rev <N>
```

Never silence a real Portuguese typo by adding it to `scripts/tcc_ptbr_wordlist.txt`; add only genuine domain terms, hardware/tool identifiers, or proper nouns.
