"""Build and one recorded dispatch for the mechanisms ladders (exploratory only).

Copied from fp32_vopd/run.py on 2026-10-25 and cut down: this folder has no
frozen confirmatory path, so the pinned-clock timing, qualification summaries
and calibration gates stay with fp32_vopd. What is kept is what makes one number
trustworthy: a source-addressed runner build checked on every call, shaders built
per ladder value into source-addressed directories, every dispatch recorded with
the driver files' hashes, the runner's exact-output oracle and this folder's
independent Python oracle on the same bytes, the negative controls, and a GPU
reset scan around each dispatch.

Artifacts live under data/microbench/mechanisms/.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from contextlib import contextmanager, nullcontext
from pathlib import Path

from core import config, gpuclock, gpuguard, paths, provenance, util
from core.errors import TccError
from core.session import Session

from . import oracle

HERE = Path(__file__).resolve().parent
SPECIMEN = "mechanisms"
BUILD_SOURCES = ("src/microbench/mechanisms/runner.cpp",
                 "lib/Fossilize/cli/volk/volk.c",
                 "lib/Fossilize/cli/volk/volk.h")
ORCHESTRATION_SOURCES = ("src/microbench/mechanisms/run.py",
                         "src/microbench/mechanisms/explore.py",
                         "src/microbench/mechanisms/ladders.json",
                         "src/microbench/mechanisms/oracle.py",
                         "src/microbench/mechanisms/analyze.py",
                         "src/core/config.py",
                         "src/core/provenance.py",
                         "src/core/gpuguard.py",
                         "src/core/gputelemetry.py")
RUNNER_BINARY = "tcc-mechanisms"
CONTROLS = ("normal", "zero-work", "partial-write", "corrupt-output")
_EXPLORE_ACTIVE = False


class MechanismsError(TccError):
    """mechanisms build, dispatch or ladder failures."""


def _hashes(names: tuple[str, ...]) -> dict[str, str]:
    root = paths.repo_root()
    return {name: provenance.sha256_file(root / name) for name in names}


def source_identity() -> dict[str, str]:
    return _hashes(BUILD_SOURCES)


def orchestration_identity() -> dict[str, str]:
    return _hashes(ORCHESTRATION_SOURCES)


def artifacts_root() -> Path:
    return paths.data_dir() / "microbench" / SPECIMEN


def build_directory() -> Path:
    digest = hashlib.sha256(json.dumps(source_identity(), sort_keys=True).encode()).hexdigest()
    return artifacts_root() / "build" / digest[:20]


def run_directory(label: str) -> Path:
    if not label or "/" in label or label.startswith("."):
        raise MechanismsError(f"invalid run label {label!r}")
    return artifacts_root() / "runs" / label


def build(session: Session) -> dict:
    """Compile this folder's runner (warnings are errors) and run its self-test."""
    directory = build_directory()
    if (directory / "build.json").is_file():
        return json.loads((directory / "build.json").read_text(encoding="utf-8"))
    if directory.exists():
        raise MechanismsError(f"partial build directory {directory}; inspect it before reuse")
    gxx = shutil.which("g++")
    if not gxx:
        raise MechanismsError("g++ not found")
    root = paths.repo_root()
    volk = root / "lib/Fossilize/cli/volk"
    directory.mkdir(parents=True)
    commands = [[gxx, "--version"],
                [gxx, "-O2", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-Wno-missing-field-initializers",
                 "-DVK_NO_PROTOTYPES", "-I", str(volk), str(root / BUILD_SOURCES[0]), str(volk / "volk.c"),
                 "-ldl", "-lpthread", "-o", str(directory / RUNNER_BINARY)],
                [str(directory / RUNNER_BINARY), "--self-test"]]
    for i, argv in enumerate(commands):
        if provenance.run_recorded(session, f"mechanisms_build_{directory.name}_{i}", argv, timeout=300).returncode:
            raise MechanismsError(f"mechanisms build step {i} failed ({argv[0]}); see the session logs")
    manifest = {"specimen": SPECIMEN, "sources": source_identity(),
                "artifacts": {RUNNER_BINARY: provenance.sha256_file(directory / RUNNER_BINARY)},
                "commands": [[str(a) for a in argv] for argv in commands]}
    util.write_json(directory / "build.json", manifest)
    session.record_artifact(directory / "build.json", kind="mechanisms_build", producer="microbench.mechanisms.run")
    return manifest


