"""Back up the whole project folder to Google Drive with rclone.

Drive cannot take ``data/`` file by file (1.8 million small files at a few creations per
second), so small files under the *bundled roots* are packed into ``.tar.zst`` bundles
staged on another drive, while any file of ``BIG_FILE`` bytes or more (``.foz``, ``.rgp``,
``.gfxr``, packs) is mirrored as itself. Everything outside the bundled roots is mirrored
as itself too, except rebuildable trees (``.venv``, ``build``, caches); the git history
goes up as one ``git bundle``.

Remote layout under ``REMOTE`` (default ``google:TCC_bug_amd``):

* ``tree/``      mirror of the repository: loose files plus every big file of the roots
* ``bundles/``   one ``.tar.zst`` per unit, paths mirroring the repository, ``_index.json``
* ``git/``       ``TCC_bug_amd.bundle`` (``git clone`` it)
* ``archive/``   mirror of the lifecycle archive drive (``[paths] archive_dir``)
* ``_replaced/<stamp>/``  whatever a sync replaced or deleted; pruned after ``KEEP_DAYS``

Guarantees: a sync never destroys a remote file, it moves it to ``_replaced/``; a bundle
is rebuilt only when the (path, size, mtime) fingerprint of its members changed; nothing
runs, and a running upload stops, while the GPU device lease is held (checked through
``/proc/locks``, so the lease itself is never taken); one instance at a time, and a
trigger that arrives during a run makes that run repeat once.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from core import paths

REMOTE = "google:TCC_bug_amd"
STAGING = Path("/mnt/SataSSD/tcc-drive-staging")
ARCHIVE = Path("/mnt/SataSSD/tcc-archive")
BUNDLED_ROOTS = ("data", "lib")
BIG_FILE = 32 << 20          # mirrored as itself, never bundled
UNIT_MAX_FILES = 20_000      # a directory within both limits is one bundle
UNIT_MAX_BYTES = 2 << 30     # (files, uncompressed bytes)
CHUNK_FILES = 5_000          # small sibling directories are grouped up to this
CHUNK_BYTES = 1 << 30
SKIP_DIRS = frozenset({"__pycache__", ".pytest_cache", ".ruff_cache"})
TREE_EXCLUDES = ("/.git/**", "/.venv/**", "/build/**", "/tools/**",
                 "__pycache__/**", ".pytest_cache/**", ".ruff_cache/**", "*.pyc")
FREE_MARGIN = 20 << 30       # project rule: keep 20 GB free on a data disk
KEEP_DAYS = 30
LEASE_BUSY = 75              # same code other agents get from `flock -n` on the lease
log = logging.getLogger("drive_backup")


@dataclass
class Node:
    files: list[tuple[str, int, int]] = field(default_factory=list)  # (relpath, size, mtime_ns)
    children: dict[str, Node] = field(default_factory=dict)
    count: int = 0
    nbytes: int = 0


@dataclass
class Unit:
    name: str                                # bundle path relative to the bundle tree
    members: list[tuple[str, int, int]]

    @property
    def fingerprint(self) -> str:
        h = hashlib.sha256()
        for rel, size, mtime in sorted(self.members):
            h.update(f"{rel}\t{size}\t{mtime}\n".encode())
        return h.hexdigest()

    @property
    def nbytes(self) -> int:
        return sum(m[1] for m in self.members)


def scan(repo: Path, root: str) -> tuple[Node, list[str]]:
    """Walk one bundled root: small files into a tree, big files into a loose list."""
    top, big = Node(), []
    stack = [(repo / root, top)]
    while stack:
        path, node = stack.pop()
        try:
            entries = list(os.scandir(path))
        except OSError as exc:
            log.warning("unreadable, skipped: %s (%s)", path, exc)
            continue
        for e in entries:
            if e.is_dir(follow_symlinks=False):
                if e.name not in SKIP_DIRS:
                    child = node.children.setdefault(e.name, Node())
                    stack.append((Path(e.path), child))
                continue
            if e.name.endswith(".pyc"):
                continue
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            rel = os.path.relpath(e.path, repo)
            if e.is_file(follow_symlinks=False) and not os.access(e.path, os.R_OK):
                # e.g. root-owned 0600 files from a root-run step: one must not sink its bundle
                log.warning("unreadable, not backed up (fix ownership): %s", rel)
                continue
            if st.st_size >= BIG_FILE and e.is_file(follow_symlinks=False):
                big.append(rel)
            else:
                node.files.append((rel, st.st_size, st.st_mtime_ns))
    _total(top)
    return top, sorted(big)


def _total(node: Node) -> None:
    node.count = len(node.files)
    node.nbytes = sum(f[1] for f in node.files)
    for child in node.children.values():
        _total(child)
        node.count += child.count
        node.nbytes += child.nbytes


def _members(node: Node) -> list[tuple[str, int, int]]:
    out = list(node.files)
    for child in node.children.values():
        out.extend(_members(child))
    return out


def _cut(name: str, child: Node) -> bool:
    """Content-defined group boundary: depends only on this child, never on its neighbours.

    The probability is the child's share of a chunk, so groups average ``CHUNK_FILES``
    files / ``CHUNK_BYTES`` bytes, and inserting or changing one run directory (names are
    labels, not timestamps, so new ones land mid-list) rebuilds only its own group.
    """
    share = max(child.count / CHUNK_FILES, child.nbytes / CHUNK_BYTES)
    return int(hashlib.sha1(name.encode()).hexdigest()[:15], 16) < share * 16**15


def plan(node: Node, rel: str, is_root: bool = True) -> list[Unit]:
    """Split a tree into bundle units small enough to rebuild cheaply.

    A directory within the unit limits is one bundle (``<dir>.tar.zst``). A larger one is
    split: its own files go into ``_files_<first>`` chunks, a large child recurses, and
    small siblings share ``_group_<first>`` bundles cut at content-defined boundaries
    (``_cut``), capped at twice the chunk size.
    """
    if not node.count:
        return []
    if not is_root and node.count <= UNIT_MAX_FILES and node.nbytes <= UNIT_MAX_BYTES:
        return [Unit(f"{rel}.tar.zst", _members(node))]
    units: list[Unit] = []
    files = sorted(node.files)
    chunk: list[tuple[str, int, int]] = []
    for f in files:
        if chunk and (len(chunk) >= CHUNK_FILES or sum(c[1] for c in chunk) + f[1] > CHUNK_BYTES):
            units.append(Unit(f"{rel}/_files_{Path(chunk[0][0]).name}.tar.zst", chunk))
            chunk = []
        chunk.append(f)
    if chunk:
        units.append(Unit(f"{rel}/_files_{Path(chunk[0][0]).name}.tar.zst", chunk))
    group: list[str] = []
    gcount = gbytes = 0

    def flush() -> None:
        nonlocal group, gcount, gbytes
        if group:
            members = [m for name in group for m in _members(node.children[name])]
            units.append(Unit(f"{rel}/_group_{group[0]}.tar.zst", members))
        group, gcount, gbytes = [], 0, 0

    for name in sorted(node.children):
        child = node.children[name]
        if not child.count:
            continue
        if child.count >= CHUNK_FILES or child.nbytes >= CHUNK_BYTES:
            flush()
            units.extend(plan(child, f"{rel}/{name}", is_root=False))
            continue
        if group and (_cut(name, child) or gcount + child.count > 2 * CHUNK_FILES
                      or gbytes + child.nbytes > 2 * CHUNK_BYTES):
            flush()
        group.append(name)
        gcount += child.count
        gbytes += child.nbytes
    flush()
    return units


def glob_escape(rel: str) -> str:
    return "".join("\\" + c if c in "\\*?[]{}" else c for c in rel)


def tree_filter(big_files: list[str], roots: tuple[str, ...] = BUNDLED_ROOTS) -> str:
    """rclone filter for ``tree/``: loose files, big files of the roots, no rebuildables."""
    lines = [f"- {p}" for p in TREE_EXCLUDES]
    lines += [f"+ /{glob_escape(rel)}" for rel in big_files]
    lines += [f"- /{r}/**" for r in roots]
    lines.append("+ **")
    return "\n".join(lines) + "\n"


def lease_busy(lease: Path, proc_locks: str | None = None) -> bool:
    """True when any process holds an flock on the GPU lease file; takes no lock itself."""
    try:
        st = lease.stat()
    except FileNotFoundError:
        return False
    if proc_locks is None:
        try:
            proc_locks = Path("/proc/locks").read_text()
        except OSError:
            return False
    dev = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}"
    return any(" FLOCK " in f" {line} " and dev in line.split() for line in proc_locks.splitlines())


def build(repo: Path, unit: Unit, out: Path) -> bool:
    """tar | zstd one unit into ``out`` atomically. False if a member vanished."""
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    listing = part.with_suffix(".list")
    listing.write_bytes(b"\0".join(m[0].encode() for m in unit.members) + b"\0")
    tar = subprocess.Popen(["tar", "-C", str(repo), "--null", "--no-recursion", "-T", str(listing),
                            "-cf", "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    zst = subprocess.run(["zstd", "-q", "-T2", "-6", "-f", "-o", str(part)], stdin=tar.stdout,
                         stderr=subprocess.PIPE)
    tar.stdout.close()
    terr = tar.stderr.read().decode(errors="replace")
    trc = tar.wait()
    listing.unlink(missing_ok=True)
    # GNU tar: 1 = a file changed while read (the next fingerprint differs and rebuilds it).
    if trc > 1 or zst.returncode:
        part.unlink(missing_ok=True)
        log.warning("bundle %s failed (tar %s, zstd %s): %s", unit.name, trc, zst.returncode,
                    terr.strip()[-500:])
        return False
    os.replace(part, out)
    return True


def stage(repo: Path, staging: Path, units: list[Unit], lease: Path) -> int:
    """Rebuild changed bundles, drop stale ones, write ``_index.json``. Returns rebuilt count."""
    bundles = staging / "bundles"
    bundles.mkdir(parents=True, exist_ok=True)
    state_path = staging / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    todo = [u for u in units
            if state.get(u.name, {}).get("fingerprint") != u.fingerprint
            or not (bundles / u.name).exists()]
    need = sum(u.nbytes for u in todo)
    free = shutil.disk_usage(staging).free
    if free - need < FREE_MARGIN:
        raise RuntimeError(f"staging {staging}: {free >> 30} GiB free, bundles need up to "
                           f"{need >> 30} GiB and {FREE_MARGIN >> 30} GiB must stay free")
    log.info("bundles: %d planned, %d to rebuild (%.1f GiB raw)", len(units), len(todo), need / 2**30)
    built = 0
    for i, unit in enumerate(todo, 1):
        if lease_busy(lease):
            raise LeaseHeld()
        if build(repo, unit, bundles / unit.name):
            state[unit.name] = {"fingerprint": unit.fingerprint, "files": len(unit.members),
                                "bytes": unit.nbytes}
            built += 1
            if built % 50 == 0:
                state_path.write_text(json.dumps(state, indent=1, sort_keys=True))
                log.info("bundles: %d/%d rebuilt", i, len(todo))
    wanted = {u.name for u in units}
    for path in sorted(bundles.rglob("*.tar.zst")):
        rel = path.relative_to(bundles).as_posix()
        if rel not in wanted:
            path.unlink()
            state.pop(rel, None)
            log.info("bundle dropped (source gone or re-split): %s", rel)
    for d in sorted((p for p in bundles.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    state = {k: v for k, v in state.items() if k in wanted}
    state_path.write_text(json.dumps(state, indent=1, sort_keys=True))
    (bundles / "_index.json").write_text(json.dumps(state, indent=1, sort_keys=True))
    return built


class LeaseHeld(Exception):
    """The GPU lease appeared: stop and let the next trigger resume."""


def rclone(args: list[str], lease: Path, log_file: Path) -> None:
    cmd = ["ionice", "-c3", "nice", "-n", "19", "rclone", *args, "--log-file", str(log_file),
           "--log-level", "INFO", "--stats", "10m", "--stats-one-line", "--transfers", "4",
           "--checkers", "8", "--drive-chunk-size", "64M", "--skip-links", "--fast-list"]
    log.info("rclone %s", " ".join(args))
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
    while True:
        try:
            rc = proc.wait(timeout=15)
            break
        except subprocess.TimeoutExpired:
            if lease_busy(lease):
                proc.terminate()
                proc.wait()
                raise LeaseHeld() from None
    if rc:
        raise RuntimeError(f"rclone {args[0]} exited {rc}; see {log_file}")


def restore_notes(remote: str) -> str:
    return f"""# TCC_bug_amd backup — restore

