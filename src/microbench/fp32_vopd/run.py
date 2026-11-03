"""Build, qualification and gated paired timing for the fp32_vopd microbenchmark.

This directory owns its build, its artifacts and its gates. It calls the
repository's operational services -- recorded subprocesses, profile
environments, the device lease and the clock owner -- because those are shared
infrastructure whose behavior must be identical for every experiment. It does
not call `benchmark.canary`, and nothing here is imported by a sibling
microbenchmark.

The three stages are enforced, not documented:

  build     source-addressed. A changed runner or shader produces a different
            build directory, so a rebuild can never quietly replace the binary
            an earlier qualification was measured against.
  qualify   untimed. Reads back every dispatch and re-checks it with the
            independent Python oracle, requires the negative controls to fail,
            and requires the legal dual-issue pair to be present under B and
            gone under C. Records no duration at all.
  time      refuses to run unless a qualification for THIS build exists, and for
            a B/C contrast unless an independent A/A calibration for the same
            configuration established equivalence first. Every block runs behind
            a passing `core.gpuenv` environment preflight and inside a verified
            clock pin.

Artifacts live under `data/microbench/fp32_vopd/`, not inside this source
directory. The findings proposed `artifacts/<run-id>/` next to the code; that
would place run manifests under `src/`, where the repository lint requires every
directory to carry a CONTEXT.md, so per-run directories there cannot be created
by a program. The isolation the layout was for is preserved -- no other
benchmark or session writes under this root, and each run gets its own immutable
directory -- only the root moved.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import statistics
from contextlib import contextmanager, nullcontext
from pathlib import Path

from core import config, gpuclock, gpuenv, gpuguard, paths, provenance, util
from core.errors import TccError
from core.session import Session

from . import analyze, oracle

HERE = Path(__file__).resolve().parent
SPECIMEN = "fp32_vopd"

# The build inputs. A change to any of these changes the build directory, and
# therefore invalidates every qualification recorded against the old one.
BUILD_SOURCES = ("src/microbench/fp32_vopd/runner.cpp",
                 "src/microbench/fp32_vopd/kernel.comp",
                 "lib/Fossilize/cli/volk/volk.c",
                 "lib/Fossilize/cli/volk/volk.h")

# The orchestration inputs. These do not change the binary, so they cannot live
# in the build digest, but a change to any of them can change what a gate
# accepts -- so timing checks that they are identical to qualification time.
ORCHESTRATION_SOURCES = ("src/microbench/fp32_vopd/run.py",
                         "src/microbench/fp32_vopd/oracle.py",
                         "src/microbench/fp32_vopd/analyze.py",
                         "src/microbench/fp32_vopd/experiment.json",
                         "src/core/config.py",
                         "src/core/provenance.py",
                         "src/core/gpuclock.py",
                         "src/core/gpuenv.py",
                         "src/core/gpuguard.py")

RUNNER_BINARY = "tcc-fp32-vopd"
KERNEL_SPV = "kernel.spv"
_TIMING_ACTIVE = False
# Set only inside `exploratory_timing()` (explore.py): timed dispatches without a
# clock pin, each recorded with the telemetry the explorer samples around it.
_EXPLORE_ACTIVE = False


class Fp32VopdError(TccError):
    """fp32_vopd build, qualification or timing failures."""


# ---------------------------------------------------------------------------
# frozen definition
# ---------------------------------------------------------------------------


def experiment() -> dict:
    """The frozen definition, cross-checked against the oracle's own constants.

    Two files stating the same bound is a latent disagreement, so the check is
    mechanical: if experiment.json and oracle.py ever drift, every command in
    this directory refuses to run rather than measuring under one of them.
    """
    spec = json.loads((HERE / "experiment.json").read_text(encoding="utf-8"))
    bounds = spec["bounds"]
    mismatched = {
        "count_min": (bounds["count_min"], oracle.COUNT_MIN),
        "count_max": (bounds["count_max"], oracle.COUNT_MAX),
        "iterations_min": (bounds["iterations_min"], oracle.ITERATIONS_MIN),
        "iterations_max": (bounds["iterations_max"], oracle.ITERATIONS_MAX),
        "work_budget_max": (bounds["work_budget_max"], oracle.WORK_BUDGET_MAX),
        "local_size": (bounds["local_size"], oracle.LOCAL_SIZE),
        "exact_integer_limit": (bounds["exact_integer_limit"], oracle.EXACT_INTEGER_LIMIT),
    }
    disagreeing = {k: v for k, v in mismatched.items() if v[0] != v[1]}
    if disagreeing:
        raise Fp32VopdError(f"experiment.json disagrees with oracle.py on {disagreeing}")
    if spec["specimen"] != SPECIMEN:
        raise Fp32VopdError(f"experiment.json describes {spec['specimen']!r}, not {SPECIMEN!r}")
    return spec


def case(name: str) -> tuple[int, int]:
    """Resolve a frozen case name to (count, iterations), refusing reserved cases."""
    spec = experiment()
    if name not in spec["cases"]:
        raise Fp32VopdError(f"unknown case {name!r}; frozen cases are {sorted(spec['cases'])}")
    entry = spec["cases"][name]
    if not entry["executable"]:
        raise Fp32VopdError(
            f"case {name!r} is reserved and must stay unexecuted: {entry['purpose']}")
    count, iterations = int(entry["count"]), int(entry["iterations"])
    oracle.validate_case(count, iterations)
    return count, iterations


def arms() -> tuple[str, str]:
    spec = experiment()["arms"]
    return spec["b"], spec["c"]


# ---------------------------------------------------------------------------
# identity and paths
# ---------------------------------------------------------------------------


def _hashes(names: tuple[str, ...]) -> dict[str, str]:
    root = paths.repo_root()
    return {name: provenance.sha256_file(root / name) for name in names}


def source_identity() -> dict[str, str]:
    return _hashes(BUILD_SOURCES)


def orchestration_identity() -> dict[str, str]:
    """Orchestration plus every profile file, because an arm's definition is an input."""
    root = paths.repo_root()
    identity = _hashes(ORCHESTRATION_SOURCES)
    for profile in sorted((root / "config/profiles").glob("*.toml")):
        identity[str(profile.relative_to(root))] = provenance.sha256_file(profile)
    return identity


