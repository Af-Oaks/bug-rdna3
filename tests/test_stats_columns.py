"""Guards analysis/stats.py's column classification.

Both cases below are real bugs that reached a stats table. Neither raised: the
column existed, held a number, and was wrong.
"""

from __future__ import annotations

from analysis.stats import _classify_column, load_stats_csv

REAL_HEADER = (
    "Database,Pipeline type,Pipeline hash,PSO wall duration (ns),PSO duration (ns),"
    "Stage duration (ns),Executable name,Subgroup size,Driver pipeline hash,SGPRs,VGPRs,"
    "Spilled SGPRs,Spilled VGPRs,Code size,LDS size,Scratch size,Subgroups per SIMD,"
    "Combined inputs,Combined outputs,Hash,Instructions,Copies,Branches,Latency,"
    "Inverse Throughput,VMEM Clause,SMEM Clause,Pre-Sched SGPRs,Pre-Sched VGPRs,"
    "VALU,SALU,VMEM,SMEM,VOPD"
)


def test_driver_pipeline_hash_does_not_shadow_pipeline_hash():
    """`Driver pipeline hash` contains the substring `pipeline hash`. Tested
    second, every row's pipeline_hash becomes the driver's internal 0x-prefixed
    value and every join against fossilize-list output silently returns nothing."""
    assert _classify_column("Driver pipeline hash") == "driver_pipeline_hash"
    assert _classify_column("Pipeline hash") == "pipeline_hash"


def test_pre_sched_vgprs_is_not_recorded_as_final_vgprs():
    """`Pre-Sched VGPRs` contains `vgpr`. Classified as vgprs, scheduling-time
    pressure gets recorded as final register usage -- and register usage is what
    the occupancy hypothesis rests on."""
    assert _classify_column("Pre-Sched VGPRs") is None
    assert _classify_column("Pre-Sched SGPRs") is None
    assert _classify_column("VGPRs") == "vgprs"
    assert _classify_column("SGPRs") == "sgprs"


def test_thesis_signal_columns_are_promoted_not_buried_in_extra():
    """subgroup_size and vopd must be first-class: compare.py and mine.py cannot
    see inside the `extra` JSON blob, and VOPD only exists on wave32."""
    for header, expected in [
        ("Subgroup size", "subgroup_size"),
        ("Subgroups per SIMD", "max_waves"),
        ("VOPD", "vopd"),
        ("VALU", "valu"),
        ("Inverse Throughput", "inverse_throughput"),
        ("Spilled VGPRs", "spilled_vgprs"),
    ]:
        assert _classify_column(header) == expected, header


def test_real_header_maps_every_thesis_column_exactly_once():
    fields = [_classify_column(h) for h in REAL_HEADER.split(",")]
    named = [f for f in fields if f]
    assert len(named) == len(set(named)), "a column was classified twice"
    for required in ("pipeline_hash", "stage", "vgprs", "vopd", "valu",
                     "subgroup_size", "max_waves", "inverse_throughput"):
        assert required in named, required


def test_unrecognised_columns_land_in_extra_and_are_never_dropped(tmp_path):
    """REPOCONTEXT: unrecognised CSV columns go to `extra`, never get dropped --
    the tolerance that lets a Fossilize version bump degrade instead of break."""
    csv = tmp_path / "s.csv"
    csv.write_text("Pipeline hash,Executable name,VGPRs,Some Future Column\n"
                   "abc123,compute,48,hello\n", encoding="utf-8")
    df = load_stats_csv(csv, driver="stock")
    assert df.loc[0, "vgprs"] == 48
    assert "Some Future Column" in df.loc[0, "extra"]
