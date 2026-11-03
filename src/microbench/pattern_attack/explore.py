"""Exploratory timing of qualified corpus-pattern cases (MB-021), with telemetry and an A/A twin.

Added 2026-10-26 under the user's 2026-10-24 direction (time without the root clock
grant, every duration read beside the clock, activity and power sampled during it).
Copied in shape from mechanisms/explore.py, owned here; nothing is imported from a
sibling microbenchmark (copied from vopd_operands/explore.py 2026-10-26). A case is
timed only when, for every slot `profile@N`, this folder's qualification report for the
same manifest marks it `qualified` at that subgroup size. Every kernel reads the 4 KB
zero probe, as in validation.

Blocks rotate the slot order; the reference profile runs twice per block in separate
processes (the A/A twin). A profile ratio is read as an effect only when its block
interval excludes both 1 and the twin's interval. Nothing here is a pinned-clock result.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import statistics
from pathlib import Path

from core import gpuenv, gputelemetry, provenance, util
from core.session import Session

from . import oracle, qualify, run

REQUIRED_GATES = ("E1", "E5", "E7", "E8")
CASES = {"full": (61440, 4096), "low": (3840, 65536)}
PROBE_BYTES = 4096
TARGET_REP_NS = 100e6
MAX_DISPATCH_NS = 500e6
WARMUP, REPETITIONS, BLOCKS = 2, 4, 6
CLAIM = ("exploratory: clocks not pinned (gate 4 unmet); durations carry sysfs telemetry, "
         "an in-run A/A twin and null controls")


def block_interval(ratios: list[float], resamples: int = 2000, seed: int = 20261026) -> dict:
    """Median of per-block ratios and a percentile bootstrap interval over whole blocks."""
    rng = random.Random(seed)
    meds = sorted(statistics.median(rng.choices(ratios, k=len(ratios))) for _ in range(resamples))
    return {"median": statistics.median(ratios), "ci": [meds[int(0.025 * resamples)], meds[int(0.975 * resamples) - 1]],
            "blocks": len(ratios), "seed": seed, "resamples": resamples}


def split_slot(slot: str) -> tuple[str, int]:
    """`profile@N[#twin]` -> (profile, required subgroup size)."""
    base = slot.split("#", 1)[0]
    profile, _, size = base.partition("@")
    if not size:
        raise run.PatternAttackError(f"slot {slot!r} needs an explicit @32 or @64")
    return profile, int(size)


def _qualified(manifest_path: Path, reports: dict[str, Path], cases: list[str]) -> dict[str, dict]:
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    out = {}
    for slot, path in reports.items():
        profile, size = split_slot(slot)
        rep = json.loads(Path(path).read_text(encoding="utf-8"))
        if rep.get("manifest_sha256") != digest:
            raise run.PatternAttackError(f"{path}: qualification is for another manifest")
        if rep.get("profile") != profile or int(rep.get("required_subgroup", 0)) != size:
            raise run.PatternAttackError(f"{path}: qualification is {rep.get('profile')}@{rep.get('required_subgroup')}, not {slot}")
        bad = [c for c in cases if not rep["cases"].get(c, {}).get("qualified")]
        if bad:
            raise run.PatternAttackError(f"{profile}: cases not statically qualified: {bad}")
        out[slot] = rep
    return out


def _timed(session: Session, label: str, slot: str, case: str, spv: Path, geometry: str, batch: int,
           block: int, sampler: gputelemetry.Sampler, expected: dict) -> list[dict]:
    profile, size = split_slot(slot)
    count, iterations = CASES[geometry]
    data = run.dispatch(session, profile,
                        f"{label}_b{block}_{geometry}_{case}_{slot.replace('#', '-').replace('@', '-w')}", spv,
                        count, iterations, mode="time", warmup=WARMUP, repetitions=REPETITIONS, batch=batch,
                        probe_bytes=PROBE_BYTES, required_subgroup=size)
    # The timed executable must be the qualified one (same final-ISA digest).
    timed_code = qualify.machine_code(qualify.final_assembly(data))
    if run.compiler_identity(data) != expected.get("compiler_identity"):
        raise run.PatternAttackError(f"{slot} {case}: compiler identity differs from qualification")
    expected_code = expected["code_sha256"]
    if timed_code != expected_code:
        raise run.PatternAttackError(f"{slot} {case}: timed code {timed_code[:12]} differs from the qualified "
                                    f"{expected_code[:12]}")
    windows = data.get("reps_host_ns") or []
    if len(windows) != len(data["reps_ns"]):
        raise run.PatternAttackError(f"{slot} {case} block {block}: host windows missing")
    rows = []
    for r, (ns, (start, end)) in enumerate(zip(data["reps_ns"], windows, strict=True)):
        tel = gputelemetry.window(sampler.samples, int(start), int(end))
        per = float(ns) / batch
        steady = tel.get("steady_mhz")
        rows.append({"block": block, "geometry": geometry, "case": case, "slot": slot, "profile": slot.split("#", 1)[0], "rep": r,
                     "batch": batch, "gpu_ns_per_dispatch": per,
                     "cycles_steady_per_dispatch": per * steady * 1e-3 if steady else None,
                     "telemetry_samples": tel["n"], **{k: tel.get(k) for k in (
                         "steady_mhz", "clock_cv", "gfx_activity_mean", "umc_activity_mean", "power_mean_w")}})
    return rows


def _ratio(rows: list[dict], key: str, num: dict, den: dict) -> dict | None:
    def per_block(match: dict) -> dict[int, float]:
        out = {}
        for b in sorted({r["block"] for r in rows}):
            vals = [r[key] for r in rows if r["block"] == b and r[key] and all(r[k] == v for k, v in match.items())]
            if vals:
                out[b] = statistics.median(vals)
        return out
    a, b = per_block(num), per_block(den)
    ratios = [a[k] / b[k] for k in sorted(a) if b.get(k)]
    return block_interval(ratios) if len(ratios) >= 2 else None


def summarize(rows: list[dict], cases: list[str], profiles: list[str], geometries: list[str],
              reports: dict[str, dict], baseline_case: str) -> list[dict]:
    ref = profiles[0]
    out = []
    for g in geometries:
        for case in cases:
            twin = _ratio(rows, "gpu_ns_per_dispatch", {"geometry": g, "case": case, "slot": ref + "#twin"},
                          {"geometry": g, "case": case, "slot": ref})
            for slot in [*profiles, ref + "#twin"]:
                mine = [r for r in rows if r["geometry"] == g and r["case"] == case and r["slot"] == slot]
                if not mine:
                    continue
                profile = slot.split("#", 1)[0]
                q = reports[profile]["cases"][case]
                vs_ref = _ratio(rows, "gpu_ns_per_dispatch", {"geometry": g, "case": case, "slot": slot},
                                {"geometry": g, "case": case, "slot": ref})
                vs_base = _ratio(rows, "cycles_steady_per_dispatch", {"geometry": g, "case": case, "slot": slot},
                                 {"geometry": g, "case": baseline_case, "slot": slot}) if baseline_case in cases else None
                identical = q["code_sha256"] == reports[ref]["cases"][case]["code_sha256"]
                if slot == ref:
                    reading = "reference"
                elif slot.endswith("#twin"):
                    reading = "A/A noise floor"
                elif identical:
                    reading = "null control (code identical to reference)"
                elif vs_ref and twin and (vs_ref["ci"][1] < min(1.0, twin["ci"][0]) or vs_ref["ci"][0] > max(1.0, twin["ci"][1])):
                    reading = "faster than reference" if vs_ref["median"] < 1 else "slower than reference"
                else:
                    reading = "not separated from noise"
                feat = q.get("features", {})
                out.append({"geometry": g, "case": case, "slot": slot, "wave": q.get("wave"),
                            "vgprs": feat.get("vgprs"), "physical_wave_capacity": feat.get("physical_wave_capacity"),
                            "median_us_per_dispatch": statistics.median(r["gpu_ns_per_dispatch"] for r in mine) / 1e3,
                            "median_steady_mhz": statistics.median(r["steady_mhz"] for r in mine if r["steady_mhz"]) if any(r["steady_mhz"] for r in mine) else None,
                            "ratio_vs_reference": vs_ref, "twin_floor": twin, "reading": reading,
                            "cycles_ratio_vs_baseline_case": vs_base})
    return out


def _write_csv(path: Path, data: list[dict]) -> None:
    keys = list(dict.fromkeys(k for r in data for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in data:
            w.writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in r.items()})


def _check_spvs(spvs: dict[str, Path], qualifications: dict[str, dict]) -> None:
    for slot, qualification in qualifications.items():
        for case, spv in spvs.items():
            if provenance.sha256_file(spv) != qualification["cases"][case].get("spv_sha256"):
                raise run.PatternAttackError(f"{slot} {case}: SPIR-V differs from qualification")
            if not qualification["cases"][case].get("compiler_identity"):
                raise run.PatternAttackError(f"{slot} {case}: qualification lacks compiler identity")


def explore(session: Session, manifest_path: Path, reports: dict[str, Path], cases: list[str], label: str,
            geometries: list[str] | None = None, blocks: int = BLOCKS) -> dict:
    geometries = geometries or ["full", "low"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    profiles = list(reports)
    unknown = [c for c in cases if c not in manifest["cases"]]
    if unknown or not cases or not profiles:
        raise run.PatternAttackError(f"unknown or empty cases/profiles: {unknown}")
    step = int(manifest.get("iteration_multiple", 1))
    for g in geometries:
        count, iterations = CASES[g]
        oracle.validate_case(count, iterations)
        if iterations % step:
            raise run.PatternAttackError(f"geometry {g}: iterations not a multiple of {step}")
    qualified = _qualified(manifest_path, reports, cases)
    out_dir = run.artifacts_root() / "explore" / label
    if out_dir.exists():
        raise run.PatternAttackError(f"refusing to reuse {out_dir}")
    report = gpuenv.preflight()
    blocking = [g for g in report.failed if g.id in REQUIRED_GATES]
    if blocking:
        raise run.PatternAttackError("exploratory timing needs " + ", ".join(REQUIRED_GATES) + "; failed: "
                                    + "; ".join(f"{g.id} {g.name} ({g.detail})" for g in blocking))
    out_dir.mkdir(parents=True)
    run.build(session)
    spvs = {c: run.variant_spv(session, manifest_path.parent / manifest["cases"][c]["source"], {}) for c in cases}
    _check_spvs(spvs, qualified)
    slots = [*profiles, profiles[0] + "#twin"]
    rows: list[dict] = []
    batches = {}
    with run.exploratory_timing(), gputelemetry.Sampler(out_dir / "telemetry.csv", interval_s=0.002) as sampler:
        for g in geometries:
            count, iterations = CASES[g]
            for c in cases:
                ref_profile, ref_size = split_slot(profiles[0])
                probe = run.dispatch(session, ref_profile, f"{label}_sizing_{g}_{c}", spvs[c], count, iterations,
                                     mode="time", warmup=1, repetitions=2, probe_bytes=PROBE_BYTES,
                                     required_subgroup=ref_size)
                expected = qualified[profiles[0]]["cases"][c]
                if (run.compiler_identity(probe) != expected.get("compiler_identity")
                        or qualify.machine_code(qualify.final_assembly(probe)) != expected.get("code_sha256")):
                    raise run.PatternAttackError(f"{profiles[0]} {c}: sizing executable or compiler differs from qualification")
                per = statistics.median(probe["reps_ns"])
                if per > MAX_DISPATCH_NS:
                    raise run.PatternAttackError(f"{g}/{c}: one dispatch takes {per / 1e6:.0f} ms; refusing to batch")
                batches[(g, c)] = max(1, min(4096, round(TARGET_REP_NS / per)))
        for b in range(blocks):
            for g in geometries:
                for i, c in enumerate(cases):
                    k = (b + i) % len(slots)
                    for slot in slots[k:] + slots[:k]:
                        rows += _timed(session, label, slot, c, spvs[c], g, batches[(g, c)], b, sampler,
                                       qualified[slot.split("#", 1)[0]]["cases"][c])
            # Completed blocks survive a shutdown (2026-10-27: a3-descriptor died in block 3 of 6
            # and its 389 dispatches left no table). Partial rows are evidence, never a summary.
            _write_csv(out_dir / "rows.partial.csv", rows)
    summary = summarize(rows, cases, profiles, geometries, qualified, "baseline")
    for name, data in (("rows.csv", rows), ("summary.csv", summary)):
        _write_csv(out_dir / name, data)
    (out_dir / "rows.partial.csv").unlink(missing_ok=True)
    result = {"label": label, "claim_level": CLAIM, "manifest": str(manifest_path),
              "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
              "qualifications": {p: str(x) for p, x in reports.items()}, "cases": cases, "geometries": geometries,
              "batches": {f"{g}/{c}": n for (g, c), n in batches.items()}, "environment": report.to_dict(),
              "identity": {"sources": run.source_identity(), "orchestration": run.orchestration_identity()},
              "summary": summary, "rows": len(rows)}
    util.write_json(out_dir / "summary.json", result)
    for p in ("summary.json", "summary.csv", "rows.csv"):
        session.record_artifact(out_dir / p, kind="pattern_attack_explore", producer="microbench.pattern_attack.explore")
    return result