def artifacts_root() -> Path:
    return paths.data_dir() / "microbench" / SPECIMEN


def build_directory() -> Path:
    """Source-addressed: the digest of every build input names the directory."""
    digest = hashlib.sha256(json.dumps(source_identity(), sort_keys=True).encode()).hexdigest()
    return artifacts_root() / "build" / digest[:20]


def run_directory(label: str) -> Path:
    """One immutable directory per run label, under this benchmark's own root."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise Fp32VopdError("run labels must be simple names without path separators")
    return artifacts_root() / "runs" / label


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------


def build(session: Session) -> dict:
    """Compile the runner and shader into a fresh source-addressed directory.

    Warnings are errors. A microbenchmark whose runner compiled with warnings is
    a microbenchmark whose Vulkan usage was never fully read.
    """
    experiment()
    directory = build_directory()
    if directory.exists():
        raise Fp32VopdError(
            f"build already exists or is partial: {directory}; inspect it before reuse")
    required = {name: shutil.which(name) for name in ("g++", "glslangValidator", "spirv-val")}
    missing = [name for name, found in required.items() if not found]
    if missing:
        raise Fp32VopdError(f"missing build tools: {missing}")
    root = paths.repo_root()
    volk = root / "lib/Fossilize/cli/volk"
    if not (volk / "volk.c").is_file():
        raise Fp32VopdError(f"missing vendored volk at {volk}; run scripts/setup_env.sh")
    with gpuclock.lease():
        directory.mkdir(parents=True)
        commands = [
            [required["g++"], "--version"],
            [required["glslangValidator"], "--version"],
            [required["g++"], "-O2", "-std=c++17", "-Wall", "-Wextra", "-Werror",
             "-Wno-missing-field-initializers", "-DVK_NO_PROTOTYPES",
             "-I", str(volk), str(root / BUILD_SOURCES[0]), str(volk / "volk.c"),
             "-ldl", "-lpthread", "-o", str(directory / RUNNER_BINARY)],
            [required["glslangValidator"], "-V", str(root / BUILD_SOURCES[1]),
             "-o", str(directory / KERNEL_SPV)],
            [required["spirv-val"], str(directory / KERNEL_SPV)],
            [str(directory / RUNNER_BINARY), "--self-test"],
        ]
        for i, argv in enumerate(commands):
            result = provenance.run_recorded(
                session, f"fp32_vopd_build_{directory.name}_{i}", argv, timeout=300)
            if result.returncode:
                raise Fp32VopdError(
                    f"fp32_vopd build step {i} failed ({argv[0]}); see the session logs")
        manifest = {
            "specimen": SPECIMEN,
            "sources": source_identity(),
            "artifacts": {name: provenance.sha256_file(directory / name)
                          for name in (RUNNER_BINARY, KERNEL_SPV)},
            "commands": [[str(a) for a in argv] for argv in commands],
        }
        util.write_json(directory / "build.json", manifest)
        for name in (RUNNER_BINARY, KERNEL_SPV, "build.json"):
            session.record_artifact(directory / name, kind="fp32_vopd_build",
                                    producer="microbench.fp32_vopd.run build")
        return manifest


def binary_path() -> Path:
    """The built runner, with its recorded identity re-verified on every call."""
    directory = build_directory()
    manifest_path = directory / "build.json"
    if not manifest_path.is_file():
        raise Fp32VopdError(
            "no fp32_vopd build for the current sources; run the build mode first")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("sources") != source_identity():
        raise Fp32VopdError("fp32_vopd build source identity changed")
    for name, digest in manifest["artifacts"].items():
        if provenance.sha256_file(directory / name) != digest:
            raise Fp32VopdError(f"fp32_vopd build artifact changed on disk: {name}")
    return directory / RUNNER_BINARY


def spv_path() -> Path:
    return binary_path().parent / KERNEL_SPV


# ---------------------------------------------------------------------------
# one dispatch
# ---------------------------------------------------------------------------


def _driver_identity(env: dict[str, str]) -> dict[str, str]:
    """Bind provenance to the actual ICD JSON and its shared library, not a label."""
    files: dict[str, str] = {}
    for entry in filter(None, env.get("VK_ICD_FILENAMES", "").split(":")):
        icd = Path(entry)
        if not icd.is_file():
            raise Fp32VopdError(f"profile names a missing ICD: {icd}")
        files[str(icd)] = provenance.sha256_file(icd)
        library = Path(json.loads(icd.read_text(encoding="utf-8"))["ICD"]["library_path"])
        if not library.is_absolute():
            library = icd.parent / library
        if not library.is_file():
            raise Fp32VopdError(f"cannot establish ICD library identity: {library}")
        files[str(library)] = provenance.sha256_file(library)
    if not files:
        raise Fp32VopdError("fp32_vopd requires an explicitly identifiable ICD")
    return files


@contextmanager
def exploratory_timing():
    """Permit timed dispatches without a clock pin, under the device lease.

    The pinned entry point stays the only way to a decision-rule verdict; this
    one exists so durations can be read next to the clock and activity they ran
    at. Anything produced here is labeled exploratory by its caller.
    """
    global _EXPLORE_ACTIVE
    with gpuclock.lease():
        _EXPLORE_ACTIVE = True
        try:
            yield
        finally:
            _EXPLORE_ACTIVE = False


def dispatch(session: Session, profile_name: str, label: str, count: int, iterations: int,
             mode: str = "validate", control: str = "normal", warmup: int = 1,
             repetitions: int = 2, batch: int = 1, icd: Path | None = None,
             spv: Path | None = None, memory: str = "host", probe_bytes: int = 0) -> dict:
    """One recorded runner invocation into its own immutable run directory.

    Returns the parsed result augmented with identity. Raises on anything the
    gates do not accept -- including a negative control that failed to fail.

    `batch` > 1 and `mode="counters"` are exploratory-only. `icd` replaces the
    profile's driver for a counter pass (the telemetry RADV build); the
    explorer checks that the code it compiles is identical to the stock one.
    `spv` runs another shader with the same oracle (the unroll ladder) and
    `memory="vram"` places the buffers in device-local memory, and `probe_bytes`
    adds the working-set sweep's zero-filled probe buffer; all are
    exploratory-only as well.
    """
    spec = experiment()
    oracle.validate_case(count, iterations)
    if mode not in ("compile", "validate", "time", "counters"):
        raise Fp32VopdError(f"unknown mode {mode!r}")
    if control not in spec["controls"]:
        raise Fp32VopdError(f"unknown control {control!r}")
    if control != "normal" and mode != "validate":
        raise Fp32VopdError("negative controls require validate mode")
    if mode == "time" and (not gpuclock.lease_held() or not (_TIMING_ACTIVE or _EXPLORE_ACTIVE)):
        raise Fp32VopdError("timing requires the run-wide controlled-clock entry point "
                            "or the exploratory telemetry entry point")
    if memory not in ("host", "vram"):
        raise Fp32VopdError(f"unknown memory placement {memory!r}")
    if (batch != 1 or mode == "counters" or icd is not None or spv is not None
            or memory != "host" or probe_bytes) and not _EXPLORE_ACTIVE:
        raise Fp32VopdError("batch, counters, another shader, VRAM placement and a driver "
                            "override are exploratory-only")
    if not 1 <= batch <= 4096:
        raise Fp32VopdError("batch must be 1..4096")
    if not 0 <= warmup <= 100 or not 1 <= repetitions <= 100:
        raise Fp32VopdError("warmup must be 0..100 and repetitions 1..100")

    directory = run_directory(label)
    if directory.exists():
        raise Fp32VopdError(f"refusing to reuse an existing run directory: {directory}")
    binary = binary_path()
    spv = spv or spv_path()
    directory.mkdir(parents=True)
    out_json = directory / "result.json"

    profile = config.load_profile_config(profile_name)
    session.use_profile(profile_name)
    env = config.profile_env(profile, session.root, force_nocache=True)
    if icd is not None:
        env["VK_ICD_FILENAMES"] = str(icd)
    identity = {"specimen": SPECIMEN, "sources": source_identity(),
                "orchestration": orchestration_identity(),
                "binary_sha256": provenance.sha256_file(binary),
                "spv_sha256": provenance.sha256_file(spv),
                "driver_files": _driver_identity(env)}
    argv = [str(binary), "--spv", str(spv), "--out", str(out_json), "--mode", mode,
            "--control", control, "--count", str(count), "--iterations", str(iterations),
            "--warmup", str(warmup), "--repetitions", str(repetitions)]
    if batch != 1:
        argv += ["--batch", str(batch)]
    if memory != "host":
        argv += ["--memory", memory]
    if probe_bytes:
        argv += ["--probe-bytes", str(probe_bytes)]

    context = nullcontext() if gpuclock.lease_held() else gpuclock.lease()
    with context:
        before = gpuclock.read_state(gpuclock.find_amd_device())
        mark = gpuguard.dmesg_mark()
        result = provenance.run_recorded(session, f"fp32_vopd_{label}", argv, env=env, timeout=120)
        reset, excerpt = gpuguard.scan_for_reset(mark)
        after = gpuclock.read_state(gpuclock.find_amd_device())

    # Register every produced file, including a partial or rejected one: the next
    # run must not be able to hide this one's failure.
    for artifact in sorted(p for p in directory.iterdir() if p.is_file()):
        session.record_artifact(artifact, kind="fp32_vopd_raw", producer=RUNNER_BINARY)
    parse_error = None
    try:
        data = json.loads(out_json.read_text(encoding="utf-8")) if out_json.is_file() else {}
    except (ValueError, OSError) as exc:
        data, parse_error = {}, str(exc)

    record = {"specimen": SPECIMEN, "profile": profile_name, "label": label, "mode": mode,
              "control": control, "count": count, "iterations": iterations,
              "identity": identity, "returncode": result.returncode, "gpu_reset": reset,
              "reset_excerpt": excerpt, "parse_error": parse_error,
              "sensors_before": before, "sensors_after": after,
              "artifact_path": str(out_json), "raw": data}
    util.write_json(directory / "record.json", record)
    session.record_artifact(directory / "record.json", kind="fp32_vopd_record",
                            producer="microbench.fp32_vopd.run")
    if reset or result.returncode not in (0, 3) or not data:
        raise Fp32VopdError(
            f"fp32_vopd dispatch failed (rc={result.returncode}, reset={reset}); "
            f"evidence retained in {directory}")
    _check_result_identity(data, mode, control, count, iterations, warmup,
                           1 if mode == "counters" else repetitions)
    if data.get("batch", 1) != batch:
        raise Fp32VopdError(f"runner ran batch {data.get('batch')}, requested {batch}")
    # A compile-only run returns before any buffer exists, so it reports no placement.
    if mode != "compile" and data.get("probe_bytes", 0) != probe_bytes:
        raise Fp32VopdError(f"runner probe {data.get('probe_bytes', 0)} B, requested {probe_bytes} B")
    if mode != "compile" and data.get("memory", "host") != memory:
        raise Fp32VopdError(f"runner placed buffers in {data.get('memory', 'host')}, requested {memory}")
    if mode == "compile":
        if result.returncode or data.get("status") != "compiled" or data.get("oracle_passed") is not None:
            raise Fp32VopdError("compile-only result is invalid")
    else:
        passes = int(data.get("counter_passes", 1)) if mode == "counters" else 1
        _check_oracles(data, directory, out_json, count, iterations, warmup,
                       (1 if mode == "counters" else repetitions) * passes,
                       control, result.returncode)
        if mode == "counters" and not data.get("counters"):
            raise Fp32VopdError("counter pass returned no counters")
    if mode != "time" and data.get("reps_ns") != []:
        raise Fp32VopdError("an untimed result must not carry durations")
    if profile_name.startswith("stock-wave32") and data.get("subgroup_size") != 32:
        raise Fp32VopdError(
            f"profile {profile_name} requested wave32 but the executable reports "
            f"{data.get('subgroup_size')}")
    data.update({key: record[key] for key in ("profile", "label", "identity", "artifact_path")})
    data["run_directory"] = str(directory)
    data["artifact_sha256"] = provenance.sha256_file(out_json)
    return data


def _check_result_identity(data: dict, mode: str, control: str, count: int, iterations: int,
                           warmup: int, repetitions: int) -> None:
    wanted = {"specimen": SPECIMEN, "mode": mode, "control": control, "count": count,
              "iterations": iterations, "warmup": warmup, "repetitions": repetitions,
              "local_size": oracle.LOCAL_SIZE, "workgroups": oracle.workgroups(count),
              "useful_additions": oracle.useful_additions(count, iterations)}
    differing = {k: (data.get(k), v) for k, v in wanted.items() if data.get(k) != v}
    if differing:
        raise Fp32VopdError(f"runner result does not match the requested run: {differing}")


def _check_oracles(data: dict, directory: Path, out_json: Path, count: int, iterations: int,
                   warmup: int, repetitions: int, control: str, returncode: int) -> None:
    """The runner's own verdict, then the independent Python oracle on the same bytes."""
    negative = control != "normal"
    readback = Path(str(out_json) + ".output.bin")
    if not readback.is_file():
        raise Fp32VopdError(f"runner produced no readback in {directory}")
    wrong = oracle.mismatches(readback.read_bytes(), count, iterations)
    if negative:
        if returncode != 3 or data.get("oracle_passed") is not False:
            raise Fp32VopdError(f"negative control {control!r} escaped the runner's oracle")
        if not wrong:
            raise Fp32VopdError(
                f"negative control {control!r} escaped the independent Python oracle")
        return
    if (returncode or data.get("oracle_passed") is not True
            or data.get("readbacks_checked") != warmup + repetitions
            or data.get("mismatched_invocations") != [0] * (warmup + repetitions)):
        raise Fp32VopdError("exact output validation failed or did not cover every dispatch")
    if wrong:
        raise Fp32VopdError(
            f"the independent Python oracle rejected {len(wrong)} invocations the runner "
            f"accepted (first: {wrong[:8]}); the two oracles disagree")


