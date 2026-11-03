"""Benchmark environment preflight: is this machine currently fit to time on?

Owner of the question `core/gpuclock.py` deliberately does not answer. `gpuclock`
can pin a clock and prove the pin was accepted once. That is necessary and not
sufficient. A timing run also needs the write grant to exist *and survive a
reboot*, the device to start from its documented baseline, the shared lease to be
free, no other process to be using the GPU, the card to be idle and cool enough
that it will not throttle, and the pin to **hold** for the duration rather than
merely be accepted.

Each of those is a gate here, reported as data rather than as a single boolean,
because a preflight that says only "not ready" is useless at 2am. Every failing
gate carries the exact remedy for that gate.

Two design commitments worth stating:

* **Read-only by default.** `preflight()` changes nothing on the device. Only
  `prove_control()` writes, and it goes through `gpuclock.pinned`, so the lease,
  the verification and the guaranteed restore are the existing owner's.
* **No subprocess.** Process discovery reads `/proc` directly. Shelling out to
  `fuser` or `lsof` would need `provenance.run_recorded` to stay inside the
  repository's subprocess rule, and a preflight should not need a session just to
  look at the machine.

What this cannot do: prove the absence of interference. It reports the state it
can see at the moment it looks. A process that opens the GPU one second later is
outside its knowledge, which is why timing also records sensors before and after
every block.
"""

from __future__ import annotations

import fcntl
import os
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from core import gpuclock
from core.errors import TccError

PROC_ROOT = Path("/proc")
DRI_PREFIX = "/dev/dri/"
UDEV_RULE = Path("/etc/udev/rules.d/90-tcc-gpuclock.rules")
GRANT_SCRIPT = "scripts/install_gpuclock_grant.sh"
EXPECTED_DEVICE_ID = "0x747e"
BUSY_FILE = "gpu_busy_percent"

# Processes that belong to a running desktop and cannot be closed without ending
# the session. Their presence is unavoidable on an interactive machine; it is
# recorded, not treated as a fault. Everything NOT in this list is reported as
# avoidable, because the honest default is that an unrecognized GPU client is
# competition. This list is a judgment call and is deliberately short and
# auditable rather than clever.
DESKTOP_BASELINE = frozenset({
    "Xwayland", "Xorg", "gnome-shell", "mutter", "mutter-x11-fram", "kwin_wayland",
    "kwin_x11", "plasmashell", "sway", "Hyprland", "wayfire", "weston",
    "gsd-xsettings", "gsd-color", "xdg-desktop-por", "gdm-session-wor", "gnome-remote-de",
})

# Judgment thresholds, all overridable. They are chosen to be obviously safe
# rather than derived: passing them does not prove a clean measurement, failing
# them does prove the machine is unfit right now.
BUSY_PERCENT_MAX = 10.0
BUSY_SAMPLES = 5
BUSY_INTERVAL_S = 0.2
TEMP_MARGIN_C = 25.0
DWELL_S = 2.0
DWELL_SAMPLES = 10


class GpuEnvError(TccError):
    """Environment preflight could not be evaluated."""


@dataclass
class Gate:
    """One checkable environment condition, with its evidence and its remedy."""

    id: str
    name: str
    passed: bool
    detail: str
    data: dict[str, Any] = field(default_factory=dict)
    remedy: str = ""


@dataclass
class Report:
    card: str
    device_id: str
    gates: list[Gate]

    @property
    def passed(self) -> bool:
        return all(gate.passed for gate in self.gates)

    @property
    def failed(self) -> list[Gate]:
        return [gate for gate in self.gates if not gate.passed]

    def to_dict(self) -> dict[str, Any]:
        return {"card": self.card, "device_id": self.device_id, "passed": self.passed,
                "failed_gates": [gate.id for gate in self.failed],
                "gates": [asdict(gate) for gate in self.gates]}


