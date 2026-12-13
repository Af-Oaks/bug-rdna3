"""Drive backup: bundles stay small and incremental, big files and stale bundles are handled,
the GPU lease is detected without being taken, and the rclone filter keeps rebuildables out."""
import json
import os
import shutil
import subprocess

import pytest

from experiment import drive_backup as db


def _write(path, size=10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "CHUNK_FILES", 4)
    monkeypatch.setattr(db, "UNIT_MAX_FILES", 6)
    monkeypatch.setattr(db, "BIG_FILE", 1000)
    monkeypatch.setattr(db, "FREE_MARGIN", 0)
    r = tmp_path / "repo"
    for i in range(3):                                   # three tiny runs: grouped
        _write(r / f"data/runs/2026110{i}-run/out.json")
    for i in range(5):                                   # one run at the chunk size: own unit
        _write(r / f"data/runs/20261109-big/f{i}.txt")
    _write(r / "data/foz/game.foz", 5000)                # big: mirrored as itself
    _write(r / "data/top.json")                          # a root's own file
    _write(r / "data/runs/__pycache__/x.pyc")            # never backed up
    return r


def _units(repo):
    tree, big = db.scan(repo, "data")
    return {u.name: u for u in db.plan(tree, "data")}, big


def test_plan_covers_every_small_file_once_and_keeps_big_files_loose(repo):
    units, big = _units(repo)
    members = sorted(m[0] for u in units.values() for m in u.members)
    assert big == ["data/foz/game.foz"]
    assert members == sorted(["data/top.json"] + [f"data/runs/2026110{i}-run/out.json" for i in range(3)]
                             + [f"data/runs/20261109-big/f{i}.txt" for i in range(5)])
    assert "data/_files_top.json.tar.zst" in units
    assert "data/runs/20261109-big.tar.zst" in units                  # big child: its own bundle
    assert all(n.startswith("data/runs/_group_") for n in units
               if any("-run/" in m[0] for m in units[n].members))


def test_large_directory_is_split_and_groups_respect_the_cap(repo):
    for i in range(30):
        _write(repo / f"data/runs/2026111{i:02d}-run/out.json")
    units, _ = _units(repo)
    assert "data/runs.tar.zst" not in units
    assert all(len(u.members) <= 2 * db.CHUNK_FILES for u in units.values())
    assert sum(len(u.members) for u in units.values()) == 39


def test_inserting_a_run_mid_list_rebuilds_only_its_own_group(repo):
    for i in range(40):
        _write(repo / f"data/runs/r{i:03d}/out.json")
    before = {u.name: u.fingerprint for u in _units(repo)[0].values()}
    _write(repo / "data/runs/r020a/out.json")                         # sorts into the middle
    after = {u.name: u.fingerprint for u in _units(repo)[0].values()}
    changed = {n for n in before.keys() | after.keys() if before.get(n) != after.get(n)}
    # its group, plus capped pieces up to the next content-defined cut — never the whole tail
    assert 1 <= len(changed) <= 3 < len(after), (changed, len(after))


@pytest.mark.skipif(not (shutil.which("tar") and shutil.which("zstd")), reason="needs tar and zstd")
def test_stage_rebuilds_only_changed_units_and_drops_stale(repo, tmp_path):
    staging, lease = tmp_path / "staging", tmp_path / "no.lock"

    def run():
        tree, _ = db.scan(repo, "data")
        return db.stage(repo, staging, db.plan(tree, "data"), lease)

    first = run()
    assert first == len(_units(repo)[0])
    assert run() == 0                                                 # nothing changed
    _write(repo / "data/runs/20261109-big/f0.txt", 11)
    assert run() == 1                                                 # only that unit
    shutil.rmtree(repo / "data/runs/20261109-big")
    run()
    assert not (staging / "bundles/data/runs/20261109-big.tar.zst").exists()
    index = json.loads((staging / "bundles/_index.json").read_text())
    assert set(index) == set(_units(repo)[0])
    on_disk = {p.relative_to(staging / "bundles").as_posix() for p in (staging / "bundles").rglob("*.tar.zst")}
    assert on_disk == set(index)
    out = tmp_path / "out"
    out.mkdir()
    for name in index:
        subprocess.run(f"zstd -dc '{staging}/bundles/{name}' | tar -C '{out}' -xf -", shell=True, check=True)
    assert (out / "data/runs/20261102-run/out.json").read_bytes() == b"x" * 10
    assert (out / "data/top.json").exists()


def test_stage_refuses_when_staging_would_drop_below_margin(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "FREE_MARGIN", 1 << 60)
    tree, _ = db.scan(repo, "data")
    with pytest.raises(RuntimeError, match="must stay free"):
        db.stage(repo, tmp_path / "s", db.plan(tree, "data"), tmp_path / "no.lock")


def test_lease_busy_reads_proc_locks_without_locking(tmp_path):
    lease = tmp_path / "research-campaign.gpu.lock"
    assert not db.lease_busy(lease)                                   # no file: free
    lease.touch()
    st = lease.stat()
    key = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}"
    held = f"1: FLOCK  ADVISORY  WRITE 4242 {key} 0 EOF\n2: POSIX  ADVISORY  WRITE 1 00:01:2 0 EOF\n"
    assert db.lease_busy(lease, held)
    assert not db.lease_busy(lease, "1: FLOCK  ADVISORY  WRITE 4242 00:01:999999 0 EOF\n")


def test_tree_filter_excludes_rebuildables_and_admits_escaped_big_files():
    lines = db.tree_filter(["data/foz/a[1].foz"]).splitlines()
    assert lines.index("+ /data/foz/a\\[1\\].foz") < lines.index("- /data/**")
    for rule in ("- /.git/**", "- /.venv/**", "- /build/**", "- __pycache__/**", "- /lib/**"):
        assert rule in lines
    assert lines[-1] == "+ **"


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_unreadable_file_is_skipped_not_fatal_to_its_bundle(repo):
    secret = repo / "data/runs/20261100-run/session.json"
    _write(secret)
    secret.chmod(0)
    units, _ = _units(repo)
    members = {m[0] for u in units.values() for m in u.members}
    assert "data/runs/20261100-run/session.json" not in members
    assert "data/runs/20261100-run/out.json" in members
