#!/usr/bin/env python3
"""Local Qwen4-35B-A3B swarm post-processor (CLI + Stdio MCP server) for TCC_bug_amd.

Connects `/home/methos/Documents/AI_PROJECTS/local_AI` (Vulkan RADV `llama-server`,
409,600-token context, port 8098) for post-processing massive logs, compressed shader
dumps (`.gz`/`.zst`), and binary SPIR-V modules (`.spv`, streamed through `spirv-dis`)
using a map-reduce swarm of N x ~100K-context local agents multiplexed over concurrent
GPU slots, while enforcing RX 7800 XT mutual exclusion against TCC GPU benchmarks.

Do not modify `/home/methos/Documents/AI_PROJECTS/local_AI`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import glob
import gzip
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCAL_AI_ROOT = Path("/home/methos/Documents/AI_PROJECTS/local_AI")
RUN_QWEN4_SH = LOCAL_AI_ROOT / "scripts" / "run_qwen4.sh"
GPU_LEASE_LOCK = REPO_ROOT / "build" / "research-campaign.gpu.lock"
QUIET_STATE_DIR = Path("/run/tcc-gpu-quiet")
SERVER_STATE = REPO_ROOT / "build" / "local-qwen4-server.json"
SERVER_LOG = REPO_ROOT / "build" / "local-qwen4-server.log"
OUTPUT_ROOT = REPO_ROOT / "data" / "analysis" / "local_ai_swarm"
DRM_DEV = Path("/sys/class/drm/card1/device")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8098
SPIRV_DIS = "/usr/bin/spirv-dis"

SKIP_DIR_NAMES = frozenset({
    ".git", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules", ".venv",
})
TEXT_SUFFIXES = frozenset({
    ".log", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".md", ".tex", ".bib",
    ".py", ".cpp", ".cc", ".c", ".hpp", ".h", ".sh", ".toml", ".yaml", ".yml",
    ".comp", ".glsl", ".vert", ".frag", ".hlsl", ".spvasm", ".isa", ".s", ".asm",
})


class LocalAiError(RuntimeError):
    """Base error for local Qwen4 swarm operations."""


class LocalAiBusyError(LocalAiError):
    """Raised when the RX 7800 XT is currently owned by a TCC GPU run."""


# ---------------------------------------------------------------------------
# 1.1 RX 7800 XT mutual exclusion & llama-server lifecycle
# ---------------------------------------------------------------------------


def _read_int(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def gpu_memory_mib(drm_dev: Path = DRM_DEV) -> dict[str, float | None]:
    vram = _read_int(drm_dev / "mem_info_vram_used")
    gtt = _read_int(drm_dev / "mem_info_gtt_used")
    busy = _read_int(drm_dev / "gpu_busy_percent")
    return {
        "vram_used_mib": round(vram / (1024 * 1024), 1) if vram is not None else None,
        "gtt_used_mib": round(gtt / (1024 * 1024), 1) if gtt is not None else None,
        "gpu_busy_pct": busy,
    }


def check_gpu_available_for_local_ai(
    lease_lock: Path = GPU_LEASE_LOCK,
    quiet_state_dir: Path = QUIET_STATE_DIR,
) -> None:
    """Refuse to start or use local AI on the RX 7800 XT during active TCC GPU runs."""
    if lease_lock.exists():
        try:
            with lease_lock.open("r+", encoding="utf-8") as fh:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError as exc:
                    raise LocalAiBusyError(
                        f"GPU lease {lease_lock} is held by an active TCC benchmark/replay; "
                        "refusing to start/use local AI on RX 7800 XT"
                    ) from exc
        except PermissionError as exc:
            raise LocalAiBusyError(
                f"GPU lease {lease_lock} is unreadable/locked; refusing to touch GPU"
            ) from exc

    try:
        state_files = sorted(quiet_state_dir.glob("*.json")) if quiet_state_dir.is_dir() else []
    except OSError:
        state_files = []
    for state_path in state_files:
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and not data.get("restored"):
            raise LocalAiBusyError(
                f"Active gpu_quiet_run detected in {state_path}; refusing to touch GPU"
            )


def _http_json(
    base_url: str,
    route: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(base_url + route, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _server_health_and_props(port: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    base_url = f"http://{DEFAULT_HOST}:{port}"
    try:
        health = _http_json(base_url, "/health", timeout=3.0)
    except (OSError, urllib.error.URLError, ValueError):
        return None, None
    props: dict[str, Any] | None = None
    try:
        props = _http_json(base_url, "/props", timeout=3.0)
    except (OSError, urllib.error.URLError, ValueError):
        props = None
    return health, props


def _read_server_state(state_path: Path = SERVER_STATE) -> dict[str, Any] | None:
    if not state_path.is_file():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _pid_is_llama_server(pid: int) -> bool:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    return b"llama-server" in raw or b"run_qwen4.sh" in raw


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def server_status(port: int = DEFAULT_PORT) -> dict[str, Any]:
    health, props = _server_health_and_props(port)
    state = _read_server_state()
    lease_free = True
    lease_error = None
    try:
        check_gpu_available_for_local_ai()
    except LocalAiBusyError as exc:
        lease_free = False
        lease_error = str(exc)

    running = health is not None and health.get("status") == "ok"
    total_slots = props.get("total_slots") if isinstance(props, dict) else None
    slot_ctx = None
    if isinstance(props, dict):
        dgs = props.get("default_generation_settings")
        if isinstance(dgs, dict):
            slot_ctx = dgs.get("n_ctx")

    return {
        "port": port,
        "url": f"http://{DEFAULT_HOST}:{port}",
        "running": running,
        "health": health,
        "total_slots": total_slots,
        "slot_ctx": slot_ctx,
        "managed_state": state,
        "gpu_free_for_local_ai": lease_free,
        "gpu_busy_reason": lease_error,
        "gpu": gpu_memory_mib(),
        "run_qwen4_exists": RUN_QWEN4_SH.is_file(),
    }


def stop_server(port: int = DEFAULT_PORT, state_path: Path = SERVER_STATE) -> dict[str, Any]:
    state = _read_server_state(state_path)
    stopped_pids: list[int] = []

    if state and state.get("port") == port:
        pid = state.get("pid")
        pgid = state.get("pgid")
        if isinstance(pid, int) and _pid_alive(pid) and _pid_is_llama_server(pid):
            target_pgid = pgid if isinstance(pgid, int) else pid
            try:
                os.killpg(target_pgid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 10.0
            while _pid_alive(pid) and time.monotonic() < deadline:
                time.sleep(0.2)
            if _pid_alive(pid):
                try:
                    os.killpg(target_pgid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                time.sleep(0.5)
            stopped_pids.append(pid)
        try:
            state_path.unlink(missing_ok=True)
        except OSError:
            pass

    # Verify port is no longer serving; if an unmanaged llama-server is bound on our port,
    # signal only llama-server processes owned by the current user on this exact port.
    health, _ = _server_health_and_props(port)
    if health is not None:
        uid = os.getuid()
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            try:
                if entry.stat().st_uid != uid:
                    continue
                cmdline = (entry / "cmdline").read_bytes().decode("utf-8", errors="ignore")
            except OSError:
                continue
            if "llama-server" in cmdline and f"--port\x00{port}" in cmdline:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    continue
                deadline = time.monotonic() + 10.0
                while _pid_alive(pid) and time.monotonic() < deadline:
                    time.sleep(0.2)
                if _pid_alive(pid):
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                stopped_pids.append(pid)

    if stopped_pids:
        time.sleep(1.0)
    health_after, _ = _server_health_and_props(port)
    return {
        "stopped": health_after is None,
        "stopped_pids": stopped_pids,
        "port": port,
        "gpu": gpu_memory_mib(),
    }


def _choose_multislot_ncmoe(baseline_vram_mib: float, slots: int) -> int:
    if slots <= 1:
        return 0
    if slots >= 4:
        return 6 if baseline_vram_mib <= 1350 else 8
    if baseline_vram_mib <= 1100:
        return 4
    if baseline_vram_mib <= 1650:
        return 6
    return 8


def _spawn_qwen4(
    port: int,
    slots: int,
    total_ctx: int,
    mode: str,
    spec_flag: str,
    think_budget: int,
    startup_timeout: float,
) -> tuple[subprocess.Popen[bytes], dict[str, Any]]:
    if not RUN_QWEN4_SH.is_file():
        raise LocalAiError(f"Missing Qwen4 launcher: {RUN_QWEN4_SH}")

    cmd = ["bash", str(RUN_QWEN4_SH), "-c", str(total_ctx), "--port", str(port)]
    if mode == "quality":
        cmd.append("--quality")
    if spec_flag == "mtp":
        cmd.append("--mtp")
    elif spec_flag == "none":
        cmd.append("--no-spec")

    # Extra args forwarded to llama-server by run_qwen4.sh (last arg wins in llama.cpp).
    cmd += ["-np", str(slots)]
    if think_budget >= 0:
        cmd += ["--reasoning-budget", str(think_budget)]

    if mode == "speed" and slots > 1:
        vram_mib = gpu_memory_mib().get("vram_used_mib") or 1500.0
        ncmoe = _choose_multislot_ncmoe(vram_mib, slots)
        cmd += [
            "--n-cpu-moe", str(ncmoe),
            "--moe-cache-mib", "256",
            "--moe-cache-cpu-share", "0.0",
            "-ub", "128" if vram_mib <= 1650 else "64",
        ]

    SERVER_LOG.parent.mkdir(parents=True, exist_ok=True)
    log_fh = SERVER_LOG.open("wb")
    proc = subprocess.Popen(
        cmd,
        cwd=str(LOCAL_AI_ROOT),
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log_fh.close()

    state = {
        "pid": proc.pid,
        "pgid": os.getpgid(proc.pid),
        "port": port,
        "slots": slots,
        "total_ctx": total_ctx,
        "mode": mode,
        "spec_used": spec_flag,
        "think_budget": think_budget,
        "command": cmd,
        "started_utc": dt.datetime.now(dt.UTC).isoformat(),
    }
    SERVER_STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    deadline = time.monotonic() + startup_timeout
    while time.monotonic() < deadline:
        rc = proc.poll()
        if rc is not None:
            tail = ""
            try:
                tail = SERVER_LOG.read_text(encoding="utf-8", errors="replace")[-2500:]
            except OSError:
                pass
            raise LocalAiError(
                f"llama-server exited early (rc={rc}) with spec={spec_flag}, slots={slots}, "
                f"ctx={total_ctx}.\nLog tail:\n{tail}"
            )
        health, props = _server_health_and_props(port)
        if health is not None and health.get("status") == "ok":
            if isinstance(props, dict):
                state["actual_total_slots"] = props.get("total_slots")
                dgs = props.get("default_generation_settings")
                if isinstance(dgs, dict):
                    state["actual_slot_ctx"] = dgs.get("n_ctx")
                SERVER_STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            return proc, state
        time.sleep(0.5)

    stop_server(port)
    raise LocalAiError(f"Timed out after {startup_timeout}s waiting for llama-server on port {port}")


def ensure_server(
    port: int = DEFAULT_PORT,
    slots: int = 4,
    total_ctx: int = 409600,
    mode: str = "speed",
    spec: str = "auto",
    think_budget: int = 1024,
    startup_timeout: float = 120.0,
) -> dict[str, Any]:
    """Ensure Qwen4 llama-server is healthy with compatible slot geometry."""
    check_gpu_available_for_local_ai()
    want_slot_ctx = total_ctx // max(1, slots)
    health, props = _server_health_and_props(port)

    if health is not None and health.get("status") == "ok":
        actual_slots = props.get("total_slots") if isinstance(props, dict) else None
        actual_slot_ctx = None
        if isinstance(props, dict) and isinstance(props.get("default_generation_settings"), dict):
            actual_slot_ctx = props["default_generation_settings"].get("n_ctx")

        if actual_slots == slots and (actual_slot_ctx is None or actual_slot_ctx >= want_slot_ctx - 1024):
            return {
                "url": f"http://{DEFAULT_HOST}:{port}",
                "slots": actual_slots or slots,
                "slot_ctx": actual_slot_ctx or want_slot_ctx,
                "reused": True,
                "gpu": gpu_memory_mib(),
            }

        state = _read_server_state()
        if state and state.get("port") == port and isinstance(state.get("pid"), int) and _pid_alive(state["pid"]):
            stop_server(port)
        else:
            # Respect unmanaged external server; adapt to its active slot geometry.
            return {
                "url": f"http://{DEFAULT_HOST}:{port}",
                "slots": int(actual_slots or 1),
                "slot_ctx": int(actual_slot_ctx or want_slot_ctx),
                "reused": True,
                "external": True,
                "gpu": gpu_memory_mib(),
            }

    spec_attempts = ["dflash2", "none"] if (spec == "auto" and slots > 1) else [
        "dflash2" if spec == "auto" else spec
    ]
    last_err: Exception | None = None
    for spec_flag in spec_attempts:
        try:
            _, state = _spawn_qwen4(
                port=port,
                slots=slots,
                total_ctx=total_ctx,
                mode=mode,
                spec_flag=spec_flag,
                think_budget=think_budget,
                startup_timeout=startup_timeout,
            )
            return {
                "url": f"http://{DEFAULT_HOST}:{port}",
                "slots": int(state.get("actual_total_slots") or slots),
                "slot_ctx": int(state.get("actual_slot_ctx") or want_slot_ctx),
                "reused": False,
                "spec_used": spec_flag,
                "gpu": gpu_memory_mib(),
            }
        except LocalAiError as exc:
            last_err = exc
            stop_server(port)
    assert last_err is not None
    raise last_err


# ---------------------------------------------------------------------------
# 1.2 Streaming million-line reader & SPIR-V / compressed-log adapter
# ---------------------------------------------------------------------------


def _is_supported_file(path: Path) -> bool:
    name = path.name.lower()
    if name.endswith(".spv") or name.endswith(".gz") or name.endswith(".zst"):
        return True
    if path.suffix.lower() in TEXT_SUFFIXES:
        return True
    # Also accept extensionless small text files? Skip binaries by null-byte check.
    try:
        sample = path.open("rb").read(2048)
    except OSError:
        return False
    return b"\x00" not in sample


def expand_input_paths(raw_paths: list[str | Path], max_files: int = 10000) -> list[Path]:
    """Expand files, directories, and glob patterns in deterministic sorted order."""
    collected: list[Path] = []
    seen: set[Path] = set()

    def add_file(fp: Path) -> None:
        rp = fp.resolve()
        if rp in seen or not fp.is_file() or not _is_supported_file(fp):
            return
        seen.add(rp)
        collected.append(fp)

    for raw in raw_paths:
        text = str(raw)
        p = Path(text)
        if not p.is_absolute():
            p = REPO_ROOT / p
        if any(ch in text for ch in "*?["):
            pattern = text if os.path.isabs(text) else str(REPO_ROOT / text)
            matches = [Path(m) for m in sorted(glob.glob(pattern, recursive=True))]
        elif p.exists():
            matches = [p]
        else:
            raise LocalAiError(f"Input path does not exist: {raw}")

        for item in matches:
            if item.is_file():
                add_file(item)
            elif item.is_dir():
                for root_dir, dirs, files in os.walk(item):
                    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIR_NAMES)
                    for fname in sorted(files):
                        add_file(Path(root_dir) / fname)
                        if len(collected) >= max_files:
                            return collected
            if len(collected) >= max_files:
                return collected

    return collected


def _display_source(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def iter_virtual_lines(
    paths: list[Path],
    spirv_dis_bin: str = SPIRV_DIS,
) -> Iterator[tuple[str, int, str]]:
    """Lazily yield (source_id, 1-based line_no, line_text) across text, .gz, .zst, and .spv."""
    for path in paths:
        src_id = _display_source(path)
        name = path.name.lower()

        if name.endswith(".spv"):
            size = path.stat().st_size
            yield (src_id, 0, f"; === SPIRV: {src_id} (bytes={size}) ===")
            proc = subprocess.Popen(
                [spirv_dis_bin, "--comment", str(path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
            )
            assert proc.stdout is not None
            try:
                for idx, line in enumerate(proc.stdout, start=1):
                    yield (src_id, idx, line.rstrip("\r\n"))
            finally:
                proc.stdout.close()
                if proc.stderr is not None:
                    proc.stderr.close()
                proc.wait()
            continue

        if name.endswith(".gz"):
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
                for idx, line in enumerate(fh, start=1):
                    yield (src_id, idx, line.rstrip("\r\n"))
            continue

        if name.endswith(".zst"):
            proc = subprocess.Popen(
                ["zstd", "-dc", str(path)],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                errors="replace",
            )
            assert proc.stdout is not None
            try:
                for idx, line in enumerate(proc.stdout, start=1):
                    yield (src_id, idx, line.rstrip("\r\n"))
            finally:
                proc.stdout.close()
                proc.wait()
            continue

        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for idx, line in enumerate(fh, start=1):
                yield (src_id, idx, line.rstrip("\r\n"))


def _finalize_shard(
    shard_id: int,
    entries: list[tuple[str, int, str]],
) -> dict[str, Any]:
    sources: list[dict[str, Any]] = []
    out_lines: list[str] = []
    cur_src: str | None = None
    cur_start: int | None = None
    cur_end: int | None = None

    for src, lineno, text in entries:
        if src != cur_src or (cur_end is not None and lineno > cur_end + 1):
            if cur_src is not None:
                sources.append({"file": cur_src, "start_line": cur_start, "end_line": cur_end})
            cur_src = src
            cur_start = lineno
            cur_end = lineno
            out_lines.append(f"--- [{src}:{lineno}] ---")
        else:
            cur_end = lineno
        out_lines.append(f"L{lineno}: {text}")

    if cur_src is not None:
        sources.append({"file": cur_src, "start_line": cur_start, "end_line": cur_end})

    formatted = "\n".join(out_lines)
    return {
        "shard_id": shard_id,
        "sources": sources,
        "line_count": len(entries),
        "char_count": len(formatted),
        "text": formatted,
    }


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for start, end in ordered[1:]:
        p_start, p_end = merged[-1]
        if start <= p_end + 1:
            merged[-1] = (p_start, max(p_end, end))
        else:
            merged.append((start, end))
    return merged


def plan_shards(
    files: list[Path],
    agents: int = 10,
    strategy: str = "sparse",
    grep_pattern: str | None = None,
    context_lines: int = 25,
    slot_ctx: int = 102400,
    max_output_tokens: int = 2048,
    think_budget: int = 1024,
    max_full_shards: int = 200,
    spirv_dis_bin: str = SPIRV_DIS,
    target_chars_override: int | None = None,
) -> dict[str, Any]:
    """Two-pass O(1)-memory sharder producing non-overlapping shards with provenance."""
    if strategy not in ("sparse", "full", "grep"):
        raise LocalAiError(f"Unknown strategy {strategy!r}; expected sparse|full|grep")
    if strategy == "grep" and not grep_pattern:
        raise LocalAiError("--strategy grep requires --grep PATTERN")
    if agents < 1:
        raise LocalAiError("agents must be >= 1")

    target_prompt_tokens = min(90000, max(2048, slot_ctx - max_output_tokens - max(0, think_budget) - 1024))
    target_chars = target_chars_override if target_chars_override is not None else target_prompt_tokens * 3

    grep_re = re.compile(grep_pattern, re.IGNORECASE) if grep_pattern else None

    # Pass 1: count lines, chars, and optional grep hit line indices.
    total_lines = 0
    total_chars = 0
    grep_hits: list[int] = []
    for _, _, line in iter_virtual_lines(files, spirv_dis_bin=spirv_dis_bin):
        if grep_re is not None and grep_re.search(line):
            grep_hits.append(total_lines)
        total_lines += 1
        total_chars += len(line) + 1

    if total_lines == 0:
        raise LocalAiError("Input paths contain zero readable lines")

    shards: list[dict[str, Any]] = []
    effective_strategy = strategy

    if strategy == "grep":
        intervals = _merge_intervals([
            (max(0, h - context_lines), min(total_lines - 1, h + context_lines))
            for h in grep_hits
        ])
        if not intervals:
            return {
                "strategy": "grep",
                "effective_strategy": "grep",
                "total_files": len(files),
                "total_lines": total_lines,
                "total_chars": total_chars,
                "sampled_lines": 0,
                "coverage_pct": 0.0,
                "target_prompt_tokens": target_prompt_tokens,
                "target_chars": target_chars,
                "grep_hits": 0,
                "shards": [],
            }
        iv_idx = 0
        cur_entries: list[tuple[str, int, str]] = []
        cur_chars = 0
        for g_idx, item in enumerate(iter_virtual_lines(files, spirv_dis_bin=spirv_dis_bin)):
            while iv_idx < len(intervals) and g_idx > intervals[iv_idx][1]:
                iv_idx += 1
            if iv_idx >= len(intervals):
                break
            if g_idx < intervals[iv_idx][0]:
                continue
            line_len = len(item[2]) + 1
            if cur_entries and cur_chars + line_len > target_chars:
                shards.append(_finalize_shard(len(shards) + 1, cur_entries))
                cur_entries = []
                cur_chars = 0
                if len(shards) >= agents:
                    break
            cur_entries.append(item)
            cur_chars += line_len
        if cur_entries and len(shards) < agents:
            shards.append(_finalize_shard(len(shards) + 1, cur_entries))

    elif strategy == "full" or total_chars <= agents * target_chars:
        if strategy == "sparse" and total_chars <= agents * target_chars:
            effective_strategy = "full_within_budget"
        # Distribute evenly across up to `agents` shards when input fits inside `agents` slots,
        # or sequentially at `target_chars` when in `full` mode.
        cap = max_full_shards if strategy == "full" else agents
        if effective_strategy == "full_within_budget" and total_chars > target_chars:
            per_shard_chars = max(1, (total_chars + agents - 1) // agents)
            per_shard_chars = min(target_chars, per_shard_chars)
        elif effective_strategy == "full_within_budget" and agents > 1 and total_lines >= agents:
            per_shard_chars = max(1, (total_chars + agents - 1) // agents)
        else:
            per_shard_chars = target_chars

        cur_entries = []
        cur_chars = 0
        for item in iter_virtual_lines(files, spirv_dis_bin=spirv_dis_bin):
            line_len = len(item[2]) + 1
            if cur_entries and cur_chars + line_len > per_shard_chars and len(shards) + 1 < cap:
                shards.append(_finalize_shard(len(shards) + 1, cur_entries))
                cur_entries = []
                cur_chars = 0
            elif cur_entries and cur_chars + line_len > target_chars:
                shards.append(_finalize_shard(len(shards) + 1, cur_entries))
                cur_entries = []
                cur_chars = 0
                if len(shards) >= cap:
                    break
            cur_entries.append(item)
            cur_chars += line_len
        if cur_entries and len(shards) < cap:
            shards.append(_finalize_shard(len(shards) + 1, cur_entries))

    else:
        # True sparse stratification across a corpus larger than agents * target_chars.
        avg_line_chars = max(1.0, total_chars / total_lines)
        est_window_lines = max(1, int(target_chars / avg_line_chars))
        if agents == 1:
            starts = [0]
        else:
            max_start = max(0, total_lines - est_window_lines)
            starts = [int(round(i * max_start / (agents - 1))) for i in range(agents)]

        windows: list[tuple[int, int]] = []
        prev_end = -1
        for start in starts:
            s = max(start, prev_end + 1)
            if s >= total_lines:
                break
            e = min(total_lines - 1, s + est_window_lines - 1)
            windows.append((s, e))
            prev_end = e

        w_idx = 0
        cur_entries = []
        cur_chars = 0
        for g_idx, item in enumerate(iter_virtual_lines(files, spirv_dis_bin=spirv_dis_bin)):
            if w_idx >= len(windows):
                break
            w_start, w_end = windows[w_idx]
            if g_idx < w_start:
                continue
            if g_idx <= w_end and cur_chars + len(item[2]) + 1 <= target_chars:
                cur_entries.append(item)
                cur_chars += len(item[2]) + 1
            if g_idx >= w_end or cur_chars + len(item[2]) + 1 > target_chars:
                if cur_entries:
                    shards.append(_finalize_shard(len(shards) + 1, cur_entries))
                    cur_entries = []
                    cur_chars = 0
                w_idx += 1
        if cur_entries:
            shards.append(_finalize_shard(len(shards) + 1, cur_entries))

    sampled_lines = sum(s["line_count"] for s in shards)
    coverage_pct = round(100.0 * sampled_lines / total_lines, 2) if total_lines else 0.0
    return {
        "strategy": strategy,
        "effective_strategy": effective_strategy,
        "total_files": len(files),
        "total_lines": total_lines,
        "total_chars": total_chars,
        "sampled_lines": sampled_lines,
        "coverage_pct": coverage_pct,
        "target_prompt_tokens": target_prompt_tokens,
        "target_chars": target_chars,
        "grep_hits": len(grep_hits) if grep_re is not None else None,
        "shards": shards,
    }


# ---------------------------------------------------------------------------
# 1.3 Tokenize verification & parallel map-reduce swarm execution
# ---------------------------------------------------------------------------


DOMAIN_PROMPTS: dict[str, str] = {
    "logs": (
        "You are a local log-forensics worker agent investigating AMD RDNA3 / Vulkan / Mesa / "
        "TCC_bug_amd execution logs. Cite exact `[file:line]` locations, timestamps, run IDs, "
        "exit codes, and error strings. Separate observed log facts from hypotheses. "
        "Do not invent numbers or extrapolate beyond your shard. "
        "If nothing in this shard relates to the question, reply exactly: NO_RELEVANT_FINDINGS."
    ),
    "spirv": (
        "You are a local SPIR-V shader analysis worker agent investigating Vulkan SPIR-V disassembly "
        "for AMD RDNA3 (`gfx1101`, Mesa RADV/ACO). Cite exact `[file:line]`, `SPIRV:` headers, "
        "SPIR-V `%id`s, decorations, capabilities, `OpLoopMerge`, `OpExtInst`, descriptor/storage "
        "classes, and precision/contraction flags. Separate observed instructions from hypotheses. "
        "If nothing in this shard relates to the question, reply exactly: NO_RELEVANT_FINDINGS."
    ),
    "isa": (
        "You are a local RDNA3 (`gfx1101`) final-ISA analysis worker agent investigating ACO/LLVM "
        "assembly dumps. Cite exact `[file:line]`, pipeline hashes, basic blocks (`BB*`), "
        "`s_waitcnt`/`s_delay_alu`/`va_vdst`, `s_buffer_load`, `v_dual_*` VOPD pairs, VGPR/SGPR "
        "pressure, and register mapping differences. Do not fabricate counts or latency claims. "
        "If nothing in this shard relates to the question, reply exactly: NO_RELEVANT_FINDINGS."
    ),
    "docs": (
        "You are a local technical documentation & codebase analyst for `TCC_bug_amd`. "
        "Extract concrete facts, architectural invariants, open gaps, and exact `[file:line]` "
        "references. Never fabricate metrics or omit caveats. "
        "If nothing in this shard relates to the question, reply exactly: NO_RELEVANT_FINDINGS."
    ),
}


def tokenize_count(base_url: str, content: str, timeout: float = 60.0) -> int:
    resp = _http_json(
        base_url,
        "/tokenize",
        {"content": content, "add_special": True},
        timeout=timeout,
    )
    tokens = resp.get("tokens")
    if not isinstance(tokens, list):
        raise LocalAiError(f"Unexpected /tokenize response: {resp}")
    return len(tokens)


def fit_shard_to_token_budget(
    base_url: str,
    system_prompt: str,
    user_header: str,
    shard_text: str,
    max_prompt_tokens: int,
) -> tuple[str, int, int]:
    """Ensure prompt fits strictly inside slot budget; trim on newline boundaries if needed."""
    lines = shard_text.splitlines()
    original_lines = len(lines)
    current = shard_text

    for _ in range(8):
        full = f"{system_prompt}\n\n{user_header}\n{current}"
        toks = tokenize_count(base_url, full)
        if toks <= max_prompt_tokens:
            return current, toks, original_lines - len(lines)
        if len(lines) <= 1:
            # Extreme single-line fallback
            keep_chars = max(256, int(len(current) * (max_prompt_tokens / toks) * 0.90))
            current = current[:keep_chars]
            lines = [current]
            continue
        ratio = (max_prompt_tokens / toks) * 0.94
        keep_n = max(1, min(len(lines) - 1, int(len(lines) * ratio)))
        lines = lines[:keep_n]
        current = "\n".join(lines)

    toks = tokenize_count(base_url, f"{system_prompt}\n\n{user_header}\n{current}")
    return current, toks, original_lines - len(lines)


def chat_complete(
    base_url: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 2048,
    temperature: float = 0.0,
    seed: int = 42,
    timeout: float = 1800.0,
) -> dict[str, Any]:
    payload = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "seed": seed,
        "max_tokens": max_tokens,
        "stream": False,
    }
    resp = _http_json(base_url, "/v1/chat/completions", payload, timeout=timeout)
    choices = resp.get("choices") or []
    msg = choices[0].get("message", {}) if choices else {}
    content = (msg.get("content") or "").strip()
    reasoning = (msg.get("reasoning_content") or "").strip()
    return {
        "content": content,
        "reasoning_content": reasoning,
        "finish_reason": choices[0].get("finish_reason") if choices else None,
        "usage": resp.get("usage") or {},
        "timings": resp.get("timings") or {},
    }


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", text.strip())
    return (cleaned.strip("_") or "run")[:48]


def run_swarm(
    paths: list[str | Path],
    question: str,
    domain: str = "logs",
    agents: int = 10,
    strategy: str = "sparse",
    grep_pattern: str | None = None,
    context_lines: int = 25,
    slots: int = 4,
    slot_ctx: int = 102400,
    max_output_tokens: int = 2048,
    think_budget: int = 1024,
    mode: str = "speed",
    spec: str = "auto",
    port: int = DEFAULT_PORT,
    stop_after: bool = False,
    label: str = "swarm",
) -> dict[str, Any]:
    """Run a parallel map-reduce Qwen4 swarm over logs, SPIR-V, ISA, or docs."""
    if domain not in DOMAIN_PROMPTS:
        raise LocalAiError(f"Unknown domain {domain!r}; expected {sorted(DOMAIN_PROMPTS)}")

    files = expand_input_paths(paths)
    if not files:
        raise LocalAiError("No supported input files found")

    t_start = time.monotonic()
    effective_slots = max(1, min(slots, agents))
    total_ctx = effective_slots * slot_ctx

    plan = plan_shards(
        files=files,
        agents=agents,
        strategy=strategy,
        grep_pattern=grep_pattern,
        context_lines=context_lines,
        slot_ctx=slot_ctx,
        max_output_tokens=max_output_tokens,
        think_budget=think_budget,
    )

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = OUTPUT_ROOT / f"{ts}_{_slug(label)}"
    shards_dir = out_dir / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)

    if not plan["shards"]:
        manifest = {
            "run_dir": str(out_dir),
            "question": question,
            "domain": domain,
            "strategy": strategy,
            "grep_pattern": grep_pattern,
            "total_files": plan["total_files"],
            "total_lines": plan["total_lines"],
            "sampled_lines": 0,
            "coverage_pct": 0.0,
            "agents_executed": 0,
            "wall_s": round(time.monotonic() - t_start, 2),
        }
        summary = f"# Local Qwen4 Swarm Summary ({label})\n\nNo lines matched `--grep {grep_pattern!r}` across {plan['total_lines']} lines in {plan['total_files']} files.\n"
        (out_dir / "summary.md").write_text(summary, encoding="utf-8")
        (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return {"summary": summary, "summary_path": str(out_dir / "summary.md"), "manifest_path": str(out_dir / "manifest.json"), "manifest": manifest}

    server_info = ensure_server(
        port=port,
        slots=effective_slots,
        total_ctx=total_ctx,
        mode=mode,
        spec=spec,
        think_budget=think_budget,
    )
    base_url = server_info["url"]
    active_slots = max(1, int(server_info["slots"]))
    actual_slot_ctx = int(server_info["slot_ctx"])
    max_prompt_tokens = max(2048, actual_slot_ctx - max_output_tokens - max(0, think_budget) - 256)
    system_prompt = DOMAIN_PROMPTS[domain]

    shard_results: list[dict[str, Any]] = []
    try:
        def process_shard(shard: dict[str, Any]) -> dict[str, Any]:
            sid = shard["shard_id"]
            src_summary = ", ".join(
                f"{s['file']}:{s['start_line']}-{s['end_line']}" for s in shard["sources"][:8]
            )
            if len(shard["sources"]) > 8:
                src_summary += f" (+{len(shard['sources']) - 8} more)"
            user_header = (
                f"Investigation question: {question}\n"
                f"Shard: agent-{sid:02d}/{len(plan['shards'])} | Lines: {shard['line_count']} | "
                f"Sources: {src_summary}\n"
                "Provide concise, structured Markdown findings with exact `[file:line]` citations.\n"
                "--- BEGIN SHARD DATA ---"
            )
            fitted_text, prompt_tokens, trimmed_lines = fit_shard_to_token_budget(
                base_url, system_prompt, user_header, shard["text"], max_prompt_tokens
            )
            t0 = time.monotonic()
            resp = chat_complete(
                base_url=base_url,
                system_prompt=system_prompt,
                user_prompt=f"{user_header}\n{fitted_text}\n--- END SHARD DATA ---",
                max_tokens=max_output_tokens,
                temperature=0.0,
                seed=42 + sid,
            )
            elapsed = round(time.monotonic() - t0, 2)
            record = {
                "shard_id": sid,
                "sources": shard["sources"],
                "line_count": shard["line_count"],
                "trimmed_lines": trimmed_lines,
                "prompt_tokens": prompt_tokens,
                "elapsed_s": elapsed,
                "finish_reason": resp["finish_reason"],
                "usage": resp["usage"],
                "timings": resp["timings"],
                "content": resp["content"],
                "reasoning_content": resp["reasoning_content"],
            }
            (shards_dir / f"agent_{sid:02d}.json").write_text(
                json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            (shards_dir / f"agent_{sid:02d}.md").write_text(
                f"# agent-{sid:02d} ({src_summary})\n\n{resp['content'] or resp['reasoning_content']}\n",
                encoding="utf-8",
            )
            return record

        with ThreadPoolExecutor(max_workers=active_slots) as pool:
            futures = [pool.submit(process_shard, shard) for shard in plan["shards"]]
            for fut in as_completed(futures):
                shard_results.append(fut.result())

        shard_results.sort(key=lambda r: r["shard_id"])

        # Reduce / Synthesis phase
        synth_system = (
            "You are the synthesis coordinator merging findings from a local Qwen4 map-reduce swarm "
            "for `TCC_bug_amd`. Deduplicate repeated issues, preserve exact `[file:line]` / hash / "
            "instruction citations, explicitly state the sampling coverage denominator, and separate "
            "verified observations from hypotheses requiring deterministic Python/C++ confirmation."
        )
        blocks = []
        for r in shard_results:
            body = r["content"] or r["reasoning_content"] or "(empty response)"
            blocks.append(
                f"## agent-{r['shard_id']:02d} ({r['line_count']} lines, {r['prompt_tokens']} prompt tok)\n{body}"
            )
        synth_header = (
            f"Question: {question}\n"
            f"Domain: {domain} | Strategy: {plan['effective_strategy']} (requested: {strategy})\n"
            f"Coverage: {plan['sampled_lines']:,} / {plan['total_lines']:,} lines "
            f"({plan['coverage_pct']}%) across {plan['total_files']} files using {len(shard_results)} local agents.\n\n"
            "Merge the shard reports below into a concise executive Markdown report with:\n"
            "1. Key findings ranked by severity/frequency (with exact `[file:line]` citations)\n"
            "2. Anomalies / patterns spotted across shards\n"
            "3. Coverage caveats & recommended deterministic follow-up checks\n"
        )
        synth_body, synth_prompt_toks, _ = fit_shard_to_token_budget(
            base_url, synth_system, synth_header, "\n\n".join(blocks), max_prompt_tokens
        )
        synth_resp = chat_complete(
            base_url=base_url,
            system_prompt=synth_system,
            user_prompt=f"{synth_header}\n{synth_body}",
            max_tokens=4096,
            temperature=0.0,
            seed=42,
        )
        summary_text = synth_resp["content"] or synth_resp["reasoning_content"]
        summary_md = (
            f"# Local Qwen4 Swarm Report: {label}\n\n"
            f"- **Question:** {question}\n"
            f"- **Domain / Strategy:** `{domain}` / `{plan['effective_strategy']}` (requested `{strategy}`)\n"
            f"- **Coverage:** `{plan['sampled_lines']:,}` / `{plan['total_lines']:,}` lines "
            f"(`{plan['coverage_pct']}%`) across `{plan['total_files']}` files (`{len(shard_results)}` agents, `{active_slots}` GPU slots)\n\n"
            f"{summary_text}\n"
        )
        summary_path = out_dir / "summary.md"
        summary_path.write_text(summary_md, encoding="utf-8")

        total_prompt_tokens = sum(r["prompt_tokens"] for r in shard_results) + synth_prompt_toks
        manifest = {
            "run_dir": str(out_dir),
            "summary_path": str(summary_path),
            "question": question,
            "domain": domain,
            "strategy": strategy,
            "effective_strategy": plan["effective_strategy"],
            "grep_pattern": grep_pattern,
            "total_files": plan["total_files"],
            "total_lines": plan["total_lines"],
            "sampled_lines": plan["sampled_lines"],
            "coverage_pct": plan["coverage_pct"],
            "agents_executed": len(shard_results),
            "server": server_info,
            "total_prompt_tokens": total_prompt_tokens,
            "wall_s": round(time.monotonic() - t_start, 2),
            "gpu_after_run": gpu_memory_mib(),
            "shards": [
                {
                    "shard_id": r["shard_id"],
                    "line_count": r["line_count"],
                    "trimmed_lines": r["trimmed_lines"],
                    "prompt_tokens": r["prompt_tokens"],
                    "elapsed_s": r["elapsed_s"],
                    "sources": r["sources"],
                    "file": str(shards_dir / f"agent_{r['shard_id']:02d}.md"),
                }
                for r in shard_results
            ],
        }
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return {
            "summary": summary_md,
            "summary_path": str(summary_path),
            "manifest_path": str(manifest_path),
            "manifest": manifest,
        }
    finally:
        if stop_after:
            stop_server(port)


def run_context_pack(
    paths: list[str | Path],
    goal: str,
    out_path: str | Path | None = None,
    mode: str = "speed",
    spec: str = "auto",
    port: int = DEFAULT_PORT,
    stop_after: bool = False,
) -> dict[str, Any]:
    """Build an up-front file-anchored context pack or draft doc (up to 400K single-slot or sharded)."""
    files = expand_input_paths(paths)
    if not files:
        raise LocalAiError("No supported input files found")

    # Quick pass to see if everything fits inside one 380K single-slot pass.
    total_lines = 0
    total_chars = 0
    for _, _, line in iter_virtual_lines(files):
        total_lines += 1
        total_chars += len(line) + 1

    if total_chars > 380000 * 3:
        res = run_swarm(
            paths=paths,
            question=f"Build an up-front context pack and technical documentation brief for this goal: {goal}",
            domain="docs",
            agents=10,
            strategy="full",
            slots=4,
            slot_ctx=102400,
            mode=mode,
            spec=spec,
            port=port,
            stop_after=stop_after,
            label="context_pack",
        )
        if out_path:
            dest = Path(out_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(res["summary"], encoding="utf-8")
            res["out_path"] = str(dest)
        return res

    t_start = time.monotonic()
    server_info = ensure_server(
        port=port,
        slots=1,
        total_ctx=409600,
        mode=mode,
        spec=spec,
        think_budget=1536,
    )
    base_url = server_info["url"]
    slot_ctx = int(server_info["slot_ctx"])
    max_output_tokens = 4096
    max_prompt_tokens = max(4096, slot_ctx - max_output_tokens - 2048)

    try:
        entries = list(iter_virtual_lines(files))
        shard = _finalize_shard(1, entries)
        system_prompt = DOMAIN_PROMPTS["docs"]
        user_header = (
            f"Goal: {goal}\n"
            f"Files: {len(files)} | Total lines: {total_lines:,}\n"
            "Produce a concise, high-density up-front context pack in Markdown covering:\n"
            "1. Key architecture, data flow, and owners with exact `[file:line]` citations\n"
            "2. Critical invariants, caveats, and failure modes\n"
            "3. Actionable starting points for the goal\n"
            "--- BEGIN FILES ---"
        )
        fitted_text, prompt_tokens, trimmed_lines = fit_shard_to_token_budget(
            base_url, system_prompt, user_header, shard["text"], max_prompt_tokens
        )
        resp = chat_complete(
            base_url=base_url,
            system_prompt=system_prompt,
            user_prompt=f"{user_header}\n{fitted_text}\n--- END FILES ---",
            max_tokens=max_output_tokens,
            temperature=0.0,
            seed=42,
        )
        body = resp["content"] or resp["reasoning_content"]
        ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        out_dir = OUTPUT_ROOT / f"{ts}_context_pack"
        out_dir.mkdir(parents=True, exist_ok=True)
        pack_md = (
            f"# Context Pack: {goal}\n\n"
            f"- **Files:** `{len(files)}` | **Lines:** `{total_lines:,}` (trimmed: `{trimmed_lines}`) | **Prompt tokens:** `{prompt_tokens:,}`\n\n"
            f"{body}\n"
        )
        default_md = out_dir / "context_pack.md"
        default_md.write_text(pack_md, encoding="utf-8")
        if out_path:
            dest = Path(out_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(pack_md, encoding="utf-8")
            written_path = str(dest)
        else:
            written_path = str(default_md)

        manifest = {
            "run_dir": str(out_dir),
            "context_pack_path": written_path,
            "goal": goal,
            "total_files": len(files),
            "total_lines": total_lines,
            "trimmed_lines": trimmed_lines,
            "prompt_tokens": prompt_tokens,
            "wall_s": round(time.monotonic() - t_start, 2),
            "server": server_info,
            "usage": resp["usage"],
            "timings": resp["timings"],
        }
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return {
            "context_pack": pack_md,
            "context_pack_path": written_path,
            "manifest_path": str(manifest_path),
            "manifest": manifest,
        }
    finally:
        if stop_after:
            stop_server(port)


# ---------------------------------------------------------------------------
# 1.4 Built-in Stdio MCP Server (UTF-8 newline-delimited JSON-RPC 2.0)
# ---------------------------------------------------------------------------


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "qwen4_swarm_investigate",
        "description": (
            "Run a local Qwen4-35B-A3B map-reduce swarm (default 10 agents of ~100K context "
            "multiplexed over 4 concurrent GPU slots) over massive logs, .gz/.zst dumps, "
            "binary .spv SPIR-V shaders (auto-disassembled via spirv-dis), or ISA listings. "
            "Raw megabytes stay local; returns only the synthesized report and manifest path."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Files, directories, or glob patterns to investigate.",
                },
                "question": {
                    "type": "string",
                    "description": "Investigation question or pattern to look for.",
                },
                "domain": {
                    "type": "string",
                    "enum": ["logs", "spirv", "isa", "docs"],
                    "default": "logs",
                },
                "agents": {"type": "integer", "default": 10, "minimum": 1, "maximum": 200},
                "strategy": {
                    "type": "string",
                    "enum": ["sparse", "full", "grep"],
                    "default": "sparse",
                },
                "grep_pattern": {"type": ["string", "null"], "default": None},
                "slots": {"type": "integer", "default": 4, "minimum": 1, "maximum": 8},
                "slot_ctx": {"type": "integer", "default": 102400},
                "stop_after": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true, stops llama-server and frees RX 7800 XT VRAM when finished.",
                },
                "label": {"type": "string", "default": "swarm"},
            },
            "required": ["paths", "question"],
        },
    },
    {
        "name": "qwen4_context_pack",
        "description": (
            "Build an up-front file-anchored technical brief or draft documentation over large "
            "code/doc files using local Qwen4 (up to 400K single-slot or sharded)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {"type": "array", "items": {"type": "string"}},
                "goal": {"type": "string"},
                "out_path": {"type": ["string", "null"], "default": None},
                "mode": {"type": "string", "enum": ["speed", "quality"], "default": "speed"},
                "stop_after": {"type": "boolean", "default": False},
            },
            "required": ["paths", "goal"],
        },
    },
    {
        "name": "qwen4_status",
        "description": "Check local Qwen4 server health, active slots/context, RX 7800 XT VRAM, and TCC GPU lease status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "port": {"type": "integer", "default": DEFAULT_PORT},
            },
        },
    },
    {
        "name": "qwen4_stop",
        "description": "Stop the local Qwen4 llama-server and free RX 7800 XT VRAM before running TCC GPU benchmarks or replays.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "port": {"type": "integer", "default": DEFAULT_PORT},
            },
        },
    },
]


def _dispatch_mcp_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "qwen4_status":
        res = server_status(port=int(arguments.get("port", DEFAULT_PORT)))
        return {"content": [{"type": "text", "text": json.dumps(res, indent=2)}]}
    if name == "qwen4_stop":
        res = stop_server(port=int(arguments.get("port", DEFAULT_PORT)))
        return {"content": [{"type": "text", "text": json.dumps(res, indent=2)}]}
    if name == "qwen4_swarm_investigate":
        res = run_swarm(
            paths=arguments["paths"],
            question=arguments["question"],
            domain=arguments.get("domain", "logs"),
            agents=int(arguments.get("agents", 10)),
            strategy=arguments.get("strategy", "sparse"),
            grep_pattern=arguments.get("grep_pattern"),
            slots=int(arguments.get("slots", 4)),
            slot_ctx=int(arguments.get("slot_ctx", 102400)),
            stop_after=bool(arguments.get("stop_after", False)),
            label=arguments.get("label", "swarm"),
        )
        out = (
            f"{res['summary']}\n\n---\n"
            f"Artifacts:\n- Summary: `{res['summary_path']}`\n- Manifest: `{res['manifest_path']}`\n"
        )
        return {"content": [{"type": "text", "text": out}]}
    if name == "qwen4_context_pack":
        res = run_context_pack(
            paths=arguments["paths"],
            goal=arguments["goal"],
            out_path=arguments.get("out_path"),
            mode=arguments.get("mode", "speed"),
            stop_after=bool(arguments.get("stop_after", False)),
        )
        text = res.get("context_pack") or res.get("summary", "")
        pack_p = res.get("context_pack_path") or res.get("summary_path", "")
        out = f"{text}\n\n---\nArtifacts:\n- Brief: `{pack_p}`\n- Manifest: `{res['manifest_path']}`\n"
        return {"content": [{"type": "text", "text": out}]}
    raise LocalAiError(f"Unknown MCP tool: {name}")


def serve_mcp() -> int:
    """Run UTF-8 newline-delimited JSON-RPC 2.0 MCP server over stdio."""
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer

    def send(obj: dict[str, Any]) -> None:
        raw = (json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
        out_stream.write(raw)
        out_stream.flush()

    for raw_line in in_stream:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        req_id = None
        try:
            msg = json.loads(line)
            req_id = msg.get("id")
            method = msg.get("method")
            params = msg.get("params") or {}

            if method == "notifications/initialized" or req_id is None:
                continue
            if method == "initialize":
                proto = params.get("protocolVersion") or "2024-11-05"
                send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": proto,
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "local-qwen4", "version": "1.0.0"},
                    },
                })
            elif method == "ping":
                send({"jsonrpc": "2.0", "id": req_id, "result": {}})
            elif method == "tools/list":
                send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}})
            elif method == "resources/list":
                send({"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}})
            elif method == "prompts/list":
                send({"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}})
            elif method == "tools/call":
                tname = params.get("name", "")
                targs = params.get("arguments") or {}
                try:
                    result = _dispatch_mcp_tool(tname, targs)
                    send({"jsonrpc": "2.0", "id": req_id, "result": result})
                except Exception as exc:
                    send({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "isError": True,
                            "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                        },
                    })
            else:
                send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                })
        except Exception as exc:
            if req_id is not None:
                send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": str(exc)},
                })
            else:
                print(f"[local-qwen4 mcp] parse/dispatch error: {exc}", file=sys.stderr, flush=True)
    return 0


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="check Qwen4 server, VRAM, and TCC GPU lease")
    p_st.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_start = sub.add_parser("start", help="start Qwen4 llama-server with slot geometry")
    p_start.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_start.add_argument("--slots", type=int, default=4)
    p_start.add_argument("--ctx", type=int, default=409600)
    p_start.add_argument("--mode", choices=("speed", "quality"), default="speed")
    p_start.add_argument("--spec", choices=("auto", "dflash2", "mtp", "none"), default="auto")
    p_start.add_argument("--think-budget", type=int, default=1024)

    p_stop = sub.add_parser("stop", help="stop Qwen4 llama-server and free RX 7800 XT VRAM")
    p_stop.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_sw = sub.add_parser("swarm", help="run N x ~100K-context local Qwen4 map-reduce swarm")
    p_sw.add_argument("--paths", nargs="+", required=True, help="files, dirs, or globs")
    p_sw.add_argument("--question", required=True)
    p_sw.add_argument("--domain", choices=sorted(DOMAIN_PROMPTS), default="logs")
    p_sw.add_argument("--agents", type=int, default=10)
    p_sw.add_argument("--strategy", choices=("sparse", "full", "grep"), default="sparse")
    p_sw.add_argument("--grep", dest="grep_pattern", default=None)
    p_sw.add_argument("--context-lines", type=int, default=25)
    p_sw.add_argument("--slots", type=int, default=4)
    p_sw.add_argument("--slot-ctx", type=int, default=102400)
    p_sw.add_argument("--max-output-tokens", type=int, default=2048)
    p_sw.add_argument("--think-budget", type=int, default=1024)
    p_sw.add_argument("--mode", choices=("speed", "quality"), default="speed")
    p_sw.add_argument("--spec", choices=("auto", "dflash2", "mtp", "none"), default="auto")
    p_sw.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_sw.add_argument("--label", default="swarm")
    p_sw.add_argument("--stop-after", action="store_true")

    p_cp = sub.add_parser("context-pack", help="build up-front context pack / draft documentation")
    p_cp.add_argument("--paths", nargs="+", required=True)
    p_cp.add_argument("--goal", required=True)
    p_cp.add_argument("--out", dest="out_path", default=None)
    p_cp.add_argument("--mode", choices=("speed", "quality"), default="speed")
    p_cp.add_argument("--spec", choices=("auto", "dflash2", "mtp", "none"), default="auto")
    p_cp.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_cp.add_argument("--stop-after", action="store_true")

    sub.add_parser("mcp", help="run UTF-8 JSON-RPC 2.0 Stdio MCP server")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "mcp":
            return serve_mcp()
        if args.cmd == "status":
            print(json.dumps(server_status(port=args.port), indent=2))
            return 0
        if args.cmd == "start":
            info = ensure_server(
                port=args.port,
                slots=args.slots,
                total_ctx=args.ctx,
                mode=args.mode,
                spec=args.spec,
                think_budget=args.think_budget,
            )
            print(json.dumps(info, indent=2))
            return 0
        if args.cmd == "stop":
            print(json.dumps(stop_server(port=args.port), indent=2))
            return 0
        if args.cmd == "swarm":
            res = run_swarm(
                paths=args.paths,
                question=args.question,
                domain=args.domain,
                agents=args.agents,
                strategy=args.strategy,
                grep_pattern=args.grep_pattern,
                context_lines=args.context_lines,
                slots=args.slots,
                slot_ctx=args.slot_ctx,
                max_output_tokens=args.max_output_tokens,
                think_budget=args.think_budget,
                mode=args.mode,
                spec=args.spec,
                port=args.port,
                stop_after=args.stop_after,
                label=args.label,
            )
            print(res["summary"])
            print(f"manifest: {res['manifest_path']}")
            return 0
        if args.cmd == "context-pack":
            res = run_context_pack(
                paths=args.paths,
                goal=args.goal,
                out_path=args.out_path,
                mode=args.mode,
                spec=args.spec,
                port=args.port,
                stop_after=args.stop_after,
            )
            print(res.get("context_pack") or res.get("summary", ""))
            print(f"manifest: {res['manifest_path']}")
            return 0
    except LocalAiError as exc:
        print(f"local_ai_swarm error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
