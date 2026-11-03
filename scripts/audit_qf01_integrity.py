#!/usr/bin/env python3
"""Audit retained qf01 step coverage and identities without changing artifacts."""

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from microbench.mechanisms import quiet


def read(path: Path, inputs: dict[str, str]) -> dict:
    raw = path.read_bytes()
    inputs[str(path)] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--manifest", type=Path, help="write a fresh JSON input and verdict manifest")
parser.add_argument("--labels", default="qf01_b01,qf01_b02",
                    help="comma-separated battery labels to audit (default: the b01/b02 audit)")
args = parser.parse_args()
errors = []
inputs: dict[str, str] = {}
coverage = []
for label in [x for x in args.labels.split(",") if x]:
    root = quiet.root(label)
    plan_path = root / "plan.json"
    plan = read(plan_path, inputs)
    plan_hash = inputs[str(plan_path)]
    rotation = plan["battery"]["rotation"]
    for unit in plan["units"]:
        if unit["status"] != "ok":
            errors.append(f"{label}/{unit['id']}: plan status {unit['status']}")
            continue
        good = invalid = 0
        for directory in sorted((root / unit["id"]).iterdir()):
            if not directory.is_dir():
                continue
            run_id = directory.name
            record_path = quiet.paths.data_dir() / "gpu_quiet" / "runs" / run_id / "result.json"
            if not record_path.is_file():
                errors.append(f"{label}/{unit['id']}/{run_id}: missing quiet result")
                continue
            result = read(record_path, inputs)
            if result.get("valid") is not True:
                invalid += 1
                continue
            good += 1
            steps = result.get("steps", [])
            if (len(steps) != len(rotation) or result.get("run_id") != run_id
                    or any(s.get("index") != i or s.get("profile") != rotation[i]
                           or s.get("clock") != "ok" or s.get("exit_code") != 0
                           for i, s in enumerate(steps))):
                errors.append(f"{label}/{unit['id']}/{run_id}: quiet step identity or clock")
            for block in range(len(rotation)):
                path = directory / f"step{block:02d}.json"
                if not path.is_file():
                    errors.append(f"{label}/{unit['id']}/{run_id}: missing step {block}")
                    continue
                step = read(path, inputs)
                env = step.get("quiet", {})
                if (step.get("label") != label or step.get("unit") != unit["id"] or step.get("block") != block
                        or step.get("plan_sha256") != plan_hash or env.get("TCC_QUIET_RUN") != run_id
                        or env.get("TCC_QUIET_STEP") != str(block) or env.get("TCC_CLOCK_PROFILE") != rotation[block]):
                    errors.append(f"{label}/{unit['id']}/{run_id}: step {block} identity")
                expected = {(v, slot, rep) for v in unit["values"] for slot in unit["slots"]
                            for rep in range(unit["repetitions"])}
                actual = Counter((r["value"], r["slot"], r["rep"]) for r in step["rows"])
                if set(actual) != expected or any(n != 1 for n in actual.values()):
                    errors.append(f"{label}/{unit['id']}/{run_id}: step {block} row coverage")
                for row in step["rows"]:
                    key = f"{row['value']}|{row['slot']}"
                    ns = row["gpu_ns_per_dispatch"]
                    if (key not in unit["batch"] or row["batch"] != unit["batch"][key]
                            or row["code_sha256"] != unit["code_sha256"].get(key)
                            or row["subgroup_size"] != unit["subgroup_size"].get(key)
                            or row["block"] != block or not isinstance(ns, (int, float))
                            or not math.isfinite(ns) or ns <= 0):
                        errors.append(f"{label}/{unit['id']}/{run_id}: step {block} row identity {key}")
        print(f"{label}/{unit['id']}: valid={good}, invalid={invalid}, required={plan['battery']['runs_per_unit']}")
        coverage.append({"label": label, "unit": unit["id"], "valid": good, "invalid": invalid,
                         "required": plan["battery"]["runs_per_unit"]})
        if good != plan["battery"]["runs_per_unit"]:
            errors.append(f"{label}/{unit['id']}: unexpected valid-run count {good}")

manifest = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()
manifest_sha = hashlib.sha256(manifest).hexdigest()
print(f"input_files={len(inputs)} input_manifest_sha256={manifest_sha}")
if args.manifest:
    payload = {"source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               "inputs_sha256": manifest_sha, "inputs": inputs, "coverage": coverage, "errors": errors}
    with args.manifest.open("x", encoding="utf-8") as output:
        json.dump(payload, output, indent=2)
        output.write("\n")
for error in errors:
    print(f"ERROR {error}")
if errors:
    raise SystemExit(1)
print("integrity checks passed")
