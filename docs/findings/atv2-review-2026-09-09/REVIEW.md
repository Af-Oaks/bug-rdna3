# ATV2 v3 review — 2026-09-09

**ATV2-REV-001 — DONE (recorded).** User-requested documentation review; no research experiment opened. Scope: concise Portuguese homework, accurate terminology, source-supported summaries and fair comparison, checked against the AA01 assignment and DOCX template. Output: [v4 source](../../faculdade/atv2/ATV2_v4.tex) and [PDF](../../faculdade/atv2/ATV2_v4.pdf). The original v3 remains unchanged; [preservation manifest](../../attic/2026-09-09/atv2-review/preservation-manifest.json) records inputs.

## Findings addressed

| Priority / location in v3 | Problem and correction in v4 |
|---|---|
| High — Motivation, relevance | Unsupported systematic regressions and double-digit penalties were presented as findings. Removed, along with promises of energy/FPS benefits. Project timing remains unvalidated. |
| High — Objectives, differentiation | New heuristics, linear complexity, cache benefits and superiority were promised before evidence. Replaced with a bounded comparison and a conditional compiler change. |
| High — Related work 1 | Incorrect architecture, numerical range and future-work attribution. Corrected from the primary paper, especially §§5 and 8. |
| High — Related work 2 | Incorrect method description, unsupported percentages and invented future directions. Corrected from §§4–6. |
| High — Differentiation | The text treated different research scopes as defects and claimed the proposal already surpassed them. Replaced with a contextual contribution and explicit limits. |
| Medium — Technical vocabulary | VOPD concerns paired vector operations; its alternative is not necessarily scalar execution. Register use is distinct from occupancy. Removed unverified cache-modifier equivalences and the suggestion that delay hints encode fixed latency. |
| Medium — Research classification | “Experimental and technological” conflated procedure with Wazlawick’s style categories. The possible optimization stage is framed as “apresentação de algo presumivelmente melhor”, with improvement still to be tested. |
| Medium — Citation format | Added working in-text citations, a linked bibliography, and source-specific references. Removed unused textbook references. |
| Medium — Length and structure | Shortened the proposal and conclusions; each paper has exactly three summary paragraphs covering all five requested elements. |

## Source audit and limits

Primary papers were opened; method, evaluation and future-work passages were checked, rather than treating DOI identity as content verification:

- [Zhang et al., author-hosted paper](https://fruitfly1026.github.io/static/files/p31-zhang.pdf): §§3–6 and 8, especially conclusion p. 42.
- [Xie et al., institution-hosted paper](https://ceca.pku.edu.cn/media/lw/22089ff9d4bb07771ff42d6afdf3d87e.pdf): §§4–6 and 8; future-work statement p. 81.
- AMD RDNA3 manual, local cover dated 15 August 2023, §§5.7 and 7.6; text extracted locally. Poppler reported pre-existing color-command warnings, but the consulted text was readable.
- [Mesa RADV documentation](https://docs.mesa3d.org/drivers/radv.html), Shader compilation: supports the distinction between driver and compiler.
- Wazlawick, 2014, chapter 5 (§5.3), consulted through a [third-party transcription of the book](https://pdfcoffee.com/metodologia-de-pesquisa-para-ciencia-da-computaao-pdf-free.html). Course slides were unavailable. This verification is weaker than consulting the publisher edition; the choice of category is the reviewer's application to the proposed stage.
- [Current research](../../currentResearch.md) and [premise](../../PREMISE.md): used to keep homework claims consistent with the recorded evidence, without promoting historical timings.

Accepted: the narrowed source-backed descriptions and explicitly planned comparisons. Rejected: unsupported gains, causal diagnoses, blanket novelty and superiority. Provisional: the course-specific classification; the user was asked about the slides. The initial question accidentally listed “apresentação de um modelo”; this was corrected to “apresentação de um produto” in the conversation, and neither erroneous label appears in v4.

Xie remains relevant to the broader memory/cache topic, but is less direct for the first VOPD experiment. If the homework is later narrowed exclusively to VOPD, selecting a scheduling/register-pressure paper would give a closer second comparison. This review preserves the user's chosen pair. The first-person learning reflection remains a proposed text for the student to review.

## Assignment and verification

The PDF retains identification, area/theme, problem, motivation, objective, relevance, all five classification fields, two academic papers with title/reference/three-paragraph summaries, scoped gaps and differentiation, learning reflection, and bibliography. No page limit is specified in the assignment.

Build/validation owner: `rtk proxy ./build/venv/bin/python scripts/atv2.py build --rev 4`. Artifact checks and hashes: [validation JSON](../../faculdade/atv2/ATV2_v4.validation.json). Final verification: [checks](checks.json). PDF text and rendered pages were reviewed. No code changed and no GPU measurement was run.

Five research gates: identity/input PASS for preserved document inputs; effect/null N/A; coverage/joins N/A; correct execution/timing N/A; interpretation/replication N/A for experimental claims. These labels do not certify an empirical result.

Next action: student reviews v4, particularly the learning reflection and course classification, before submission. BK-004 remains blocked and outside this review.


## ATV2-REV-002 — original motivation restored — DONE (recorded)

The user rejected v4's change of research intent: the primary motivation is investigating the difference between AMD's initial RDNA3 presentation and independent reviews from Hardware Unboxed and GamersNexus. Compiler analysis is a means of investigating that question. Accuracy corrections must preserve that priority.

[v5 source](../../faculdade/atv2/ATV2_v5.tex) and [v5 PDF](../../faculdade/atv2/ATV2_v5.pdf) restore that motivation throughout the theme, question, objectives, method, differentiation and conclusion. Instruction pairing, dependency hints, registers and memory are candidate mechanisms. VOPD remains the first controlled case. Earlier source corrections and the two academic summaries remain intact. The preceding review's endorsement of the narrowed motivation is superseded by this correction.

Added source checks:

- [AMD launch announcement, 3 November 2022](https://www.amd.com/en/newsroom/press-releases/2022-11-3-amd-unveils-world-s-most-advanced-gaming-graphics-.html): selected-title, native-4K claim and named GPU baseline checked in the body.
- [Walton, TechSpot review, 12 December 2022](https://www.techspot.com/review/2588-amd-radeon-7900-xtx/): 16-game 4K comparison and discussion of launch expectations read. The numerical contrast is contextual, not a matched experimental deficit or an estimate attributable to the compiler. Driver identity and populations are not established as equivalent.
- [Hardware Unboxed original video](https://www.youtube.com/watch?v=4UFiG7CwpHk) and [GamersNexus original video](https://www.youtube.com/watch?v=We71eXwKODw): titles and review identity located; browser did not expose full transcripts. They document the user's stated motivation; no specific measured figure or causal conclusion is newly attributed to either video. The launch figures are supported by AMD and the independent numerical example by the readable TechSpot article.

The RX 7900 XTX launch comparison and the available RX 7800 XT experiment are distinguished. The proposal does not presume the entire historical contrast will be explained by an ACO intervention. Full review of the exact original slide deck and both video transcripts remains relevant when conducting the proposed historical comparison; this revision does not claim to have completed that research.

[Preservation manifest](../../attic/2026-09-09/atv2-motivation-restoration/preservation-manifest.json) retains v4 and pre-edit ONGOING. [v5 checks](checks-v5.json) record build and review. Five gates: identity/input PASS for preserved documents; effect/null, coverage/joins, correct execution/timing and interpretation/replication N/A for experimental claims. No experiment was run or reopened. Next action: user reviews v5 for fidelity to the original intent before submission.
