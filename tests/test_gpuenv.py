"""CPU regressions for the benchmark-environment preflight and the pin-hold proof.

Everything runs against fake sysfs and fake /proc trees. The gates that matter
most are the ones that must FAIL: a missing grant, a grant that will not survive
a reboot, a foreign process on the GPU, and a pin that is accepted but does not
hold. A preflight that cannot fail is decoration.
"""
import os
from pathlib import Path

import pytest

# tests/ has no __init__.py, so pytest puts this directory on sys.path and the
# clock module's fake-sysfs builder is importable by name. Reusing it is
# deliberate: two fake cards that drift apart would hide a real discovery bug.
from test_gpuclock import FakeSession, fake_card

from core import gpuclock, gpuenv


def fake_proc(root: Path, entries: dict[int, tuple[str, list[str]]]) -> Path:
    """A /proc-shaped tree: {pid: (comm, [dri nodes held])}."""
    proc = root / "proc"
    for pid, (comm, nodes) in entries.items():
        fd = proc / str(pid) / "fd"
        fd.mkdir(parents=True)
        (proc / str(pid) / "comm").write_text(comm + "\n")
        for i, node in enumerate(nodes):
            os.symlink(node, fd / str(i + 3))
    # A process holding no GPU fd at all, plus a non-numeric entry to skip.
    other = proc / "999" / "fd"
    other.mkdir(parents=True)
    (proc / "999" / "comm").write_text("bash\n")
    os.symlink("/dev/null", other / "3")
    (proc / "self").mkdir(parents=True, exist_ok=True)
    return proc


def busy(dev_dir: Path, value: str) -> None:
    (dev_dir / gpuenv.BUSY_FILE).write_text(value + "\n")


def full_hwmon(dev_dir: Path, temp_c: float = 43.0, crit_c: float = 100.0) -> None:
    hw = dev_dir / "hwmon" / "hwmon2"
    hw.mkdir(parents=True, exist_ok=True)
    (hw / "temp1_input").write_text(f"{int(temp_c * 1000)}\n")
    (hw / "temp1_crit").write_text(f"{int(crit_c * 1000)}\n")
    (hw / "temp1_emergency").write_text(f"{int((crit_c + 5) * 1000)}\n")
    (hw / "power1_average").write_text("31000000\n")
    (hw / "fan1_input").write_text("0\n")


def udev_rule(root: Path, good: bool = True) -> Path:
    path = root / "90-tcc-gpuclock.rules"
    body = ('SUBSYSTEM=="pci", DRIVER=="amdgpu", RUN+="/bin/chmod g+w '
            f'/sys%p/{gpuclock.LEVEL_FILE}"\n') if good else 'SUBSYSTEM=="pci"\n'
    path.write_text(body)
    return path


# ---------------------------------------------------------------------------
# process discovery and exclusivity
# ---------------------------------------------------------------------------


def test_gpu_clients_finds_only_processes_holding_a_dri_node(tmp_path):
    proc = fake_proc(tmp_path, {
        100: ("Xwayland", ["/dev/dri/renderD128"]),
        200: ("librewolf", ["/dev/dri/renderD128", "/dev/dri/card1"]),
    })
    clients = gpuenv.gpu_clients(proc)
    assert [(c.pid, c.comm) for c in clients] == [(100, "Xwayland"), (200, "librewolf")]
    assert clients[1].nodes == ("/dev/dri/card1", "/dev/dri/renderD128")


def test_desktop_baseline_is_separated_from_avoidable_clients(tmp_path):
    proc = fake_proc(tmp_path, {
        100: ("Xwayland", ["/dev/dri/renderD128"]),
        101: ("mutter-x11-fram", ["/dev/dri/renderD128"]),
        200: ("steam", ["/dev/dri/renderD128"]),
        201: ("Discord", ["/dev/dri/renderD128"]),
    })
    gate = gpuenv.gate_exclusive_gpu(proc_root=proc)
    assert not gate.passed
    assert {c["comm"] for c in gate.data["avoidable"]} == {"steam", "Discord"}
    assert {c["comm"] for c in gate.data["desktop_baseline"]} == {"Xwayland", "mutter-x11-fram"}
    assert "steam" in gate.remedy and "Discord" in gate.remedy


