"""CPU unit tests for scripts/local_ai_swarm.py (sharding, SPIR-V/gz streaming, GPU lock, MCP stdio)."""
from __future__ import annotations

import gzip
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "local_ai_swarm.py"


def load():
    spec = importlib.util.spec_from_file_location("local_ai_swarm_tool", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_iter_virtual_lines_plain_gz_and_spv(tmp_path):
    tool = load()
    plain = tmp_path / "run.log"
    plain.write_text("line1\nline2\n", encoding="utf-8")

    gz = tmp_path / "isa.log.gz"
    with gzip.open(gz, "wt", encoding="utf-8") as fh:
        fh.write("v_fma_f32 v0, v1, v2, v3\ns_waitcnt vmcnt(0)\n")

    spv = tmp_path / "shader.spv"
    spv.write_bytes(b"\x03\x02\x23\x07fake-spv")
    fake_dis = tmp_path / "fake_spirv_dis.sh"
    fake_dis.write_text("#!/bin/sh\necho '; SPIR-V'\necho 'OpCapability Shader'\n", encoding="utf-8")
    fake_dis.chmod(0o755)

    rows = list(tool.iter_virtual_lines([plain, gz, spv], spirv_dis_bin=str(fake_dis)))
    texts = [r[2] for r in rows]
    assert texts[0:2] == ["line1", "line2"]
    assert texts[2:4] == ["v_fma_f32 v0, v1, v2, v3", "s_waitcnt vmcnt(0)"]
    assert texts[4].startswith("; === SPIRV:")
    assert texts[5:7] == ["; SPIR-V", "OpCapability Shader"]


def test_plan_shards_sparse_full_and_grep_non_overlapping(tmp_path):
    tool = load()
    big = tmp_path / "million_sim.log"
    lines = [
        f"2026-12-07T09:00:00Z seq={i:06d} msg=payload_abcdefghijklmnopqrstuvwxyz_{i % 97}"
        + (" ERROR_SPIKE" if i in (500, 25000, 49500) else "")
        for i in range(1, 50001)
    ]
    big.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Sparse: 10 agents with 8,000-char shard cap over ~3.9 MB log
    sparse = tool.plan_shards([big], agents=10, strategy="sparse", target_chars_override=8000)
    assert sparse["effective_strategy"] == "sparse"
    assert sparse["total_lines"] == 50000
    assert len(sparse["shards"]) == 10
    assert 0 < sparse["sampled_lines"] < sparse["total_lines"]
    assert sparse["coverage_pct"] == round(100.0 * sparse["sampled_lines"] / 50000, 2)

    # Verify non-overlapping strictly ascending line ranges
    prev_end = 0
    for shard in sparse["shards"]:
        assert len(shard["sources"]) == 1
        src = shard["sources"][0]
        assert src["start_line"] > prev_end
        assert src["end_line"] >= src["start_line"]
        prev_end = src["end_line"]

    # Grep-guided mode finds all 3 spikes with +/- 5 lines of context
    grepped = tool.plan_shards(
        [big], agents=5, strategy="grep", grep_pattern="ERROR_SPIKE", context_lines=5, target_chars_override=8000
    )
    assert grepped["grep_hits"] == 3
    assert grepped["sampled_lines"] == 3 * 11  # 3 isolated hits * (5 + 1 + 5)
    assert all("ERROR_SPIKE" in s["text"] for s in grepped["shards"])

    # Full mode covers 100% of a smaller log
    small = tmp_path / "small.log"
    small.write_text("\n".join(f"row {i}" for i in range(200)) + "\n", encoding="utf-8")
    full = tool.plan_shards([small], agents=4, strategy="full", target_chars_override=400)
    assert full["sampled_lines"] == 200
    assert full["coverage_pct"] == 100.0


def test_gpu_lease_lock_blocks_local_ai(tmp_path):
    tool = load()
    lock = tmp_path / "research-campaign.gpu.lock"
    lock.write_text("active\n", encoding="utf-8")

    # Hold exclusive flock in a separate OS process
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import fcntl, sys, time; "
                f"f = open({str(lock)!r}, 'r+'); "
                "fcntl.flock(f.fileno(), fcntl.LOCK_EX); "
                "print('LOCKED', flush=True); "
                "time.sleep(10)"
            ),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "LOCKED"
        with pytest.raises(tool.LocalAiBusyError, match="GPU lease"):
            tool.check_gpu_available_for_local_ai(lease_lock=lock, quiet_state_dir=tmp_path / "no_quiet")
    finally:
        holder.terminate()
        holder.wait(timeout=5)

    # Once released, check passes
    tool.check_gpu_available_for_local_ai(lease_lock=lock, quiet_state_dir=tmp_path / "no_quiet")


def test_fit_shard_to_token_budget_trims_cleanly(monkeypatch):
    tool = load()
    # Pretend each character is 1 token
    monkeypatch.setattr(tool, "tokenize_count", lambda _url, content, timeout=60.0: len(content))
    shard_text = "\n".join(f"line_{i:04d}_" + "x" * 40 for i in range(100))
    fitted, toks, trimmed = tool.fit_shard_to_token_budget(
        "http://127.0.0.1:8098", "SYS", "HDR", shard_text, max_prompt_tokens=600
    )
    assert toks <= 600
    assert trimmed > 0
    assert all(line.startswith("line_") for line in fitted.splitlines())


def test_mcp_stdio_handshake_and_status():
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "qwen4_status", "arguments": {}}},
    ]
    wire_in = "\n".join(json.dumps(m) for m in msgs) + "\n"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "mcp"],
        input=wire_in,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert [r["id"] for r in responses] == [1, 2, 3]
    assert responses[0]["result"]["serverInfo"]["name"] == "local-qwen4"
    tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
    assert tool_names == {"qwen4_swarm_investigate", "qwen4_context_pack", "qwen4_status", "qwen4_stop"}
    status_payload = json.loads(responses[2]["result"]["content"][0]["text"])
    assert status_payload["port"] == 8098
    assert "gpu_free_for_local_ai" in status_payload
