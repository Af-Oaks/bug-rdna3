"""Provenance helpers: hashing, environment snapshots, recorded subprocess runs."""

from __future__ import annotations

import contextlib
import hashlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, TYPE_CHECKING

from . import util

if TYPE_CHECKING:
    from .session import Session

# Prefixes worth snapshotting: Vulkan loader, RADV/Mesa driver, our own state.
ENV_SNAPSHOT_PREFIXES = ("VK_", "RADV_", "ACO_", "MESA_", "ENABLE_VULKAN_", "AMD_", "TCC_")


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def env_snapshot(
    env: dict[str, str] | None = None,
    prefixes: tuple[str, ...] = ENV_SNAPSHOT_PREFIXES,
) -> dict[str, str]:
    """The driver-relevant variables from `env` (default: this process's).

    Callers must pass the environment the CHILD actually received. Snapshotting
    os.environ instead records the parent's environment, which for a stats run
    contains no VK_ICD_FILENAMES at all -- the ICD is injected per-subprocess.
    That produced an empty snapshot on every recorded step, defeating the whole
    point of recording one."""
    source = os.environ if env is None else env
    return {k: v for k, v in source.items() if k.startswith(prefixes)}


def _pump(stream: IO[bytes], log_file: IO[bytes], mirror: IO[bytes]) -> None:
    for line in iter(stream.readline, b""):
        log_file.write(line)
        log_file.flush()
        try:
            mirror.write(line)
            mirror.flush()
        except (OSError, ValueError):
            pass  # mirror stream closed (e.g. captured test output); logging still happened
    stream.close()


def run_recorded(
    session: Session,
    step: str,
    argv: list[str],
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    log_dir: Path | None = None,
) -> subprocess.CompletedProcess:
    """Run argv, tee stdout/stderr into session logs/<step>.{stdout,stderr}.log,
    and append a step record (name, argv, timestamp, returncode, duration_s...)
    to session.json via session.record_step."""
    run_env = dict(os.environ)
    if env is not None:
        # An explicit profile must not inherit undeclared driver/debug switches.
        run_env = {k: v for k, v in run_env.items() if not k.startswith(ENV_SNAPSHOT_PREFIXES)}
        run_env.update(env)

    log_dir = util.ensure_dir(log_dir if log_dir is not None else session.subdir("logs"))
    safe_name = step.replace("/", "_").replace(" ", "_")
    stdout_path = log_dir / f"{safe_name}.stdout.log"
    stderr_path = log_dir / f"{safe_name}.stderr.log"

    argv_str = [str(a) for a in argv]
    started = time.monotonic()
    timed_out = False
    with stdout_path.open("wb") as out_log, stderr_path.open("wb") as err_log:
        proc = subprocess.Popen(
            argv_str, env=run_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        out_thread = threading.Thread(target=_pump, args=(proc.stdout, out_log, sys.stdout.buffer))
        err_thread = threading.Thread(target=_pump, args=(proc.stderr, err_log, sys.stderr.buffer))
        out_thread.start()
        err_thread.start()
        try:
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            returncode = proc.wait()
            timed_out = True
        out_thread.join()
        err_thread.join()
    duration_s = round(time.monotonic() - started, 3)

    session.record_step(
        step,
        argv_str,
        returncode,
        duration_s=duration_s,
        timed_out=timed_out,
        stdout_log=str(stdout_path.relative_to(session.root)) if stdout_path.is_relative_to(session.root) else str(stdout_path.resolve()),
        stderr_log=str(stderr_path.relative_to(session.root)) if stderr_path.is_relative_to(session.root) else str(stderr_path.resolve()),
        env_snapshot=env_snapshot(run_env),
    )
    return subprocess.CompletedProcess(argv_str, returncode)

@contextlib.contextmanager
def stream_recorded(session: Session, step: str, argv: list[str], env: dict[str, str] | None = None):
    """Like run_recorded, for a tool whose stdout is the data and too large to keep.

    Yields an iterator over stdout lines (text). stderr goes to logs/<step>.stderr.log;
    stdout is not stored, only its byte count and SHA-256, so a later run can show it
    read the same output. The step record (argv, return code, duration, environment)
    is written when the block exits, also on error, and a reader that stops early
    kills the process instead of leaving it blocked on a full pipe (2026-10-25: a
    gfxrecon-convert child waited forever on its pipe after the parser raised).
    """
    run_env = dict(os.environ)
    if env is not None:
        run_env = {k: v for k, v in run_env.items() if not k.startswith(ENV_SNAPSHOT_PREFIXES)}
        run_env.update(env)
    log_dir = util.ensure_dir(session.subdir("logs"))
    safe_name = step.replace("/", "_").replace(" ", "_")
    stderr_path = log_dir / f"{safe_name}.stderr.log"
    argv_str = [str(a) for a in argv]
    digest, size = hashlib.sha256(), 0
    started = time.monotonic()
    with stderr_path.open("wb") as err_log:
        proc = subprocess.Popen(argv_str, env=run_env, stdout=subprocess.PIPE, stderr=err_log)

        def lines():
            nonlocal size
            for raw in proc.stdout:
                digest.update(raw)
                size += len(raw)
                yield raw.decode("utf-8", "replace")

        failed = False
        try:
            yield lines()
        except BaseException:
            failed = True
            proc.kill()
            raise
        finally:
            if not failed:
                for raw in proc.stdout:           # drain what the reader did not consume
                    digest.update(raw)
                    size += len(raw)
            returncode = proc.wait()
            session.record_step(step, argv_str, returncode, duration_s=round(time.monotonic() - started, 3),
                                timed_out=False, stdout_bytes=size, stdout_sha256=digest.hexdigest(),
                                stderr_log=str(stderr_path.relative_to(session.root)),
                                env_snapshot=env_snapshot(run_env))
            if returncode and not failed:
                raise subprocess.CalledProcessError(returncode, argv_str)


def spawn_detached(argv: list[str], log: Path) -> int:
    """Start argv in its own session (it survives the parent's terminal), logging to `log`.
    Used to re-launch a tcc command in the background; the child records its own steps."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "w") as fh:
        proc = subprocess.Popen([str(a) for a in argv], stdin=subprocess.DEVNULL, stdout=fh,
                                stderr=subprocess.STDOUT, start_new_session=True)
    return proc.pid
