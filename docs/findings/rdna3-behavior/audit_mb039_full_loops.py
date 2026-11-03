"""Compare same-target MB-039 reported loop blocks; never infer timing validity."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    baseline_path, twin_path, output = map(Path, sys.argv[1:4])
    baseline = json.loads(baseline_path.read_text())
    twin = json.loads(twin_path.read_text())
    if baseline["ladder"] != "MB-039-full-baseline":
        raise ValueError("incorrect baseline")
    lookup = {(r["slot"], r["value"]): r for r in baseline["results"]}
    twins = [r for r in twin["rows"] if r["clock"] == 1]
    if len(lookup) != 8 or len(twins) != 8 or set(lookup) != {(r["slot"], r["serial"]) for r in twins}:
        raise ValueError("profile/serial coverage differs")
    gate = explore.definition()["ladders"]["MB-039-full-baseline"]["work_loop_gate"]
    rows = []
    for t in twins:
        b = lookup[t["slot"], t["serial"]]
        fields = ("driver_files", "binary_sha256")
        if any(b["identity"][k] != t["identity"][k] for k in fields):
            raise ValueError("driver or runner identity differs")
        paths = [Path(b["runs"]["compile"]) / "result.json.ir2.txt",
                 Path(t["run_directory"]) / "result.json.ir2.txt"]
        records = [json.loads((Path(b["runs"]["compile"]) / "result.json").read_text()),
                   json.loads((Path(t["run_directory"]) / "result.json").read_text())]
        if not all(record.get("full_subgroups") is True for record in records):
            raise ValueError("full subgroup flag missing from a run")
        detail = []
        for path in paths:
            asm = path.read_text(errors="replace")
            audit = explore.work_loop_audit(asm, gate)
            blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(asm)}
            detail.append({"assembly_sha256": sha(path), "loop_label": audit["loop_label"],
                           "gate_passed": audit["passed"], "counts": audit["counts"],
                           "loop_digest": explore.code_digest(blocks[audit["loop_label"]])})
        inputs = [Path(b["runs"]["validate"]) / "result.json.input.bin",
                  Path(t["run_directory"]) / "result.json.input.bin"]
        outputs = [Path(b["runs"]["validate"]) / "result.json.output.bin",
                   Path(t["run_directory"]) / "result.json.output.bin"]
        rows.append({"slot": t["slot"], "serial": t["serial"], "baseline": detail[0], "clocked": detail[1],
                     "same_loop_words": detail[0]["loop_digest"] == detail[1]["loop_digest"],
                     "same_input": sha(inputs[0]) == sha(inputs[1]), "same_output": sha(outputs[0]) == sha(outputs[1])})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"baseline_sha256": sha(baseline_path), "twin_sha256": sha(twin_path),
                   "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
