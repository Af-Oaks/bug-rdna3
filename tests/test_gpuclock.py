"""CPU regressions for recorded clock control: discovery, verification, restore and lease."""
import os
from pathlib import Path

import pytest

from core import gpuclock


class FakeSession:
    def __init__(self):
        self.steps = []

    def record_step(self, name, argv, returncode, **extra):
        self.steps.append((name, returncode, extra))


def fake_card(root: Path, name: str, vendor="0x1002", level="auto", peak_active=False,
              with_hwmon=True) -> Path:
    dev = root / name / "device"
    dev.mkdir(parents=True)
    (dev / "vendor").write_text(vendor + "\n")
    (dev / "device").write_text("0x747e\n")
    (dev / gpuclock.LEVEL_FILE).write_text(level + "\n")
    star = ("", "", " *") if peak_active else (" *", "", "")
    (dev / gpuclock.SCLK_FILE).write_text(
        f"S: 40Mhz{star[0]}\n1: 500Mhz{star[1]}\n2: 2213Mhz{star[2]}\n")
    if with_hwmon:
        hw = dev / "hwmon" / "hwmon2"
        hw.mkdir(parents=True)
        (hw / "temp1_input").write_text("41000\n")
        (hw / "freq1_input").write_text("500000000\n")
    return dev


def test_discovery_requires_exactly_one_amd_card(tmp_path):
    with pytest.raises(gpuclock.GpuClockError, match="found 0"):
        gpuclock.find_amd_device(tmp_path)
    fake_card(tmp_path, "card0", vendor="0x10de")
    fake_card(tmp_path, "card1")
    dev = gpuclock.find_amd_device(tmp_path)
    assert dev.card == "card1" and dev.device_id == "0x747e"
    fake_card(tmp_path, "card2")
    with pytest.raises(gpuclock.GpuClockError, match="found 2"):
        gpuclock.find_amd_device(tmp_path)


def test_state_readback_parses_active_sclk_and_sensors(tmp_path):
    fake_card(tmp_path, "card1")
    state = gpuclock.read_state(gpuclock.find_amd_device(tmp_path))
    assert state["level"] == "auto" and state["sclk"]["active_index"] == 0
    assert state["edge_temp_c"] == 41.0 and state["gfx_clock_mhz"] == 500.0
    assert state["writable"] is True


def test_pinned_records_pin_and_restore_and_restores_on_body_failure(tmp_path):
    dev_dir = fake_card(tmp_path, "card1", peak_active=True)
    dev = gpuclock.find_amd_device(tmp_path)
    session = FakeSession()
    with pytest.raises(RuntimeError):
        with gpuclock.pinned(session, dev, lease_file=tmp_path / "lease"):
            assert (dev_dir / gpuclock.LEVEL_FILE).read_text().strip() == "profile_peak"
            raise RuntimeError("body failed")
    assert (dev_dir / gpuclock.LEVEL_FILE).read_text().strip() == "auto"
    names = [s[0] for s in session.steps]
    assert names == ["gpuclock_pin", "gpuclock_restore"]
    assert session.steps[0][2]["pinned"]["level"] == "profile_peak"
    assert session.steps[1][2]["restored"]["level"] == "auto"


def test_inert_pin_is_rejected_and_restored(tmp_path):
    fake_card(tmp_path, "card1", peak_active=False)   # level accepts writes, sclk never moves
    dev = gpuclock.find_amd_device(tmp_path)
    session = FakeSession()
    with pytest.raises(gpuclock.GpuClockError, match="did not move"):
        with gpuclock.pinned(session, dev, lease_file=tmp_path / "lease"):
            pass
    assert (dev.level_file.read_text().strip()) == "auto"
    assert [(s[0], s[1]) for s in session.steps] == [("gpuclock_pin", 1), ("gpuclock_restore", 0)]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write read-only files")
def test_unwritable_level_file_is_a_recorded_gate_failure(tmp_path):
    dev_dir = fake_card(tmp_path, "card1", peak_active=True)
    (dev_dir / gpuclock.LEVEL_FILE).chmod(0o444)
    dev = gpuclock.find_amd_device(tmp_path)
    session = FakeSession()
    with pytest.raises(gpuclock.GpuClockError, match="Gate 4"):
        with gpuclock.pinned(session, dev, lease_file=tmp_path / "lease"):
            pass
    assert session.steps == [("gpuclock_pin", 1, session.steps[0][2])]
    assert "error" in session.steps[0][2]


def test_lease_is_exclusive_and_visible_to_dispatchers(tmp_path):
    lock = tmp_path / "lease"
    assert not gpuclock.lease_held()
    with gpuclock.lease(lock):
        assert gpuclock.lease_held()
        with pytest.raises(gpuclock.GpuClockError, match="already held"):
            with gpuclock.lease(lock):
                pass
    assert not gpuclock.lease_held()


def test_setup_text_names_the_resolved_device_and_never_runs_anything(tmp_path):
    fake_card(tmp_path, "card1")
    text = gpuclock.setup_text(gpuclock.find_amd_device(tmp_path))
    assert "card1/device/power_dpm_force_performance_level" in text
    assert "udev" in text and "sudo" in text
