"""Build and recorded compile/validate dispatches for corpus-pattern kernels.

Copied from the mechanisms runner on 2026-10-26. The source-addressed build,
driver hashes, two exact-output oracles, negative controls, reset scan and
session records are independently owned here. No timing mode is exposed until
an E7/pinned-clock/A-A owner is implemented and qualified for this folder.

Artifacts live under data/microbench/vopd_operands/.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from contextlib import contextmanager, nullcontext
from pathlib import Path

from core import config, gpuclock, gpuguard, paths, provenance, util
from core.errors import TccError
from core.session import Session

from . import oracle

HERE = Path(__file__).resolve().parent
SPECIMEN = "vopd_operands"
BUILD_SOURCES = ("src/microbench/vopd_operands/runner.cpp",
                 "lib/Fossilize/cli/volk/volk.c",
                 "lib/Fossilize/cli/volk/volk.h")
ORCHESTRATION_SOURCES = ("src/microbench/vopd_operands/run.py",
                         "src/microbench/vopd_operands/oracle.py",
                         "src/microbench/vopd_operands/audit.py",
                         "src/microbench/vopd_operands/generate.py",
                         "src/microbench/vopd_operands/qualify.py",
                         "src/microbench/vopd_operands/validate.py",
                         "src/microbench/vopd_operands/probe_bank.py",
                         "src/microbench/vopd_operands/scan_isa.py",
                         "src/microbench/vopd_operands/command.py",
                         "src/microbench/vopd_operands/explore.py",
                         "src/microbench/vopd_operands/cases.json",
                         "src/core/config.py",
                         "src/core/provenance.py",
                         "src/core/gpuguard.py")
RUNNER_BINARY = "tcc-vopd_operands"
CONTROLS = ("normal", "zero-work", "partial-write", "corrupt-output")


class VopdOperandsError(TccError):
    """vopd_operands build, dispatch or ladder failures."""


_EXPLORE_ACTIVE = False


@contextmanager
def exploratory_timing():
    """Timed dispatches without a clock pin, under the device lease (user direction
    2026-10-24). Callers label every result exploratory; explore.py owns the gates."""
    global _EXPLORE_ACTIVE
    with gpuclock.lease():
        _EXPLORE_ACTIVE = True
        try:
            yield
        finally:
            _EXPLORE_ACTIVE = False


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
        raise VopdOperandsError(f"invalid run label {label!r}")
    return artifacts_root() / "runs" / label


def build(session: Session) -> dict:
    """Compile this folder's runner (warnings are errors) and run its self-test."""
    directory = build_directory()
    if (directory / "build.json").is_file():
        return json.loads((directory / "build.json").read_text(encoding="utf-8"))
    if directory.exists():
        raise VopdOperandsError(f"partial build directory {directory}; inspect it before reuse")
    gxx = shutil.which("g++")
    if not gxx:
        raise VopdOperandsError("g++ not found")
    root = paths.repo_root()
    volk = root / "lib/Fossilize/cli/volk"
    directory.mkdir(parents=True)
    commands = [[gxx, "--version"],
                [gxx, "-O2", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-Wno-missing-field-initializers",
                 "-DVK_NO_PROTOTYPES", "-I", str(volk), str(root / BUILD_SOURCES[0]), str(volk / "volk.c"),
                 "-ldl", "-lpthread", "-o", str(directory / RUNNER_BINARY)],
                [str(directory / RUNNER_BINARY), "--self-test"]]
    for i, argv in enumerate(commands):
        if provenance.run_recorded(session, f"vopd_operands_build_{directory.name}_{i}", argv, timeout=300).returncode:
            raise VopdOperandsError(f"vopd_operands build step {i} failed ({argv[0]}); see the session logs")
    manifest = {"specimen": SPECIMEN, "sources": source_identity(),
                "artifacts": {RUNNER_BINARY: provenance.sha256_file(directory / RUNNER_BINARY)},
                "commands": [[str(a) for a in argv] for argv in commands]}
    util.write_json(directory / "build.json", manifest)
    session.record_artifact(directory / "build.json", kind="vopd_operands_build", producer="microbench.vopd_operands.run")
    return manifest


def binary_path() -> Path:
    directory = build_directory()
    manifest_path = directory / "build.json"
    if not manifest_path.is_file():
        raise VopdOperandsError("no vopd_operands runner build for the current sources")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("sources") != source_identity():
        raise VopdOperandsError("vopd_operands build source identity changed")
    for name, digest in manifest["artifacts"].items():
        if provenance.sha256_file(directory / name) != digest:
            raise VopdOperandsError(f"vopd_operands build artifact changed on disk: {name}")
    return directory / RUNNER_BINARY