def test_a_desktop_only_machine_passes_exclusivity(tmp_path):
    proc = fake_proc(tmp_path, {100: ("gnome-shell", ["/dev/dri/renderD128"])})
    gate = gpuenv.gate_exclusive_gpu(proc_root=proc)
    assert gate.passed and not gate.remedy


def test_an_empty_machine_passes_exclusivity(tmp_path):
    gate = gpuenv.gate_exclusive_gpu(proc_root=fake_proc(tmp_path, {}))
    assert gate.passed
    assert gate.data["avoidable"] == []


# ---------------------------------------------------------------------------
# the grant, its persistence, and the baseline level
# ---------------------------------------------------------------------------


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write read-only files")
def test_missing_grant_fails_with_the_permissions_that_explain_it(tmp_path):
    dev_dir = fake_card(tmp_path, "card1")
    (dev_dir / gpuclock.LEVEL_FILE).chmod(0o444)
    gate = gpuenv.gate_write_grant(gpuclock.find_amd_device(tmp_path))
    assert not gate.passed
    assert gate.data["mode"] == "0o444"
    assert gate.data["group_writable"] is False
    assert gpuenv.GRANT_SCRIPT in gate.remedy


def test_present_grant_passes(tmp_path):
    dev_dir = fake_card(tmp_path, "card1")
    (dev_dir / gpuclock.LEVEL_FILE).chmod(0o664)
    gate = gpuenv.gate_write_grant(gpuclock.find_amd_device(tmp_path))
    assert gate.passed and gate.data["group_writable"] is True and not gate.remedy


def test_grant_without_a_udev_rule_is_reported_as_not_surviving_reboot(tmp_path):
    assert not gpuenv.gate_grant_persistence(tmp_path / "absent.rules").passed
    assert not gpuenv.gate_grant_persistence(udev_rule(tmp_path, good=False)).passed
    good = gpuenv.gate_grant_persistence(udev_rule(tmp_path, good=True))
    assert good.passed and not good.remedy


def test_a_device_left_pinned_fails_the_baseline_gate(tmp_path):
    fake_card(tmp_path, "card1", level=gpuclock.PINNED_LEVEL)
    gate = gpuenv.gate_baseline_level(gpuclock.find_amd_device(tmp_path))
    assert not gate.passed
    assert "did not restore" in gate.remedy or "left the device pinned" in gate.remedy
    fake_card(tmp_path / "clean", "card1", level="auto")
    assert gpuenv.gate_baseline_level(gpuclock.find_amd_device(tmp_path / "clean")).passed


# ---------------------------------------------------------------------------
# lease, idle, thermal
# ---------------------------------------------------------------------------


def test_lease_gate_reports_free_and_leaves_it_free(tmp_path):
    lock = tmp_path / "lease"
    assert gpuenv.gate_lease_free(lock).passed
    # The check must not keep the lease: taking it immediately afterwards works.
    with gpuclock.lease(lock):
        pass
    assert gpuenv.gate_lease_free(lock).passed


def test_lease_gate_fails_while_this_process_holds_it(tmp_path):
    lock = tmp_path / "lease"
    with gpuclock.lease(lock):
        gate = gpuenv.gate_lease_free(lock)
    assert not gate.passed and gate.data["held_by_self"] is True


def test_idle_gate_uses_the_median_and_records_the_maximum(tmp_path):
    dev_dir = fake_card(tmp_path, "card1")
    busy(dev_dir, "4")
    dev = gpuclock.find_amd_device(tmp_path)
    gate = gpuenv.gate_gpu_idle(dev, samples=3, sleep=lambda s: None)
    assert gate.passed and gate.data["median"] == 4.0 and gate.data["max"] == 4.0


def test_busy_gpu_fails_the_idle_gate(tmp_path):
    dev_dir = fake_card(tmp_path, "card1")
    busy(dev_dir, "77")
    gate = gpuenv.gate_gpu_idle(gpuclock.find_amd_device(tmp_path), samples=2,
                               sleep=lambda s: None)
    assert not gate.passed and gate.data["median"] == 77.0


