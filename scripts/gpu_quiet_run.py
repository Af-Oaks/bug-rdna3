#!/usr/bin/env python3
"""Quiet, clock-controlled GPU run for TCC microbenchmarks. The USER runs it as root.

    python3 -I scripts/gpu_quiet_run.py --self-test                     # no root, no GPU change
    python3 -I scripts/gpu_quiet_run.py --dry-run --profiles max,max -- CMD ...    # read-only plan
    sudo python3 -I scripts/gpu_quiet_run.py --calibrate --label ref -- CMD ...
    sudo python3 -I scripts/gpu_quiet_run.py --profiles both6,both6 \
         --label NAME -- CMD ...
    sudo python3 -I scripts/gpu_quiet_run.py --restore /run/tcc-gpu-quiet/<run-id>.json
    sudo python3 -I scripts/gpu_quiet_run.py --set max|standard|both6|auto [--for S]
        (or scripts/clock/<profile>.sh; exploratory clock setting outside a quiet run, logged)

Rules: .rules/GPU_CLOCKS.md. Design and rationale: docs/plans/GPU_QUIET_RUN_AND_CLOCKS.md.

READ THIS BEFORE RUNNING IT AS ROOT. No agent, plan or skill is authorization to run the
root modes; agents may run only --self-test and --dry-run. A root run changes, and restores:

  1. Closes the invoking user's network applications listed in CLOSE_APPS (Steam through
     `steam -shutdown`, others with SIGTERM, then SIGKILL after CLOSE_WAIT_S). Browsers
     (librewolf, firefox, chrome) and editors are kept. A running game is never killed:
     the run refuses until the user closes it. Closed applications are not restarted.
  2. Detaches the desktop from the GPU by switching to text console QUIET_VT (`chvt`).
     logind then deactivates the graphical session and the compositor stops rendering;
     applications keep running. The original console is restored at the end.
  3. Sets the clock profile: `max` = level `manual` with pp_dpm_sclk/pp_dpm_mclk masked to
     their top DPM level (the stock maximum, no firmware boost above it, no OverDrive); the
     OD profiles pin min=max through pp_od_clk_voltage (frequency only: never voltage, power
     limit or fan), at most MAX_RAISE above the reference measured under `max`. Restores the
     full DPM masks and `auto`.
  4. Runs CMD as the invoking user (never as root), once per profile step, inside a hard
     budget of at most MAX_RUN_S seconds in total.
  5. Arms an independent systemd timer (watchdog) that restores everything at most
     MAX_RUN_S + WATCHDOG_GRACE_S seconds after detaching, even if this process hangs
     or dies. Emergency manual return: Ctrl+Alt+F<original console> (invalidates the run).

Evidence is written to data/gpu_quiet/runs/<run-id>/ and owned by the invoking user.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import math
import os
import pwd
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

SELF = Path(__file__).resolve()
REPO = SELF.parent.parent  # TCC-REPO-LINE: scripts/install_gpu_clock_helper.sh pins this in its root-owned copy
AMD_VENDOR = "0x1002"
EXPECTED_DEVICE = "0x747e"
LEVEL = "power_dpm_force_performance_level"
OD_FILE = "pp_od_clk_voltage"
PP_OVERDRIVE_MASK = 0x4000           # amd_shared.h PP_OVERDRIVE_MASK
MAX_RUN_S = 120                      # user rule: no quiet run benchmarks longer than 2 minutes
WATCHDOG_GRACE_S = 30                # detach, clock changes, settles and restore
MAX_RAISE = 1.06                     # user rule: at most +6% over the measured reference
QUIET_VT = 9
IDLE_BUSY_MAX = 3.0                  # median engine busy % (EngineMeter) allowed before each step
IDLE_SAMPLES, IDLE_INTERVAL_S = 5, 0.2
SETTLE_S = 2.0
SAMPLE_INTERVAL_S = 0.1
# "Under load" = interior of a sustained active segment. fdinfo credits a job's engine time
# unevenly across 100 ms samples when one submit lasts longer than a sample (MB-039.full: 954
# dispatches per submit, ~170 ms), so single samples alternate ~45/100%; a per-sample 90%
# threshold rejected a fully loaded step (quiet_battery01 run 09). Activity, smoothed over
# LOAD_SMOOTH samples, is reliable; its edges are trimmed so idle-clock samples never count.
LOAD_ACTIVE_MIN = 25.0               # smoothed engine busy % that counts as active
LOAD_SMOOTH = 5                      # centered moving-average width, samples
LOAD_EDGE_TRIM = 2                   # samples dropped at each end of an active segment
MIN_LOAD_SAMPLES = 20
CLOCK_TOL = 0.02                     # under-load median clock vs target
TEMP_START_MARGIN_C, TEMP_ABORT_MARGIN_C = 25.0, 10.0
CLOSE_WAIT_S = 15.0
STATE_DIR = Path("/run/tcc-gpu-quiet")
RUNS_DIR = REPO / "data/gpu_quiet/runs"
REFERENCE = REPO / "data/gpu_quiet/reference.json"
LEASE = REPO / "build/research-campaign.gpu.lock"   # core.gpuclock.lease_path()
# max: top DPM level of sclk and mclk under level `manual` (stock maximum without the firmware
#      boost above it; measured 2026-11-02 on the RX 7800 XT: 2213/1218 MHz, while `auto`
#      boosts to ~2560-2610 MHz under load). The reference profile.
# standard: profile_standard (UMD pstate, ~1534 MHz here). Kept for --set only; user decision
#      2026-11-02: too low to be useful, not a quiet-run step.
# both6: OverDrive min=max at +6% of the reference on sclk and mclk together. User decision
#      2026-11-02: only `max` and `both6`, each run as its own battery by the user (max-od,
#      sclk6 and mclk6 removed; per-clock attribution is therefore not available).
CALIBRATION_PROFILE = "max"
OD_PROFILES = ("both6",)
QUIET_PROFILES = ("max", *OD_PROFILES)
PROFILES = ("max", "standard", *OD_PROFILES)
DPM_FILES = ("pp_dpm_sclk", "pp_dpm_mclk")

# Network applications closed before a run (process comm, compared on its first 15 chars).
CLOSE_APPS = frozenset({
    "steam", "steamwebhelper", "Discord", "discord", "vesktop", "telegram-desktop", "Telegram",
    "spotify", "slack", "zoom", "teams-for-linux", "signal-desktop", "whatsapp-for-linux",
    "insync", "dropbox", "thunderbird", "heroic", "lutris", "obs",
})
# GPU clients that may stay: the desktop (core.gpuenv.DESKTOP_BASELINE), browsers, editors.
KEEP_CLIENTS = frozenset({
    "Xwayland", "Xorg", "gnome-shell", "mutter", "mutter-x11-fram", "kwin_wayland", "kwin_x11",
    "plasmashell", "sway", "Hyprland", "wayfire", "weston", "gsd-xsettings", "gsd-color",
    "xdg-desktop-por", "gdm-session-wor", "gnome-remote-de", "ibus-x11",
    "librewolf", "firefox", "RDD Process", "GPU Process", "Web Content", "Isolated Web Co",
    "chrome", "google-chrome", "code", "nautilus", "gnome-terminal-", "ptyxis", "kgx", "gjs",
})
# Root-owned system daemons that hold /dev/dri fds: logind opens DRM devices for the session
# (TakeDevice) and PID 1 keeps them in logind's fd store; the display manager and seat/boot
# helpers likewise. Only a root preflight sees them, and they are kept only when uid 0, so a
# user process with the same name stays "unknown".
SYSTEM_CLIENTS = frozenset({
    "systemd", "systemd-logind", "systemd-udevd", "gdm", "gdm3", "sddm", "lightdm",
    "seatd", "plymouthd",
})
GAME_COMMS = re.compile(r"^(wine|wine64|wineserver|wine-preloader|wine64-preloade|gamescope|"
                        r"pressure-vessel.*|reaper|proton|gameoverlayui)$")


class QuietError(Exception):
    """A refusal with its reason; the run does not start or is aborted and restored."""


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def comm_is(name: str, comm: str) -> bool:
    return comm == name[:15]


def in_set(names: frozenset[str], comm: str) -> bool:
    return any(comm_is(n, comm) for n in names)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def read_num(path: Path) -> float | None:
    try:
        return float(read(path))
    except (OSError, ValueError):
        return None


# --------------------------------------------------------------------------- device

@dataclass
class Device:
    dir: Path
    card: str
    device_id: str
    hwmon: Path | None

    @property
    def level(self) -> Path:
        return self.dir / LEVEL

    @property
    def od(self) -> Path:
        return self.dir / OD_FILE


def find_device(drm: Path = Path("/sys/class/drm")) -> Device:
    found = []
    for card in sorted(drm.glob("card[0-9]*")):
        d = card / "device"
        if (d / LEVEL).is_file() and (d / "vendor").is_file() and read(d / "vendor") == AMD_VENDOR:
            found.append(d)
    if len(found) != 1:
        raise QuietError(f"expected exactly one AMD GPU exposing {LEVEL}, found {len(found)}")
    d = found[0]
    device_id = read(d / "device")
    if device_id != EXPECTED_DEVICE:
        raise QuietError(f"device {device_id} is not the studied {EXPECTED_DEVICE}")
    hwmon = next((h for h in sorted((d / "hwmon").glob("hwmon*")) if (h / "freq1_input").is_file()), None)
    return Device(d, d.parent.name, device_id, hwmon)


def overdrive_enabled() -> bool:
    try:
        mask = int(read(Path("/sys/module/amdgpu/parameters/ppfeaturemask")), 0)
    except (OSError, ValueError):
        return False
    return bool(mask & PP_OVERDRIVE_MASK)


def parse_od(text: str) -> dict:
    """Parse pp_od_clk_voltage (Vega20+ layout): OD_SCLK/OD_MCLK/OD_FCLK index lines and OD_RANGE."""
    out: dict = {"RANGE": {}}
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r"OD_[A-Z_]+:", line):
            section = line[3:-1]
            continue
        mhz = [int(x) for x in re.findall(r"(\d+)\s*mhz", line, re.IGNORECASE)]
        if section == "RANGE":
            m = re.match(r"([A-Z]+):", line)
            if m and len(mhz) == 2:
                out["RANGE"][m.group(1)] = (mhz[0], mhz[1])
        elif section in ("SCLK", "MCLK", "FCLK"):
            m = re.match(r"(\d+):", line)
            if m and len(mhz) == 1:
                out.setdefault(section, {})[int(m.group(1))] = mhz[0]
    return out


def od_targets(profile: str, ref: dict, od: dict) -> tuple[int, int]:
    """Frequencies for an OD profile: the reference, or at most MAX_RAISE above it (floored)."""
    s, m = int(ref["sclk_mhz"]), int(ref["mclk_mhz"])
    up = lambda f: math.floor(f * MAX_RAISE)  # noqa: E731
    sclk, mclk = {"both6": (up(s), up(m))}[profile]
    for name, value, base in (("SCLK", sclk, s), ("MCLK", mclk, m)):
        if value > base * MAX_RAISE:
            raise QuietError(f"{profile}: {name} {value} MHz exceeds +6% of {base} MHz")
        lo_hi = od.get("RANGE", {}).get(name)
        if lo_hi is None:
            raise QuietError(f"OD_RANGE has no {name}; the OD table format is unverified, refusing")
        if not lo_hi[0] <= value <= lo_hi[1]:
            raise QuietError(f"{profile}: {name} {value} MHz outside OD_RANGE {lo_hi}")
    for sec in ("SCLK", "MCLK"):
        if set(od.get(sec, {})) != {0, 1}:
            raise QuietError(f"OD_{sec} does not list min/max (0/1); OD format unverified, refusing")
    return sclk, mclk


def parse_dpm(text: str) -> list[tuple[int, int]]:
    """[(index, MHz)] from pp_dpm_*; the deep-sleep line `S:` is not a selectable level."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*(\d+):\s*(\d+)\s*[Mm]hz", line)
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    if not out:
        raise QuietError(f"unrecognized DPM table: {text!r}")
    return out