def variant_spv(session: Session, kernel: str | Path, defines: dict[str, int], target_env: str | None = None) -> Path:
    """Build or reuse a shader only for the same source, toolchain and target."""
    source = Path(kernel)
    if not source.is_absolute() and not source.is_file():
        source = HERE / source
    if not source.is_file():
        raise VopdOperandsError(f"missing generated kernel: {source}")
    digest = provenance.sha256_file(source)
    tool_paths = {name: shutil.which(name) for name in ("glslangValidator", "spirv-val")}
    if any(path is None for path in tool_paths.values()):
        raise VopdOperandsError("glslangValidator and spirv-val are required to build shaders")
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
            raise VopdOperandsError(f"shader identity or artifact changed on disk: {spv}")
        return spv
    if spv.exists() or record.exists():
        raise VopdOperandsError(f"partial shader build in {directory}; inspect it before reuse")
    directory.mkdir(parents=True, exist_ok=True)
    env_args = ["--target-env", target_env] if target_env else []
    argvs = ([tools["glslangValidator"]["path"], "-V", *env_args, *(f"-D{k}={v}" for k, v in sorted(defines.items())),
              str(source), "-o", str(spv)],
             [tools["spirv-val"]["path"], *env_args, str(spv)])
    for i, argv in enumerate(argvs):
        if provenance.run_recorded(session, f"vopd_operands_{source.stem}_{build_digest[:16]}_{i}", argv, timeout=120).returncode:
            raise VopdOperandsError(f"building {kernel} {defines} failed at {argv[0]}; see the session logs")
    util.write_json(record, {"source": str(source), "identity": identity,
                             "spv_sha256": provenance.sha256_file(spv)})
    return spv


def _driver_identity(env: dict[str, str]) -> dict[str, str]:
    files: dict[str, str] = {}
    for entry in filter(None, env.get("VK_ICD_FILENAMES", "").split(":")):
        icd = Path(entry)
        if not icd.is_file():
            raise VopdOperandsError(f"profile names a missing ICD: {icd}")
        files[str(icd)] = provenance.sha256_file(icd)
        library = Path(json.loads(icd.read_text(encoding="utf-8"))["ICD"]["library_path"])
        if not library.is_absolute():
            library = icd.parent / library
        files[str(library)] = provenance.sha256_file(library)
    if not files:
        raise VopdOperandsError("vopd_operands requires an explicitly identifiable ICD")
    return files