# ---------------------------------------------------------------------------
# untimed qualification
# ---------------------------------------------------------------------------


def _isa_report(record: dict) -> analyze.IsaReport:
    def read_text(path: str) -> str:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    return analyze.inspect_isa(analyze.final_assembly(record, read_text))


def qualify(session: Session, label: str) -> dict:
    """Stage two: correctness, controls and the emitted-code effect. Times nothing."""
    spec = experiment()
    arm_b, arm_c = arms()
    smoke_count, smoke_iterations = case("smoke")
    primary_count, primary_iterations = case("primary")
    records: list[dict] = []
    with gpuclock.lease():
        for index, profile in enumerate((arm_b, arm_c)):
            for control in spec["controls"]:
                records.append(dispatch(
                    session, profile, f"{label}_{index}_{control}",
                    smoke_count, smoke_iterations, mode="validate", control=control))
            records.append(dispatch(
                session, profile, f"{label}_{index}_primary",
                primary_count, primary_iterations, mode="validate"))
    per_arm = len(spec["controls"]) + 1
    b_primary, c_primary = records[per_arm - 1], records[2 * per_arm - 1]
    effect = analyze.compare_arms(_isa_report(b_primary), _isa_report(c_primary),
                                  b_primary["statistics"], c_primary["statistics"])
    result = {"kind": "fp32_vopd_qualification", "specimen": SPECIMEN, "label": label,
              "profiles": [arm_b, arm_c], "case": {"count": primary_count,
                                                   "iterations": primary_iterations},
              "correctness_passed": True, "effect": effect,
              "effect_passed": bool(effect["effect_passed"]),
              "records": records, "source_identity": source_identity(),
              "orchestration": orchestration_identity(),
              "clock_status": gpuclock.read_state(gpuclock.find_amd_device()),
              "timing_calibration": "NOT RUN"}
    return result