def load_reference() -> dict | None:
    if not REFERENCE.is_file():
        return None
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    if ref.get("signal") != CLOCK_SIGNAL:
        raise QuietError(f"reference clock came from {ref.get('signal') or 'hwmon'!r}, not in-window "
                         "evidence: recalibrate with --calibrate")
    if ref.get("profile") != CALIBRATION_PROFILE:
        raise QuietError(f"reference was measured under {ref.get('profile') or ref.get('level')!r}, "
                         f"not {CALIBRATION_PROFILE!r}: recalibrate with --calibrate")
    if ref.get("kernel") != os.uname().release:
        raise QuietError(f"reference was measured on kernel {ref.get('kernel')}, running "
                         f"{os.uname().release}: recalibrate with --calibrate")
    return ref


# --------------------------------------------------------------------------- processes

@dataclass
class Proc:
    pid: int
    uid: int
    comm: str
    exe0: str
    gpu: bool


def processes(proc: Path = Path("/proc")) -> list[Proc]:
    out = []
    for p in proc.iterdir():
        if not p.name.isdigit():
            continue
        try:
            comm = read(p / "comm")
            uid = p.stat().st_uid
            exe0 = (p / "cmdline").read_bytes().split(b"\0", 1)[0].decode(errors="replace")
        except OSError:
            continue
        gpu = False
        with contextlib.suppress(OSError):
            for fd in (p / "fd").iterdir():
                with contextlib.suppress(OSError):
                    if os.readlink(fd).startswith("/dev/dri/"):
                        gpu = True
                        break
        out.append(Proc(int(p.name), uid, comm, exe0, gpu))
    return out


def is_game(p: Proc) -> bool:
    return bool(GAME_COMMS.match(p.comm)) or p.comm.lower().endswith(".exe") \
        or p.exe0.lower().endswith(".exe")


def classify(procs: list[Proc], uid: int, extra_keep: frozenset[str]) -> dict[str, list[Proc]]:
    keep = KEEP_CLIENTS | extra_keep
    out: dict[str, list[Proc]] = {"game": [], "close": [], "keep": [], "unknown": []}
    for p in procs:
        if is_game(p):
            out["game"].append(p)
        elif p.uid == uid and in_set(CLOSE_APPS, p.comm):
            out["close"].append(p)
        elif p.gpu and (in_set(keep, p.comm) or (p.uid == 0 and in_set(SYSTEM_CLIENTS, p.comm))):
            out["keep"].append(p)
        elif p.gpu:
            out["unknown"].append(p)
    return out


def names(ps: list[Proc]) -> list[str]:
    return sorted({p.comm for p in ps})


# --------------------------------------------------------------------------- telemetry
#
# Busy is measured from DRM fdinfo engine time, not sysfs gpu_busy_percent: on this Navi 32
# (RX 7800 XT) gpu_busy_percent reads a constant 100% under profile_standard even on an idle desktop
# (measured 2026-11-02: ~1% at auto, 100% at profile_standard, same idle desktop), which made
# every idle check fail and every telemetry sample count as "under load".

CLK_TCK = os.sysconf("SC_CLK_TCK")


def pid_drm_fdinfos(pid_dir: Path) -> list[Path]:
    out = []
    with contextlib.suppress(OSError):
        for fd in (pid_dir / "fd").iterdir():
            with contextlib.suppress(OSError):
                if os.readlink(fd).startswith("/dev/dri/"):
                    out.append(pid_dir / "fdinfo" / fd.name)
    return out


def proc_start_s(pid_dir: Path) -> float | None:
    """Process start, seconds since boot (CLOCK_BOOTTIME), from /proc/PID/stat field 22."""
    try:
        return int(read(pid_dir / "stat").rsplit(")", 1)[1].split()[19]) / CLK_TCK
    except (OSError, IndexError, ValueError):
        return None


