"""Census FMA-bearing blocks in the MB-047 branch and select loop regions."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(asm, expected_blocks):
    blocks = [(m.group(1), m.group(2)) for m in explore._BLOCK.finditer(asm)]
    positions = {name: i for i, (name, _) in enumerate(blocks)}
    if len(positions) != len(blocks):
        raise ValueError("duplicate assembly labels")
    backedges = [(positions[target], i) for i, (_, body) in enumerate(blocks)
                 for target in explore._BRANCH_TARGET.findall(body)
                 if target in positions and positions[target] <= i]
    if len(backedges) != 1:
        raise ValueError(f"expected one backward edge: {backedges}")
    first, last = backedges[0]
    region = blocks[first:last + 1]
    fmas = []
    for label, body in region:
        counts = explore.mnemonic_counts(body)
        count = sum(n for op, n in counts.items() if op.startswith(("v_fma", "v_fmac")))
        if count:
            fmas.append({"block": label, "scalar_fma_slots": count})
    if sorted(row["scalar_fma_slots"] for row in fmas) != expected_blocks:
        raise ValueError(f"unexpected FMA block counts: {fmas}")
    mask_branches = sum(explore.mnemonic_counts(body).get("s_cbranch_execz", 0)
                        for _, body in region)
    if len(expected_blocks) == 2 and mask_branches < 2:
        raise ValueError("branch loop lacks two execution-mask branches")
    return {"loop_first": blocks[first][0], "loop_last": blocks[last][0],
            "fma_blocks": fmas, "execution_mask_branches": mask_branches}


def main():
    branch, select, output = map(Path, sys.argv[1:4])
    docs = [json.loads(p.read_text()) for p in (branch, select)]
    if [d["ladder"] for d in docs] != ["MB-047a", "MB-047b"]:
        raise ValueError("expected branch and select pilot summaries")
    rows = []
    for document, expected in zip(docs, ([32, 32], [32]), strict=True):
        if len(document["results"]) != 15:
            raise ValueError("missing profile/predicate cases")
        for row in document["results"]:
            asm = Path(row["runs"]["compile"]) / "result.json.ir2.txt"
            if sha(asm) != row["assembly_sha256"]:
                raise ValueError(f"changed assembly: {asm}")
            text = asm.read_text(errors="replace")
            if explore.code_digest(text) != row["code_sha256"]:
                raise ValueError(f"changed code: {asm}")
            try:
                result = {"passed": True, **inspect(text, expected)}
            except ValueError as error:
                result = {"passed": False, "reason": str(error)}
            rows.append({"ladder": document["ladder"], "slot": row["slot"],
                         "pattern": row["value"], "assembly_sha256": sha(asm),
                         **result})
    if len({(r["ladder"], r["slot"], r["pattern"]) for r in rows}) != 30:
        raise ValueError("duplicate cases")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"inputs": [{"path": str(p), "sha256": sha(p)} for p in (branch, select)],
                   "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