# ---------------------------------------------------------------------------
# process discovery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GpuClient:
    pid: int
    comm: str
    nodes: tuple[str, ...]

    @property
    def desktop_baseline(self) -> bool:
        return self.comm in DESKTOP_BASELINE


def gpu_clients(proc_root: Path = PROC_ROOT, dri_prefix: str = DRI_PREFIX) -> list[GpuClient]:
    """Every process holding a /dev/dri node open, by reading /proc/<pid>/fd.

    Processes owned by other users are counted only if their fd directory is
    readable, which for a normal user it is not. That is a real blind spot and it
    is reported rather than hidden: `unreadable_pids` in the gate data says how
    many processes could not be inspected.
    """
    clients: list[GpuClient] = []
    for entry in sorted(proc_root.glob("[0-9]*")):
        try:
            pid = int(entry.name)
        except ValueError:
            continue
        nodes: set[str] = set()
        try:
            for fd in (entry / "fd").iterdir():
                try:
                    target = os.readlink(fd)
                except OSError:
                    continue  # fd closed between listing and reading
                if target.startswith(dri_prefix):
                    nodes.add(target)
        except OSError:
            continue  # process gone, or not ours to inspect
        if not nodes:
            continue
        comm_file = entry / "comm"
        try:
            comm = comm_file.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            comm = "unknown"
        clients.append(GpuClient(pid=pid, comm=comm, nodes=tuple(sorted(nodes))))
    return clients


def _unreadable_pids(proc_root: Path = PROC_ROOT) -> int:
    unreadable = 0
    for entry in sorted(proc_root.glob("[0-9]*")):
        if not entry.name.isdigit():
            continue
        try:
            (entry / "fd").iterdir()
        except OSError:
            unreadable += 1
    return unreadable


# ---------------------------------------------------------------------------
# individual gates
# ---------------------------------------------------------------------------


def gate_device(dev: gpuclock.GpuDevice, expected_device_id: str = EXPECTED_DEVICE_ID) -> Gate:
    ok = dev.device_id == expected_device_id
    return Gate("E1", "target device", ok,
                f"{dev.card} reports {dev.device_id}"
                + ("" if ok else f", expected {expected_device_id}"),
                {"card": dev.card, "device_id": dev.device_id,
                 "expected_device_id": expected_device_id},
                "" if ok else "This is not the device the runners accept; measure on the "
                              "gfx1101 part or change the frozen expectation deliberately.")


def gate_baseline_level(dev: gpuclock.GpuDevice) -> Gate:
    """The device must start from `auto`.

    A device found already pinned means some earlier run exited without
    restoring. The pin itself is harmless; what it destroys is the meaning of the
    `before` snapshot every timed block records, and it is evidence that a
    restore path failed.
    """
    level = dev.level_file.read_text(encoding="utf-8").strip()
    ok = level == gpuclock.AUTO_LEVEL
    return Gate("E2", "baseline performance level", ok,
                f"level={level!r}", {"level": level, "expected": gpuclock.AUTO_LEVEL},
                "" if ok else "A previous run left the device pinned. Run "
                              "`tcc gpu clock check --session <id>`, which pins and then "
                              "restores `auto`, and find out which run failed to restore.")


def gate_write_grant(dev: gpuclock.GpuDevice) -> Gate:
    """The grant itself, with enough detail to say *why* it is missing."""
    path = dev.level_file
    writable = os.access(path, os.W_OK)
    info: dict[str, Any] = {"path": str(path), "writable": writable}
    try:
        stat = path.stat()
        info["mode"] = oct(stat.st_mode & 0o777)
        info["uid"] = stat.st_uid
        info["gid"] = stat.st_gid
        info["group_writable"] = bool(stat.st_mode & 0o020)
        info["in_file_group"] = stat.st_gid in os.getgroups()
    except OSError as exc:
        info["stat_error"] = str(exc)
    return Gate("E3", "clock write grant", writable,
                f"{path} writable={writable}", info,
                "" if writable else
                f"Gate 4 is unmet. Review and run: sudo bash {GRANT_SCRIPT}  "
                "(`tcc gpu clock setup --print` shows the same commands). "
                "This is the one step that needs root and it is the user's to take.")