def engine_clients(fdinfos: list[Path], pdev: str) -> dict[str, dict[str, int]]:
    """{drm-client-id: {engine: ns}} for clients of the GPU `pdev`, deduplicated by client id."""
    clients: dict[str, dict[str, int]] = {}
    for f in fdinfos:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        kv = {}
        for line in text.splitlines():
            k, _, v = line.partition(":")
            kv[k.strip()] = v.strip()
        cid = kv.get("drm-client-id")
        if not cid or kv.get("drm-pdev") != pdev:
            continue
        clients[cid] = {k.removeprefix("drm-engine-"): int(v.split()[0]) for k, v in kv.items()
                        if k.startswith("drm-engine-") and v.endswith(" ns") and v.split()[0].isdigit()}
    return clients


class EngineMeter:
    """Busy % of the busiest engine (gfx, compute, dma...) since the previous read, summed over
    all DRM clients of the GPU (as root: every process).

    Benchmarks start one short-lived runner process per call, so new processes are found on
    every read: a pid not seen before, or one younger than YOUNG_S, has its fds rescanned each
    read; older processes are rescanned every RESCAN_S. A client seen for the first time counts
    its whole engine time when its process started after the previous read (all of it falls in
    this interval); otherwise it only sets a baseline. A client that exits loses its last interval.
    """

    RESCAN_S = 1.0
    YOUNG_S = 5.0

    def __init__(self, pdev: str, proc: Path = Path("/proc")):
        self.pdev, self.proc = pdev, proc
        self.fds: dict[str, list[Path]] = {}
        self.start: dict[str, float | None] = {}
        self.scanned = -math.inf
        self.prev: dict[str, dict[str, int]] | None = None
        self.t = 0.0
        self.boot = 0.0

    def _scan(self, now: float, boot: float) -> dict[str, float | None]:
        full = now - self.scanned >= self.RESCAN_S
        if full:
            self.scanned = now
        seen = {}
        with contextlib.suppress(OSError):
            for d in self.proc.iterdir():
                if not d.name.isdigit():
                    continue
                if d.name not in self.start:
                    self.start[d.name] = proc_start_s(d)
                st = self.start[d.name]
                seen[d.name] = st
                if full or d.name not in self.fds or (st is not None and boot - st < self.YOUNG_S):
                    self.fds[d.name] = pid_drm_fdinfos(d)
        for gone in set(self.start) - set(seen):
            self.start.pop(gone, None)
            self.fds.pop(gone, None)
        return seen

    def read(self, now: float | None = None, boot: float | None = None) -> float | None:
        now = time.monotonic() if now is None else now
        boot = time.clock_gettime(time.CLOCK_BOOTTIME) if boot is None else boot
        self._scan(now, boot)
        cur: dict[str, dict[str, int]] = {}
        born: dict[str, float | None] = {}
        for pid, fds in self.fds.items():
            for cid, eng in engine_clients(fds, self.pdev).items():
                cur[cid] = eng
                born[cid] = self.start.get(pid)
        prev, t0, b0 = self.prev, self.t, self.boot
        self.prev, self.t, self.boot = cur, now, boot
        if prev is None or now <= t0:
            return None
        per: dict[str, int] = {}
        for cid, eng in cur.items():
            if cid in prev:
                base = prev[cid]
            elif born[cid] is not None and born[cid] >= b0 - 1.0 / CLK_TCK:
                base = {}
            else:
                continue
            for e, ns in eng.items():
                per[e] = per.get(e, 0) + max(0, ns - base.get(e, 0))
        # Not clamped: a long job can be credited late (>100% in one sample); load_rows smooths it.
        return 100.0 * max(per.values(), default=0) / ((now - t0) * 1e9)


def pdev_of(dev: Device) -> str:
    return dev.dir.resolve().name


def sample(dev: Device, meter: EngineMeter | None = None) -> dict:
    h = dev.hwmon
    get = (lambda f: read_num(h / f)) if h else (lambda f: None)
    junction = junction_input(dev)
    return {"t": time.monotonic(), "sclk_hz": get("freq1_input"), "mclk_hz": get("freq2_input"),
            "busy": meter.read() if meter else None, "busy_sysfs": read_num(dev.dir / "gpu_busy_percent"),
            "mem_busy": read_num(dev.dir / "mem_busy_percent"),
            "junction_mc": read_num(junction) if junction else None, "power_uw": get("power1_average")}


class Sampler(threading.Thread):
    def __init__(self, dev: Device):
        super().__init__(daemon=True)
        self.dev, self.rows, self.stop_flag = dev, [], threading.Event()
        self.meter = EngineMeter(pdev_of(dev))
        self.meter.read()  # baseline

    def run(self) -> None:
        while not self.stop_flag.is_set():
            self.rows.append(sample(self.dev, self.meter))
            self.stop_flag.wait(SAMPLE_INTERVAL_S)

    def finish(self) -> list[dict]:
        self.stop_flag.set()
        self.join(timeout=2)
        return self.rows


def load_rows(rows: list[dict]) -> list[dict]:
    busy = [float(r.get("busy") or 0.0) for r in rows]
    h = LOAD_SMOOTH // 2
    active = [statistics.fmean(busy[max(0, i - h):i + h + 1]) >= LOAD_ACTIVE_MIN for i in range(len(rows))]
    out, i = [], 0
    while i < len(rows):
        if not active[i]:
            i += 1
            continue
        j = i
        while j < len(rows) and active[j]:
            j += 1
        out.extend(rows[i + LOAD_EDGE_TRIM:j - LOAD_EDGE_TRIM])
        i = j
    return out


def under_load(rows: list[dict]) -> dict:
    load = [r for r in load_rows(rows) if r["sclk_hz"] and r["mclk_hz"]]
    med = lambda k: statistics.median(r[k] for r in load) / 1e6 if load else None  # noqa: E731
    temps = [r["junction_mc"] for r in rows if r["junction_mc"]]
    return {"samples": len(rows), "load_samples": len(load), "sclk_mhz": med("sclk_hz"),
            "mclk_mhz": med("mclk_hz"), "junction_max_c": max(temps) / 1000 if temps else None}


# Clock evidence: the step command may write <run_dir>/stepNN.clock.json with the clocks read
# *inside its timed windows* ({"source", "sclk_mhz": [...], "mclk_mhz": [...]}). Under `manual`
# the GPU drops its clock (deep sleep / gfxoff) in host gaps between repetitions, so 100 ms hwmon
# averages read low although the timed work ran at the target (quiet_battery02, MB-039.full:
# hwmon 2000-2164 MHz, in-window 2265-2269 MHz, per-dispatch time within 0.4%). When present,
# the evidence decides; hwmon stays recorded as `hwmon`. The reference records its signal and a
# reference from another signal is refused.
CLOCK_SIGNAL = "in-window"
EVIDENCE_MAX = 100_000


def read_evidence(path: Path) -> dict | None:
    """Validated in-window clock evidence, or None when the command wrote none."""
    if not path.is_file():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        s, m = d["sclk_mhz"], d["mclk_mhz"]
        if not (isinstance(s, list) and isinstance(m, list) and len(s) == len(m) <= EVIDENCE_MAX
                and all(isinstance(v, int) and 0 <= v < 100_000 for v in s + m)):
            raise ValueError("malformed clock lists")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise QuietError(f"unreadable clock evidence {path}: {exc}") from exc
    return {"samples": len(s), "load_samples": len(s), "source": str(d.get("source", ""))[:200],
            "sclk_mhz": statistics.median(s) if s else None, "mclk_mhz": statistics.median(m) if m else None,
            "sclk_min_mhz": min(s) if s else None, "sclk_max_mhz": max(s) if s else None}


def step_load(rows: list[dict], evidence: dict | None) -> dict:
    hw = under_load(rows)
    if evidence is None:
        return {**hw, "signal": "hwmon"}
    return {**evidence, "junction_max_c": hw["junction_max_c"], "signal": CLOCK_SIGNAL, "hwmon": hw}


def verify_clock(load: dict, target: tuple[float, float] | None) -> str:
    if target is None:
        return "unverified-no-reference"
    if load["load_samples"] < MIN_LOAD_SAMPLES:
        return "unverified-too-few-load-samples"
    ok = all(abs(got / want - 1) <= CLOCK_TOL for got, want in
             ((load["sclk_mhz"], target[0]), (load["mclk_mhz"], target[1])))
    return "ok" if ok else "mismatch"