def dispatch(session: Session, profile_name: str, label: str, spv: Path, count: int, iterations: int,
             mode: str = "validate", control: str = "normal", warmup: int = 1, repetitions: int = 2,
             batch: int = 1, memory: str = "host", probe_bytes: int = 0, required_subgroup: int = 0,
             expect_oracle_failure: bool = False) -> dict:
    """One recorded runner invocation into its own immutable run directory, checked by both oracles.
    `required_subgroup` (32/64) pins the compute stage's subgroup size through
    VK_EXT_subgroup_size_control; the executable's reported size must then match."""
    oracle.validate_case(count, iterations)
    if mode not in ("compile", "validate", "time"):
        raise VopdOperandsError(f"unknown mode {mode!r}")
    if mode == "time" and not _EXPLORE_ACTIVE:
        raise VopdOperandsError("timing requires the exploratory entry point (explore.py: E7 preflight, lease, A/A twin)")
    if control not in CONTROLS or (control != "normal" and mode != "validate"):
        raise VopdOperandsError(f"control {control!r} needs validate mode")
    if expect_oracle_failure and (mode != "validate" or control != "normal"):
        raise VopdOperandsError("expect_oracle_failure requires normal validate mode")
    if memory not in ("host", "vram") or not 1 <= batch <= 4096:
        raise VopdOperandsError("memory must be host|vram and batch 1..4096")
    directory = run_directory(label)
    if directory.exists():
        raise VopdOperandsError(f"refusing to reuse an existing run directory: {directory}")
    binary = binary_path()
    directory.mkdir(parents=True)
    out_json = directory / "result.json"
    profile = config.load_profile_config(profile_name)
    session.use_profile(profile_name)
    env = config.profile_env(profile, session.root, force_nocache=True)
    identity = {"specimen": SPECIMEN, "sources": source_identity(), "orchestration": orchestration_identity(),
                "binary_sha256": provenance.sha256_file(binary), "spv": str(spv),
                "spv_sha256": provenance.sha256_file(spv), "driver_files": _driver_identity(env),
                "profile_sha256": provenance.sha256_file(config.profiles_dir() / f"{profile_name}.toml"),
                "compiler_environment": {k: v for k, v in env.items() if k != "MESA_SHADER_CACHE_DIR"}}
    argv = [str(binary), "--spv", str(spv), "--out", str(out_json), "--mode", mode, "--control", control,
            "--count", str(count), "--iterations", str(iterations), "--warmup", str(warmup),
            "--repetitions", str(repetitions)]
    if batch != 1:
        argv += ["--batch", str(batch)]
    if memory != "host":
        argv += ["--memory", memory]
    if probe_bytes:
        argv += ["--probe-bytes", str(probe_bytes)]
    if required_subgroup:
        argv += ["--subgroup-size", str(required_subgroup)]
    context = nullcontext() if gpuclock.lease_held() else gpuclock.lease()
    with context:
        mark = gpuguard.dmesg_mark()
        result = provenance.run_recorded(session, f"vopd_operands_{label}", argv, env=env, timeout=120)
        reset, excerpt = gpuguard.scan_for_reset(mark)
    for artifact in sorted(p for p in directory.iterdir() if p.is_file()):
        session.record_artifact(artifact, kind="vopd_operands_raw", producer=RUNNER_BINARY)
    try:
        data = json.loads(out_json.read_text(encoding="utf-8")) if out_json.is_file() else {}
    except (ValueError, OSError):
        data = {}
    util.write_json(directory / "record.json", {"profile": profile_name, "label": label, "mode": mode,
                                                "control": control, "count": count, "iterations": iterations,
                                                "identity": identity, "returncode": result.returncode,
                                                "gpu_reset": reset, "reset_excerpt": excerpt, "raw": data})
    if reset or result.returncode not in (0, 3) or not data:
        raise VopdOperandsError(f"vopd_operands dispatch failed (rc={result.returncode}, reset={reset}); "
                              f"evidence retained in {directory}")
    wanted = {"specimen": SPECIMEN, "mode": mode, "control": control, "count": count, "iterations": iterations,
              "local_size": oracle.LOCAL_SIZE, "workgroups": oracle.workgroups(count)}
    differing = {k: (data.get(k), v) for k, v in wanted.items() if data.get(k) != v}
    if differing:
        raise VopdOperandsError(f"runner result does not match the requested run: {differing}")
    if mode == "compile":
        if result.returncode or data.get("status") != "compiled":
            raise VopdOperandsError("compile-only result is invalid")
    else:
        _check_oracles(data, directory, out_json, count, iterations, warmup, repetitions, control,
                       result.returncode, expect_oracle_failure=expect_oracle_failure)
    if required_subgroup and data.get("subgroup_size") != required_subgroup:
        raise VopdOperandsError(f"required subgroup size {required_subgroup}, executable reports {data.get('subgroup_size')}")
    if not required_subgroup and profile_name.startswith("stock-wave32") and data.get("subgroup_size") != 32:
        raise VopdOperandsError(f"{profile_name} requested wave32 but the executable reports {data.get('subgroup_size')}")
    data.update({"profile": profile_name, "label": label, "identity": identity, "run_directory": str(directory)})
    return data


def compiler_identity(data: dict) -> dict:
    """Identity used to bind each qualification to the actual driver and device."""
    identity = data["identity"]
    return {"driver_files": identity["driver_files"], "profile_sha256": identity["profile_sha256"],
            "environment": identity["compiler_environment"], "device_id": data["device_id"],
            "vendor_id": data["vendor_id"], "driver_info": data["driver_info"]}


def _check_oracles(data: dict, directory: Path, out_json: Path, count: int, iterations: int, warmup: int,
                   repetitions: int, control: str, returncode: int,
                   expect_oracle_failure: bool = False) -> None:
    readback = Path(str(out_json) + ".output.bin")
    if not readback.is_file():
        raise VopdOperandsError(f"runner produced no readback in {directory}")
    wrong = oracle.mismatches(readback.read_bytes(), count, iterations)
    if control != "normal":
        if returncode != 3 or data.get("oracle_passed") is not False or not wrong:
            raise VopdOperandsError(f"negative control {control!r} escaped an oracle")
        return
    if expect_oracle_failure:
        if (returncode != 3 or data.get("oracle_passed") is not False
                or data.get("mismatched_invocations") != [count]
                or len(wrong) != count):
            raise VopdOperandsError("expected-failure shader escaped an oracle")
        return
    if (returncode or data.get("oracle_passed") is not True
            or data.get("readbacks_checked") != warmup + repetitions
            or data.get("mismatched_invocations") != [0] * (warmup + repetitions)):
        raise VopdOperandsError("exact output validation failed or did not cover every dispatch")
    if wrong:
        raise VopdOperandsError(f"the Python oracle rejected {len(wrong)} invocations the runner accepted")
