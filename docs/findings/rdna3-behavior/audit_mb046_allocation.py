"""Join MB-045/046 sweeps and check fixed LDS allocation, work, and outputs."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    first, second, output = map(Path, sys.argv[1:4])
    summaries = [json.loads(p.read_text()) for p in (first, second)]
    if [x["ladder"] for x in summaries] != ["MB-045", "MB-046"]:
        raise ValueError("expected cross-lane and fixed-allocation summaries")
    maps = [{(r["slot"], r["value"]): r for r in s["results"]} for s in summaries]
    if any(len(m) != len(s["results"]) for m, s in zip(maps, summaries, strict=True)):
        raise ValueError("duplicate profile/stride keys")
    slots = {"stock-wave32@32", "stock-wave32-nosched@32", "stock@64", "stock-llvm@32", "stock-llvm@64"}
    strides = {1, 2, 4, 8, 16, 32, 64}
    if maps[0].keys() != {(slot, stride) for slot in slots for stride in strides} or maps[0].keys() != maps[1].keys():
        raise ValueError("profile/stride coverage differs")
    gate = explore.definition()["ladders"]["MB-046"]["work_loop_gate"]
    rows = []
    for key in sorted(maps[0]):
        arms = [m[key] for m in maps]
        if arms[1]["statistics"].get("LDS size") != 16384:
            raise ValueError(f"fixed allocation failed: {key}")
        fields = ("binary_sha256", "driver_files", "environment", "profile_sha256",
                  "device_id", "vendor_id", "driver_info", "subgroup_size")
        if any(arms[0]["identity"][k] != arms[1]["identity"][k] for k in fields):
            raise ValueError(f"compiler identity differs: {key}")
        payload = []
        for arm in arms:
            assembly = Path(arm["runs"]["compile"]) / "result.json.ir2.txt"
            readback = Path(arm["runs"]["validate"]) / "result.json.output.bin"
            inputs = Path(arm["runs"]["validate"]) / "result.json.input.bin"
            if sha(assembly) != arm["assembly_sha256"]:
                raise ValueError(f"assembly changed: {assembly}")
            asm = assembly.read_text(errors="replace")
            loop = explore.work_loop_audit(asm, gate)
            if not loop["passed"] or explore.code_digest(asm) != arm["code_sha256"]:
                raise ValueError(f"work gate or code identity failed: {key}")
            blocks = {m.group(1): m.group(2) for m in explore._BLOCK.finditer(asm)}
            payload.append({"input_sha256": sha(inputs), "output_sha256": sha(readback),
                            "code_sha256": arm["code_sha256"], "statistics": arm["statistics"],
                            "mnemonics": explore.mnemonic_counts(blocks[loop["loop_label"]])})
        if any(payload[0][name] != payload[1][name] for name in ("input_sha256", "output_sha256")):
            raise ValueError(f"input or output mismatch: {key}")
        rows.append({"slot": key[0], "stride": key[1], "original": payload[0],
                     "fixed_allocation": payload[1], "identical_code": payload[0]["code_sha256"] == payload[1]["code_sha256"]})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"inputs": [{"path": str(p), "sha256": sha(p)} for p in (first, second)],
                   "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
