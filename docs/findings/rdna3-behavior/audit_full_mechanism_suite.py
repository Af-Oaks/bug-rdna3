"""Recheck the retained suite-full mechanism comparison records, without GPU access."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from microbench.mechanisms import explore, oracle

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data/microbench/mechanisms/backend_compare"
SESSION = ROOT / "data/sessions/microbench/20261101-192611_microbench_suite-complete-ladders"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    definition_path = ROOT / "data/analysis/suite-backend-audit/ladders-20261101.json"
    spec = load(definition_path)["ladders"]
    summaries = sorted(DATA.glob("suite-full-*/summary.json"))
    by_ladder = {load(path)["ladder"]: path for path in summaries}
    require(len(summaries) == len(by_ladder) and set(by_ladder) == set(spec), "ladder coverage differs")
    total = 0
    failures = []
    controls_seen: set[str] = set()
    hashes = {}
    for name, path in by_ladder.items():
        summary = load(path)
        hashes[name] = digest(path)
        require(summary["definition_sha256"] == digest(definition_path), f"{name}: definition changed")
        require(summary["profiles"] == ["stock", "stock-llvm"], f"{name}: unexpected profiles")
        require(summary["values"] == spec[name]["values"], f"{name}: unexpected values")
        wanted = {(p, v) for p in summary["profiles"] for v in summary["values"]}
        rows = summary["results"]
        require(len(rows) == len(wanted) and {(r["slot"], r["value"]) for r in rows} == wanted,
                f"{name}: incomplete or duplicate cases")
        for value in summary["values"]:
            peers = [r for r in rows if r["value"] == value]
            for key in ("spv_sha256", "device_id", "vendor_id"):
                require(len({r["identity"][key] for r in peers}) == 1, f"{name} {value}: {key} mismatch")
        for row in rows:
            total += 1
            ident = row["identity"]
            records = {mode: load(Path(directory) / "record.json") for mode, directory in row["runs"].items()}
            for mode, record in records.items():
                require(record["mode"] == mode and record["returncode"] == 0 and not record["gpu_reset"],
                        f"{name} {row['slot']} {row['value']}: bad {mode}")
                require(record["identity"]["spv_sha256"] == ident["spv_sha256"] and
                        record["identity"]["driver_files"] == ident["driver_files"], "record identity mismatch")
                require(digest(Path(record["identity"]["spv"])) == ident["spv_sha256"], "SPIR-V bytes changed")
                raw = record["raw"]
                require(raw["subgroup_size"] == ident["subgroup_size"], "subgroup mismatch")
                asm = [r for r in raw["representations"] if r["name"] == "Assembly" and r["is_text"]]
                require(len(asm) == 1, "missing assembly")
                assembly = Path(asm[0]["file"]).read_text(encoding="utf-8", errors="replace")
                require(explore.code_digest(assembly) == row["code_sha256"], "code digest mismatch")
                require(explore.signature_count(assembly, spec[name]["signature"]) == row["signature_count"],
                        "signature mismatch")
            validate = records["validate"]
            require(validate["raw"]["oracle_passed"] and validate["raw"]["readbacks_checked"] == 2,
                    "normal runner oracle failed")
            readback = Path(row["runs"]["validate"]) / "result.json.output.bin"
            require(not oracle.mismatches(readback.read_bytes(), validate["count"], validate["iterations"]),
                    "Python oracle rejected final normal readback")
            require(row["signature_minimum"] == int(spec[name].get("min_signature", 1)) and
                    row["signature_passed"] == (row["signature_count"] >= row["signature_minimum"]),
                    "signature verdict mismatch")
            if not row["signature_passed"]:
                failures.append([name, row["slot"], row["value"]])
            if row["backend_representation"] == "llvm":
                require(row["statistics"]["Instructions"] is None and row["statistics"]["VOPD"] is None,
                        "LLVM ACO-only statistics are not missing")
            require({c["control"] for c in row["controls"]} == {"zero-work", "partial-write", "corrupt-output"},
                    "missing negative control")
            for control in row["controls"]:
                directory = Path(control["run_directory"])
                if str(directory) in controls_seen:
                    continue
                controls_seen.add(str(directory))
                record = load(directory / "record.json")
                require(record["returncode"] == 3 and record["control"] == control["control"] and
                        record["raw"]["oracle_passed"] is False, "negative runner control failed")
                readback = directory / "result.json.output.bin"
                require(bool(oracle.mismatches(readback.read_bytes(), record["count"], record["iterations"])),
                        "negative control escaped Python oracle")
    print(json.dumps({"ladders": len(by_ladder), "rows": total, "signature_failed": failures,
                      "negative_controls": len(controls_seen), "summary_sha256": hashes,
                      "session_manifest_sha256": digest(SESSION / "session.json"),
                      "registry_sha256": digest(SESSION / "artifacts.json"),
                      "audit_source_sha256": digest(Path(__file__))}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