def junction_input(dev: Device) -> Path | None:
    """The hwmon temperature labelled 'junction' (hotspot), found by label, not by index."""
    if not dev.hwmon:
        return None
    for label in sorted(dev.hwmon.glob("temp*_label")):
        with contextlib.suppress(OSError):
            if read(label) == "junction":
                return label.with_name(label.name.replace("_label", "_input"))
    return None


def junction_c(dev: Device) -> float | None:
    path = junction_input(dev)
    value = read_num(path) if path else None
    return value / 1000 if value is not None else None


def junction_limit(dev: Device) -> float | None:
    path = junction_input(dev)
    value = read_num(path.with_name(path.name.replace("_input", "_crit"))) if path else None
    return value / 1000 if value is not None else None


def idle_check(dev: Device) -> dict:
    meter = EngineMeter(pdev_of(dev))
    meter.read()  # baseline
    vals, sysfs = [], []
    for _ in range(IDLE_SAMPLES):
        time.sleep(IDLE_INTERVAL_S)
        vals.append(round(meter.read() or 0.0, 2))
        sysfs.append(read_num(dev.dir / "gpu_busy_percent"))
    med = statistics.median(vals)
    return {"readings": vals, "median": med, "ok": med <= IDLE_BUSY_MAX,
            "source": "drm-fdinfo engine time", "sysfs_gpu_busy_percent": sysfs}


# --------------------------------------------------------------------------- state and restore

def active_vt() -> int:
    return int(read(Path("/sys/class/tty/tty0/active")).removeprefix("tty"))


def graphical_session(user: str, vt: int) -> str | None:
    out = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True,
                         check=False).stdout
    for line in out.splitlines():
        f = line.split()
        if len(f) >= 7 and f[2] == user and f[6] == f"tty{vt}":
            return f[0]
    return None


def session_active(sid: str) -> str:
    return subprocess.run(["loginctl", "show-session", sid, "-p", "Active", "--value"],
                          capture_output=True, text=True, check=False).stdout.strip()


def write(path: Path, value: str, log) -> None:
    log(f"write {path.name} <- {value!r}")
    path.write_text(value + "\n", encoding="utf-8")


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def chown_tree(root: Path, uid: int, gid: int) -> None:
    for p in [root, *root.rglob("*")]:
        with contextlib.suppress(OSError):
            os.chown(p, uid, gid)


def kill_group(pgid: int | None, log) -> None:
    if not pgid:
        return
    try:
        if os.getpgid(pgid) != pgid:
            return
    except ProcessLookupError:
        return
    log(f"SIGTERM process group {pgid}")
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pgid, signal.SIGTERM)
    for _ in range(50):
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    log(f"SIGKILL process group {pgid}")
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pgid, signal.SIGKILL)


def reset_dpm(dev_dir: Path, log) -> None:
    """Unmask every DPM level (only writable under `manual`), so no soft limit outlives a profile."""
    if read(dev_dir / LEVEL) != "manual":
        return
    for name in DPM_FILES:
        f = dev_dir / name
        if f.is_file():
            top = max(i for i, _ in parse_dpm(read(f)))
            write(f, " ".join(str(i) for i in range(top + 1)), log)


def apply_profile(dev: Device, profile: str, target: tuple[int, int] | None, log,
                  od_dirty: bool) -> list[str]:
    """Write one profile (or `auto`). OD limits and DPM masks are reset before another level so
    profiles never stack."""
    reset_dpm(dev.dir, log)
    if profile == "max":
        if od_dirty and dev.od.is_file():
            write(dev.od, "r", log)
            write(dev.od, "c", log)
        write(dev.level, "manual", log)
        applied = ["manual"]
        for name in DPM_FILES:
            idx, mhz = max(parse_dpm(read(dev.dir / name)))
            write(dev.dir / name, str(idx), log)
            applied.append(f"{name}={idx}({mhz}MHz)")
        return applied
    if profile in OD_PROFILES:
        sclk, mclk = target
        write(dev.level, "manual", log)
        for cmd in (f"s 0 {sclk}", f"s 1 {sclk}", f"m 0 {mclk}", f"m 1 {mclk}", "c"):
            write(dev.od, cmd, log)
        return ["manual", f"sclk={sclk}", f"mclk={mclk}"]
    if od_dirty and dev.od.is_file():
        write(dev.od, "r", log)
        write(dev.od, "c", log)
    level = "profile_standard" if profile == "standard" else "auto"
    write(dev.level, level, log)
    return [level]


def manual_targets(dev: Device, profile: str) -> tuple[int, int] | None:
    """Targets for --set: OD profiles need OverDrive, a same-kernel reference and a verified table."""
    if profile not in OD_PROFILES:
        return None
    if not (overdrive_enabled() and dev.od.is_file()):
        raise QuietError(f"{profile} needs OverDrive (amdgpu.ppfeaturemask bit 0x4000); it is off")
    ref = load_reference()
    if ref is None:
        raise QuietError(f"{profile} needs data/gpu_quiet/reference.json: run --calibrate first")
    return od_targets(profile, ref, parse_od(read(dev.od)))


def set_profile(args) -> int:
    """--set: apply one profile (or auto) and leave it; exploratory use only, logged."""
    if os.geteuid() != 0:
        raise QuietError("--set needs root (scripts/clock/<profile>.sh calls sudo)")
    with contextlib.suppress(OSError):
        for s in STATE_DIR.glob("*.json"):
            if not json.loads(s.read_text(encoding="utf-8")).get("restored"):
                raise QuietError(f"a quiet run is active or unrestored ({s}); not changing clocks")
    dev = find_device()
    profile = args.set
    before = read(dev.level)
    target = manual_targets(dev, profile)
    lines: list[str] = []
    applied = apply_profile(dev, profile, target, lines.append, od_dirty=before == "manual")
    after = read(dev.level)
    owner = REPO.stat()
    record = {"at": now_iso(), "profile": profile, "before": before, "after": after, "applied": applied,
              "target_mhz": list(target) if target else None, "writes": lines,
              "by": os.environ.get("SUDO_USER", "root"), "revert_after_s": args.for_seconds}
    log_path = REPO / "data/gpu_quiet/manual-set.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    for p in (log_path.parent, log_path):
        os.chown(p, owner.st_uid, owner.st_gid)
    if args.for_seconds:
        subprocess.run(["systemd-run", f"--unit=tcc-gpu-clock-revert-{int(time.time())}",
                        f"--on-active={int(args.for_seconds)}", "--timer-property=AccuracySec=1s",
                        "--description=TCC GPU clock auto-revert", sys.executable, "-I", str(SELF),
                        "--set", "auto"], check=True, capture_output=True)
    print(json.dumps(record, indent=1))
    if profile != "auto":
        print(f"\n{profile} is active until `scripts/clock/auto.sh`, a reboot"
              + (f", or the auto-revert in {int(args.for_seconds)} s." if args.for_seconds else ".")
              + "\nTimings taken under --set are exploratory only (.rules/GPU_CLOCKS.md); a quiet run "
                "refuses to start until the level is back to auto.")
    expected = {"auto": "auto", "standard": "profile_standard"}.get(profile, "manual")  # max, OD: manual
    if after != expected:
        print(f"level reads {after!r}, expected {expected!r}", file=sys.stderr)
        return 1
    return 0


