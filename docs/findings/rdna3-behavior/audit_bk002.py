"""Recheck saved BK-002/BK-003 canary outputs independently; CPU only, no driver loading.

Usage: audit_bk002.py <qualification_summary.json> <fresh output.json>

Recomputes the BK-001 integer oracle from the retained input/output bytes, checks every
record against its raw artifact hash, counts VOPD pairs in the retained final assembly,
and verifies the emitted pair against the documented bank/parity legality that ACO
implements (`get_vopd_info` mask {0x3, 0x3, 0x1}, opposite destination parity).
"""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

DUAL = re.compile(r"v_dual_add_f32 v(\d+), v(\d+), v(\d+) :: v_dual_add_f32 v(\d+), v(\d+), v(\d+)")
BANK_MASK = (0x3, 0x3, 0x1)


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def src_banks(regs):
    banks = 0
    for port, reg in enumerate(regs):
        banks |= 1 << (port * 4 + (reg & BANK_MASK[port]))
    return banks


def pair_legality(assembly):
    """Return the documented-constraint check for the single emitted dual ADD."""
    matches = DUAL.findall(assembly)
    assert len(matches) == 1, matches
    dx, x0, x1, dy, y0, y1 = (int(v) for v in matches[0])
    x_banks, y_banks = src_banks((x0, x1)), src_banks((y0, y1))
    return {"opx": f"v{dx} = v{x0} + v{x1}", "opy": f"v{dy} = v{y0} + v{y1}",
            "dst_parity_opposite": (dx & 1) != (dy & 1),
            "src0_banks": [x0 % 4, y0 % 4], "src1_banks": [x1 % 4, y1 % 4],
            "src_banks_disjoint": (x_banks & y_banks) == 0}


def audit(path):
    summary = json.loads(path.read_text())
    records = summary["records"]
    assert len(records) == 10
    rows, artifacts, legality = [], {str(path): digest(path)}, None
    for record in records:
        raw_path = Path(record["artifact_path"])
        assert digest(raw_path) == record["artifact_sha256"]
        raw = json.loads(raw_path.read_text())
        for k, v in raw.items():
            assert record[k] == v, k
        for f in raw_path.parent.glob(raw_path.name + "*"):
            artifacts[str(f)] = digest(f)
        count, n = raw["count"], raw["iterations"]
        initial, expected = [], []
        for i in range(count):
            x, y, z, w = 1 + i % 251, 3 + 17 * i % 251, 1 + i % 3, 1 + 7 * i % 5
            initial.extend((x, y, z, w))
            expected.extend((x + n * z, y + n * w, z, w))
        expected = struct.pack("<" + "f" * len(expected), *expected)
        assert Path(str(raw_path) + ".input.bin").read_bytes() == struct.pack("<" + "f" * len(initial), *initial)
        observed = Path(str(raw_path) + ".output.bin").read_bytes()
        assert len(observed) == len(expected)
        wrong = sum(observed[i:i + 16] != expected[i:i + 16] for i in range(0, len(expected), 16))
        target = {"normal": 0, "zero-work": count, "partial-write": 1, "corrupt-output": 1}[raw["control"]]
        assert wrong == target, (raw["control"], wrong)
        assert raw["mismatched_invocations"][-1] == wrong
        assert raw["reps_ns"] == [] and raw["subgroup_size"] == 32
        assembly = next(Path(x["file"]).read_text() for x in raw["representations"] if x["name"] == "Assembly")
        dual = sum("v_dual_add_f32" in line for line in assembly.splitlines())
        scalar_adds = sum("v_add_f32_e32" in line for line in assembly.splitlines())
        novopd = record["profile"].endswith("novopd")
        assert dual == raw["statistics"]["VOPD"]
        assert (dual, scalar_adds) == ((0, 2) if novopd else (1, 0)), (dual, scalar_adds)
        if not novopd:
            check = pair_legality(assembly)
            assert check["dst_parity_opposite"] and check["src_banks_disjoint"], check
            assert legality in (None, check)
            legality = check
        rows.append({"tag": record["tag"], "profile": record["profile"], "count": count, "iterations": n,
                     "readbacks": raw["readbacks_checked"], "final_mismatched_invocations": wrong,
                     "vopd_add_instructions": dual, "scalar_encoded_adds": scalar_adds,
                     "assembly_sha256": digest(next(x["file"] for x in raw["representations"] if x["name"] == "Assembly"))})
    return {"summary_sha256": digest(path), "process_calls": len(rows),
            "readbacks": sum(r["readbacks"] for r in rows),
            "dispatches": sum(r["readbacks"] for r in rows if "zero-work" not in r["tag"]),
            "timed_dispatches": 0, "emitted_pair_legality": legality, "rows": rows,
            "artifact_sha256": artifacts, "audit_source_sha256": digest(__file__)}


if __name__ == "__main__":
    result = audit(Path(sys.argv[1]))
    with Path(sys.argv[2]).open("x") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("rows", "artifact_sha256")}))
