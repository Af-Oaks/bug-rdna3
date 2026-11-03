"""CPU checks for the mechanisms ladders: definitions, every shader builds, gates and summary math."""

import json
import shutil
import struct
from pathlib import Path

import pytest

from microbench.mechanisms import explore, oracle, run

HERE = Path(__file__).resolve().parents[1]


def test_lane_stride_addresses_are_in_bounds_and_separate_lanes():
    ladder = explore.definition()["ladders"]["MB-027"]
    elements = 1 << ladder["fixed"]["WSET_LOG2"]
    assert (16 << ladder["probe_log2"]) == elements * 16
    for stride in ladder["values"]:
        for group in (0, 1, 959):
            for iteration in (0, 3, 65535):
                indices = [((group * 64 * stride + lane * stride + iteration * 4096) & (elements - 1))
                           for lane in range(64)]
                assert len(set(indices)) == 64
                assert all(0 <= index < elements for index in indices)
        assert [(lane * stride) & (elements - 1) for lane in range(4)] == [0, stride, 2 * stride, 3 * stride]


def test_address_sensitive_stride_oracle_rejects_constant_address():
    ladder = explore.definition()["ladders"]["MB-028"]
    for stride in ladder["values"]:
        for gid in range(64):
            expected_total = [0, 0]
            faulty_total = [0, 0]
            for iteration in range(64):
                index = (gid * stride + iteration * 67) & 63
                expected = oracle.inputs(index)[2:]
                actual = oracle.inputs(index)[2:]
                wrong = oracle.inputs(0)[2:]
                for lane in range(2):
                    expected_total[lane] += actual[lane] - expected[lane]
                    faulty_total[lane] += wrong[lane] - expected[lane]
            assert expected_total == [0, 0]
            assert faulty_total != [0, 0]
    for count in (4096, 65536):
        for stride in ladder["values"]:
            indices = [(lane * stride) & (count - 1) for lane in range(64)]
            assert len(set(indices)) == 64


def test_address_sensitive_ladder_rejects_non_power_of_two_count(tmp_path, monkeypatch):
    spec = explore.definition()
    spec["cases"]["stride_full"]["count"] = 65535
    (tmp_path / "ladders.json").write_text(json.dumps(spec), encoding="utf-8")
    monkeypatch.setattr(explore, "HERE", tmp_path)
    monkeypatch.setattr(explore.Path, "is_file", lambda self: True)
    with pytest.raises(run.MechanismsError, match="power of two"):
        explore.definition()


