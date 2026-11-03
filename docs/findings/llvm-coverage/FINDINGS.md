# P3 — reviewed LLVM coverage diagnosis

Reviewed 2026-09-08. **Retain the backend coverage restriction; correct identity and accounting claims.** [Independent review](../review-2026-09-08/FINDINGS.md) · [raw reproduction](../review-2026-09-08/evidence.json).

## What the recorded data establishes

E2.6 raw statistics contain 410 ACO executables and 110 LLVM executables. The string-preserving join has 110 rows: **26.83% of the ACO emitted population**. The 300 missing executables are 150 vertex and 150 fragment rows, corresponding to 150 graphics pipelines. This is not evidence that LLVM compiled all inputs more slowly or with worse runtime behavior.

Of those 150 missing pipeline identities, 118 match explicit replay feature-filter messages. The remaining 32 correspond numerically to 32 invalid-graphics-create-info log messages. The inspected pipeline-library handling supports the resolver explanation, but subtracting counts does not independently assign a cause to every missing pipeline. Preserve this distinction rather than declaring a fully proven disjoint partition.

Pinned [RADV feature declarations](../../../lib/mesa/src/amd/vulkan/radv_physical_device.c) at `6e3d8057357e9375952343c6ed7bc4ef0237f5c7` condition pipeline-library/graphics-pipeline-library support on `!use_llvm`. This explains a substantive backend capability/coverage confound. It is not merely a missing statistics export. The result is specific to this compiler/replay configuration.

## Corrections to the original report

Raw and tidy row counts being equal did **not** establish zero key clobbering. Input hash `83430875235e9742` was parsed as infinity in two executable rows. Corruption shared across both arms can preserve a join. The shared parser now keeps hashes as strings in raw parsing and all relevant tidy CSV reloads; the original patch alone did not cover those reloads or all-digit identifiers with leading zeros.

The reported accounting cannot be a disjoint partition: 1,818−256=1,562, while 140+1,425=1,565. Log counters may overlap or describe different replay phases. Do not force these into a reconciled population without per-identity evidence. Recorded provenance paths also do not by themselves prove which Steam cache environment originally produced every capture object.

## Tool decision and next use

The denominator script is a useful inspection aid for this one saved run. It hardcodes some counts and turns residual counts into causal categories; it is not a generic validated auditor. Its tests against fixed artifacts do not prove those inferences. Keep it outside the package and do not use its headline cause labels as new measured evidence.

The hash parser fix is integrated more broadly and regression-tested. Reproduced counts in the review use raw identifiers and report the unresolved residual honestly. Historical tools, patches and outputs are retained for traceability.

A comparison of the **110 matched emitted executables** may describe supported static resources after checking identifier uniqueness and cross-backend counter semantics. ACO-only counters stored as zero under LLVM are not measured LLVM zeros. Full-corpus compiler averages or performance rankings remain invalid; matched static results also do not establish game performance.

**Conclusion:** A1-14's coverage diagnosis is useful and sufficient to keep whole-corpus LLVM timing out of the current study. No additional backend campaign is needed before the selected ACO canary qualification.
