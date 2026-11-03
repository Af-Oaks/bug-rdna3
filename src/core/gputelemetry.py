"""GPU clock, activity, power and throttle telemetry from amdgpu's `gpu_metrics`.

Why (2026-10-24, user request): timing has been blocked behind a clock *pin*
that needs root. This is the complementary, unprivileged path: instead of
forcing the clock, record what it did. A child process reads the SMU metrics
table hundreds of times a second while a benchmark runs; each timed window is
then summarized by the clock and activity samples that fall inside it, so a
duration can be read together with the frequency it ran at (ns x MHz is an
estimate of core cycles) and with how busy the graphics engine and the memory
controller were.

What it is not: a pin. A window whose clock moved is reported as having moved
(`clock_cv`), not corrected. Cycles estimated from an average clock are an
estimate, valid only when the clock is steady across the window; the summary
carries the spread so a reader can see when it was not.

Only the v1.3 table (SMU 13, RDNA3 discrete) is decoded; any other version is
refused rather than misread. Field order is the kernel's `struct
gpu_metrics_v1_3` (drivers/gpu/drm/amd/include/kgd_pp_interface.h); the decode
was checked on this card on 2026-10-24 against hwmon (edge temperature, power,
sclk) before use.
"""

from __future__ import annotations

import dataclasses
import itertools
import signal
import statistics
import struct
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from core.errors import TccError

# One code per field, in _V13_FIELDS order; the header (u16 size, u8 format,
# u8 content) is skipped by the 4x. Every field is naturally aligned in the C
# struct, so "<" (no padding) gives the same 120-byte layout.
_V13_CODES = "HHHHHH" "HHH" "H" "QQ" "HHHHHHH" "HHHHHHH" "I" "HHHH" "II" "HHHH" "Q" "HHHH" "Q"
_V13 = struct.Struct("<4x" + _V13_CODES)
_V13_FIELDS = (
    "temperature_edge", "temperature_hotspot", "temperature_mem", "temperature_vrgfx",
    "temperature_vrsoc", "temperature_vrmem", "average_gfx_activity", "average_umc_activity",
    "average_mm_activity", "average_socket_power", "energy_accumulator", "system_clock_counter",
    "average_gfxclk_frequency", "average_socclk_frequency", "average_uclk_frequency",
    "average_vclk0_frequency", "average_dclk0_frequency", "average_vclk1_frequency",
    "average_dclk1_frequency", "current_gfxclk", "current_socclk", "current_uclk",
    "current_vclk0", "current_dclk0", "current_vclk1", "current_dclk1", "throttle_status",
    "current_fan_speed", "pcie_link_width", "pcie_link_speed", "padding", "gfx_activity_acc",
    "mem_activity_acc", "temperature_hbm0", "temperature_hbm1", "temperature_hbm2",
    "temperature_hbm3", "firmware_timestamp", "voltage_soc", "voltage_gfx", "voltage_mem",
    "padding1", "indep_throttle_status")
# The table marks fields the firmware does not fill with all-ones.
_UNSET = {2: 0xFFFF, 4: 0xFFFFFFFF, 8: 0xFFFFFFFFFFFFFFFF}


class TelemetryError(TccError):
    """gpu_metrics is missing, unreadable or of a version this module does not decode."""


@dataclass(frozen=True)
class Sample:
    """One table read. `host_ns` is CLOCK_MONOTONIC, the runner's window clock."""

    host_ns: int
    gfxclk_mhz: int          # current_gfxclk
    gfxclk_avg_mhz: int      # average_gfxclk_frequency (firmware-averaged)
    uclk_mhz: int            # current_uclk (memory)
    gfx_activity: int        # average_gfx_activity, percent
    umc_activity: int        # average_umc_activity, percent (memory controller)
    power_w: int             # average_socket_power
    edge_c: int
    hotspot_c: int
    throttle_status: int
    indep_throttle_status: int
    # Driver stamp of the table fetch (boot-time ns). On this card (SMU 13, 2026-11-03)
    # it changes once per table refresh, ~every 6.2 ms, while `firmware_timestamp` is
    # unset; it is what identifies a new reading. 0 in records written before it existed.
    system_clock_counter: int = 0