def test_missing_utilization_counter_is_not_treated_as_a_failure(tmp_path):
    fake_card(tmp_path, "card1")
    gate = gpuenv.gate_gpu_idle(gpuclock.find_amd_device(tmp_path), sleep=lambda s: None)
    assert gate.passed and gate.data["available"] is False


def test_unreadable_utilization_counter_fails_rather_than_passing_silently(tmp_path):
    dev_dir = fake_card(tmp_path, "card1")
    busy(dev_dir, "not a number")
    gate = gpuenv.gate_gpu_idle(gpuclock.find_amd_device(tmp_path), sleep=lambda s: None)
    assert not gate.passed and "error" in gate.data


def test_thermal_headroom_passes_cool_and_fails_hot(tmp_path):
    cool = tmp_path / "cool"
    full_hwmon(fake_card(cool, "card1", with_hwmon=False), temp_c=43.0, crit_c=100.0)
    gate = gpuenv.gate_thermal_headroom(gpuclock.find_amd_device(cool))
    assert gate.passed and gate.data["headroom_c"] == 57.0

    hot = tmp_path / "hot"
    full_hwmon(fake_card(hot, "card1", with_hwmon=False), temp_c=92.0, crit_c=100.0)
    gate = gpuenv.gate_thermal_headroom(gpuclock.find_amd_device(hot))
    assert not gate.passed and gate.data["headroom_c"] == 8.0
    assert "cool" in gate.remedy


def test_thermal_gate_fails_when_no_hwmon_exists(tmp_path):
    fake_card(tmp_path, "card1", with_hwmon=False)
    gate = gpuenv.gate_thermal_headroom(gpuclock.find_amd_device(tmp_path))
    assert not gate.passed and gate.data["available"] is False


def test_thermal_gate_fails_when_the_critical_limit_is_unreadable(tmp_path):
    dev_dir = fake_card(tmp_path, "card1")  # hwmon exists but has no temp1_crit
    assert (dev_dir / "hwmon" / "hwmon2" / "temp1_input").is_file()
    gate = gpuenv.gate_thermal_headroom(gpuclock.find_amd_device(tmp_path))
    assert not gate.passed


# ---------------------------------------------------------------------------
# the whole preflight
# ---------------------------------------------------------------------------


def _ready_machine(tmp_path):
    dev_dir = fake_card(tmp_path, "card1", peak_active=False, with_hwmon=False)
    (dev_dir / gpuclock.LEVEL_FILE).chmod(0o664)
    full_hwmon(dev_dir)
    busy(dev_dir, "2")
    return dev_dir


def test_a_ready_machine_passes_every_gate(tmp_path):
    _ready_machine(tmp_path)
    report = gpuenv.preflight(drm_root=tmp_path, proc_root=fake_proc(tmp_path, {}),
                              rule_path=udev_rule(tmp_path), lease_file=tmp_path / "lease")
    assert report.passed, [g.id for g in report.failed]
    assert [g.id for g in report.gates] == ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"]


def test_wrong_device_fails_the_first_gate(tmp_path):
    _ready_machine(tmp_path)
    report = gpuenv.preflight(drm_root=tmp_path, proc_root=fake_proc(tmp_path, {}),
                              rule_path=udev_rule(tmp_path), lease_file=tmp_path / "lease",
                              expected_device_id="0x1234")
    assert not report.passed and [g.id for g in report.failed] == ["E1"]


def test_preflight_changes_nothing_on_the_device(tmp_path):
    dev_dir = _ready_machine(tmp_path)
    level_file = dev_dir / gpuclock.LEVEL_FILE
    before = level_file.read_text()
    gpuenv.preflight(drm_root=tmp_path, proc_root=fake_proc(tmp_path, {}),
                     rule_path=udev_rule(tmp_path), lease_file=tmp_path / "lease")
    assert level_file.read_text() == before