# ---------------------------------------------------------------------------
# timing
# ---------------------------------------------------------------------------


def _verify_qualification(path: Path | None, arm_x: str, arm_y: str) -> dict:
    if path is None:
        raise Fp32VopdError("timing requires a recorded qualification result")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("kind") != "fp32_vopd_qualification":
        raise Fp32VopdError(f"{path} is not an fp32_vopd qualification")
    if not data.get("correctness_passed") or not data.get("effect_passed"):
        raise Fp32VopdError("the recorded qualification did not pass its gates")
    if data.get("source_identity") != source_identity():
        raise Fp32VopdError("qualification was recorded against different build sources")
    if data.get("orchestration") != orchestration_identity():
        raise Fp32VopdError("qualification was recorded against different orchestration")
    for arm in (arm_x, arm_y):
        if arm not in data.get("profiles", []):
            raise Fp32VopdError(f"arm {arm!r} was not qualified")
    binary_hash = provenance.sha256_file(binary_path())
    spv_hash = provenance.sha256_file(spv_path())
    for run in data["records"]:
        if provenance.sha256_file(Path(run["artifact_path"])) != run["artifact_sha256"]:
            raise Fp32VopdError("qualification raw evidence changed on disk")
        if run["identity"]["binary_sha256"] != binary_hash or run["identity"]["spv_sha256"] != spv_hash:
            raise Fp32VopdError("qualification does not match the current build")
        for file, digest in run["identity"]["driver_files"].items():
            if provenance.sha256_file(Path(file)) != digest:
                raise Fp32VopdError(f"qualified driver identity changed: {file}")
    return data