def restore(state_path: Path, reason: str) -> dict:
    """Idempotent: kill the benchmark, reset OD, level auto, original console, stop watchdog."""
    with open(state_path, "r+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        state = json.load(fh)
        if state.get("restored"):
            return state["restored"]
        run_dir = Path(state["run_dir"])
        events = run_dir / "events.log"

        def log(msg: str) -> None:
            with contextlib.suppress(OSError), open(events, "a", encoding="utf-8") as f:
                f.write(f"{now_iso()} restore: {msg}\n")

        log(f"start ({reason})")
        main_pid = state.get("main_pid")
        if main_pid and main_pid != os.getpid():
            with contextlib.suppress(ProcessLookupError):
                os.kill(main_pid, signal.SIGTERM)
                log(f"SIGTERM main pid {main_pid}")
        kill_group(state.get("bench_pgid"), log)
        dev_dir = Path(state["device_dir"])
        errors = []
        if state.get("od_touched") and (dev_dir / OD_FILE).is_file():
            for value in ("r", "c"):
                try:
                    write(dev_dir / OD_FILE, value, log)
                except OSError as exc:
                    errors.append(f"od {value}: {exc}")
        try:
            reset_dpm(dev_dir, log)
        except (OSError, QuietError) as exc:
            errors.append(f"dpm unmask: {exc}")
        try:
            write(dev_dir / LEVEL, "auto", log)
        except OSError as exc:
            errors.append(f"level auto: {exc}")
        level_after = read(dev_dir / LEVEL) if (dev_dir / LEVEL).is_file() else None
        if state.get("orig_vt"):
            r = subprocess.run(["chvt", str(state["orig_vt"])], check=False)
            if r.returncode:
                errors.append(f"chvt {state['orig_vt']} exited {r.returncode}")
        if state.get("watchdog_unit"):
            subprocess.run(["systemctl", "stop", f"{state['watchdog_unit']}.timer"], check=False,
                           capture_output=True)
        restored = {"at": now_iso(), "reason": reason, "level_after": level_after, "errors": errors}
        state["restored"] = restored
        fh.seek(0)
        fh.truncate()
        json.dump(state, fh, indent=1)
        log(f"done level={level_after} errors={errors}")
        chown_tree(run_dir, state["uid"], state["gid"])
        return restored


# --------------------------------------------------------------------------- run

@dataclass
class Step:
    index: int
    profile: str
    target_mhz: list | None
    applied: list[str] = field(default_factory=list)
    idle: dict | None = None
    exit_code: int | None = None
    duration_s: float | None = None
    timed_out: bool = False
    load: dict | None = None
    clock: str = "not-run"
    vt_ok: bool | None = None


def preflight(args, procs: list[Proc], uid: int) -> dict:
    """Read-only checks shared by --dry-run and a real run. Returns facts plus blocking reasons."""
    dev = find_device()
    blockers, facts = [], {}
    facts["device"] = {"card": dev.card, "device_id": dev.device_id, "hwmon": str(dev.hwmon)}
    facts["level"] = read(dev.level)
    if facts["level"] != "auto":
        blockers.append(f"performance level is {facts['level']!r}, expected 'auto' at start")
    od_on, od_file = overdrive_enabled(), dev.od.is_file()
    facts["overdrive"] = {"ppfeaturemask_bit": od_on, "pp_od_clk_voltage": od_file}
    od = parse_od(read(dev.od)) if od_file else {}
    facts["od_table"] = od
    try:
        ref = load_reference()
    except QuietError as exc:
        ref = None
        if not args.calibrate:
            blockers.append(str(exc))
    facts["reference"] = ref
    wants_od = [p for p in args.profiles if p in OD_PROFILES]
    if wants_od and not (od_on and od_file):
        blockers.append(f"profiles {wants_od} need OverDrive (amdgpu.ppfeaturemask bit 0x4000 and "
                        f"{OD_FILE}); it is off. Enabling it is the user's decision (kernel parameter)")
    if wants_od and ref is None:
        blockers.append("OD profiles need data/gpu_quiet/reference.json: run --calibrate first")
    facts["targets"] = {}
    if wants_od and ref and od:
        for p in dict.fromkeys(wants_od):
            try:
                facts["targets"][p] = od_targets(p, ref, od)
            except QuietError as exc:
                blockers.append(str(exc))
    if dev.hwmon is None:
        blockers.append("no amdgpu hwmon with freq1_input: under-load clock verification impossible")
    else:
        temp, crit = junction_c(dev), junction_limit(dev)
        facts["junction_c"], facts["junction_crit_c"] = temp, crit
        if temp is None or crit is None:
            blockers.append("junction temperature or its limit is unreadable")
        elif temp > crit - TEMP_START_MARGIN_C:
            blockers.append(f"junction {temp:.0f} C within {TEMP_START_MARGIN_C} C of {crit} C")
    cls = classify(procs, uid, frozenset(args.keep_client))
    facts["clients"] = {k: names(v) for k, v in cls.items()}
    if cls["game"]:
        blockers.append(f"a game is running ({names(cls['game'])}): close it yourself; it is never killed")
    if cls["unknown"]:
        who = ", ".join(f"{q.comm} (pid {q.pid}, uid {q.uid})" for q in cls["unknown"])
        blockers.append(f"unrecognized GPU clients [{who}]: close them, or pass "
                        "--keep-client NAME after deciding they are harmless")
    facts["active_vt"] = active_vt()
    if facts["active_vt"] == QUIET_VT:
        blockers.append(f"already on console {QUIET_VT}")
    if LEASE.exists():
        with open(LEASE, encoding="utf-8") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
                facts["lease"] = "free"
            except OSError:
                facts["lease"] = "held"
                blockers.append(f"GPU lease {LEASE} is held by another run")
    else:
        facts["lease"] = "absent (free)"
    with contextlib.suppress(OSError):
        for s in sorted(STATE_DIR.glob("*.json")):
            with contextlib.suppress(OSError, ValueError):
                if not json.loads(s.read_text(encoding="utf-8")).get("restored"):
                    blockers.append(f"unrestored quiet run {s}: run --restore {s}")
    facts["blockers"] = blockers
    facts["close_planned"] = names(cls["close"])
    return {"dev": dev, "od": od, "ref": ref, "cls": cls, "facts": facts}


def close_apps(cls: dict, user: pwd.struct_passwd, log) -> list[str]:
    targets = cls["close"]
    if not targets:
        return []
    if any(comm_is("steam", p.comm) for p in targets):
        log("steam -shutdown")
        with contextlib.suppress(subprocess.TimeoutExpired, OSError):
            subprocess.run(["runuser", "-u", user.pw_name, "--", "env", f"HOME={user.pw_dir}",
                            "steam", "-shutdown"], check=False, capture_output=True, timeout=20)
    for p in targets:
        with contextlib.suppress(ProcessLookupError):
            os.kill(p.pid, signal.SIGTERM)
    deadline = time.monotonic() + CLOSE_WAIT_S
    alive = lambda: [p for p in targets if Path(f"/proc/{p.pid}").exists()]  # noqa: E731
    while alive() and time.monotonic() < deadline:
        time.sleep(0.25)
    for p in alive():
        log(f"SIGKILL {p.comm} {p.pid}")
        with contextlib.suppress(ProcessLookupError):
            os.kill(p.pid, signal.SIGKILL)
    time.sleep(1)
    left = [p for p in processes() if p.uid == user.pw_uid and in_set(CLOSE_APPS, p.comm)]
    if left:
        raise QuietError(f"could not close {names(left)}")
    return names(targets)


def banner(text: str, clear: bool = True) -> None:
    """Text on the quiet console. The console is drawn by the CPU (fbcon), not by GPU engines."""
    with contextlib.suppress(OSError), open(f"/dev/tty{QUIET_VT}", "w", encoding="utf-8") as tty:
        tty.write(("\033[2J" if clear else "") + "\033[H\033[?25l" + text.replace("\n", "\033[K\n") + "\033[K\n")


PROGRESS_EVERY_S = 1.0
BAR_WIDTH = 30


def bar(frac: float, width: int = BAR_WIDTH) -> str:
    frac = min(1.0, max(0.0, frac))
    full = int(frac * width)
    return "[" + "#" * full + "-" * (width - full) + f"] {frac * 100:3.0f}%"


def fmt_s(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}h{m:02d}m{sec:02d}s" if h else f"{m}m{sec:02d}s" if m else f"{sec}s"


def parse_progress(text: str | None) -> dict:
    """--progress JSON from an orchestrator: {title, done, total, eta_end (epoch s), expected_step_s}.
    Display only: nothing in the run depends on it."""
    if not text:
        return {}
    try:
        d = json.loads(text)
    except ValueError as exc:
        raise QuietError(f"--progress is not JSON: {exc}") from exc
    if not isinstance(d, dict):
        raise QuietError("--progress must be a JSON object")
    return d


def progress_screen(head: str, step_i: int, steps_n: int, elapsed: float, expected: float | None,
                    limit: float, prog: dict, now_epoch: float) -> str:
    lines = [head, ""]
    exp = expected if expected and expected > 0 else limit
    lines.append(f"step {step_i + 1}/{steps_n} {bar(elapsed / exp)}  {fmt_s(elapsed)} / ~{fmt_s(exp)}"
                 f"  (limit {fmt_s(limit)})")
    run_frac = (step_i + min(1.0, elapsed / exp)) / steps_n
    lines.append(f"run        {bar(run_frac)}")
    if prog.get("total"):
        done, total = int(prog.get("done", 0)), int(prog["total"])
        eta = prog.get("eta_end")
        left = f"  ETA {datetime.fromtimestamp(eta).strftime('%H:%M')} (in {fmt_s(eta - now_epoch)})" \
            if isinstance(eta, (int, float)) else ""
        lines.append(f"battery    {bar((done + run_frac) / total)}  run {done + 1}/{total}{left}")
    if prog.get("title"):
        lines.append(str(prog["title"]))
    return "\n".join(lines)


def run(args) -> int:
    if os.geteuid() != 0:
        raise QuietError("a run needs root: sudo python3 -I scripts/gpu_quiet_run.py ...")
    sudo_user = os.environ.get("SUDO_USER")
    if not sudo_user or sudo_user == "root":
        raise QuietError("start it with sudo from your own account; the benchmark runs as that user")
    user = pwd.getpwnam(sudo_user)
    prog = parse_progress(args.progress)
    pre = preflight(args, processes(), user.pw_uid)
    dev, facts = pre["dev"], pre["facts"]
    if facts["blockers"]:
        raise QuietError("preflight refused:\n  " + "\n  ".join(facts["blockers"]))
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"[^A-Za-z0-9_.-]", "_", args.label)
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True)
    for d in (RUNS_DIR.parent, RUNS_DIR, run_dir):   # the benchmark runs as the user and writes here
        os.chown(d, user.pw_uid, user.pw_gid)
    events = run_dir / "events.log"

    def log(msg: str) -> None:
        line = f"{now_iso()} {msg}"
        print(line, flush=True)
        with open(events, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    if pre["cls"]["close"] and not args.yes:
        answer = input(f"close {facts['close_planned']} (browsers stay open)? [y/N] ")
        if answer.strip().lower() != "y":
            raise QuietError("user declined closing applications")
    closed = close_apps(pre["cls"], user, log)
    log(f"closed: {closed}")

    STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    state_path = STATE_DIR / f"{run_id}.json"
    orig_vt = facts["active_vt"]
    unit = f"tcc-gpu-quiet-wd-{run_id}".replace(".", "_")
    state = {"run_id": run_id, "run_dir": str(run_dir), "device_dir": str(dev.dir), "orig_vt": orig_vt,
             "main_pid": os.getpid(), "bench_pgid": None, "od_touched": False, "watchdog_unit": unit,
             "uid": user.pw_uid, "gid": user.pw_gid, "restored": None}
    save_state(state_path, state)
    budget = min(args.max_seconds, MAX_RUN_S)
    watchdog_s = budget + WATCHDOG_GRACE_S

    def interrupted(signum, _frame):
        raise QuietError(f"received signal {signum}")

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    steps: list[Step] = []
    aborted = None
    session = graphical_session(user.pw_name, orig_vt)
    try:
        # Armed before anything changes, inside the block whose `finally` restores.
        subprocess.run(["systemd-run", f"--unit={unit}", f"--on-active={watchdog_s}",
                        "--timer-property=AccuracySec=1s", "--description=TCC GPU quiet-run watchdog",
                        sys.executable, "-I", str(SELF), "--restore", str(state_path)],
                       check=True, capture_output=True)
        log(f"watchdog {unit} armed: restore at +{watchdog_s}s")
        subprocess.run(["chvt", str(QUIET_VT)], check=True)
        time.sleep(1)
        detached = {"session": session, "active_after": session_active(session) if session else None,
                    "vt": active_vt()}
        log(f"detached: {detached}")
        if detached["vt"] != QUIET_VT or (session and detached["active_after"] != "no"):
            raise QuietError(f"desktop did not detach: {detached}")
        start = time.monotonic()
        for i, profile in enumerate(args.profiles):
            target = None
            if profile in OD_PROFILES:
                target = facts["targets"][profile]
            elif pre["ref"]:
                target = (pre["ref"]["sclk_mhz"], pre["ref"]["mclk_mhz"])
            step = Step(i, profile, list(target) if target else None)
            steps.append(step)
            head = (f"TCC GPU quiet run {run_id}  step {i + 1}/{len(args.profiles)}: {profile}\n"
                    f"automatic return within {watchdog_s} s of start.\n"
                    f"Emergency: Ctrl+Alt+F{orig_vt} (invalidates the run).")
            banner(head)
            od_was_touched = state["od_touched"]
            if profile in OD_PROFILES:
                state["od_touched"] = True
                save_state(state_path, state)
            step.applied = apply_profile(dev, profile, target, log, od_was_touched)
            # Flush dirty pages now, before the settle, so kernel writeback of earlier output
            # (the previous step's files, the runner's) does not land inside timed work.
            os.sync()
            time.sleep(SETTLE_S)
            step.idle = idle_check(dev)
            if not step.idle["ok"]:
                raise QuietError(f"GPU not idle before step {i}: {step.idle}")
            remaining = budget - (time.monotonic() - start)
            if remaining <= 1:
                raise QuietError(f"budget {budget}s exhausted before step {i}")
            env = {"HOME": user.pw_dir, "USER": user.pw_name, "LOGNAME": user.pw_name,
                   "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                   "LANG": os.environ.get("LANG", "C.UTF-8"), "TCC_QUIET_RUN": run_id,
                   "TCC_QUIET_RUN_DIR": str(run_dir), "TCC_QUIET_STEP": str(i),
                   "TCC_CLOCK_PROFILE": profile, "TCC_QUIET_DEADLINE_S": f"{remaining:.1f}",
                   "TCC_CLOCK_TARGET_MHZ": ",".join(map(str, target)) if target else ""}
            argv = ["runuser", "-u", user.pw_name, "--", "env", "-i",
                    *[f"{k}={v}" for k, v in env.items()], *args.command]
            sampler = Sampler(dev)
            sampler.start()
            t0 = time.monotonic()
            with open(run_dir / f"step{i:02d}-{profile}.out.log", "wb") as out:
                child = subprocess.Popen(argv, cwd=REPO, stdout=out, stderr=subprocess.STDOUT,
                                         start_new_session=True)
                state["bench_pgid"] = child.pid
                save_state(state_path, state)
                crit = junction_limit(dev)
                expected = steps[i - 1].duration_s if i and steps[i - 1].duration_s else \
                    prog.get("expected_step_s")
                drawn = -math.inf
                while child.poll() is None:
                    if time.monotonic() - drawn >= PROGRESS_EVERY_S:
                        drawn = time.monotonic()
                        banner(progress_screen(head, i, len(args.profiles), drawn - t0, expected,
                                               remaining, prog, time.time()), clear=False)
                    if time.monotonic() - t0 > remaining:
                        step.timed_out = True
                        kill_group(child.pid, log)
                        break
                    temp = junction_c(dev)
                    if crit and temp and temp > crit - TEMP_ABORT_MARGIN_C:
                        kill_group(child.pid, log)
                        raise QuietError(f"junction {temp:.0f} C near limit {crit} C")
                    time.sleep(0.2)
                step.exit_code = child.wait()
            step.duration_s = round(time.monotonic() - t0, 3)
            state["bench_pgid"] = None
            save_state(state_path, state)
            rows = sampler.finish()
            with open(run_dir / f"step{i:02d}-{profile}.telemetry.csv", "w", encoding="utf-8") as f:
                f.write("t,sclk_hz,mclk_hz,busy,busy_sysfs,mem_busy,junction_mc,power_uw\n")
                for r in rows:
                    f.write(",".join("" if r[k] is None else str(r[k]) for k in
                                     ("t", "sclk_hz", "mclk_hz", "busy", "busy_sysfs", "mem_busy", "junction_mc",
                                      "power_uw")) + "\n")
            step.load = step_load(rows, read_evidence(run_dir / f"step{i:02d}.clock.json"))
            step.clock = verify_clock(step.load, target)
            step.vt_ok = active_vt() == QUIET_VT
            log(f"step {i} {profile}: exit={step.exit_code} {step.duration_s}s clock={step.clock} "
                f"load={step.load}")
            if step.timed_out:
                raise QuietError(f"step {i} exceeded the {budget}s budget and was killed")
            if step.exit_code != 0:
                raise QuietError(f"step {i} command exited {step.exit_code}")
            if not step.vt_ok:
                raise QuietError("console was switched during the run")
    except (QuietError, subprocess.CalledProcessError, OSError, KeyboardInterrupt) as exc:
        aborted = f"{type(exc).__name__}: {exc}"
        log(f"ABORT {aborted}")
    finally:
        restored = restore(state_path, "aborted" if aborted else "completed")
    valid = aborted is None and all(s.clock == "ok" or (s.profile == CALIBRATION_PROFILE and args.calibrate)
                                    for s in steps)
    result = {"run_id": run_id, "label": args.label, "created": now_iso(), "command": args.command,
              "profiles": args.profiles, "budget_s": budget, "watchdog_s": watchdog_s,
              "kernel": os.uname().release, "preflight": facts, "closed_apps": closed,
              "steps": [asdict(s) for s in steps], "aborted": aborted, "restored": restored,
              "valid": valid}
    if args.calibrate and aborted is None and steps:
        load = steps[0].load or {}
        if load.get("signal") != CLOCK_SIGNAL:
            result["calibration"] = "refused: the load wrote no in-window clock evidence"
            result["valid"] = False
        elif load.get("load_samples", 0) < MIN_LOAD_SAMPLES:
            result["calibration"] = f"refused: {load.get('load_samples')} load samples < {MIN_LOAD_SAMPLES}"
            result["valid"] = False
        else:
            ref = {"sclk_mhz": round(load["sclk_mhz"]), "mclk_mhz": round(load["mclk_mhz"]),
                   "load_samples": load["load_samples"], "signal": load.get("signal"),
                   "run_id": run_id, "created": now_iso(),
                   "kernel": os.uname().release, "profile": CALIBRATION_PROFILE, "level": "manual",
                   "requested": steps[0].applied,
                   "device_id": dev.device_id}
            REFERENCE.parent.mkdir(parents=True, exist_ok=True)
            tmp = REFERENCE.with_suffix(".tmp")
            tmp.write_text(json.dumps(ref, indent=1) + "\n", encoding="utf-8")
            os.replace(tmp, REFERENCE)
            os.chown(REFERENCE, user.pw_uid, user.pw_gid)
            result["calibration"] = ref
            result["valid"] = True
    (run_dir / "result.json").write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    chown_tree(run_dir, user.pw_uid, user.pw_gid)
    print(json.dumps({"run_id": run_id, "valid": result["valid"], "aborted": aborted,
                      "restored": restored, "result": str(run_dir / "result.json")}, indent=1))
    return 0 if result["valid"] else 1


# --------------------------------------------------------------------------- self-test

def self_test() -> int:
    checks = 0

    def check(cond: bool, what: str) -> None:
        nonlocal checks
        if not cond:
            raise SystemExit(f"self-test FAILED: {what}")
        checks += 1

    od_text = ("OD_SCLK:\n0: 500Mhz\n1: 2565Mhz\nOD_MCLK:\n0: 97Mhz\n1: 1249MHz\n"
               "OD_VDDGFX_OFFSET:\n0mV\nOD_RANGE:\nSCLK:     500Mhz       3000Mhz\n"
               "MCLK:      97Mhz       1500Mhz\n")
    od = parse_od(od_text)
    check(od["SCLK"] == {0: 500, 1: 2565} and od["MCLK"] == {0: 97, 1: 1249}, "OD index lines")
    check(od["RANGE"] == {"SCLK": (500, 3000), "MCLK": (97, 1500)}, "OD_RANGE")
    ref = {"sclk_mhz": 2000, "mclk_mhz": 1218}
    dpm = parse_dpm("S: 40Mhz *\n1: 500Mhz \n2: 2213Mhz \n")
    check(dpm == [(1, 500), (2, 2213)] and max(dpm) == (2, 2213), "DPM table: deep sleep skipped, top level")
    check(max(parse_dpm("0: 96Mhz *\n1: 456Mhz\n2: 772Mhz\n3: 1218Mhz\n")) == (3, 1218), "mclk top level")
    check(set(QUIET_PROFILES).isdisjoint({"standard"}) and CALIBRATION_PROFILE in QUIET_PROFILES,
          "profile_standard is not a quiet-run step")
    check(od_targets("both6", ref, od) == (2120, 1291), "both +6% floored")
    check(OD_PROFILES == ("both6",) and QUIET_PROFILES == ("max", "both6"), "only max and both6")
    try:
        with contextlib.redirect_stderr(open(os.devnull, "w")):
            parse_args(["--restore", "/tmp/evil.json"])
        check(False, "--restore outside the state dir is refused")
    except SystemExit as exc:
        check(exc.code == 2, "--restore outside the state dir is refused")
    check(parse_args(["--restore", str(STATE_DIR / "x.json")]).restore == STATE_DIR / "x.json",
          "--restore inside the state dir parses")
    for p in OD_PROFILES:
        s, m = od_targets(p, ref, od)
        check(s <= 2000 * MAX_RAISE and m <= 1218 * MAX_RAISE, f"{p} never above +6%")
    try:
        od_targets("both6", {"sclk_mhz": 2000, "mclk_mhz": 1450}, od)
        check(False, "out-of-range target refused")
    except QuietError:
        check(True, "")
    try:
        od_targets("both6", ref, parse_od("OD_SCLK:\n0: 500Mhz\n"))
        check(False, "unknown OD format refused")
    except QuietError:
        check(True, "")
    check(comm_is("telegram-desktop", "telegram-deskto"), "15-char comm truncation")
    check(not comm_is("steam", "steamwebhelper"), "exact comm, not prefix")
    procs = [Proc(1, 1000, "steam", "/usr/bin/steam", True), Proc(2, 1000, "eldenring.exe", "x", True),
             Proc(3, 1000, "librewolf", "/usr/bin/librewolf", True), Proc(4, 1000, "foo", "foo", True),
             Proc(5, 1000, "start_protected", "Z:\\game\\start_protected_game.exe", False),
             Proc(6, 0, "steam", "/usr/bin/steam", False), Proc(7, 1000, "Discord", "Discord", False)]
    cls = classify(procs, 1000, frozenset())
    check(names(cls["game"]) == ["eldenring.exe", "start_protected"], "games by comm and exe path")
    check(names(cls["close"]) == ["Discord", "steam"] and len(cls["close"]) == 2,
          "only the user's network apps are closed")
    check(names(cls["keep"]) == ["librewolf"], "browser kept")
    check(names(cls["unknown"]) == ["foo"], "unknown GPU client reported")
    check(names(classify(procs, 1000, frozenset({"foo"}))["keep"]) == ["foo", "librewolf"], "--keep-client")
    sysd = [Proc(1, 0, "systemd", "/sbin/init", True), Proc(2, 0, "systemd-logind", "x", True),
            Proc(3, 1000, "systemd", "/usr/lib/systemd/systemd", True)]
    cls = classify(sysd, 1000, frozenset())
    check([p.pid for p in cls["keep"]] == [1, 2] and [p.pid for p in cls["unknown"]] == [3],
          "root system daemons kept, same-named user process not")
    rows = [{"busy": 99, "sclk_hz": 2.0e9, "mclk_hz": 1.218e9, "junction_mc": 60000}] * 25 + \
           [{"busy": 0, "sclk_hz": 5e8, "mclk_hz": 9.6e7, "junction_mc": 50000}] * 10
    load = under_load(rows)
    check(load["load_samples"] == 22 and load["sclk_mhz"] == 2000, "idle samples and segment edges excluded")
    zig = [{"i": i, "busy": b, "sclk_hz": 1.534e9, "mclk_hz": 1.218e9, "junction_mc": 60000}
           for i, b in enumerate([0.0] * 5 + [45.0, 145.0] * 15 + [0.0] * 5)]
    got = [r["i"] for r in load_rows(zig)]
    check(len(got) >= 26 and all(5 <= i < 35 for i in got),
          "late-credited long jobs (45/145% zigzag) count as load, idle rows never")
    check(verify_clock(load, (2000, 1218)) == "ok", "clock verified within tolerance")
    check(verify_clock(load, (2120, 1218)) == "mismatch", "6% miss detected")
    check(verify_clock(under_load(rows[:5]), (2000, 1218)).startswith("unverified"), "too few samples")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def fdinfo(pid: int, cid: str, gfx: int, comp: int, born_s: float = 0.0,
                   pdev: str = "0000:09:00.0") -> None:
            d = root / str(pid)
            (d / "fd").mkdir(parents=True, exist_ok=True)
            (d / "fdinfo").mkdir(exist_ok=True)
            (d / "stat").write_text(f"{pid} (x y) S " + "0 " * 18 + f"{int(born_s * CLK_TCK)} 0 0\n")
            with contextlib.suppress(FileExistsError):
                (d / "fd" / "5").symlink_to("/dev/dri/renderD128")
            (d / "fdinfo" / "5").write_text(f"drm-client-id:\t{cid}\ndrm-pdev:\t{pdev}\n"
                                            f"drm-engine-gfx:\t{gfx} ns\ndrm-engine-compute:\t{comp} ns\n")
        check(proc_start_s(root / "nope") is None, "missing stat tolerated")
        fdinfo(10, "1", 1000, 0)
        fdinfo(11, "2", 0, 0)
        fdinfo(12, "9", 0, 0, pdev="0000:03:00.0")
        m = EngineMeter("0000:09:00.0", root)
        check(m.read(now=1.0, boot=100.0) is None, "meter baseline")
        fdinfo(10, "1", 1000 + 10_000_000, 0)         # 1% gfx over 1 s
        fdinfo(11, "2", 0, 500_000_000)                # 50% compute
        fdinfo(12, "9", 0, 900_000_000, pdev="0000:03:00.0")
        check(abs(m.read(now=2.0, boot=101.0) - 50.0) < 1e-6, "busiest engine, other GPU ignored")
        fdinfo(13, "3", 5_000_000_000, 0, born_s=50.0)  # old process, first seen: baseline only
        check(m.read(now=3.0, boot=102.0) == 0.0, "old process does not count its past lifetime")
        fdinfo(14, "4", 600_000_000, 0, born_s=102.5)   # started and finished work in this interval
        check(abs(m.read(now=4.0, boot=103.0) - 60.0) < 1e-6, "short-lived new process counted in full")
        (root / "14" / "fdinfo" / "5").unlink()
        (root / "14" / "fd" / "5").unlink()
        (root / "14" / "stat").unlink()
        (root / "14" / "fd").rmdir()
        (root / "14" / "fdinfo").rmdir()
        (root / "14").rmdir()
        check(m.read(now=5.0, boot=104.0) == 0.0 and "14" not in m.fds, "exited process dropped")
    scr = progress_screen("H", 1, 2, 10.0, 20.0, 36.0,
                          {"done": 3, "total": 10, "eta_end": 1000.0 + 600, "title": "MB-039.full"}, 1000.0)
    check("run 4/10" in scr and "in 10m00s" in scr and "75%" in scr and "MB-039.full" in scr,
          "progress screen: step, run and battery bars with ETA")
    check(bar(2.0).count("#") == BAR_WIDTH and bar(-1).count("#") == 0, "bar clamps")
    with tempfile.TemporaryDirectory() as tmp:
        ev = Path(tmp) / "step00.clock.json"
        check(read_evidence(ev) is None, "no evidence file: hwmon fallback")
        ev.write_text(json.dumps({"source": "t", "sclk_mhz": [2267] * 30 + [2265] * 10, "mclk_mhz": [1218] * 40}))
        sl = step_load([{"busy": 0.0, "sclk_hz": 2.0e9, "mclk_hz": 1.218e9, "junction_mc": 61000}] * 5,
                       read_evidence(ev))
        check(sl["signal"] == CLOCK_SIGNAL and sl["load_samples"] == 40 and
              verify_clock(sl, (2267, 1218)) == "ok", "in-window evidence decides the clock check")
        ev.write_text(json.dumps({"sclk_mhz": [2267, "x"], "mclk_mhz": [1218, 1218]}))
        try:
            read_evidence(ev)
            check(False, "malformed evidence refused")
        except QuietError:
            check(True, "")
    check(MAX_RUN_S <= 120 and WATCHDOG_GRACE_S <= 30, "budget constants within the user rule")
    print(f"self-test: {checks} checks passed")
    return 0


# --------------------------------------------------------------------------- main

def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="read-only preflight and plan of the run or calibration; no root, no change")
    mode.add_argument("--calibrate", action="store_true", help="measure the reference under the max profile")
    mode.add_argument("--restore", type=Path, metavar="STATE", help="restore a run (watchdog uses this)")
    mode.add_argument("--set", choices=(*PROFILES, "auto"),
                      help="apply one clock profile and leave it (exploratory; scripts/clock/*.sh)")
    ap.add_argument("--for", dest="for_seconds", type=int, metavar="SECONDS",
                    help="with --set: arm a systemd timer that reverts to auto after SECONDS")
    ap.add_argument("--profiles", default="max,max",
                    help=f"comma-separated steps, in order, from {','.join(QUIET_PROFILES)}")
    ap.add_argument("--label", default="quiet")
    ap.add_argument("--max-seconds", type=float, default=MAX_RUN_S)
    ap.add_argument("--keep-client", action="append", default=[], metavar="COMM")
    ap.add_argument("--yes", action="store_true", help="do not ask before closing applications")
    ap.add_argument("--progress", metavar="JSON",
                    help="display only: {title, done, total, eta_end, expected_step_s} from an orchestrator")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    args.profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
    if args.calibrate:
        args.profiles = [CALIBRATION_PROFILE]
    bad = [p for p in args.profiles if p not in QUIET_PROFILES]
    if bad:
        ap.error(f"unknown profiles {bad}")
    if not 0 < args.max_seconds <= MAX_RUN_S:
        ap.error(f"--max-seconds must be in (0, {MAX_RUN_S}]")
    if args.for_seconds is not None and (not args.set or args.for_seconds <= 0):
        ap.error("--for needs --set and a positive number of seconds")
    if not (args.self_test or args.restore or args.set) and not args.command:
        ap.error("give the benchmark command after --")
    if args.set and args.command:
        ap.error("--set takes no command")
    if args.restore and (args.restore.parent != STATE_DIR or args.restore.suffix != ".json"):
        # Passwordless quiet runs (install_gpu_clock_helper.sh --allow-quiet-runs) must not let
        # a user-written file drive root writes: only this script's own root-only state.
        ap.error(f"--restore takes a state file in {STATE_DIR}")
    return args


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        if args.self_test:
            return self_test()
        if args.restore:
            if os.geteuid() != 0:
                raise QuietError("--restore needs root")
            print(json.dumps(restore(args.restore, "watchdog-or-manual"), indent=1))
            return 0
        if args.set and args.dry_run:
            dev = find_device()
            target = manual_targets(dev, args.set)
            print(json.dumps({"set": args.set, "level_now": read(dev.level), "target_mhz": target,
                              "revert_after_s": args.for_seconds}, indent=1))
            print("dry-run: nothing was changed; READY")
            return 0
        if args.set:
            return set_profile(args)
        if args.dry_run:
            uid = pwd.getpwnam(os.environ.get("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name).pw_uid
            pre = preflight(args, processes(), uid)
            budget = min(args.max_seconds, MAX_RUN_S)
            plan = {"profiles": args.profiles, "command": args.command, "budget_s": budget,
                    "watchdog_s": budget + WATCHDOG_GRACE_S, "quiet_vt": QUIET_VT, **pre["facts"]}
            print(json.dumps(plan, indent=1, default=str))
            print("dry-run: nothing was changed;", "READY" if not pre["facts"]["blockers"] else "BLOCKED")
            return 0 if not pre["facts"]["blockers"] else 1
        return run(args)
    except QuietError as exc:
        print(f"gpu_quiet_run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
