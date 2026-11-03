"""Fault control must reject wrong output, not just an arbitrary error."""

import json
import struct

import pytest

from microbench.mechanisms import address_fault, oracle, run


def test_mutant_is_exactly_the_wrong_address():
    normal = (run.HERE / address_fault.NORMAL).read_text(encoding="utf-8")
    fault = (run.HERE / address_fault.FAULT).read_text(encoding="utf-8")
    original = "return src.data[index].zw - expected_value(index);"
    changed = "return src.data[0u].zw - expected_value(index); // Deliberate wrong-address control."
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
    assert address_fault.verify_fault(tmp_path, "stock", 32)["mismatched_invocations"] == 64
    record["returncode"] = 1
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(run.MechanismsError, match="did not fail as an output mismatch"):
        address_fault.verify_fault(tmp_path, "stock", 32)
    record["returncode"] = 3
    path.write_text(json.dumps(record), encoding="utf-8")
    output.write_bytes(oracle.expected_buffer(64, 64))
    with pytest.raises(run.MechanismsError, match="not rejected for every invocation"):
        address_fault.verify_fault(tmp_path, "stock", 32)