def paired_blocks(session: Session, arm_x: str, arm_y: str, label: str, blocks: int,
                  count: int, iterations: int, warmup: int, repetitions: int) -> dict:
    """Order-balanced paired blocks. Slot paths stay distinct even for A/A.

    The x and y slots always get their own run directories and their own
    executions, so an A/A comparison cannot degenerate into comparing one
    measurement with itself -- a null that always passes and means nothing.
    """
    if blocks < 2 or blocks % 2:
        raise Fp32VopdError("order-balanced timing needs an even number of at least two blocks")
    records, ratios = [], []
    for b in range(blocks):
        slots = [("x", arm_x), ("y", arm_y)]
        if b % 2:
            slots.reverse()
        medians: dict[str, float] = {}
        runs: dict[str, dict] = {}
        for slot, profile in slots:
            run = dispatch(session, profile, f"{label}_b{b}_{slot}_{profile}", count, iterations,
                           mode="time", warmup=warmup, repetitions=repetitions)
            samples = run["reps_ns"]
            if len(samples) != repetitions or not all(
                    isinstance(s, (int, float)) and not isinstance(s, bool)
                    and math.isfinite(s) and s > 0 for s in samples):
                raise Fp32VopdError(
                    f"invalid or incomplete timings in block {b}, slot {slot}: {samples}")
            runs[slot] = run
            medians[slot] = float(statistics.median(samples))
        ratios.append(medians["x"] / medians["y"])
        records.append({"block": b, "order": [slot for slot, _ in slots], "ratio": ratios[-1],
                        "x_median_ns": medians["x"], "y_median_ns": medians["y"],
                        "untrimmed_samples": {slot: runs[slot]["reps_ns"] for slot in runs},
                        "runs": runs})
    return {"numerator_arm": arm_x, "denominator_arm": arm_y, "block_records": records,
            "ratios": ratios}


