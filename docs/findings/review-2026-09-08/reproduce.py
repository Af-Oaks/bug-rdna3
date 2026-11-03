"""Offline review of recorded P1/P2/P3 artifacts; never runs Vulkan or changes input data."""
from __future__ import annotations
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[3]
INPUTS = {}

def read(path):
    path = ROOT / path
    data = path.read_bytes()
    INPUTS[str(path.relative_to(ROOT))] = hashlib.sha256(data).hexdigest()
    return data.decode()

def rows(path):
    return list(csv.DictReader(read(path).splitlines()))

def keyed(data):
    out = {(r["Pipeline hash"], r["Executable name"]): r for r in data}
    assert len(out) == len(data), "duplicate executable identity"
    return out

def static_review():
    base = "data/sessions/solcesto/20260907-233034_solcesto_experiment-e2-2/stats/"
    arms = {a: keyed(rows(base + "_raw.solcesto." + a + ".csv")) for a in
            ("stock", "stock-wave32", "stock-wave32-novopd")}
    a, b, c = arms.values()
    common = a.keys() & b.keys() & c.keys()
    totals = {label: {metric: sum(int(r[metric]) for r in data.values()) for metric in
              ("VOPD", "VALU", "Instructions", "VGPRs", "Code size", "Latency", "Inverse Throughput")}
              for label, data in arms.items()}
    vgpr = [int(b[k]["VGPRs"]) - int(a[k]["VGPRs"]) for k in common]
    capacity = Counter((int(a[k]["Subgroups per SIMD"]) / (int(a[k]["Subgroup size"])/32),
                        int(b[k]["Subgroups per SIMD"]) / (int(b[k]["Subgroup size"])/32)) for k in common)
    tidy = rows(base + "stats.solcesto.stock.csv")
    corrupted = [(r["Pipeline hash"], t["pipeline_hash"]) for r, t in
                 zip(rows(base + "_raw.solcesto.stock.csv"), tidy, strict=True)
                 if r["Pipeline hash"] != t["pipeline_hash"]]
    return {"rows": {a: len(d) for a,d in arms.items()}, "joined": len(common),
        "union": len(a.keys() | b.keys() | c.keys()), "totals": totals,
        "vopd_presence": dict(Counter(r["Executable name"] for r in b.values() if int(r["VOPD"])>0)),
        "identity_holds": sum(int(c[k]["VALU"])-int(b[k]["VALU"])==int(b[k]["VOPD"]) for k in common),
        "vgpr_increases": sum(d>0 for d in vgpr), "vgpr_mean_all":sum(vgpr)/len(vgpr),
        "vgpr_mean_increased":sum(d for d in vgpr if d>0)/sum(d>0 for d in vgpr),
        "physical_wave_transitions": {str(k):v for k,v in sorted(capacity.items())},
        "tidy_identity_corruptions": corrupted}

def timing_review():
    base = "data/sessions/canary/20260907-234013_canary_p1-004-timing/"
    summary = json.loads(read(base+"canary_timing_summary.json"))
    session = json.loads(read(base+"session.json"))
    paths = [s["argv"][s["argv"].index("--out")+1] for s in session["steps"] if "--out" in s["argv"]]
    unique = set(paths)
    records = [json.loads(read(Path(p).relative_to(ROOT))) for p in sorted(unique)]
    contrasts = {}
    for name, contrast in summary.items():
        if not isinstance(contrast,dict):continue
        x,y = contrast["numerator_arm"],contrast["denominator_arm"]
        ratios=[median(r[x+"_reps_ns"])/median(r[y+"_reps_ns"]) for r in contrast["block_records"]]
        contrasts[name]={"blocks":len(ratios), "median_recomputed":median(ratios),
            "stored_median":contrast["median_ratio"], "same_profile_key":x==y,
            "ci_as_recorded":[contrast["ci_95_lower"],contrast["ci_95_upper"]]}
    report = read("docs/attic/2026-09-08/research-review/docs/findings/current-research/FINDINGS.md")
    checked={}
    for name in ("canary_fp32.comp","canary_fp32.spv","canary_runner.cpp","tcc-canary"):
        path=ROOT/"shaderlab/harness"/name; sha=hashlib.sha256(path.read_bytes()).hexdigest()
        INPUTS[str(path.relative_to(ROOT))]=sha
        checked[name]={"current_sha256":sha,"listed_in_original_report":sha in report}
    return {"recorded_process_calls":len(paths),"unique_output_files":len(unique),
            "overwritten_paths":{str(Path(p).relative_to(ROOT)):n for p,n in Counter(paths).items() if n>1},
            "retained_oracle_passes":sum(r["oracle_passed"] is True for r in records),
            "retained_timed_dispatches":sum(r["repetitions"] for r in records),
            "aco_env_recorded_calls":sum("ACO_DEBUG" in s.get("env_snapshot",{}) for s in session["steps"]),
            "contrasts":contrasts,"current_tool_hash_checks":checked}

