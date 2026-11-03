"""Find emitted, unpaired VOPD operand candidates in recorded synthetic ISA.

This is a source-selection aid, not evidence that ACO attempted a pair or that
the unpaired instructions have a measured performance cost.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from analysis import pairing

from .qualify import code_digest, expand_repetitions


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scan(roots: list[Path], profile: str, wave: int) -> dict:
    inventory = []
    distinct = {}
    for root in roots:
        for asm_path in sorted(root.glob("*/result.json.ir2.txt")):
            record_path = asm_path.parent / "record.json"
            if not record_path.is_file():
                continue
            record = json.loads(record_path.read_text(encoding="utf-8"))
            if record.get("profile") != profile or record.get("raw", {}).get("subgroup_size") != wave:
                continue
            raw = asm_path.read_text(encoding="utf-8", errors="replace")
            asm = expand_repetitions(raw)
            digest = code_digest(asm)
            source = record.get("identity", {})
            item = {"assembly": str(asm_path), "assembly_sha256": sha256(asm_path),
                    "record_sha256": sha256(record_path), "code_sha256": digest,
                    "spv_sha256": source.get("spv_sha256"),
                    "driver_files": source.get("driver_files", {})}
            inventory.append(item)
            if digest in distinct:
                continue
            report = pairing.analyse_text("Representation: Final Assembly\n" + asm,
                                          path=str(asm_path), stage="compute")
            distinct[digest] = {"assembly": str(asm_path),
                                "assembly_sha256": item["assembly_sha256"],
                                "code_sha256": digest,
                                "outcomes": report.outcomes,
                                "ineligible_reasons": report.ineligible_reasons,
                                "adjacent_candidates": report.adjacent_candidates,
                                "already_vopd": report.already_vopd,
                                "examples": report.examples}
    if not inventory:
        raise ValueError("no matching recorded final ISA")
    inventory.sort(key=lambda x: x["assembly"])
    summary = Counter()
    for row in distinct.values():
        summary.update(row["outcomes"])
    selected = {}
    for reason in ("dst_parity", "bank_conflict", "literal_conflict", "would_pair"):
        selected[reason] = sorted(
            (row for row in distinct.values() if row["outcomes"].get(reason, 0)),
            key=lambda row: (-row["outcomes"].get(reason, 0), row["assembly"]),
        )[:20]
    return {"schema_version": 1, "scope": "recorded synthetic final ISA, unique emitted code",
            "profile": profile, "actual_wave": wave,
            "roots": [str(p) for p in roots], "recorded_files": len(inventory),
            "unique_code": len(distinct), "inventory": inventory,
            "outcomes_unique_code_sum": dict(summary), "selected": selected}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, action="append", required=True)
    parser.add_argument("--profile", default="stock-wave32")
    parser.add_argument("--wave", type=int, default=32)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = scan(args.root, args.profile, args.wave)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"FILES={report['recorded_files']} UNIQUE_CODE={report['unique_code']} "
          f"OUT={args.output}")


if __name__ == "__main__":
    main()