def test_distinct_select_closed_form_and_inverted_predicate():
    # Exercise both lane parities, both choices, and distinct low/high bits.
    # This loop is deliberately in the test, not in the production oracle.
    def bits(x):
        return struct.unpack("<I", struct.pack("<f", x))[0]

    for gid in range(64):
        for n in (4, 64):
            for low in (oracle.step_z(gid), oracle.step_w(gid)):
                total = inverted = 0
                for phase in range(n):
                    bit = (gid + phase) & 1
                    high = low + 1 + (phase & 1)
                    mask = (-bit) & 0xFFFFFFFF
                    selected = (bits(high) & mask) | (bits(low) & (~mask & 0xFFFFFFFF))
                    assert selected == bits(high if bit else low)
                    total += high if bit else low
                    inverted += low if bit else high
                correction = (n // 2) * (2 - (gid & 1))
                assert total - correction == n * low
                assert inverted - correction != n * low


def test_every_ladder_is_well_formed_and_its_cases_are_multiples_of_its_step():
    spec = explore.definition()
    for mb, lad in spec["ladders"].items():
        assert lad["reference"] in lad["profiles"], mb
        for case in lad["cases"]:
            c = spec["cases"][case]
            oracle.validate_case(int(c["count"]), int(c["iterations"]))
            assert int(c["iterations"]) % int(lad["step"]) == 0, (mb, case)
    for slot in {p for lad in spec["ladders"].values() for p in lad["profiles"]}:
        profile, size = explore.split_slot(slot)
        assert size in (0, 32, 64)
        assert (HERE.parents[2] / "config/profiles" / f"{profile}.toml").is_file(), profile
    assert explore.split_slot("stock@32#twin") == ("stock", 32) and explore.split_slot("stock-wave32") == ("stock-wave32", 0)


class _Session:
    """The two Session calls run_recorded makes, writing under a temporary root."""

    def __init__(self, root: Path):
        self.root = root
        self.steps = []

    def subdir(self, name: str) -> Path:
        return self.root / name

    def record_step(self, step, argv, returncode, **extra):
        self.steps.append((step, returncode))


@pytest.mark.skipif(not shutil.which("glslangValidator") or not shutil.which("spirv-val"), reason="no shader tools")
def test_shader_cache_separates_target_and_compiler_and_checks_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "artifacts_root", lambda: tmp_path / "artifacts")
    session = _Session(tmp_path)
    args = (session, "kernel_occupancy.comp", {"BOUND": 0, "LDS_BYTES": 0})
    first = run.variant_spv(*args, "vulkan1.0")
    assert run.variant_spv(*args, "vulkan1.0") == first
    other_target = run.variant_spv(*args, "vulkan1.1")
    assert other_target != first

    original_which = shutil.which
    compiler = Path(original_which("glslangValidator")).resolve()
    wrapper = tmp_path / "other-glslang"
    wrapper.write_text(f'#!/bin/sh\nexec "{compiler}" "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    monkeypatch.setattr(shutil, "which", lambda name: str(wrapper) if name == "glslangValidator" else original_which(name))
    other_compiler = run.variant_spv(*args, "vulkan1.0")
    assert other_compiler != first
    wrapper.write_text(f'#!/bin/sh\n# changed tool identity\nexec "{compiler}" "$@"\n', encoding="utf-8")
    changed_compiler = run.variant_spv(*args, "vulkan1.0")
    assert changed_compiler != other_compiler
    metadata = other_compiler.with_suffix(".json")
    data = json.loads(metadata.read_text(encoding="utf-8"))
    data["identity"]["target_env"] = "vulkan1.1"
    metadata.write_text(json.dumps(data), encoding="utf-8")
    wrapper.write_text(f'#!/bin/sh\nexec "{compiler}" "$@"\n', encoding="utf-8")
    with pytest.raises(run.MechanismsError, match="identity or artifact"):
        run.variant_spv(*args, "vulkan1.0")


@pytest.mark.skipif(not shutil.which("glslangValidator") or not shutil.which("spirv-val"), reason="no glslang")
def test_every_ladder_value_compiles_and_validates(tmp_path):
    from core import provenance
    session = _Session(tmp_path)
    spec = explore.definition()
    for mb, lad in spec["ladders"].items():
        env = ["--target-env", lad["target_env"]] if lad.get("target_env") else []
        for v in lad["values"]:
            defs = [f"-D{k}={x}" for k, x in {**lad.get("fixed", {}), lad["variable"]: v}.items()]
            spv = tmp_path / f"{mb}_{v}.spv"
            built = provenance.run_recorded(session, f"{mb}_{v}", ["glslangValidator", "-V", *env, *defs,
                                                                   str(HERE / lad["kernel"]), "-o", str(spv)])
            assert built.returncode == 0, (mb, v)
            assert provenance.run_recorded(session, f"{mb}_{v}_val", ["spirv-val", *env, str(spv)]).returncode == 0


ASM = """
  s_clause 0x1                                      ; bfa00001
  buffer_load_b128 v[0:3], v4, s[0:3], 0 offen       ; e05c0000 80000004
  s_waitcnt vmcnt(0)                                 ; bf8903f7
  v_dual_fmac_f32 v5, v5, v7 :: v_dual_fmac_f32 v4, v4, v6 ; ca000000 05040e06
  s_waitcnt_depctr 0xfffe                            ; bf88fffe
  s_cbranch_scc1 BB1                                 ; bfa20003
BB1:
  s_endpgm                                           ; bfb00000
"""


def test_signature_and_mnemonic_counts_read_opcodes_not_comments():
    assert explore.signature_count(ASM, "buffer_load|global_load") == 1
    assert explore.signature_count(ASM, "^s_cbranch") == 1
    counts = explore.mnemonic_counts(ASM)
    assert counts["s_waitcnt_depctr"] == 1 and counts["s_clause"] == 1 and "BB1" not in counts


def test_the_code_digest_uses_encodings_so_operand_spelling_does_not_matter():
    a = explore.code_digest(ASM)
    b = explore.code_digest(ASM.replace("v[0:3]", "v[0:3].l"))
    assert a == b
    assert explore.code_digest(ASM.replace("bf88fffe", "bf880000")) != a


def test_repeat_annotations_affect_digest_and_instruction_counts():
    instruction = "v_add_f32_e32 v0, v0, v1 ; 06000200"
    compressed = f"BB0:\n{instruction}\n(then repeated 2 times)\n"
    expanded = "BB0:\n" + (instruction + "\n") * 3
    assert explore.code_digest(compressed) == explore.code_digest(expanded)
    assert explore.code_digest(compressed) != explore.code_digest(f"BB0:\n{instruction}\n")
    assert explore.signature_count(compressed, "v_add_f32") == 3
    assert explore.mnemonic_counts(compressed)["v_add_f32_e32"] == 3
    for invalid in ("(then repeated 1 times)", f"{instruction}\n(then repeated 99999 times)",
                    f"{instruction}\n(then repeated x times)"):
        with pytest.raises(run.MechanismsError, match="repeated-instruction"):
            explore.code_digest(invalid)


def _rows(values, slots, base, effect):
    rows = []
    for b in range(4):
        for v in values:
            for s in slots:
                for rep in range(2):
                    ns = base * effect.get((v, s), 1.0) * (1 + 0.001 * ((b + rep) % 3))
                    rows.append({"block": b, "case": "full", "value": v, "slot": s, "profile": s.split("#")[0],
                                 "rep": rep, "gpu_ns_per_dispatch": ns, "cycles_steady_per_dispatch": ns * 2.0,
                                 "steady_mhz": 2000.0, "power_mean_w": 100.0, "umc_activity_mean": 1.0})
    return rows


def _static(values, profiles, same=()):
    return [{"value": v, "profile": p, "subgroup_size": 32 if ("wave32" in p or p in same) else 64,
             "code_sha256": "ref" if (p in same or "wave32" in p) else p, "signature": 3, "VOPD": 0, "VGPRs": 8,
             "Subgroups per SIMD": 16, "Instructions": 40, "depctr": 0, "waitcnt": 1, "clause": 0}
            for v in values for p in profiles]


def test_summary_reads_effects_against_the_twin_and_ratios_against_the_first_value():
    lad = {"cases": ["full"], "values": [0, 1], "profiles": ["stock", "stock-wave32"], "reference": "stock-wave32"}
    slots = ["stock", "stock-wave32", "stock-wave32#twin"]
    rows = _rows([0, 1], slots, 1000.0, {(0, "stock"): 1.5, (1, "stock"): 1.5, (1, "stock-wave32"): 2.0,
                                          (1, "stock-wave32#twin"): 2.0})
    out = {(r["value"], r["slot"]): r for r in explore.summarize(rows, _static([0, 1], lad["profiles"]), lad)}
    assert out[(0, "stock")]["reading"] == "slower than reference"
    assert out[(0, "stock")]["ratio_vs_reference"]["median"] == pytest.approx(1.5, rel=0.01)
    assert out[(0, "stock-wave32#twin")]["reading"] == "A/A noise floor"
    assert out[(1, "stock-wave32")]["ratio_vs_first_value"]["median"] == pytest.approx(2.0, rel=0.01)
    same = {(r["value"], r["slot"]): r for r in explore.summarize(rows, _static([0, 1], lad["profiles"], same=("stock",)), lad)}
    assert same[(0, "stock")]["reading"].startswith("null control")


def test_timing_is_refused_outside_the_exploratory_entry_point(tmp_path):
    with pytest.raises(run.MechanismsError, match="exploratory"):
        run.dispatch(None, "stock", "x", tmp_path / "k.spv", 64, 64, mode="time")


def test_heap_descriptors_follow_the_kernel_define_and_controls_have_none():
    lad = explore.definition()["ladders"]["MB-025"]
    assert explore._heap(lad, 16384) == 16384
    assert explore._heap(explore.definition()["ladders"]["MB-024"], 4) == 0
    assert explore._heap({"step": 8, "memory": "host"}, 0) == 0
    # The heap indexes the probe: every MB-025 ladder must bind one.
    for mb in ("MB-025", "MB-025b", "MB-025c"):
        assert explore._probe(explore.definition()["ladders"][mb])[1] == 4096, mb