def binary_path() -> Path:
    directory = build_directory()
    manifest_path = directory / "build.json"
    if not manifest_path.is_file():
        raise MechanismsError("no mechanisms runner build for the current sources")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("sources") != source_identity():
        raise MechanismsError("mechanisms build source identity changed")
    for name, digest in manifest["artifacts"].items():
        if provenance.sha256_file(directory / name) != digest:
            raise MechanismsError(f"mechanisms build artifact changed on disk: {name}")
    return directory / RUNNER_BINARY


def variant_spv(session: Session, kernel: str, defines: dict[str, int], target_env: str | None = None) -> Path:
    """Build or reuse a shader only for the same source, toolchain and target."""
    source = HERE / kernel
    digest = provenance.sha256_file(source)
    tool_paths = {name: shutil.which(name) for name in ("glslangValidator", "spirv-val")}
    if any(path is None for path in tool_paths.values()):
        raise MechanismsError("glslangValidator and spirv-val are required to build shaders")
    tools = {name: {"path": str(Path(path).resolve()), "sha256": provenance.sha256_file(Path(path).resolve())}
             for name, path in tool_paths.items()}
    identity = {"source_sha256": digest, "defines": defines, "target_env": target_env, "tools": tools}
    build_digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    directory = artifacts_root() / "spv" / f"{source.stem}-{build_digest}"
    stem = "_".join(f"{k.lower()}{v}" for k, v in sorted(defines.items())) or "base"
    spv, record = directory / f"{stem}.spv", directory / f"{stem}.json"
    if spv.is_file() and record.is_file():
        cached = json.loads(record.read_text(encoding="utf-8"))
        if cached.get("identity") != identity or cached.get("spv_sha256") != provenance.sha256_file(spv):
            raise MechanismsError(f"shader identity or artifact changed on disk: {spv}")
        return spv
    if spv.exists() or record.exists():
        raise MechanismsError(f"partial shader build in {directory}; inspect it before reuse")
    directory.mkdir(parents=True, exist_ok=True)
    env_args = ["--target-env", target_env] if target_env else []
    argvs = ([tools["glslangValidator"]["path"], "-V", *env_args, *(f"-D{k}={v}" for k, v in sorted(defines.items())),
              str(source), "-o", str(spv)],
             [tools["spirv-val"]["path"], *env_args, str(spv)])
    for i, argv in enumerate(argvs):
        if provenance.run_recorded(session, f"mechanisms_{source.stem}_{build_digest[:16]}_{i}", argv, timeout=120).returncode:
            raise MechanismsError(f"building {kernel} {defines} failed at {argv[0]}; see the session logs")
    util.write_json(record, {"source": str(source), "identity": identity,
                             "spv_sha256": provenance.sha256_file(spv)})
    return spv


_HASHES: dict[tuple, str] = {}


def _sha256_stat_cached(path: Path) -> str:
    """sha256 of a file, cached per process on (path, inode, size, mtime): the 123 MB
    driver library cost 65 ms per dispatch, inside quiet steps."""
    st = path.stat()
    key = (str(path.resolve()), st.st_ino, st.st_size, st.st_mtime_ns)
    if key not in _HASHES:
        _HASHES[key] = provenance.sha256_file(path)
    return _HASHES[key]


def _driver_identity(env: dict[str, str]) -> dict[str, str]:
    files: dict[str, str] = {}
    for entry in filter(None, env.get("VK_ICD_FILENAMES", "").split(":")):
        icd = Path(entry)
        if not icd.is_file():
            raise MechanismsError(f"profile names a missing ICD: {icd}")
        files[str(icd)] = provenance.sha256_file(icd)
        library = Path(json.loads(icd.read_text(encoding="utf-8"))["ICD"]["library_path"])
        if not library.is_absolute():
            library = icd.parent / library
        files[str(library)] = _sha256_stat_cached(library)
    if not files:
        raise MechanismsError("mechanisms requires an explicitly identifiable ICD")
    return files


@contextmanager
def exploratory_timing():
    """Timed dispatches without a clock pin, under the device lease; callers label them exploratory."""
    global _EXPLORE_ACTIVE
    with gpuclock.lease():
        _EXPLORE_ACTIVE = True
        try:
            yield
        finally:
            _EXPLORE_ACTIVE = False


