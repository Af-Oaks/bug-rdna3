"""Census clock, comparison and reduction mnemonics in retained listings.

This checks textual order and counts, not control flow or register dataflow.
"""

import hashlib
import json
import re
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def census(text, serial):
    lines = [line.partition(";")[0].strip() for line in text.splitlines()]
    cycles = [i for i, line in enumerate(lines)
              if "s_getreg_b32" in line and "HW_REG_SHADER_CYCLES" in line]
    realtime = [i for i, line in enumerate(lines)
                if "s_sendmsg_rtn_b64" in line and "REALTIME" in line]
    if len(cycles) != 2 or len(realtime) != 2:
        raise ValueError("expected exactly two cycle and two realtime reads")
    start, end = cycles
    inside = lines[start + 1:end]
    fmas = [line for line in inside if re.match(r"v_(?:dual_)?fma(?:c|ak|mk)?_f32\b", line)]
    comparisons = [line for line in inside if re.match(r"v_cmp_\w+_f32", line)]
    adds = [line for line in lines[end + 1:] if "add_f32" in line]
    return {"cycle_read_lines": [start + 1, end + 1], "realtime_read_lines": [i + 1 for i in realtime],
            "fma_encodings_between": len(fmas), "comparison_encodings_between": len(comparisons),
            "add_encodings_after": len(adds), "realtime_inside_cycle_bracket": any(start < i < end for i in realtime),
            "expected_fma_count": len(fmas) == 8, "expected_comparison_count": len(comparisons) == (2 if serial else 8)}


def main():
    summary, output = map(Path, sys.argv[1:3])
    data = json.loads(summary.read_text())
    cases = [r for r in data["rows"] if r["clock"] == 1]
    if len(cases) != 8 or len({(r["slot"], r["serial"]) for r in cases}) != 8:
        raise ValueError("expected eight distinct measured twin cases")
    rows = []
    for case in cases:
        assembly = Path(case["run_directory"]) / "result.json.ir2.txt"
        rows.append({"slot": case["slot"], "serial": case["serial"], "assembly_sha256": sha(assembly),
                     **census(assembly.read_text(errors="replace"), case["serial"])})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary_sha256": sha(summary), "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
