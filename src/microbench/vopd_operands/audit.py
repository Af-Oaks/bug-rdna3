"""Audit frozen A1 fixed-register fixtures against the pinned ACO-aligned parser.

Only predicts legality of the named hypothetical instructions. A later final-ISA
compile must establish whether actual shader code has those operands.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from analysis import pairing
from core import paths, provenance
from core.errors import TccError

HERE = Path(__file__).resolve().parent
SPEC = HERE / "cases.json"


class OperandAuditError(TccError):
    """A frozen legality fixture is invalid or its prediction changed."""


def audit(spec_path: Path = SPEC) -> dict:
    root = paths.repo_root()
    source = json.loads(spec_path.read_text(encoding="utf-8"))
    if source.get("schema_version") != 1 or len(source.get("cases", {})) != 6:
        raise OperandAuditError("expected six version-1 frozen operand cases")
    rows = {}
    for name, case in source["cases"].items():
        instructions = case["instructions"]
        if len(instructions) != 2:
            raise OperandAuditError(f"{name}: expected two instructions")
        parsed = [pairing.parse_instruction(line, i) for i, line in enumerate(instructions)]
        if any(insn is None for insn in parsed):
            raise OperandAuditError(f"{name}: an instruction did not parse")
        infos = [pairing.vopd_info(insn) for insn in parsed]
        ineligible = [info.reason for info in infos if not info.eligible]
        observed = ineligible[0] if ineligible else pairing.pair_outcome(*infos)
        if observed != case["expected"]:
            raise OperandAuditError(f"{name}: expected {case['expected']}, parser gave {observed}")
        rows[name] = {"instructions": instructions, "expected": case["expected"],
                      "parser_outcome": observed, "eligible": not ineligible,
                      "destination_parity": [info.dst_odd for info in infos if info.eligible],
                      "source_bank_masks": [f"0x{info.src_banks:03x}" for info in infos if info.eligible]}
    return {"schema_version": 1, "scope": source["scope"], "cases": rows,
            "sources_sha256": {str(spec_path.resolve()): provenance.sha256_file(spec_path),
                               source["compiler_source"]: provenance.sha256_file(root / source["compiler_source"]),
                               source["model_source"]: provenance.sha256_file(root / source["model_source"])}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = audit()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"{len(result['cases'])} fixed-register fixture predictions: {args.out}")


if __name__ == "__main__":
    main()