def _validate_clock_abi(spv: Path, clock: bool | int) -> None:
    """Refuse a known extended shader bound to the legacy-sized stamp buffer."""
    metadata_path = spv.with_suffix('.json')
    if not metadata_path.is_file():
        if clock == 2:
            raise MechanismsError('extended stamp mode needs a source-identified variant manifest')
        return
    try:
        manifest = json.loads(metadata_path.read_text(encoding='utf-8'))
        identity = manifest['identity']
        defines = identity['defines']
        if not isinstance(defines, dict):
            raise ValueError('defines are not an object')
        is_clock8 = (defines.get('CLOCK') == 8 and
                     Path(manifest.get('source', '')).name == 'kernel_fma_multiplicand.comp')
        if is_clock8 or clock == 2:
            if (not is_clock8 or clock != 2 or
                    identity.get('source_sha256') != provenance.sha256_file(HERE / 'kernel_fma_multiplicand.comp') or
                    manifest['spv_sha256'] != provenance.sha256_file(spv)):
                raise MechanismsError('extended shader and 64-byte stamp mode must match the variant manifest')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise MechanismsError(f'invalid shader variant manifest {metadata_path}: {exc}') from exc


def dispatch(session: Session, profile_name: str, label: str, spv: Path, count: int, iterations: int,
             mode: str = "validate", control: str = "normal", warmup: int = 1, repetitions: int = 2,
             batch: int = 1, memory: str = "host", probe_bytes: int = 0, required_subgroup: int = 0,
             heap: int = 0, probe_pattern: str = "zero", output_oracle: str = "float", clock: bool | int = False,
             full_subgroups: bool = False, preroll: int = 0) -> dict:
    """One recorded runner invocation into its own immutable run directory, checked by both oracles.
    `required_subgroup` (32/64) pins the compute stage's subgroup size through
    VK_EXT_subgroup_size_control; the executable's reported size must then match. `heap` binds the
    probe as an array of that many descriptors (MB-025's descriptor-heap index). `preroll` untimed
    dispatches precede each timed batch in its command buffer; their own time is `preroll_ns`."""
    oracle.validate_case(count, iterations)
    if type(clock) not in (bool, int) or clock not in (0, 1, 2):
        raise MechanismsError("clock must be 0, 1 (32-byte rows), or 2 (64-byte rows)")
    _validate_clock_abi(spv, clock)
    if (clock or full_subgroups) and (count % oracle.LOCAL_SIZE or required_subgroup not in (32, 64)):
        raise MechanismsError("full subgroups require an explicit subgroup size and full workgroups")
    if mode not in ("compile", "validate", "time"):
        raise MechanismsError(f"unknown mode {mode!r}")
    if control not in CONTROLS or (control != "normal" and mode != "validate"):
        raise MechanismsError(f"control {control!r} needs validate mode")
    if mode == "time" and not _EXPLORE_ACTIVE:
        raise MechanismsError("timing requires the exploratory telemetry entry point")
    if not 0 <= preroll <= 4096 or (preroll and (mode != "time" or control != "normal" or clock)):
        raise MechanismsError("preroll needs time mode, the normal control and no clock stamps (0..4096)")
    if memory not in ("host", "vram") or not 1 <= batch <= 4096:
        raise MechanismsError("memory must be host|vram and batch 1..4096")
    impulse = re.fullmatch(r"impulse:(0|[1-9][0-9]*)", probe_pattern)
    if (probe_pattern not in ("zero", "index", "lcg") and not impulse) or (probe_pattern != "zero" and not probe_bytes):
        raise MechanismsError("invalid or unbound probe pattern")
    if impulse and (mode == "time" or int(impulse.group(1)) >= probe_bytes // 16):
        raise MechanismsError("impulse probe is untimed and its element must be in bounds")
    if output_oracle not in ("float", "u32-serial", "u32-independent"):
        raise MechanismsError("unknown output oracle")
    if output_oracle != "float" and iterations % 4:
        raise MechanismsError("integer oracle needs iterations divisible by four")
    directory = run_directory(label)
    if directory.exists():
        raise MechanismsError(f"refusing to reuse an existing run directory: {directory}")
    binary = binary_path()
    directory.mkdir(parents=True)
    out_json = directory / "result.json"
    profile = config.load_profile_config(profile_name)
    session.use_profile(profile_name)
    env = config.profile_env(profile, session.root, force_nocache=True)
    identity = {"specimen": SPECIMEN, "sources": source_identity(), "orchestration": orchestration_identity(),
                "binary_sha256": provenance.sha256_file(binary), "spv": str(spv),
                "spv_sha256": provenance.sha256_file(spv), "driver_files": _driver_identity(env)}
    argv = [str(binary), "--spv", str(spv), "--out", str(out_json), "--mode", mode, "--control", control,
            "--count", str(count), "--iterations", str(iterations), "--warmup", str(warmup),
            "--repetitions", str(repetitions)]
    if batch != 1:
        argv += ["--batch", str(batch)]
    if preroll:
        argv += ["--preroll", str(preroll)]
    if memory != "host":
        argv += ["--memory", memory]
    if probe_bytes:
        argv += ["--probe-bytes", str(probe_bytes)]
        if probe_pattern != "zero":
            argv += ["--probe-pattern", probe_pattern]
    if output_oracle != "float":
        argv += ["--oracle", output_oracle]
    if required_subgroup:
        argv += ["--subgroup-size", str(required_subgroup)]
    if clock:
        argv += ["--clock", str(int(clock))]
    if full_subgroups:
        argv += ["--full-subgroups", "1"]
    if heap:
        argv += ["--heap", str(heap)]
    context = nullcontext() if gpuclock.lease_held() else gpuclock.lease()
    with context:
        mark = gpuguard.dmesg_mark()
        result = provenance.run_recorded(session, f"mechanisms_{label}", argv, env=env, timeout=120)
        reset, excerpt = gpuguard.scan_for_reset(mark)
    for artifact in sorted(p for p in directory.iterdir() if p.is_file()):
        session.record_artifact(artifact, kind="mechanisms_raw", producer=RUNNER_BINARY)
    try:
        data = json.loads(out_json.read_text(encoding="utf-8")) if out_json.is_file() else {}
    except (ValueError, OSError):
        data = {}
    record_path = directory / "record.json"
    util.write_json(record_path, {"profile": profile_name, "label": label, "mode": mode,
                                  "control": control, "count": count, "iterations": iterations,
                                  "identity": identity, "returncode": result.returncode,
                                  "gpu_reset": reset, "reset_excerpt": excerpt, "raw": data})
    session.record_artifact(record_path, kind="mechanisms_raw", producer=RUNNER_BINARY)
    if reset or result.returncode not in (0, 3) or not data:
        raise MechanismsError(f"mechanisms dispatch failed (rc={result.returncode}, reset={reset}); "
                              f"evidence retained in {directory}")
    wanted = {"specimen": SPECIMEN, "mode": mode, "control": control, "count": count, "iterations": iterations,
              "local_size": oracle.LOCAL_SIZE, "workgroups": oracle.workgroups(count), "oracle_mode": output_oracle}
    if clock or full_subgroups:
        wanted["full_subgroups"] = True
    if clock == 2:
        wanted["stamp_stride_bytes"] = 64
    if probe_bytes:
        wanted["probe_pattern"] = probe_pattern
    if preroll:
        wanted["preroll"] = preroll
    differing = {k: (data.get(k), v) for k, v in wanted.items() if data.get(k) != v}
    if differing:
        raise MechanismsError(f"runner result does not match the requested run: {differing}")
    if mode == "compile":
        if result.returncode or data.get("status") != "compiled":
            raise MechanismsError("compile-only result is invalid")
    else:
        _check_oracles(data, directory, out_json, count, iterations, warmup, repetitions, control,
                       result.returncode, output_oracle)
    if required_subgroup and data.get("subgroup_size") != required_subgroup:
        raise MechanismsError(f"required subgroup size {required_subgroup}, executable reports {data.get('subgroup_size')}")
    if not required_subgroup and profile_name.startswith("stock-wave32") and data.get("subgroup_size") != 32:
        raise MechanismsError(f"{profile_name} requested wave32 but the executable reports {data.get('subgroup_size')}")
    data.update({"profile": profile_name, "label": label, "identity": identity, "run_directory": str(directory)})
    return data


def _check_oracles(data: dict, directory: Path, out_json: Path, count: int, iterations: int, warmup: int,
                   repetitions: int, control: str, returncode: int, output_oracle: str = "float") -> None:
    readback = Path(str(out_json) + ".output.bin")
    if not readback.is_file():
        raise MechanismsError(f"runner produced no readback in {directory}")
    raw = readback.read_bytes()
    wrong = (oracle.mismatches(raw, count, iterations) if output_oracle == "float" else
             oracle.integer_chain_mismatches(raw, count, iterations, output_oracle == "u32-serial"))
    if control != "normal":
        if returncode != 3 or data.get("oracle_passed") is not False or not wrong:
            raise MechanismsError(f"negative control {control!r} escaped an oracle")
        return
    if (returncode or data.get("oracle_passed") is not True
            or data.get("readbacks_checked") != warmup + repetitions
            or data.get("mismatched_invocations") != [0] * (warmup + repetitions)):
        raise MechanismsError("exact output validation failed or did not cover every dispatch")
    if wrong:
        raise MechanismsError(f"the Python oracle rejected {len(wrong)} invocations the runner accepted")