def decode(raw: bytes) -> dict[str, int | None]:
    """The v1.3 table as a field dict; firmware-unset fields become None."""
    if len(raw) < 4:
        raise TelemetryError("gpu_metrics shorter than its header")
    size, fmt, content = struct.unpack_from("<HBB", raw, 0)
    if (fmt, content) != (1, 3) or size != _V13.size or len(raw) < _V13.size:
        raise TelemetryError(
            f"gpu_metrics v{fmt}.{content} ({size} bytes) is not the decoded v1.3 layout")
    values = _V13.unpack_from(raw, 0)
    return {name: (None if _UNSET[struct.calcsize("<" + code)] == value else value)
            for name, value, code in zip(_V13_FIELDS, values, _V13_CODES, strict=True)}


def find_metrics(drm_root: Path = Path("/sys/class/drm")) -> Path:
    """The single AMD card's gpu_metrics file (vendor 0x1002)."""
    found = [card / "device" / "gpu_metrics" for card in sorted(drm_root.glob("card[0-9]*"))
             if "-" not in card.name and (card / "device" / "gpu_metrics").is_file()
             and (card / "device" / "vendor").read_text().strip() == "0x1002"]
    if len(found) != 1:
        raise TelemetryError(f"expected one AMD gpu_metrics node, found {len(found)}")
    return found[0]


# Byte offset of `system_clock_counter` in the v1.3 table (header + the fields before it).
_COUNTER_OFFSET = struct.calcsize("<4x" + _V13_CODES[:_V13_FIELDS.index("system_clock_counter")])


def raw_counter(raw: bytes) -> int:
    """The refresh counter straight from the raw table, without decoding the rest (the
    on_change poll's cheap test). Only meaningful for a table `decode` accepts."""
    return struct.unpack_from("<Q", raw, _COUNTER_OFFSET)[0]


def read_sample(path: Path, raw: bytes | None = None, host: int | None = None) -> Sample:
    host = time.monotonic_ns() if host is None else host
    d = decode(path.read_bytes() if raw is None else raw)
    return Sample(host_ns=host, gfxclk_mhz=d["current_gfxclk"] or 0,
                  gfxclk_avg_mhz=d["average_gfxclk_frequency"] or 0,
                  uclk_mhz=d["current_uclk"] or 0, gfx_activity=d["average_gfx_activity"] or 0,
                  umc_activity=d["average_umc_activity"] or 0,
                  power_w=d["average_socket_power"] or 0, edge_c=d["temperature_edge"] or 0,
                  hotspot_c=d["temperature_hotspot"] or 0,
                  throttle_status=d["throttle_status"] or 0,
                  indep_throttle_status=d["indep_throttle_status"] or 0,
                  system_clock_counter=d["system_clock_counter"] or 0)