def gate_grant_persistence(rule_path: Path = UDEV_RULE) -> Gate:
    """Without the udev rule the grant disappears at the next boot.

    That failure mode is worse than not having the grant at all: a campaign works
    today and silently cannot pin tomorrow, which looks like a device problem.
    """
    exists = rule_path.is_file()
    text = rule_path.read_text(encoding="utf-8", errors="replace") if exists else ""
    matches = gpuclock.LEVEL_FILE in text and "amdgpu" in text
    ok = exists and matches
    return Gate("E4", "grant survives reboot", ok,
                f"{rule_path} exists={exists} names_level_file={matches}",
                {"path": str(rule_path), "exists": exists, "names_level_file": matches},
                "" if ok else
                f"sysfs permissions reset at boot. Run `sudo bash {GRANT_SCRIPT}`, which "
                "installs the udev rule as well as applying the grant now.")


def gate_lease_free(lease_file: Path | None = None) -> Gate:
    """Is the shared device lease free right now?

    Taken and released immediately. This is a check, not a reservation: the run
    that follows takes its own lease, and something else can win the race in
    between. It answers "is another agent measuring", which is the common case.
    """
    path = lease_file or gpuclock.lease_path()
    if gpuclock.lease_held():
        return Gate("E5", "device lease", False, f"{path} already held by this process",
                    {"path": str(path), "free": False, "held_by_self": True},
                    "This process already holds the lease; run the preflight outside a "
                    "timing block.")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o664)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return Gate("E5", "device lease", False, f"{path} held by another process",
                        {"path": str(path), "free": False, "held_by_self": False},
                        "Another agent holds the device lease. Wait for it, or find out "
                        "which session is measuring before starting a second one.")
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
    return Gate("E5", "device lease", True, f"{path} free", {"path": str(path), "free": True})


def gate_exclusive_gpu(clients: list[GpuClient] | None = None,
                       proc_root: Path = PROC_ROOT) -> Gate:
    """No avoidable process may be holding the GPU.

    This is the gate that matters most in practice and the one no amount of clock
    pinning replaces: a browser, a game launcher or a compositor compositing
    video competes for the same shader engines and the same power budget. A
    pinned clock does not partition the device.
    """
    found = gpu_clients(proc_root) if clients is None else clients
    avoidable = [c for c in found if not c.desktop_baseline]
    baseline = [c for c in found if c.desktop_baseline]
    ok = not avoidable
    names = sorted({c.comm for c in avoidable})
    return Gate("E6", "exclusive GPU access", ok,
                f"{len(avoidable)} avoidable client(s)"
                + (f": {', '.join(names)}" if names else "")
                + f"; {len(baseline)} desktop baseline",
                {"avoidable": [asdict(c) for c in avoidable],
                 "desktop_baseline": [asdict(c) for c in baseline],
                 "unreadable_pids": _unreadable_pids(proc_root)},
                "" if ok else
                "Close these before timing: " + ", ".join(names)
                + ". A pinned clock does not stop them competing for shader engines and "
                  "the power budget. Processes belonging to other users are invisible here.")