Made by `src/experiment/drive_backup.py` (`scripts/drive_backup.py`).

1. Code and history: `rclone copy {remote}/git . && git clone TCC_bug_amd.bundle TCC_bug_amd`
2. Loose files (docs, configs, TCC LaTeX, big .foz/.rgp/.gfxr): `rclone copy {remote}/tree TCC_bug_amd`
3. Small-file data: for each bundle `rclone copy {remote}/bundles B && find B -name '*.tar.zst'
   -exec sh -c 'zstd -dc "$1" | tar -C TCC_bug_amd -xf -' _ {{}} \\;` (paths inside are repo-relative)
4. Lifecycle archive: `rclone copy {remote}/archive /mnt/SataSSD/tcc-archive`

`bundles/_index.json` lists each bundle's member count and bytes. Anything a sync
replaced or deleted is in `_replaced/<stamp>/` for {KEEP_DAYS} days.
Rebuildable trees are not backed up: `.venv` (uv sync), `build/` (Mesa/Fossilize builds).
"""


def git_bundle(repo: Path, staging: Path) -> bool:
    """Refresh ``git/TCC_bug_amd.bundle`` when any ref moved. True when rewritten."""
    refs = subprocess.run(["git", "-C", str(repo), "for-each-ref", "--format=%(objectname) %(refname)"],
                          capture_output=True, text=True, check=True).stdout
    stamp = staging / "git" / "refs.txt"
    out = staging / "git" / "TCC_bug_amd.bundle"
    if out.exists() and stamp.exists() and stamp.read_text() == refs:
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    subprocess.run(["git", "-C", str(repo), "bundle", "create", str(part), "--all"],
                   check=True, capture_output=True)
    os.replace(part, out)
    stamp.write_text(refs)
    return True


def sync_once(repo: Path, staging: Path, remote: str, dry_run: bool, upload: bool) -> None:
    lease = paths.repo_root() / "build" / "research-campaign.gpu.lock"
    if lease_busy(lease):
        raise LeaseHeld()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_file = staging / "logs" / f"backup-{stamp}.log"
    units: list[Unit] = []
    big: list[str] = []
    for root in BUNDLED_ROOTS:
        if (repo / root).is_dir():
            tree, loose = scan(repo, root)
            units += plan(tree, root)
            big += loose
    log.info("scan: %d bundle units (%d files), %d big files mirrored as themselves",
             len(units), sum(len(u.members) for u in units), len(big))
    if dry_run:
        for u in units:
            print(f"{len(u.members):8d} {u.nbytes / 2**20:10.1f} MiB  {u.name}")
        print(f"{len(units)} bundles, {len(big)} big loose files")
        return
    stage(repo, staging, units, lease)
    git_bundle(repo, staging)
    (staging / "RESTORE.md").write_text(restore_notes(remote))
    filt = staging / "tree.filter"
    filt.write_text(tree_filter(big))
    if not upload:
        return
    rep = f"{remote}/_replaced/{stamp}"
    rclone(["sync", str(repo), f"{remote}/tree", "--filter-from", str(filt),
            "--delete-excluded", "--backup-dir", f"{rep}/tree"], lease, log_file)
    rclone(["sync", str(staging / "bundles"), f"{remote}/bundles", "--backup-dir", f"{rep}/bundles"],
           lease, log_file)
    rclone(["sync", str(staging / "git"), f"{remote}/git", "--exclude", "*.part", "--exclude", "refs.txt",
            "--backup-dir", f"{rep}/git"], lease, log_file)
    if ARCHIVE.is_dir():
        rclone(["sync", str(ARCHIVE), f"{remote}/archive", "--backup-dir", f"{rep}/archive"],
               lease, log_file)
    rclone(["copyto", str(staging / "RESTORE.md"), f"{remote}/RESTORE.md"], lease, log_file)
    rclone(["delete", f"{remote}/_replaced", "--min-age", f"{KEEP_DAYS}d", "--rmdirs"], lease, log_file)
    log.info("backup complete -> %s", remote)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--remote", default=REMOTE)
    ap.add_argument("--staging", type=Path, default=STAGING)
    ap.add_argument("--dry-run", action="store_true", help="print the bundle plan; change nothing")
    ap.add_argument("--no-upload", action="store_true", help="stage bundles only")
    ap.add_argument("--trigger", default="manual", help="recorded in the log (post-commit, timer, …)")
    args = ap.parse_args(argv)
    repo = paths.repo_root()
    args.staging.mkdir(parents=True, exist_ok=True)
    (args.staging / "logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stderr),
                                  logging.FileHandler(args.staging / "logs" / "drive_backup.log")])
    pending = args.staging / ".pending"
    lock_fd = os.open(args.staging / ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        pending.touch()
        log.info("trigger %s: a backup is running; it will repeat once when done", args.trigger)
        return 0
    try:
        os.nice(10)
        for _ in range(3):
            pending.unlink(missing_ok=True)
            log.info("backup start (trigger %s)", args.trigger)
            sync_once(repo, args.staging, args.remote, args.dry_run, not args.no_upload)
            if args.dry_run or not pending.exists():
                break
        return 0
    except LeaseHeld:
        log.info("GPU lease held: backup stopped; the next trigger resumes it")
        pending.touch()
        return LEASE_BUSY
    except Exception:
        log.exception("backup failed")
        return 1
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
