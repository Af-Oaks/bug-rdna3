"""Find a narrow CLOCK=4 reported-text dependency pattern, not a CFG proof."""

import hashlib
import json
import re
import sys
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace(text, serial):
    lines = [line.partition(";")[0].strip() for line in text.splitlines()]
    reads = [(i, re.search(r"s_getreg_b32\s+(s\d+),.*HW_REG_SHADER_CYCLES", line))
             for i, line in enumerate(lines)]
    reads = [(i, m.group(1)) for i, m in reads if m]
    if len(reads) != 2:
        raise ValueError("expected two cycle reads")
    (start, scalar), (end, _) = reads
    fmas = [i for i, line in enumerate(lines[:start]) if re.match(r"v_fma_f32\b", line)]
    if len(fmas) != 8:
        raise ValueError("expected eight textual pre-read FMAs")
    pre = lines[fmas[-1] + 1:start]
    if sum(bool(re.match(r"v_cmp_le_f32", line)) for line in pre) != (2 if serial else 8):
        raise ValueError("unexpected pre-read result comparisons")
    if not any("s_cbranch_execz" in line or "s_and_saveexec" in line for line in pre):
        raise ValueError("missing pre-read mask operation")
    between = lines[start + 1:end]
    # Some listings use an alternate zero assignment under a different EXEC
    # mask. This identifies the visible read path, not all dynamic paths.
    copies = []
    for line in between:
        for part in line.split("::"):
            m = re.search(r"v_(?:dual_)?mov_b32(?:_e\d+)?\s+(v\d+),\s*(s\d+)\b", part)
            if m and m.group(2) == scalar:
                copies.append(m.group(1))
    candidates = []
    for i, line in enumerate(between):
        m = re.match(r"v_and_or_b32\s+(v\d+),\s*(v\d+),\s*1,\s*0\.5\b", line)
        if m and m.group(2) in copies:
            candidates.append((i, m.group(1)))
        m = re.match(r"v_and_b32(?:_e\d+)?\s+(v\d+),\s*1,\s*(v\d+)\b", line)
        if m and m.group(2) in copies:
            j = i + 1
            while j < len(between) and between[j].startswith("s_delay_alu"):
                j += 1
            if j < len(between) and re.match(rf"v_add_nc_u32(?:_e\d+)?\s+{m.group(1)},\s*0\.5,\s*{m.group(1)}\b", between[j]):
                candidates.append((j, m.group(1)))
    if len(candidates) != 1:
        raise ValueError(f"expected one visible threshold path, found {candidates}")
    i, threshold = candidates[0]
    comparisons = [line for line in between[i + 1:] if re.match(r"v_cmp_ge_f32", line)]
    if len(comparisons) != (2 if serial else 8) or any(not re.search(rf",\s*{threshold}\b", line) for line in comparisons):
        raise ValueError("unexpected threshold comparison operands")
    if not any("s_cbranch_execz" in line or re.search(r"s_and_b(?:32|64)\s+exec", line)
               for line in between[i + 1:]):
        raise ValueError("missing end-read mask operation")
    return {"read_scalar": scalar, "copied_vectors": copies, "threshold_vector": threshold,
            "pre_read_compares": 2 if serial else 8, "threshold_compares": len(comparisons)}


def main():
    summary, output = map(Path, sys.argv[1:3])
    data = json.loads(summary.read_text())
    cases = [r for r in data["rows"] if r["clock"] == 4]
    if len(cases) != 8 or len({(r["slot"], r["serial"]) for r in cases}) != 8:
        raise ValueError("expected eight distinct control cases")
    rows = []
    for case in cases:
        path = Path(case["run_directory"]) / "result.json.ir2.txt"
        try:
            result = {"matched": True, **trace(path.read_text(errors="replace"), case["serial"])}
        except ValueError as error:
            result = {"matched": False, "reason": str(error)}
        rows.append({"slot": case["slot"], "serial": case["serial"], "assembly_sha256": sha(path), **result})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"summary_sha256": sha(summary), "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