def _pinned_paired_blocks(session: Session, arm_x: str, arm_y: str, label: str, blocks: int,
                          count: int, iterations: int, warmup: int,
                          repetitions: int) -> tuple[dict, dict, dict]:
    """Preflight the machine, then run timed blocks inside one verified clock pin.

    Three things are enforced here rather than trusted:

    * The `core.gpuenv` preflight must pass. A pinned clock is not clock control
      on its own -- it does not stop a browser or a game launcher competing for
      the same shader engines and power budget, and it does not survive a thermal
      throttle. The whole report is returned and stored, so a reader can see the
      machine state that was accepted, not just that something was checked.
    * `_TIMING_ACTIVE` is what `dispatch` checks: a timed dispatch outside this
      function is refused, so no code path can record a duration at whatever
      clock the device happened to be running at.
    * The pilot goes through here too. Measuring instrument resolution under
      uncontrolled clocks describes a different machine than the comparison it is
      supposed to license.

    The preflight is deliberately strict and has no override. If it is ever too
    strict for a real situation, the fix is to change it deliberately and record
    why, not to pass a flag that makes a run look qualified.
    """
    global _TIMING_ACTIVE
    if experiment()["timing"]["environment_preflight"]:
        report = gpuenv.preflight()
        session.record_step("gpuenv_preflight", ["gpuenv", "preflight", report.card],
                            0 if report.passed else 1, **report.to_dict())
        if not report.passed:
            raise Fp32VopdError(
                "the benchmark environment is not fit to time on: "
                + "; ".join(f"{g.id} {g.name} ({g.detail})" for g in report.failed)
                + ". Run `tcc gpu env --check` for the remedies.")
    else:
        raise Fp32VopdError("experiment.json disables the environment preflight; timing "
                            "requires it")
    with gpuclock.pinned(session) as clocks:
        _TIMING_ACTIVE = True
        try:
            paired = paired_blocks(session, arm_x, arm_y, label, blocks, count, iterations,
                                   warmup, repetitions)
        finally:
            _TIMING_ACTIVE = False
    return paired, clocks, report.to_dict()