def test_report_lists_every_failure_not_just_the_first(tmp_path):
    dev_dir = fake_card(tmp_path, "card1", level=gpuclock.PINNED_LEVEL, with_hwmon=False)
    full_hwmon(dev_dir, temp_c=95.0)
    busy(dev_dir, "80")
    proc = fake_proc(tmp_path, {200: ("steam", ["/dev/dri/renderD128"])})
    report = gpuenv.preflight(drm_root=tmp_path, proc_root=proc,
                              rule_path=tmp_path / "absent.rules",
                              lease_file=tmp_path / "lease")
    failed = [g.id for g in report.failed]
    assert failed == ["E2", "E4", "E6", "E7", "E8"] or failed == ["E2", "E3", "E4", "E6",
                                                                  "E7", "E8"]
    assert all(g.remedy for g in report.failed)


def test_format_report_is_readable_and_names_the_remedies(tmp_path):
    _ready_machine(tmp_path)
    report = gpuenv.preflight(drm_root=tmp_path, proc_root=fake_proc(tmp_path, {}),
                              rule_path=tmp_path / "absent.rules",
                              lease_file=tmp_path / "lease")
    text = gpuenv.format_report(report)
    assert "NOT READY" in text and "E4" in text and gpuenv.GRANT_SCRIPT in text


# ---------------------------------------------------------------------------
# the pin-hold proof
# ---------------------------------------------------------------------------


def test_control_proof_requires_the_pin_to_hold_for_every_sample(tmp_path, monkeypatch):
    monkeypatch.setattr(gpuclock, "lease_path", lambda: tmp_path / "gpu.lock")
    dev_dir = fake_card(tmp_path, "card1", peak_active=True, with_hwmon=False)
    full_hwmon(dev_dir)
    dev = gpuclock.find_amd_device(tmp_path)
    session = FakeSession()
    result = gpuenv.prove_control(session, dev, dwell_s=0.0, samples=4, sleep=lambda s: None)
    assert result["held"] and result["samples_at_peak"] == 4
    assert all(s["at_peak"] for s in result["dwell"])
    assert (dev_dir / gpuclock.LEVEL_FILE).read_text().strip() == gpuclock.AUTO_LEVEL
    names = [s[0] for s in session.steps]
    assert names == ["gpuclock_pin", "gpuclock_restore", "gpuenv_control_proof"]
    assert session.steps[-1][1] == 0


def test_a_clock_that_wanders_off_peak_fails_the_proof(tmp_path, monkeypatch):
    monkeypatch.setattr(gpuclock, "lease_path", lambda: tmp_path / "gpu.lock")
    dev_dir = fake_card(tmp_path, "card1", peak_active=True, with_hwmon=False)
    full_hwmon(dev_dir)
    dev = gpuclock.find_amd_device(tmp_path)
    session = FakeSession()
    sclk = dev_dir / gpuclock.SCLK_FILE

    def drop(_seconds):
        # The pin was accepted, then the device slid back to the lowest state --
        # exactly the failure a one-shot verify_pinned cannot see.
        sclk.write_text("S: 40Mhz *\n1: 500Mhz\n2: 2213Mhz\n")

    result = gpuenv.prove_control(session, dev, dwell_s=1.0, samples=4, sleep=drop)
    assert not result["held"] and result["samples_at_peak"] == 1
    assert (dev_dir / gpuclock.LEVEL_FILE).read_text().strip() == gpuclock.AUTO_LEVEL
    assert session.steps[-1][1] == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write read-only files")
def test_control_proof_propagates_the_unmet_grant_and_leaves_auto(tmp_path):
    dev_dir = fake_card(tmp_path, "card1", peak_active=True, with_hwmon=False)
    full_hwmon(dev_dir)
    (dev_dir / gpuclock.LEVEL_FILE).chmod(0o444)
    dev = gpuclock.find_amd_device(tmp_path)
    with pytest.raises(gpuclock.GpuClockError, match="Gate 4"):
        gpuenv.prove_control(FakeSession(), dev, dwell_s=0.0, samples=2, sleep=lambda s: None)
    assert (dev_dir / gpuclock.LEVEL_FILE).read_text().strip() == gpuclock.AUTO_LEVEL