class Sampler:
    """Sampling in a child process for the lifetime of a `with` block.

    A separate process, not a thread. Measured 2026-10-25: a sampler thread in
    the orchestrating process got 0-12 reads per 26 ms window under load, with
    gaps up to 245 ms, because the GIL was held by the orchestration. A separate
    process reading the same file got 12 reads per window every time. The child
    appends one CSV line per read; `samples` re-reads the new lines on access.
    Both processes stamp CLOCK_MONOTONIC, the runner's window clock.

    The read rate is bounded by the sysfs read itself (~0.1 ms here); the
    firmware refreshes the table itself only every ~5-7 ms, so consecutive reads
    often repeat a value.

    `on_change=True` keeps a read only when the table was refreshed since the last kept
    read (its `system_clock_counter` changed, tested on the raw bytes before decoding).
    Measured 2026-11-03 on this card: the driver fetches the table from the SMU on demand
    and caches it ~5-6 ms; each fetch costs ~0.5-0.8 ms of CPU while the kernel waits on
    the SMU, and a cached re-read is cheap. So `interval_s` sets both resolution and cost:
    below ~6 ms every refresh is kept once (~6.5 ms apart, ~10% of a core), at 10 ms
    every read is a new refresh (~5% of a core). Dispatch times were the same at both
    (qf01_diag_clock01 vs 02: median ratio 1.0003). A table without a counter is never deduplicated.

    `buffered=True` keeps every line after the first sample in the child's memory and
    writes the record once, on exit: no file write happens while the measured work
    runs (quiet-run battery rule, .rules/GPU_CLOCKS.md). `samples` is then complete
    only after the `with` block; compute windows after it.
    """

    def __init__(self, record: Path, path: Path | None = None, interval_s: float = 0.002,
                 buffered: bool = False, on_change: bool = False):
        self.path = path or find_metrics()
        self.record = Path(record)
        self.interval_s = interval_s
        self.buffered = buffered
        self.on_change = on_change
        self._samples: list[Sample] = []
        self._offset = 0
        self._child: subprocess.Popen | None = None
        self.errors: list[str] = []

    @property
    def samples(self) -> list[Sample]:
        if self.record.is_file():
            with self.record.open("rb") as f:
                f.seek(self._offset)
                chunk = f.read()
            complete = chunk[:chunk.rfind(b"\n") + 1]
            self._offset += len(complete)
            for line in complete.decode().splitlines():
                if line.startswith("#"):
                    self.errors.append(line[1:].strip())
                elif line and not line.startswith("host_ns"):
                    self._samples.append(Sample(*map(int, line.split(","))))
        return self._samples

    def __enter__(self) -> Sampler:
        read_sample(self.path)                           # fail loudly before the run
        if self.record.exists():
            raise TelemetryError(f"refusing to overwrite telemetry record {self.record}")
        self.record.parent.mkdir(parents=True, exist_ok=True)
        src = Path(__file__).resolve().parents[1]
        self._child = subprocess.Popen(
            [sys.executable, "-I", "-c",
             f"import sys; sys.path.insert(0, {str(src)!r}); from core import gputelemetry; "
             f"gputelemetry.record({str(self.path)!r}, {str(self.record)!r}, {self.interval_s!r}, "
             f"{self.buffered!r}, {self.on_change!r})"])
        deadline = time.monotonic() + 5
        while not self.samples and time.monotonic() < deadline:
            time.sleep(0.01)
        if not self.samples:
            self.__exit__()
            raise TelemetryError("telemetry child produced no sample within 5 s")
        return self

    def __exit__(self, *exc) -> None:
        if self._child and self._child.poll() is None:
            self._child.send_signal(signal.SIGTERM)
            try:
                self._child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._child.kill()
        _ = self.samples


def is_new_reading(sample: Sample, last_counter: int | None) -> bool:
    """Whether a read is a new table refresh: always, unless both it and the last kept
    read carry a counter and the counter is unchanged."""
    return not (sample.system_clock_counter and last_counter == sample.system_clock_counter)


def record(path: str, out: str, interval_s: float, buffered: bool = False,
           on_change: bool = False) -> None:
    """Child-process loop: one CSV line per read (per new table refresh with `on_change`)
    until SIGTERM. Buffered: the header and first sample are written at once (the parent's
    start handshake), the rest on exit."""
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    fields = [f.name for f in dataclasses.fields(Sample)]
    errors = 0
    held: list[str] = []
    last_counter: int | None = None
    with open(out, "w", buffering=1, encoding="utf-8") as f:
        f.write(",".join(fields) + "\n")
        first = True
        try:
            while not stop:
                try:
                    host = time.monotonic_ns()
                    raw = Path(path).read_bytes()
                    if on_change and last_counter and len(raw) >= _V13.size \
                            and raw_counter(raw) == last_counter:
                        time.sleep(interval_s)                 # unchanged table: no decode
                        continue
                    s = read_sample(Path(path), raw, host)
                    if on_change and not is_new_reading(s, last_counter):
                        time.sleep(interval_s)
                        continue
                    last_counter = s.system_clock_counter
                    line = ",".join(str(getattr(s, k)) for k in fields) + "\n"
                except (OSError, TelemetryError) as exc:     # recorded, never silent
                    errors += 1
                    line = f"# {exc}\n"
                if buffered and not first:
                    held.append(line)
                else:
                    f.write(line)
                    first = first and line.startswith("#")
                if errors > 100:
                    return
                time.sleep(interval_s)
        finally:
            f.write("".join(held))