def pilot(session: Session, arm: str, label: str, count: int, iterations: int,
          warmup: int, repetitions: int) -> dict:
    """Instrument resolution and overhead, measured before any comparison.

    A ratio between two durations that sit near the timestamp resolution is not
    a measurement of the kernel. This reports the observed spread against the
    device's reported timestamp period so the frozen case can be rejected as too
    short to time before any B/C data exists.

    `resolution_ok` demands the shortest sample exceed a thousand timestamp
    periods. That factor is a deliberately conservative judgment, not a derived
    threshold: failing it means the case is certainly too short, while passing it
    does not prove the duration is dominated by the kernel rather than by launch
    overhead.
    """
    spec = experiment()
    blocks = int(spec["timing"]["pilot_blocks"])
    result, clocks, environment = _pinned_paired_blocks(session, arm, arm, label, blocks,
                                                        count, iterations, warmup, repetitions)
    samples = [s for record in result["block_records"]
               for values in record["untrimmed_samples"].values() for s in values]
    first = result["block_records"][0]["runs"]["x"]
    period = float(first["timestamp_period_ns"])
    shortest = min(samples)
    return {"kind": "fp32_vopd_pilot", "specimen": SPECIMEN, "label": label, "arm": arm,
            "blocks": blocks, "config": {"count": count, "iterations": iterations,
                                         "warmup": warmup, "repetitions": repetitions},
            "timestamp_period_ns": period, "timestamp_valid_bits": first["timestamp_valid_bits"],
            "samples": samples, "shortest_ns": shortest, "longest_ns": max(samples),
            "resolution_periods": shortest / period,
            "useful_additions": first["useful_additions"],
            "resolution_ok": shortest > period * 1000,
            "clock_control": clocks, "environment": environment,
            "block_records": result["block_records"]}