def gate_gpu_idle(dev: gpuclock.GpuDevice, threshold: float = BUSY_PERCENT_MAX,
                  samples: int = BUSY_SAMPLES, interval_s: float = BUSY_INTERVAL_S,
                  sleep=time.sleep) -> Gate:
    """Sample utilization; a busy card is not a quiet baseline.

    The median is the gate and the maximum is recorded, because a single spike
    from the compositor is not the same as sustained load.
    """
    busy_file = dev.device_dir / BUSY_FILE
    if not busy_file.is_file():
        return Gate("E7", "GPU idle", True, f"{BUSY_FILE} not exposed; not checked",
                    {"available": False}, "")
    readings: list[float] = []
    for i in range(max(1, samples)):
        if i:
            sleep(interval_s)
        try:
            readings.append(float(busy_file.read_text(encoding="utf-8").strip()))
        except (OSError, ValueError) as exc:
            return Gate("E7", "GPU idle", False, f"cannot read {BUSY_FILE}: {exc}",
                        {"available": True, "error": str(exc)},
                        "The utilization counter is unreadable; investigate before timing.")
    median = statistics.median(readings)
    ok = median <= threshold
    return Gate("E7", "GPU idle", ok,
                f"median {median:.1f}% of {threshold:.1f}% allowed (max {max(readings):.1f}%)",
                {"available": True, "readings": readings, "median": median,
                 "max": max(readings), "threshold": threshold},
                "" if ok else
                "The GPU is doing work already. Resolve gate E6 first; if nothing is "
                "listed there, something outside this user's view is using the device.")


def gate_thermal_headroom(dev: gpuclock.GpuDevice, margin_c: float = TEMP_MARGIN_C) -> Gate:
    """Headroom before the card throttles, which would silently end clock control."""
    if dev.hwmon is None:
        return Gate("E8", "thermal headroom", False, "no hwmon node found",
                    {"available": False},
                    "Without hwmon the card's temperature cannot be read, so a thermal "
                    "throttle during a run would be invisible.")
    data: dict[str, Any] = {"available": True}
    for key, name, div in (("temp_c", "temp1_input", 1e3), ("crit_c", "temp1_crit", 1e3),
                           ("emergency_c", "temp1_emergency", 1e3),
                           ("power_w", "power1_average", 1e6),
                           ("power_cap_w", "power1_cap", 1e6),
                           ("power_cap_max_w", "power1_cap_max", 1e6),
                           ("fan_rpm", "fan1_input", 1)):
        file = dev.hwmon / name
        if file.is_file():
            try:
                data[key] = round(int(file.read_text(encoding="utf-8").strip()) / div, 2)
            except (OSError, ValueError):
                data[key] = None
    temp, crit = data.get("temp_c"), data.get("crit_c")
    if temp is None or crit is None:
        return Gate("E8", "thermal headroom", False, "temperature or critical limit unreadable",
                    data, "Investigate hwmon before timing; an unread throttle is a silent "
                          "loss of clock control.")
    headroom = crit - temp
    data["headroom_c"] = round(headroom, 2)
    data["margin_c"] = margin_c
    ok = headroom >= margin_c
    return Gate("E8", "thermal headroom", ok,
                f"{temp:.1f}C, {headroom:.1f}C below critical ({crit:.1f}C), "
                f"{margin_c:.1f}C required", data,
                "" if ok else
                "Let the card cool before timing. Starting this close to the limit means "
                "the pin will be overridden by a thermal throttle mid-run.")


# ---------------------------------------------------------------------------
# the preflight, and the proof
# ---------------------------------------------------------------------------


def preflight(dev: gpuclock.GpuDevice | None = None, drm_root: Path = gpuclock.SYSFS_DRM,
              proc_root: Path = PROC_ROOT, rule_path: Path = UDEV_RULE,
              lease_file: Path | None = None,
              expected_device_id: str = EXPECTED_DEVICE_ID) -> Report:
    """Every read-only gate. Changes nothing on the device."""
    dev = dev or gpuclock.find_amd_device(drm_root)
    gates = [
        gate_device(dev, expected_device_id),
        gate_baseline_level(dev),
        gate_write_grant(dev),
        gate_grant_persistence(rule_path),
        gate_lease_free(lease_file),
        gate_exclusive_gpu(proc_root=proc_root),
        gate_gpu_idle(dev),
        gate_thermal_headroom(dev),
    ]
    return Report(card=dev.card, device_id=dev.device_id, gates=gates)


