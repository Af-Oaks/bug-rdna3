"""Offline cross-check of retained MB-031 executable and volatile evidence."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(summary_path, output_path):
    summary_path = Path(summary_path)
    summary = json.loads(summary_path.read_text())
    if summary["ladder"] != "MB-031" or summary["iterations"] != 256 or len(summary["results"]) != 16:
        raise ValueError("unexpected matrix or geometry")
    version = subprocess.run(["spirv-dis", "--version"], check=True, capture_output=True, text=True).stdout.strip()
    rows = []
    for case in summary["results"]:
        record = json.loads((Path(case["runs"]["compile"]) / "record.json").read_text())
        spv = Path(record["identity"]["spv"])
        if digest(spv) != case["identity"]["spv_sha256"]:
            raise ValueError("SPIR-V hash differs from summary")
        dis = subprocess.run(["spirv-dis", str(spv)], check=True, capture_output=True, text=True).stdout
        if "OpMemoryModel Logical GLSL450" not in dis or not re.search(r"OpMemberDecorate %\S+ 0 Volatile", dis):
            raise ValueError("expected GLSL450 and volatile member decoration")
        representations = {r["name"]: Path(r["file"]) for r in record["raw"]["representations"]}
        asm = representations["Assembly"].read_text(errors="replace")
        probe_loads = [line.strip() for line in asm.splitlines() if re.search(r"\bbuffer_load_b64\b", line)]
        if len(probe_loads) != case["signature_count"] - 1 or not all("glc" in line for line in probe_loads):
            raise ValueError("unexpected load encodings or memory policy")
        row = {"slot": case["slot"], "range_log2": case["value"], "probe_load_count": len(probe_loads),
               "signature_passed": case["signature_passed"], "spv_sha256": digest(spv),
               "assembly_sha256": digest(representations["Assembly"])}
        if case["backend_representation"] == "llvm" and case["value"] == 0:
            nir = representations["NIR Shader(s)"].read_text(errors="replace")
            llvm = representations["LLVM IR"].read_text(errors="replace")
            row["nir_volatile_load_count"] = len(re.findall(r"@load_ssbo[^\n]*access=coherent\|volatile\|readonly", nir))
            row["llvm_buffer_load_calls"] = len(re.findall(r"call <2 x float> @llvm\.amdgcn\.raw\.buffer\.load", llvm))
            if (row["nir_volatile_load_count"], row["llvm_buffer_load_calls"]) != (4, 1):
                raise ValueError("unexpected NIR/LLVM volatile load counts")
        rows.append(row)
    expected = {("stock-llvm@32", 0), ("stock-llvm@64", 0)}
    failed = {(r["slot"], r["range_log2"]) for r in rows if not r["signature_passed"]}
    if failed != expected:
        raise ValueError(f"unexpected signature failures: {failed}")
    Path(output_path).write_text(json.dumps({"input_sha256": digest(summary_path), "spirv_dis_version": version,
                                            "rows": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
