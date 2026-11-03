"""Fault control must reject wrong output, not just an arbitrary error."""

import json
import struct

import pytest

from microbench.mechanisms import oracle, run, select_fault


def test_mutant_is_exactly_the_predicate_flip():
    normal = (run.HERE / select_fault.NORMAL).read_text(encoding="utf-8")
    fault = (run.HERE / select_fault.FAULT).read_text(encoding="utf-8")
    original = "uint bit = (gid + phase) & 1u;"
    changed = "uint bit = ((gid + phase) & 1u) ^ 1u; // Deliberate faulty control."
    assert normal.count(original) == 1 and fault == normal.replace(original, changed)


def test_fault_requires_matching_runner_and_python_failures(tmp_path):
    record = {"profile": "stock", "mode": "validate", "control": "normal",
              "count": 64, "iterations": 64, "returncode": 3, "gpu_reset": False,
              "raw": {"status": "mismatch", "oracle_passed": False,
                      "subgroup_size": 32, "mismatched_invocations": [64]}}
    path = tmp_path / "record.json"
    output = tmp_path / "result.json.output.bin"
    path.write_text(json.dumps(record), encoding="utf-8")
    bad = bytearray(oracle.expected_buffer(64, 64))
    for i in range(64):
        struct.pack_into("<f", bad, i * 16, -42.0)
    output.write_bytes(bad)
    assert select_fault.verify_fault(tmp_path, "stock", 32)["mismatched_invocations"] == 64
    record["returncode"] = 1
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(run.MechanismsError, match="did not fail as an output mismatch"):
        select_fault.verify_fault(tmp_path, "stock", 32)
    record["returncode"] = 3
    path.write_text(json.dumps(record), encoding="utf-8")
    output.write_bytes(oracle.expected_buffer(64, 64))
    with pytest.raises(run.MechanismsError, match="not rejected for every invocation"):
        select_fault.verify_fault(tmp_path, "stock", 32)