def prove_control(session: Any, dev: gpuclock.GpuDevice | None = None,
                  drm_root: Path = gpuclock.SYSFS_DRM, dwell_s: float = DWELL_S,
                  samples: int = DWELL_SAMPLES, sleep=time.sleep) -> dict[str, Any]:
    """Pin, then watch the pin *hold*, then restore. The recorded proof of control.

    `gpuclock.verify_pinned` establishes that the peak state was reached once.
    That is not the property a timed run depends on: it depends on the clock
    still being pinned at the end of the last block. So this holds the pin for
    `dwell_s` and samples the active sclk entry, the reported frequency and the
    temperature throughout. A single sample off peak fails the proof, because
    a clock that wandered once will wander during a measurement.

    Runs inside `gpuclock.pinned`, so the lease, the recorded pin/restore steps
    and the guaranteed restore are the existing owner's behavior, not a copy.
    """
    dev = dev or gpuclock.find_amd_device(drm_root)
    interval = dwell_s / max(1, samples)
    dwell: list[dict[str, Any]] = []
    with gpuclock.pinned(session, dev) as record:
        for i in range(max(1, samples)):
            if i:
                sleep(interval)
            state = gpuclock.read_state(dev)
            table = state["sclk"]
            dwell.append({"sample": i, "level": state["level"],
                          "active_index": table["active_index"],
                          "peak_index": len(table["states"]) - 1,
                          "at_peak": table["active_index"] == len(table["states"]) - 1,
                          "gfx_clock_mhz": state.get("gfx_clock_mhz"),
                          "edge_temp_c": state.get("edge_temp_c"),
                          "power_w": state.get("power_w")})
    held = sum(1 for s in dwell if s["at_peak"] and s["level"] == gpuclock.PINNED_LEVEL)
    clocks = [s["gfx_clock_mhz"] for s in dwell if s["gfx_clock_mhz"] is not None]
    result = {"kind": "gpu_control_proof", "card": dev.card, "device_id": dev.device_id,
              "dwell_s": dwell_s, "samples": len(dwell), "samples_at_peak": held,
              "held": held == len(dwell), "dwell": dwell,
              "clock_mhz_min": min(clocks) if clocks else None,
              "clock_mhz_max": max(clocks) if clocks else None,
              "before": record["before"], "pinned": record["pinned"],
              "restored": record.get("restored")}
    session.record_step("gpuenv_control_proof",
                        ["gpuenv", "prove", dev.card, gpuclock.PINNED_LEVEL],
                        0 if result["held"] else 1,
                        samples=len(dwell), samples_at_peak=held, held=result["held"],
                        clock_mhz_min=result["clock_mhz_min"],
                        clock_mhz_max=result["clock_mhz_max"])
    return result


def format_report(report: Report, proof: dict[str, Any] | None = None) -> str:
    """One line per gate, then the remedies. Written to be read in a terminal."""
    lines = [f"{report.card} {report.device_id}: "
             f"{'READY' if report.passed else 'NOT READY'} for timing"]
    for gate in report.gates:
        lines.append(f"  [{'PASS' if gate.passed else 'FAIL'}] {gate.id} {gate.name}: "
                     f"{gate.detail}")
    if proof is not None:
        lines.append(f"  [{'PASS' if proof['held'] else 'FAIL'}] E9 pin holds: "
                     f"{proof['samples_at_peak']}/{proof['samples']} samples at peak, "
                     f"{proof['clock_mhz_min']}-{proof['clock_mhz_max']} MHz over "
                     f"{proof['dwell_s']}s")
    remedies = [gate for gate in report.gates if not gate.passed and gate.remedy]
    if remedies:
        lines.append("")
        for gate in remedies:
            lines.append(f"  {gate.id}: {gate.remedy}")
    return "\n".join(lines)