# A reading is "busy" when the engine was clocked and working: gfxclk at or above the lowest
# real DPM level (500 MHz here; deep sleep reads 0-35 MHz) and graphics activity >= 50%.
BUSY_MIN_MHZ = 500
BUSY_MIN_ACTIVITY = 50


def is_busy(sample: Sample) -> bool:
    return sample.gfxclk_mhz >= BUSY_MIN_MHZ and sample.gfx_activity >= BUSY_MIN_ACTIVITY


def window(samples: list[Sample], start_ns: int, end_ns: int) -> dict:
    """Summary of the samples inside [start_ns, end_ns].

    `cycles_est` integrates the current clock over the window (piecewise
    constant between samples, the sample before the window carrying into it), so
    a clock that ramps inside the window is weighted by how long it held each
    value. `n` is how many reads fell inside; a window with none is reported with
    n=0 and the carried value, and should not be read as measured.
    """
    if end_ns <= start_ns:
        raise TelemetryError("telemetry window must have positive length")
    inside = [s for s in samples if start_ns <= s.host_ns <= end_ns]
    before = [s for s in samples if s.host_ns < start_ns]
    points = ([before[-1]] if before else []) + inside
    if not points:
        return {"n": 0, "duration_ns": end_ns - start_ns}
    cycles = 0.0
    for i, s in enumerate(points):
        a = max(s.host_ns, start_ns)
        b = points[i + 1].host_ns if i + 1 < len(points) else end_ns
        cycles += s.gfxclk_mhz * 1e-3 * max(0, b - a)
    clocks = [s.gfxclk_mhz for s in points]
    mean_clock = statistics.fmean(clocks)
    # The clock after the ramp: samples in the window's second half. The table
    # lags the hardware by up to one firmware refresh (~5-7 ms), so the first
    # half of a repetition that starts from idle reads low.
    late = [s.gfxclk_mhz for s in inside if s.host_ns >= start_ns + (end_ns - start_ns) // 2]
    # Busy-only clock (2026-11-03): host gaps between dispatches put the engine in deep sleep
    # (0-35 MHz) and the next refreshes average the ramp; those readings say nothing about the
    # clock the timed work ran at. qf01_diag_preroll02 measured the wake-up itself at <= ~0.2 ms
    # per repetition, so excluding them describes the timed work rather than hiding a cost.
    busy = [s.gfxclk_mhz for s in inside if is_busy(s)]
    return {
        "n": len(inside), "duration_ns": end_ns - start_ns,
        "gfxclk_mean_mhz": mean_clock,
        "steady_mhz": statistics.median(late) if late else None,
        "busy_mhz": statistics.median(busy) if busy else None,
        "busy_samples": len(busy),
        "gfxclk_min_mhz": min(clocks), "gfxclk_max_mhz": max(clocks),
        "clock_cv": (statistics.pstdev(clocks) / mean_clock) if mean_clock else None,
        "gfxclk_avg_fw_mhz": statistics.fmean(s.gfxclk_avg_mhz for s in points),
        "cycles_est": cycles,
        "effective_mhz": cycles / (end_ns - start_ns) * 1e3,
        "uclk_mean_mhz": statistics.fmean(s.uclk_mhz for s in points),
        "gfx_activity_mean": statistics.fmean(s.gfx_activity for s in points),
        "umc_activity_mean": statistics.fmean(s.umc_activity for s in points),
        "power_mean_w": statistics.fmean(s.power_w for s in points),
        "hotspot_max_c": max(s.hotspot_c for s in points),
        # Raw bits, OR-ed over the window: the card reports non-zero bits while
        # idle (2026-10-24), so "any bit set" is not "throttled"; read the bits.
        "throttle_bits": hex(_or(s.throttle_status for s in points)),
        "indep_throttle_bits": hex(_or(s.indep_throttle_status for s in points)),
    }


def _or(values) -> int:
    out = 0
    for v in values:
        out |= v
    return out


def as_rows(samples: list[Sample]) -> list[dict]:
    return [asdict(s) for s in samples]


# Scale for UMC activity: 100% = the RX 7800 XT's published peak (19.5 Gbps x 256
# bit). Same constant and cross-check as microbench.fp32_vopd.explore (MB-008:
# implies 116 B per missing load against RDNA3's 128 B line); kept here, not
# imported, because core must not depend on a microbenchmark.
DRAM_PEAK_BYTES_PER_S = 624e9


def session_ledger(samples: list[Sample], busy_activity: int = 50,
                   windows: dict[str, tuple[int, int]] | None = None) -> dict:
    """Whole-run and per-second sums of an uninstrumented workload (a game session).

    Each sample's values hold until the next one (time-weighted, like `window`).
    For every second and for the whole run:
    * engine-active cycles = clock x graphics activity x time held;
    * DRAM bytes = (UMC activity - idle baseline) x DRAM_PEAK_BYTES_PER_S x time,
      the baseline being the median UMC while graphics activity was 0;
    * energy = power x time.
    `busy` repeats the totals over the time with activity >= busy_activity, so
    menus and loading screens do not dilute the gameplay. `windows` adds the same
    totals over named [start_ns, end_ns] host-clock spans, each sample counted
    for the part of its hold inside the span (a replay's frames, without the
    state load and pipeline compilation before them). No hit *rate* exists
    here: that needs the request count, which only in-dispatch counters see.
    """
    if len(samples) < 2:
        raise TelemetryError("a session ledger needs at least two samples")
    idle = sorted(s.umc_activity for s in samples if s.gfx_activity == 0)
    baseline = idle[len(idle) // 2] if idle else 0
    t0 = samples[0].host_ns
    seconds: dict[int, dict] = {}

    def acc(bucket: dict, s: Sample, dt: float) -> None:
        bucket["held_s"] = bucket.get("held_s", 0.0) + dt
        bucket["engine_active_cycles"] = bucket.get("engine_active_cycles", 0.0) + \
            s.gfxclk_mhz * 1e6 * s.gfx_activity / 100 * dt
        bucket["dram_bytes"] = bucket.get("dram_bytes", 0.0) + \
            max(0, s.umc_activity - baseline) / 100 * DRAM_PEAK_BYTES_PER_S * dt
        bucket["energy_j"] = bucket.get("energy_j", 0.0) + s.power_w * dt
        for key in ("gfxclk_mhz", "gfx_activity", "umc_activity", "power_w"):
            bucket[f"_{key}"] = bucket.get(f"_{key}", 0.0) + getattr(s, key) * dt

    total: dict = {}
    busy: dict = {}
    spans = {name: {} for name in (windows or {})}
    for name, (start, end) in (windows or {}).items():
        if end <= start:
            raise TelemetryError(f"ledger window {name} must have positive length")
    for s, nxt in itertools.pairwise(samples):
        dt = (nxt.host_ns - s.host_ns) * 1e-9
        if dt <= 0:
            continue
        for name, (start, end) in (windows or {}).items():
            inside = min(nxt.host_ns, end) - max(s.host_ns, start)
            if inside > 0:
                acc(spans[name], s, inside * 1e-9)
        acc(total, s, dt)
        if s.gfx_activity >= busy_activity:
            acc(busy, s, dt)
        acc(seconds.setdefault(int((s.host_ns - t0) // 1_000_000_000), {}), s, dt)

    def finish(bucket: dict) -> dict:
        held = bucket.get("held_s", 0.0)
        out = {k: v for k, v in bucket.items() if not k.startswith("_")}
        for key in ("gfxclk_mhz", "gfx_activity", "umc_activity", "power_w"):
            out[f"mean_{key}"] = bucket[f"_{key}"] / held if held else None
        out["dram_gb_per_s"] = bucket.get("dram_bytes", 0.0) / held / 1e9 if held else None
        return out

    return {"samples": len(samples), "idle_umc_baseline": baseline, "busy_activity": busy_activity,
            "whole": finish(total), "busy": finish(busy) if busy else None,
            "windows": {name: finish(b) if b else None for name, b in spans.items()},
            "per_second": [{"second": k, **finish(v)} for k, v in sorted(seconds.items())]}
