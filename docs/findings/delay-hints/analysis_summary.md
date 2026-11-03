# Delay sample — corrected interpretation

Reviewed 2026-09-08. Use the cohort table in [FINDINGS.md](FINDINGS.md) and per-record [evidence.json](../review-2026-09-08/evidence.json).

The inspected material contains 102,823 hint encodings and 1,286,298 encoded instruction lines. Five live files contain five final programs; 60 archive records contain mixed compiler text and 780 encoded program endings. These are separate observation units, not 65 independent shaders.

`sample_metrics.csv` is the preserved historical output with incomplete instruction denominators and no file-hash column. The repaired analyzer writes five live final-executable records with SHA-256 to a new output directory. The review reproduction separately counts archived text; neither result establishes timing or cache savings.
