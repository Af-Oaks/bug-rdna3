"""Compare reported code and outputs before/after full-subgroup pipeline mode."""

import hashlib
import json
import sys
from pathlib import Path

from microbench.mechanisms import explore


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    old_path, new_path, output = map(Path, sys.argv[1:4])
    old, new = (json.loads(path.read_text()) for path in (old_path, new_path))
    def key(row):
        return row["slot"], row["serial"], row["clock"]

    a = {key(row): row for row in old["rows"]}
    b = {key(row): row for row in new["rows"]}
    if len(a) != 24 or len(b) != 24 or len(old["rows"]) != 24 or len(new["rows"]) != 24 or a.keys() != b.keys():
        raise ValueError("missing, duplicate or mismatched cases")
    rows = []
    for case in sorted(a):
        left, right = a[case], b[case]
        for field in ("spv_sha256", "driver_files"):
            if left["identity"][field] != right["identity"][field]:
                raise ValueError(f"{case}: shader or driver identity changed")
        dirs = [Path(r["run_directory"]) for r in (left, right)]
        paths = [p / "result.json.ir2.txt" for p in dirs]
        code = [explore.code_digest(p.read_text(errors="replace")) for p in paths]
        rows.append({"slot": case[0], "serial": case[1], "clock": case[2],
                     "assembly_sha256": [sha(p) for p in paths], "same_reported_code": code[0] == code[1],
                     "same_input": sha(dirs[0] / "result.json.input.bin") == sha(dirs[1] / "result.json.input.bin"),
                     "same_output": sha(dirs[0] / "result.json.output.bin") == sha(dirs[1] / "result.json.output.bin")})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        json.dump({"old_sha256": sha(old_path), "new_sha256": sha(new_path),
                   "script_sha256": sha(Path(__file__)), "rows": rows}, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
