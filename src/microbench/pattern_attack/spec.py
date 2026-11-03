"""Freeze descriptive final-ISA patterns for the three named source titles.

The input tables are saved 2026-10-10 samples/census. This program makes no GPU
claims and does not reinterpret a load-to-wait distance as a data-use latency.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
from pathlib import Path

from core.errors import TccError

ROOT = Path(__file__).resolve().parents[3]
GAMES = ("eldenring", "sottr", "cyberpunk2077")
STAGES = ("fragment", "compute")
CENSUS = "data/analysis/mix/census_structure.A1.1-20261009-120625.csv"
FEATURES = ("instructions", "smem_loads_p100", "waitcnt_p100", "delay_valu_p100",
            "load_use_distance_mean", "clauses_p100", "vmem_loads_p100",
            "cls_valu_f32_p100", "cls_valu_int_p100")


class PatternSpecError(TccError):
    """Missing, malformed, or contradictory corpus pattern input."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        table = list(csv.DictReader(handle))
    if not table:
        raise PatternSpecError(f"empty table: {path}")
    return table


def distribution(records: list[dict[str, str]], key: str) -> dict:
    vals = []
    for row in records:
        if key not in row:
            raise PatternSpecError(f"missing {key} column in sample")
        if not row[key].strip():
            continue
        try:
            value = float(row[key])
        except ValueError as exc:
            raise PatternSpecError(f"invalid {key} in sample") from exc
        if math.isfinite(value):
            vals.append(value)
    if not vals:
        raise PatternSpecError(f"no finite {key} values")
    return {"p10": round(statistics.quantiles(vals, n=10, method="inclusive")[0], 4),
            "p50": round(statistics.median(vals), 4),
            "p90": round(statistics.quantiles(vals, n=10, method="inclusive")[8], 4),
            "valid": len(vals), "missing": len(records) - len(vals)}


def freeze(root: Path = ROOT) -> dict:
    census_path = root / CENSUS
    census = rows(census_path)
    lookup = {row["game"]: row for row in census}
    if any(sum(row["game"] == game for row in census) != 1 for game in GAMES):
        raise PatternSpecError("census must have one row for each named title")
    sources = {CENSUS: sha256(census_path)}
    result = {"schema_version": 1, "kind": "descriptive_pattern_spec",
              "sample_method": "seed=0; up to 1000 distinct pipeline hashes per title; one parsed row per emitted shader occurrence",
              "measurement_unit": "static final-ISA shader occurrence, not invocation/time or a dynamic game weight",
              "load_distance_definition": "VMEM load to next vmcnt wait in final ISA, not actual consumption or elapsed cycles",
              "corpus_linkage": "sample CSVs lack source corpus hashes; historical source snapshot not proved by the CSV",
              "sources_sha256": sources, "titles": {}}
    for game in GAMES:
        rel = f"data/analysis/isa_structure/{game}.n1000.csv"
        path = root / rel
        sources[rel] = sha256(path)
        table = rows(path)
        if any(row.get("game") != game for row in table):
            raise PatternSpecError(f"mixed game rows: {path}")
        current = root / "data/corpus" / game / "corpus.json"
        sources[str(current.relative_to(root))] = sha256(current)
        old = root / "data/archive/corpus-before-2026-10-24" / game / "corpus.json"
        if old.is_file():
            sources[str(old.relative_to(root))] = sha256(old)
        title = {"sample_rows": len(table), "stages": {},
                 "corpus_metadata_current_sha256": sha256(current),
                 "census": {}}
        c = lookup[game]
        for stage in STAGES:
            part = [row for row in table if row["stage"] == stage]
            if not part:
                raise PatternSpecError(f"no {stage} rows for {game}")
            title["stages"][stage] = {"rows": len(part),
                "metrics": {key: distribution(part, key) for key in FEATURES}}
            title["census"][stage] = {key: float(c[f"{stage}_{key}"])
                for key in ("n", "instr_p50", "vgpr_p50", "vgpr_p90", "waves_p50",
                            "scratch_use", "spill")}
        result["titles"][game] = title
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(freeze(), stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(output)


if __name__ == "__main__":
    main()
