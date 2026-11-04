#!/usr/bin/env python3
"""Tool validation for VK_LAYER_TCC_drawtime (join tooling T1, T5; docs/plans/JOIN_TOOLING_PLAN.md).

Exploratory GPU runs (clock `auto`, no quiet run): these check the tool, not a result.
Each test writes `data/layer_validation/<UTC time>_<test>.json` with its inputs and verdict.

  compute   the mechanisms runner under the layer: (a) batch 8: per-submission span equals the
            runner's own query-pool repetition time (<= 0.5%); (b) batch 1: the layer's dispatch
            duration equals the runner's single-dispatch repetition (<= 2%). The runner's batch
            average includes the barrier gaps between dispatches, which increments exclude.
  graphics  build/tcc_layer/draw_app under RADV_DEBUG=syncshaders: per recording path
            (render pass, dynamic rendering, secondary), draw time linear in the fragment
            loop count (max residual <= 2% of the mean), every draw recorded once. Loop counts
            start at 256: below that a draw is bound by writing the 16 MiB RGBA32F target.
  amplify   draw_app and the mechanisms runner (batch 1) with TCC_AMPLIFY on their pipeline,
            under syncshaders: time vs K linear, slope = the single draw / dispatch time within 3% (T5).
  amplify-replay
            analyse finished serial `tcc capture drawtime` replays, two without and some with
            `--amplify <hash>:K`: the target's time scales with K, the other pipelines' times stay
            within the A/A noise, no GPU reset (T5).
  replay    analyse finished `tcc capture drawtime` replays: event coverage per frame, join
            rate to an inventory (>= 95% of events), overlap overhead vs the mean of no-layer
            replays (<= 3% median frame time), serial busy >= overlap busy per frame, top-of-pipe
            policy (first vs all) share agreement, and the frame mapping against RGP captures.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from analysis import drawtime  # noqa: E402
from launcher import drawlayer  # noqa: E402

OUT = REPO / "data" / "layer_validation"


def save(test: str, result: dict) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    path = OUT / f"{stamp}_{test}.json"
    n = 1
    while path.exists():
        n += 1
        path = OUT / f"{stamp}_{test}_{n}.json"
    result = {"test": test, "layer_build": drawlayer.build_record()["artifacts"], **result}
    path.write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"{test}: {'PASS' if result['passed'] else 'FAIL'} -> {path}")
    return path


def fit(xs, ys):
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    icpt = my - slope * mx
    resid = max(abs(y - (icpt + slope * x)) for x, y in zip(xs, ys))
    return slope, icpt, resid


def run_layer(argv: list[str], out: Path, extra: dict | None = None) -> subprocess.CompletedProcess:
    import os
    env = {**os.environ, **drawlayer.env(out, "overlap"), **(extra or {})}
    return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=300)


def _runner_under_layer(tmp: Path, batch: int, reps: int) -> tuple[dict, list[dict], float, Path, Path]:
    runs = sorted((REPO / "data/microbench/mechanisms/build").glob("*/tcc-mechanisms"))
    spvs = sorted((REPO / "data/microbench/mechanisms/spv").glob("kernel_latency-*/depth64_op0.spv"))
    if not runs or not spvs:
        raise SystemExit("needs a mechanisms runner build and an MB-060 SPIR-V (tcc microbench mechanisms --mode build/static)")
    r = run_layer([str(runs[-1]), "--spv", str(spvs[0]), "--out", str(tmp / "res.json"), "--mode", "time",
                   "--count", "64", "--iterations", "16384", "--warmup", "1", "--repetitions", str(reps),
                   "--batch", str(batch)], tmp / "layer")
    if r.returncode:
        raise SystemExit(f"runner failed: {r.stderr[-2000:]}")
    res = json.loads((tmp / "res.json").read_text())
    data = drawtime.load(tmp / "layer")
    period = float(data["meta"]["timestamp_period_ns"])
    return res, drawtime.attribute(data["events"], period), period, runs[-1], spvs[0]


def test_compute(_args) -> bool:
    checks = {"batch8": [], "batch1": []}
    for name, batch, reps in (("batch8", 8, 5), ("batch1", 1, 8)):
        with tempfile.TemporaryDirectory() as tmp:
            res, rows, period, runner, spv = _runner_under_layer(Path(tmp), batch, reps)
        by_submit: dict[int, list[dict]] = {}
        for e in rows:
            by_submit.setdefault(e["submit"], []).append(e)
        submits = sorted(by_submit)[-reps:]      # earlier submissions: the warm-up
        for s, rep_ns in zip(submits, res["reps_ns"]):
            es = by_submit[s]
            span = (max(e["t1"] for e in es) - min(e["t0"] for e in es if e["t0"])) * period
            durs = [e["dur_ns"] for e in es if e["dur_ns"] is not None]   # top-of-pipe: first action per cb
            dur = statistics.fmean(durs) if len(durs) == len(es) else None
            checks[name].append({"submit": s, "dispatches": len(es), "runner_rep_ns": rep_ns, "layer_span_ns": span,
                                 "span_error": span / rep_ns - 1, "layer_dispatch_ns": dur,
                                 "dispatch_error": dur / (rep_ns / batch) - 1 if dur is not None else None})
    passed = (all(c["dispatches"] == 8 for c in checks["batch8"]) and all(c["dispatches"] == 1 for c in checks["batch1"])
              and all(abs(c["span_error"]) <= 0.005 for c in checks["batch8"])
              and all(abs(c["dispatch_error"]) <= 0.02 for c in checks["batch1"]))
    save("compute", {"passed": passed, "runner": str(runner), "spv": str(spv), "checks": checks,
                     "criteria": "batch 8: span within 0.5% of the runner's repetition; batch 1: dispatch duration within 2%"})
    for name, cs in checks.items():
        for c in cs:
            de = f"{c['dispatch_error']:+.4%}" if c["dispatch_error"] is not None else "n/a (no top-of-pipe)"
            print(f"  {name} submit {c['submit']}: span {c['span_error']:+.4%}, dispatch {de}")
    return passed


def _draw_app(loops: str, out: Path, extra: dict | None = None, repeat: int = 1) -> tuple[list[dict], dict]:
    build = REPO / "build/tcc_layer"
    r = run_layer([str(build / "draw_app"), str(build / "shaders"), loops, str(repeat)], out, extra)
    if r.returncode:
        raise SystemExit(f"draw_app failed: {r.stderr[-2000:]}")
    expect = [json.loads(line) for line in r.stdout.splitlines() if line.strip()]
    return expect, drawtime.load(out)


def test_graphics(_args) -> bool:
    loops = [1, 256, 512, 1024, 2048, 4096]
    repeat = 6                     # repeat 0 warms the GPU clock (exploratory runs stay at `auto`)
    with tempfile.TemporaryDirectory() as tmp:
        expect, data = _draw_app(",".join(map(str, loops)), Path(tmp) / "layer",
                                 {"RADV_DEBUG": "syncshaders", "TCC_DRAWTIME_TOP": "all"}, repeat)
    period = float(data["meta"]["timestamp_period_ns"])
    draws = [e for e in data["events"] if e["kind"] == "draw"]
    # Pair layer events with the app's recording order: per submission, in sequence order
    # (a secondary's draws carry the primary's submission).
    draws.sort(key=lambda e: (e["submit"], e["seq"]))
    # Under `auto` the clock moves between submissions (0.19-0.34 us/loop seen run to run), so
    # each (repeat, variant) submission is fitted on its own: one submission is ~5 ms of
    # contiguous GPU work at one clock. A variant passes on its median residual over repeats.
    per_repeat = 3 * len(loops)
    fits: dict[str, list[dict]] = {}
    for r in range(1, repeat):
        chunk = list(zip(expect, draws))[r * per_repeat:(r + 1) * per_repeat]
        by_variant: dict[str, list] = {}
        for want, got in chunk:
            by_variant.setdefault(want["variant"], []).append((want["loops"], (got["t1"] - got["t0"]) * period / 1e3))
        for v, pts in by_variant.items():
            pts = sorted(pts)[1:]        # the 1-loop draw is first in its pass: it also pays the clear
            slope, icpt, resid = fit([n for n, _ in pts], [t for _, t in pts])
            fits.setdefault(v, []).append({"repeat": r, "points_us": pts, "slope_us_per_loop": slope,
                                           "intercept_us": icpt, "max_resid_pct": 100 * resid / statistics.fmean(t for _, t in pts)})
    checks = {v: {"median_max_resid_pct": statistics.median(f["max_resid_pct"] for f in fs),
                  "median_slope_us_per_loop": statistics.median(f["slope_us_per_loop"] for f in fs), "fits": fs}
              for v, fs in fits.items()}
    passed = (len(draws) == len(expect) == repeat * 3 * len(loops) and set(checks) == {"renderpass", "dynamic", "secondary"}
              and all(c["median_max_resid_pct"] <= 2.0 for c in checks.values()))
    save("graphics", {"passed": passed, "draws_expected": len(expect), "draws_recorded": len(draws), "checks": checks,
                      "criteria": "every draw recorded; repeat 0 discarded (clock warm-up); per repeat and recording path, "
                                  "draw time linear in loops; median over repeats of the max residual <= 2% of the mean"})
    for v, c in checks.items():
        print(f"  {v}: median slope {c['median_slope_us_per_loop']:.4f} us/loop, median max resid {c['median_max_resid_pct']:.2f}% "
              f"(per repeat {[round(f['max_resid_pct'], 2) for f in c['fits']]})")
    return passed


def test_amplify(_args) -> bool:
    # One pipeline (render-pass path, 1024 loops per draw); K = 1, 2, 4, 8 in separate runs.
    with tempfile.TemporaryDirectory() as tmp:
        _, base = _draw_app("1024", Path(tmp) / "k1", {"RADV_DEBUG": "syncshaders", "TCC_DRAWTIME_TOP": "all"})
        gfx = [p for p in base["pipelines"].values() if p["kind"] == "graphics"]
        target = gfx[0]["driver_hash"]
        times = {}
        for k in (1, 2, 4, 8):
            _, data = _draw_app("1024", Path(tmp) / f"amp{k}",
                                {"RADV_DEBUG": "syncshaders", "TCC_DRAWTIME_TOP": "all", "TCC_AMPLIFY": f"{target}:{k}"})
            period = float(data["meta"]["timestamp_period_ns"])
            ev = [e for e in data["events"] if e["kind"] == "draw" and e["submit"] == 1]
            if not ev or ev[0]["repeats"] != k:
                raise SystemExit(f"K={k}: layer did not amplify the render-pass draw ({ev[:1]})")
            times[k] = (ev[0]["t1"] - ev[0]["t0"]) * period / 1e3
        others = [e for e in base["events"] if e["repeats"] != 1]
    ks = sorted(times)
    slope, icpt, resid = fit(ks, [times[k] for k in ks])
    single = times[1]
    err = slope / single - 1
    gfx_ok = abs(err) <= 0.03 and not others and resid / statistics.fmean(times.values()) <= 0.02
    print(f"  graphics K->us {times}; slope {slope:.2f} us vs single {single:.2f} us ({err:+.2%})")
    compute = _amplify_compute()
    passed = gfx_ok and compute["passed"]
    save("amplify", {"passed": passed, "graphics": {"passed": gfx_ok, "pipeline": target, "times_us": times, "slope_us": slope,
                                                    "single_us": single, "slope_vs_single": err},
                     "compute": compute,
                     "criteria": "per kind: time linear in K (max residual <= 2% of the mean), slope within 3% of the K=1 "
                                 "action; nothing amplified without TCC_AMPLIFY. Both under RADV_DEBUG=syncshaders: the "
                                 "layer issues repeats without a barrier, so without it a small dispatch's repeats overlap"})
    return passed


def _amplify_compute() -> dict:
    """The mechanisms runner's dispatch amplified K = 1, 2, 4, 8, with K x batch = 8 dispatches per submission.

    At `auto` the GPU clock follows the load's duty cycle, and amplification changes it: with a fixed
    batch, K=1 ran at ~2.41 ms per dispatch while K=8 stepped through 1.71 and 1.15 ms states (DPM
    levels, 2026-11-04; a 60-batch warm-up did not move K=1). Holding the dispatches per submission
    constant gives every K the same load, so the per-repeat time is comparable.
    """
    runs = sorted((REPO / "data/microbench/mechanisms/build").glob("*/tcc-mechanisms"))
    spvs = sorted((REPO / "data/microbench/mechanisms/spv").glob("kernel_latency-*/depth64_op0.spv"))
    if not runs or not spvs:
        raise SystemExit("needs a mechanisms runner build and an MB-060 SPIR-V")
    argv = [str(runs[-1]), "--spv", str(spvs[0]), "--mode", "time", "--count", "61440", "--iterations", "4096",
            "--warmup", "4", "--repetitions", "8"]
    sync = {"RADV_DEBUG": "syncshaders", "TCC_DRAWTIME_TOP": "all"}
    times, target, unamplified = {}, None, None
    with tempfile.TemporaryDirectory() as tmp:
        for run, k in enumerate((1, 1, 2, 4, 8)):       # the first K=1 run finds the hash and warms the clock
            out = Path(tmp) / f"run{run}_k{k}"
            extra = dict(sync, **({"TCC_AMPLIFY": f"{target}:{k}"} if target else {}))
            r = run_layer([*argv, "--batch", str(8 // k), "--out", str(out / "res.json")], out / "layer", extra)
            if r.returncode:
                raise SystemExit(f"runner failed: {r.stderr[-2000:]}")
            data = drawtime.load(out / "layer")
            period = float(data["meta"]["timestamp_period_ns"])
            ev = [e for e in data["events"] if e["kind"] == "dispatch"]
            if target is None:
                target = next(p["driver_hash"] for p in data["pipelines"].values() if p["kind"] == "compute")
                unamplified = [e for e in ev if e["repeats"] != 1]
                continue
            if not ev or any(e["repeats"] != k for e in ev):
                raise SystemExit(f"K={k}: layer did not amplify the runner's dispatch ({ev[:1]})")
            # the timed repetitions: the last 8 submissions of 8 // k dispatches
            times[k] = statistics.median((e["t1"] - e["t0"]) * period / 1e3 for e in ev[-8 * (8 // k):])
    ks = sorted(times)
    slope, icpt, resid = fit(ks, [times[k] for k in ks])
    err = slope / times[1] - 1
    passed = abs(err) <= 0.03 and not unamplified and resid / statistics.fmean(times.values()) <= 0.02
    print(f"  compute K->us {times}; slope {slope:.2f} us vs single {times[1]:.2f} us ({err:+.2%})")
    return {"passed": passed, "pipeline": target, "runner": str(runs[-1]), "spv": str(spvs[0]), "times_us": times,
            "slope_us": slope, "single_us": times[1], "slope_vs_single": err,
            "max_resid_pct": 100 * resid / statistics.fmean(times.values())}


def test_amplify_replay(args) -> bool:
    """Serial-mode replays: >= 2 without amplification (run-to-run noise) and >= 1 with `--amplify <hash>:K`."""
    base_dir = Path(args.session_root) / "captures" / "replay"
    lo, hi = (int(x) for x in args.frames.split("-"))
    frames = set(range(lo, hi + 1))

    def load(label):
        d = base_dir / label
        rec = json.loads((d / "replay.json").read_text())
        data = drawtime.load(d / "drawtime")
        rows = [r for r in drawtime.attribute(data["events"], float(data["meta"]["timestamp_period_ns"]))
                if r["frame"] in frames]
        table = {a["driver_hash"]: a for a in drawtime.per_pipeline(rows, data["pipelines"])}
        hashes = {p["id"]: p["driver_hash"] for p in data["pipelines"].values()}
        return {"label": label, "rec": rec, "rows": rows, "table": table, "hashes": hashes,
                "amplify": (rec.get("layer") or {}).get("amplify")}

    bases = [load(x) for x in args.base.split(",")]
    amps = [load(x) for x in args.amp.split(",")]
    if len(bases) < 2 or any(b["amplify"] for b in bases) or not all(a["amplify"] for a in amps):
        raise SystemExit("need >= 2 base replays without --amplify and amplified replays with it")
    target = {a["amplify"].split(":")[0] for a in amps}
    if len(target) != 1:
        raise SystemExit(f"amplified replays target different pipelines: {target}")
    target = target.pop()
    t_base = statistics.fmean(b["table"][target]["incr_ns"] for b in bases)
    scaling, repeats_ok = [], True
    for a in amps:
        k = int(a["amplify"].split(":")[1])
        tr = [r for r in a["rows"] if a["hashes"].get(r["pipeline"]) == target]
        repeats_ok &= bool(tr) and all(r["repeats"] == k for r in tr)
        repeats_ok &= all(r["repeats"] == 1 for r in a["rows"] if a["hashes"].get(r["pipeline"]) != target)
        repeats_ok &= len(tr) == bases[0]["table"][target]["events"]
        t = a["table"][target]["incr_ns"]
        scaling.append({"label": a["label"], "k": k, "target_ms": t / 1e6, "ratio": t / t_base, "ratio_vs_k": t / t_base / k - 1})
    ks = [1] + [s["k"] for s in scaling]
    ts = [t_base] + [s["target_ms"] * 1e6 for s in scaling]
    slope, icpt, resid = fit(ks, ts)
    # Other pipelines: the 30 costliest in the first base, each against the base mean; the A/A spread
    # between the two bases is the noise floor.
    others = [h for h in list(bases[0]["table"])[:31] if h != target][:30]
    mean_base = {h: statistics.fmean(b["table"][h]["incr_ns"] for b in bases if h in b["table"]) for h in others}
    aa = [abs(bases[0]["table"][h]["incr_ns"] / bases[1]["table"][h]["incr_ns"] - 1) for h in others
          if h in bases[1]["table"]]
    aa_total = abs(sum(bases[0]["table"][h]["incr_ns"] for h in others)
                   / sum(bases[1]["table"][h]["incr_ns"] for h in others if h in bases[1]["table"]) - 1)
    other_change = []
    for a in amps:
        ch = [abs(a["table"][h]["incr_ns"] / mean_base[h] - 1) for h in others if h in a["table"]]
        tot = abs(sum(a["table"][h]["incr_ns"] for h in others if h in a["table"]) / sum(mean_base.values()) - 1)
        other_change.append({"label": a["label"], "median_abs_change": statistics.median(ch), "total_abs_change": tot,
                             "pipelines": len(ch)})
    noise_med, noise_tot = max(2 * statistics.median(aa), 0.02), max(2 * aa_total, 0.02)
    resets = {r["label"]: (r["rec"]["gpu_reset"], r["rec"]["returncode"]) for r in bases + amps}
    no_fault = all(reset is False and rc == 0 for reset, rc in resets.values())
    passed = (repeats_ok and no_fault and all(abs(s["ratio_vs_k"]) <= 0.15 for s in scaling)
              and resid / statistics.fmean(ts) <= 0.05
              and all(o["median_abs_change"] <= noise_med and o["total_abs_change"] <= noise_tot for o in other_change))
    save("amplify_replay", {"passed": passed, "target": target, "frames": args.frames, "base": args.base, "amp": args.amp,
                            "target_base_ms": t_base / 1e6, "scaling": scaling, "fit_slope_ms": slope / 1e6,
                            "fit_max_resid_pct": 100 * resid / statistics.fmean(ts), "repeats_ok": repeats_ok,
                            "others": other_change, "aa_median_abs": statistics.median(aa), "aa_total_abs": aa_total,
                            "noise_limits": {"median": noise_med, "total": noise_tot}, "resets": resets,
                            "criteria": "every target action carries repeats = K and nothing else is amplified; target "
                                        "time / base time within 15% of K, linear in K (max residual <= 5% of the mean); "
                                        "the 30 costliest other pipelines: median and total |change| vs the base mean within "
                                        "max(2x the A/A spread, 2%); no GPU reset and replay exit 0"})
    print(f"  target {target}: base {t_base / 1e6:.3f} ms; " + "; ".join(
        f"K={s['k']} {s['target_ms']:.3f} ms (x{s['ratio']:.2f})" for s in scaling))
    print(f"  others: {[(o['label'], round(o['median_abs_change'], 4), round(o['total_abs_change'], 4)) for o in other_change]}"
          f" vs limits {noise_med:.4f}/{noise_tot:.4f} (A/A {statistics.median(aa):.4f}/{aa_total:.4f}); resets {resets}")
    return passed


def _measurement_frames(replay_dir: Path) -> list[int]:
    rec = json.loads((replay_dir / "replay.json").read_text())
    return rec["frames"]["frame_durations"] if rec.get("frames") else []


def test_replay(args) -> bool:
    session_root = Path(args.session_root)
    base = session_root / "captures" / "replay"
    overlap, serial, topall = base / args.overlap, base / args.serial, base / args.topall
    nolayers = [base / x for x in args.nolayer.split(",")]
    inv = base / args.inventory / "pipelines.csv"
    res_o = drawtime.report(overlap / "drawtime", inv)
    res_s = drawtime.report(serial / "drawtime", inv)
    res_a = drawtime.report(topall / "drawtime", inv)
    fo, fs = res_o["frames"], res_s["frames"]
    common = sorted(set(fo) & set(fs), key=int)
    per_frame = [{"frame": f, "events_overlap": fo[f]["events"], "events_serial": fs[f]["events"],
                  "busy_overlap_ms": fo[f]["busy_ns"] / 1e6, "busy_serial_ms": fs[f]["busy_ns"] / 1e6} for f in common]
    lo, hi = (int(x) for x in args.frames.split("-"))
    window = slice(lo, hi + 1)   # gfxrecon frame_durations[k] = replay frame k (frame 0 restores state)
    med = lambda d: statistics.median(_measurement_frames(d)[window])
    base_ms = statistics.fmean(med(d) for d in nolayers)
    aa = (max(med(d) for d in nolayers) / min(med(d) for d in nolayers) - 1) if len(nolayers) > 1 else None
    overhead = med(overlap) / base_ms - 1
    same_events = all(p["events_overlap"] == p["events_serial"] for p in per_frame)
    serial_ge = all(p["busy_serial_ms"] >= p["busy_overlap_ms"] * 0.999 for p in per_frame)
    # top-of-pipe policy: shares of the 20 most expensive pipelines (TCC_DRAWTIME_TOP=all as reference)
    sa = {r["driver_hash"]: r["share"] for r in res_a["table"]}
    so = {r["driver_hash"]: r["share"] for r in res_o["table"]}
    top20 = [r["driver_hash"] for r in res_a["table"][:20]]
    share_diff_pp = 100 * max(abs(so.get(h, 0.0) - sa[h]) for h in top20)
    # frame mapping: layer frame k vs the RGP-captured replay frame k of the inventory replay
    inv_meta = json.loads((base / args.inventory / "inventory.json").read_text())
    mapping = [{"replay_frame": c["replay_frame"], "rgp_actions": c["draws"] + c["dispatches"],
                "layer_events": fo.get(str(c["replay_frame"]), {}).get("events")}
               for c in inv_meta["captures"] if str(c["replay_frame"]) in fo]
    mapping_ok = bool(mapping) and all(m["layer_events"] == m["rgp_actions"] for m in mapping)
    passed = (res_o["join"]["events_joined"] >= 0.95 and same_events and serial_ge and abs(overhead) <= 0.03
              and len(common) == hi - lo + 1 and share_diff_pp <= 1.0 and mapping_ok)
    save("replay", {"passed": passed, "overlap": str(overlap), "serial": str(serial), "topall": str(topall),
                    "nolayer": [str(d) for d in nolayers], "inventory": str(inv),
                    "join_overlap": res_o["join"], "join_serial": res_s["join"], "frames": per_frame,
                    "median_frame_ms": {"overlap": med(overlap) / 1e6, "nolayer_mean": base_ms / 1e6,
                                        "serial": med(serial) / 1e6, "topall": med(topall) / 1e6},
                    "overlap_overhead": overhead, "nolayer_aa_spread": aa, "same_events_both_modes": same_events,
                    "serial_busy_ge_overlap": serial_ge, "top_policy_share_diff_pp": share_diff_pp,
                    "frame_mapping": mapping,
                    "criteria": "join >= 95% of events; every layer frame in the range present in overlap and serial with "
                                "the same event count; serial busy >= overlap busy; overlap median frame time within 3% "
                                "of the no-layer mean; top=first vs top=all shares of the 20 costliest pipelines within "
                                "1 percentage point; layer frame k's event count = the RGP capture of replay frame k"})
    print(f"  join {res_o['join']['events_joined']:.1%} events / {res_o['join']['time_joined']:.1%} time; "
          f"overhead {overhead:+.2%} (A/A {aa if aa is None else f'{aa:+.2%}'}); frames {len(common)}; same events {same_events}; "
          f"serial >= overlap {serial_ge}; share diff {share_diff_pp:.2f} pp; mapping {mapping}")
    return passed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="test", required=True)
    sub.add_parser("compute").set_defaults(func=test_compute)
    sub.add_parser("graphics").set_defaults(func=test_graphics)
    sub.add_parser("amplify").set_defaults(func=test_amplify)
    p = sub.add_parser("amplify-replay")
    p.set_defaults(func=test_amplify_replay)
    p.add_argument("--session-root", required=True)
    p.add_argument("--base", required=True, help="comma-separated serial replay labels without --amplify (>= 2)")
    p.add_argument("--amp", required=True, help="comma-separated serial replay labels with --amplify <hash>:K")
    p.add_argument("--frames", required=True, help="layer frames a-b compared")
    p = sub.add_parser("replay")
    p.set_defaults(func=test_replay)
    p.add_argument("--session-root", required=True)
    p.add_argument("--overlap", required=True)
    p.add_argument("--serial", required=True)
    p.add_argument("--nolayer", required=True, help="comma-separated no-layer replay labels (A/A)")
    p.add_argument("--topall", required=True, help="overlap replay with --top all (top-of-pipe policy check)")
    p.add_argument("--inventory", required=True, help="replay label with pipelines.csv (same profile)")
    p.add_argument("--frames", required=True, help="layer frames a-b instrumented in both drawtime replays")
    args = ap.parse_args()
    return 0 if args.func(args) else 1


if __name__ == "__main__":
    sys.exit(main())