def delay_review():
    base=ROOT/"data/sessions"
    files=[]
    for game,session in (("solcesto","20260907-233320_solcesto_p2-delay-audit"),
                         ("remnant2","20260907-233500_remnant2_p2-delay-audit")):
        files.extend(("live_"+game, str(p.relative_to(ROOT)), read(p.relative_to(ROOT)))
                     for p in sorted((base/game/session/"isa/stock").glob("*.comp")))
    archive=json.loads(read("data/archive/rdna3_pipeline_samples.json"))
    files.extend(("archive_"+x["category"],x["blake3_hash"],x["assembly_snippet"]) for x in archive)
    # Encoding-bearing lines exclude NIR and ACO IR, unlike the original prefix-only counter.
    encoded=re.compile(r"^\s*([a-z][a-z0-9_]*)\b.*;\s*[0-9a-fA-F]{8}(?:\s|$)")
    result=[]
    for cohort,identity,text in files:
        ops=[]; hints=[]
        for line in text.splitlines():
            m=encoded.match(line)
            if not m:continue
            op=m.group(1);ops.append(op)
            if op=="s_delay_alu": hints.append(line)
        result.append({"cohort":cohort,"identity":identity,"encoded_instruction_lines":len(ops),
            "s_delay_alu":len(hints),"encoded_program_ends":ops.count("s_endpgm"),
            "nir_or_ir_mixed": "decl_function" in text or "BB" in text and " = " in text,
            "delay_density":len(hints)/len(ops) if ops else None})
    by_cohort={}
    for r in result:
        total=by_cohort.setdefault(r["cohort"],{"records":0,"instructions":0,"hints":0,"program_ends":0})
        total["records"]+=1;total["instructions"]+=r["encoded_instruction_lines"]
        total["hints"]+=r["s_delay_alu"];total["program_ends"]+=r["encoded_program_ends"]
    old=rows("docs/findings/delay-hints/sample_metrics.csv")
    return {"records":result,"cohorts":by_cohort,"original_reported_totals":{
        key:sum(int(r[key]) for r in old) for key in ("total_instructions","s_delay_alu_count")},
        "original_csv_has_file_hash":any("sha" in k.lower() for k in old[0])}

def llvm_review():
    base="data/sessions/solcesto/20260902-185918_solcesto_experiment-e2-6/"
    a=keyed(rows(base+"stats/_raw.solcesto.stock.csv")); b=keyed(rows(base+"stats/_raw.solcesto.stock-llvm.csv"))
    log=read(base+"logs/stats_replay_solcesto.stock-llvm.stderr.log")
    skipped=set(re.findall(r"Graphics pipeline ([0-9a-f]+) is not supported",log))
    missing=a.keys()-b.keys(); missing_pipes={h for h,s in missing}
    invalid=re.findall(r".*Invalid graphics create info.*",log)
    return {"stock_executables":len(a),"llvm_executables":len(b),"joined":len(a.keys()&b.keys()),
        "missing_executables":len(missing),"missing_pipelines":len(missing_pipes),
        "missing_by_stage":dict(Counter(s for h,s in missing)),
        "direct_filter_matches":len(missing_pipes&skipped),
        "unmatched_missing_pipelines":len(missing_pipes-skipped),
        "invalid_create_info_log_count":len(invalid),"log_skipped_pipeline_ids":len(skipped),
        "accounting_warning":"A set difference is not proof of resolver cause; inspect dependency objects/source separately.",
        "original_partition_arithmetic":{"1818_minus_256":1818-256,"140_plus_1425":140+1425}}

def main():
    result={"review_date":"2026-09-08","scope":"offline reproduction, no GPU runs",
            "P1_static":static_review(),"P1_timing":timing_review(),
            "P2":delay_review(),"P3":llvm_review()}
    result["input_sha256"]=INPUTS
    result["review_script_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    path=Path(__file__).with_name("evidence.json")
    path.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({"evidence":str(path.relative_to(ROOT)),"inputs_hashed":len(INPUTS),
         "P1_static":result["P1_static"],"P1_timing":result["P1_timing"],
         "P2_cohorts":result["P2"]["cohorts"],"P3":result["P3"]},indent=2))

if __name__ == "__main__":
    main()
