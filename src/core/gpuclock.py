"""Recorded GPU performance-state control for timing runs.

Owner of: AMD device discovery by vendor id, the run-wide device lease, clock
pin with verification, guaranteed restore, and the provenance record of all
four. This makes METHODOLOGY gate 4's clock/lease requirement executable and
auditable. It does not qualify the Vulkan instrument itself.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core import paths
from core.errors import TccError

SYSFS_DRM = Path("/sys/class/drm")
AMD_VENDOR = "0x1002"
PINNED_LEVEL = "profile_peak"
AUTO_LEVEL = "auto"
LEVEL_FILE = "power_dpm_force_performance_level"
SCLK_FILE = "pp_dpm_sclk"
LEASE_NAME = "research-campaign.gpu.lock"

_ACTIVE_LEASE: Path | None = None


class GpuClockError(TccError):
    """Device discovery, lease or performance-state control failed."""


@dataclass(frozen=True)
class GpuDevice:
    card: str
    device_dir: Path
    device_id: str
    hwmon: Path | None

    @property
    def level_file(self) -> Path:
        return self.device_dir / LEVEL_FILE

    @property
    def sclk_file(self) -> Path:
        return self.device_dir / SCLK_FILE


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def find_amd_device(drm_root: Path = SYSFS_DRM) -> GpuDevice:
    """Exactly one AMD card exposing the performance-level control; never assume card1."""
    found: list[GpuDevice] = []
    for card in sorted(drm_root.glob("card*")):
        dev = card / "device"
        vendor, level = dev / "vendor", dev / LEVEL_FILE
        if not (vendor.is_file() and level.is_file()) or _read(vendor) != AMD_VENDOR:
            continue
        hwmons = sorted((dev / "hwmon").glob("hwmon*")) if (dev / "hwmon").is_dir() else []
        ident = _read(dev / "device") if (dev / "device").is_file() else "unknown"
        found.append(GpuDevice(card.name, dev, ident, hwmons[0] if hwmons else None))
    if len(found) != 1:
        raise GpuClockError(
            f"expected exactly one AMD GPU with {LEVEL_FILE}, found {len(found)}: "
            f"{[d.card for d in found]}"
        )
    return found[0]


def parse_sclk(text: str) -> dict[str, Any]:
    """Parse pp_dpm_sclk lines such as `2: 2213Mhz *`; the starred entry is active."""
    states: list[dict[str, Any]] = []
    active: int | None = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        index, _, rest = line.partition(":")
        starred = rest.rstrip().endswith("*")
        states.append({"index": index.strip(), "clock": rest.strip().rstrip("*").strip(),
                       "active": starred})
        if starred:
            active = len(states) - 1
    if not states:
        raise GpuClockError(f"{SCLK_FILE} is empty or unreadable")
    return {"states": states, "active_index": active}


def read_state(dev: GpuDevice) -> dict[str, Any]:
    """Snapshot level, sclk table and hwmon sensors. A readback, not continuous telemetry."""
    state: dict[str, Any] = {
        "card": dev.card,
        "device_id": dev.device_id,
        "level": _read(dev.level_file),
        "sclk": parse_sclk(_read(dev.sclk_file)),
        "writable": os.access(dev.level_file, os.W_OK),
    }
    if dev.hwmon is not None:
        for key, name, div in (("gfx_clock_mhz", "freq1_input", 1e6),
                               ("edge_temp_c", "temp1_input", 1e3),
                               ("power_w", "power1_average", 1e6)):
            file = dev.hwmon / name
            if file.is_file():
                try:
                    state[key] = round(int(_read(file)) / div, 2)
                except (OSError, ValueError):
                    state[key] = None
    return state


def set_level(dev: GpuDevice, level: str) -> None:
    """Write the performance level and confirm the device reports it back."""
    try:
        dev.level_file.write_text(level + "\n", encoding="utf-8")
    except PermissionError as exc:
        raise GpuClockError(
            f"cannot write {dev.level_file}: {exc}. Gate 4 (clock control) is unmet for this "
            "user; run `tcc gpu clock setup --print` and apply it with approval."
        ) from exc
    got = _read(dev.level_file)
    if got != level:
        raise GpuClockError(f"requested level {level!r} but {dev.card} reports {got!r}")


def verify_pinned(dev: GpuDevice, attempts: int = 5, delay_s: float = 0.1) -> dict[str, Any]:
    """After pinning, the active sclk entry must be the peak one; otherwise the pin is inert."""
    state = read_state(dev)
    for _ in range(attempts):
        table = state["sclk"]
        if state["level"] == PINNED_LEVEL and table["active_index"] == len(table["states"]) - 1:
            return state
        time.sleep(delay_s)
        state = read_state(dev)
    raise GpuClockError(
        f"{PINNED_LEVEL} was accepted but the sclk state did not move to the peak entry: "
        f"level={state['level']!r} active_index={state['sclk']['active_index']}"
    )


def lease_path() -> Path:
    return paths.repo_root() / "build" / LEASE_NAME


def lease_held() -> bool:
    return _ACTIVE_LEASE is not None


@contextlib.contextmanager
def lease(path: Path | None = None) -> Iterator[Path]:
    """Hold the shared device lease for the whole block; other agents' `flock -n` gets 75."""
    global _ACTIVE_LEASE
    path = path or lease_path()
    if _ACTIVE_LEASE is not None:
        raise GpuClockError(f"device lease already held by this process: {_ACTIVE_LEASE}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o664)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise GpuClockError(f"device lease busy: {path} (another agent holds it)") from exc
        _ACTIVE_LEASE = path
        try:
            yield path
        finally:
            _ACTIVE_LEASE = None
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _restore(dev: GpuDevice, session: Any, record: dict[str, Any],
             pin_failed: str | None = None) -> None:
    set_level(dev, AUTO_LEVEL)
    record["restored"] = read_state(dev)
    extra = {k: record[k] for k in ("card", "device_id", "lease", "restored")}
    if pin_failed:
        extra["pin_failed"] = pin_failed
    session.record_step("gpuclock_restore", ["gpuclock", "restore", dev.card, AUTO_LEVEL], 0,
                        **extra)


@contextlib.contextmanager
def pinned(session: Any, dev: GpuDevice | None = None, level: str = PINNED_LEVEL,
           lease_file: Path | None = None) -> Iterator[dict[str, Any]]:
    """Lease + pin + verify around the body; restore `auto` always; record every step.

    A pin failure is recorded as a failed step (gate 4 unmet) and re-raised. A restore
    failure raises loudly: the device must never be left pinned silently.
    """
    dev = dev or find_amd_device()
    with lease(lease_file) as lease_file_used:
        before = read_state(dev)
        record: dict[str, Any] = {"card": dev.card, "device_id": dev.device_id,
                                  "lease": str(lease_file_used), "before": before}
        try:
            set_level(dev, level)
            record["pinned"] = verify_pinned(dev)
        except GpuClockError as exc:
            session.record_step("gpuclock_pin", ["gpuclock", "pin", dev.card, level], 1,
                                error=str(exc), before=before)
            if _read(dev.level_file) != AUTO_LEVEL:
                _restore(dev, session, record, pin_failed=str(exc))
            raise
        session.record_step("gpuclock_pin", ["gpuclock", "pin", dev.card, level], 0,
                            **{k: record[k] for k in ("card", "device_id", "lease", "before",
                                                       "pinned")})
        try:
            yield record
        finally:
            _restore(dev, session, record)


def check(session: Any, dev: GpuDevice | None = None) -> dict[str, Any]:
    """Prove the controller once: pin, verify, restore. Records both steps; times nothing."""
    with pinned(session, dev) as record:
        return dict(record)


def setup_text(dev: GpuDevice | None = None) -> str:
    """Print, never run: the one-time privilege grant that makes gate 4 reachable."""
    dev = dev or find_amd_device()
    return (
        "# One-time grant so the timing owner can write the performance level without sudo.\n"
        "# Review, then apply with your approval. The user must belong to group `video`.\n"
        f"sudo chgrp video {dev.level_file} && sudo chmod g+w {dev.level_file}\n"
        "# Persist across reboots (the sysfs file is recreated at boot):\n"
        "sudo tee /etc/udev/rules.d/90-tcc-gpuclock.rules <<'EOF'\n"
        'SUBSYSTEM=="pci", DRIVER=="amdgpu", ACTION=="add|change", '
        'RUN+="/bin/chgrp video /sys%p/power_dpm_force_performance_level", '
        'RUN+="/bin/chmod g+w /sys%p/power_dpm_force_performance_level"\n'
        "EOF\n"
        "sudo udevadm control --reload\n"
        f"# Verify: tcc gpu clock status  ->  writable: true for {dev.card} ({dev.device_id})\n"
    )