def timed_contrast(session: Session, arm_x: str, arm_y: str, label: str, blocks: int,
                   qualification: Path | None = None, calibration: Path | None = None) -> dict:
    """Stage three. Pins and verifies the clock around every block, restores always."""
    spec = experiment()
    timing = spec["timing"]
    margin = (float(timing["margin"][0]), float(timing["margin"][1]))
    count, iterations = case("primary")
    warmup, repetitions = int(timing["warmup"]), int(timing["repetitions"])
    qualification_data = _verify_qualification(qualification, arm_x, arm_y)
    if qualification_data["case"] != {"count": count, "iterations": iterations}:
        raise Fp32VopdError("qualification measured a different case than the frozen primary one")
    calibration_digest = None
    if arm_x == arm_y:
        minimum = int(timing["calibration_min_blocks"])
    else:
        minimum = int(timing["contrast_min_blocks"])
        if calibration is None:
            raise Fp32VopdError("a B/C contrast requires an independent A/A calibration")
        cal = json.loads(calibration.read_text(encoding="utf-8"))
        if cal.get("numerator_arm") != cal.get("denominator_arm"):
            raise Fp32VopdError("the calibration file is not an A/A comparison")
        if cal.get("numerator_arm") != arm_x:
            raise Fp32VopdError(
                f"calibration is for {cal.get('numerator_arm')!r}, not the numerator {arm_x!r}")
        if cal.get("config") != {"count": count, "iterations": iterations,
                                 "warmup": warmup, "repetitions": repetitions}:
            raise Fp32VopdError("calibration used a different configuration")
        if cal.get("qualification_sha256") != provenance.sha256_file(qualification):
            raise Fp32VopdError("calibration was not run against this qualification")
        if not analyze.calibration_passed(cal["statistics"], margin,
                                          int(timing["calibration_min_blocks"])):
            raise Fp32VopdError("the A/A calibration does not establish equivalence")
        calibration_digest = provenance.sha256_file(calibration)
    if blocks < minimum:
        raise Fp32VopdError(f"this contrast needs at least {minimum} blocks, got {blocks}")

    paired, clocks, environment = _pinned_paired_blocks(session, arm_x, arm_y, label, blocks,
                                                        count, iterations, warmup, repetitions)
    bootstrap = timing["bootstrap"]
    statistics = analyze.paired_block_stats(
        paired["ratios"], margin, n_resamples=int(bootstrap["resamples"]),
        alpha=float(bootstrap["alpha"]), seed=int(bootstrap["seed"]))
    return {"kind": "fp32_vopd_timing", "specimen": SPECIMEN, "label": label,
            "config": {"count": count, "iterations": iterations,
                       "warmup": warmup, "repetitions": repetitions},
            "statistics": statistics, "clock_control": clocks, "environment": environment,
            "qualification_sha256": provenance.sha256_file(qualification),
            "calibration_sha256": calibration_digest,
            "source_identity": source_identity(), "orchestration": orchestration_identity(),
            **paired}
