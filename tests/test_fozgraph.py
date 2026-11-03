"""The eligibility classifier may only remove what it can prove unbuildable.

Built on synthetic stream archives in the real on-disk format. The failure that
matters most is the one-sided one: a pipeline wrongly called ineligible leaves
the coverage denominator and hides a real replayer loss.
"""
import json
import struct
import zlib
from types import SimpleNamespace

import pytest

from shader_extractor import fozgraph

D24S8, D32S8 = 129, 130
RAW_ACCESS_CHAINS_NV, SHADER_INT64 = 5414, 11
LIMITS = fozgraph.DeviceLimits(formats=frozenset({125, D24S8}),
                               capabilities=frozenset({RAW_ACCESS_CHAINS_NV}))
ROOT_KEYS = {0: "applicationInfo", 1: "samplers", 2: "setLayouts", 3: "pipelineLayouts", 4: "shaderModules", 5: "renderPasses",
             6: "graphicsPipelines", 7: "computePipelines", 9: "raytracingPipelines"}


def h(n: int) -> str:
    return f"{n:016x}"


def write_foz(path, entries):
    """entries: (tag, hash, info dict or None for a hash-only whitelist entry)."""
    with open(path, "wb") as fh:
        fh.write(b"\x81FOSSILIZEDB\x00\x00\x00\x06")
        for tag, key, info in entries:
            name = f"{tag:024x}{key}".encode()
            if info is None:
                fh.write(name + struct.pack("<4I", 0, 2, 0, 0))
                continue
            if isinstance(info, bytes):
                raw = info                      # a pre-serialized shader module
            else:
                raw = json.dumps({"version": 6, ROOT_KEYS[tag]: {key: info}}).encode()
            blob = zlib.compress(raw)
            fh.write(name + struct.pack("<4I", len(blob), 2, 0, len(raw)) + blob)
    return path


def varint(words):
    out = bytearray()
    for w in words:
        while True:
            byte, w = w & 0x7F, w >> 7
            out.append(byte | (0x80 if w else 0))
            if not w:
                break
    return bytes(out)


def spirv_module(key, capabilities, extensions=()):
    """A module serialized as Fossilize does: JSON, NUL, varint SPIR-V words."""
    words = [0x07230203, 0x00010600, 0, 100, 0]
    for cap in capabilities:
        words += [(2 << 16) | 17, cap]
    for name in extensions:
        text = name.encode() + b"\0" * (4 - len(name) % 4)
        operands = [int.from_bytes(text[i:i + 4], "little") for i in range(0, len(text), 4)]
        words += [((1 + len(operands)) << 16) | 10, *operands]
    words += [(3 << 16) | 14, 0, 1]             # OpMemoryModel ends the section
    payload = varint(words)
    meta = {"version": 6, "shaderModules": {key: {"varintOffset": 0, "varintSize": len(payload),
                                                   "codeSize": 4 * len(words), "flags": 0}}}
    return json.dumps(meta).encode() + b"\0" + payload


def graphics(*, libraries=(), library=False, render_pass=0, depth=0, layout=1, modules=(10,)):
    p_next = []
    if libraries:
        p_next.append({"sType": 1000290000, "libraries": [h(x) for x in libraries]})
    if depth:
        p_next.append({"sType": 1000044002, "depthAttachmentFormat": depth,
                       "stencilAttachmentFormat": depth})
    return {"flags": 0x800 if library else 0, "basePipelineHandle": h(0),
            "layout": h(layout), "renderPass": h(render_pass),
            "stages": [{"module": h(m), "stage": 1} for m in modules], "pNext": p_next}


BASE = [(3, h(1), {"flags": 0}), (4, h(10), {"varintOffset": 0})]


def reasons(tmp_path, entries):
    df = fozgraph.eligibility(write_foz(tmp_path / "corpus.foz", [*BASE, *entries]), LIMITS)
    return dict(zip(df["pipeline_hash"], df["reason"], strict=True))


def test_a_plain_pipeline_is_eligible(tmp_path):
    assert reasons(tmp_path, [(6, h(100), graphics())]) == {h(100): ""}


def test_a_linked_pipeline_without_its_library_is_missing_its_parent(tmp_path):
    got = reasons(tmp_path, [(6, h(100), graphics(libraries=(200,)))])
    assert got[h(100)] == "missing-parent"


def test_a_hash_only_library_counts_as_missing(tmp_path):
    got = reasons(tmp_path, [(6, h(200), None), (6, h(100), graphics(libraries=(200,)))])
    assert got == {h(100): "missing-parent"}


def test_a_d24_library_blocks_every_pipeline_linking_it(tmp_path):
    got = reasons(tmp_path, [
        (6, h(200), graphics(library=True, depth=D24S8, modules=())),
        (6, h(201), graphics(library=True)),
        (6, h(100), graphics(libraries=(201, 200), modules=())),
        (6, h(101), graphics(libraries=(201,), modules=())),
    ])
    assert got == {h(200): "unsupported-format-dynamic-rendering", h(201): "",
                   h(100): "via-library", h(101): ""}


def test_render_pass_formats_are_judged_against_the_device(tmp_path):
    got = reasons(tmp_path, [
        (5, h(50), {"attachments": [{"format": 44}, {"format": D24S8}]}),
        (5, h(51), {"attachments": [{"format": 44}, {"format": D32S8}]}),
        (6, h(100), graphics(render_pass=50)),
        (6, h(101), graphics(render_pass=51)),
        (6, h(102), graphics(render_pass=52)),
    ])
    assert got == {h(100): "unsupported-format-render-pass", h(101): "",
                   h(102): "missing-render-pass"}


def test_missing_layout_and_module_are_named(tmp_path):
    got = reasons(tmp_path, [(6, h(100), graphics(layout=2)),
                             (7, h(101), {"flags": 0, "layout": h(1),
                                          "stage": {"module": h(11), "stage": 32}})])
    assert got == {h(100): "missing-layout", h(101): "missing-module"}


def test_a_self_referencing_chain_terminates(tmp_path):
    got = reasons(tmp_path, [(6, h(100), graphics(libraries=(101,))),
                             (6, h(101), graphics(libraries=(100,)))])
    assert set(got) == {h(100), h(101)}


def test_the_cache_is_reused_and_rebuilt_for_another_device(tmp_path, monkeypatch):
    foz = write_foz(tmp_path / "corpus.foz",
                    [*BASE, (6, h(100), graphics(depth=D24S8))])
    assert fozgraph.eligibility(foz, LIMITS)["reason"].tolist() == [
        "unsupported-format-dynamic-rendering"]
    calls = []
    real_scan = fozgraph.scan
    monkeypatch.setattr(fozgraph, "scan", lambda p: calls.append(p) or real_scan(p))
    fozgraph.eligibility(foz, LIMITS)
    assert calls == []
    other_device = fozgraph.DeviceLimits(frozenset(), frozenset())
    assert fozgraph.eligibility(foz, other_device)["reason"].tolist() == [""]
    assert len(calls) == 1


def test_summary_counts_each_reason():
    import pandas as pd
    df = pd.DataFrame({"pipeline_hash": ["a", "b", "c"], "kind": "graphics", "library": False,
                       "reason": ["", "via-library", "via-library"]})
    assert fozgraph.summarize(df) == {"pipelines": 3, "eligible": 1,
                                      "ineligible": {"via-library": 2}}


def test_device_formats_come_from_the_radv_device(monkeypatch):
    summary = ("GPU0:\n\tdeviceName = llvmpipe\n\tdriverID = DRIVER_ID_MESA_LLVMPIPE\n"
               "GPU1:\n\tdeviceName = AMD\n\tdriverID = DRIVER_ID_MESA_RADV\n")
    attach = {"VkFormatProperties": {"optimalTilingFeatures": [
        "VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT"]}}
    sampled_only = {"VkFormatProperties": {"optimalTilingFeatures": [
        "VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT"]}}
    formats = {"VK_FORMAT_D16_UNORM": attach, "VK_FORMAT_D32_SFLOAT": attach,
               "VK_FORMAT_S8_UINT": attach, "VK_FORMAT_D16_UNORM_S8_UINT": attach,
               "VK_FORMAT_D32_SFLOAT_S8_UINT": attach, "VK_FORMAT_D24_UNORM_S8_UINT": sampled_only}
    seen = []

    def fake_run(name, args, env=None, timeout=600):
        argv = [name, *args]
        seen.append(argv)
        if argv[1] == "--summary":
            return SimpleNamespace(stdout=summary)
        out = argv[argv.index("-o") + 1]
        with open(out, "w") as fh:
            json.dump({"capabilities": {"device": {
                "formats": formats,
                "extensions": {"VK_EXT_shader_float8": 1, "VK_KHR_swapchain": 70}}}}, fh)
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(fozgraph.foz_mod, "run_tool", fake_run)
    limits = fozgraph.device_limits({"VK_ICD_FILENAMES": "x"})
    assert limits.formats == {125, 129}
    assert 4212 not in limits.capabilities          # float8 exposed
    assert {5414, 5383, 5431} <= limits.capabilities
    assert seen[1][1] == "--json=1"


def test_no_radv_device_is_an_error_not_an_empty_set(monkeypatch):
    monkeypatch.setattr(fozgraph.foz_mod, "run_tool",
                        lambda name, args, **kw: SimpleNamespace(
                            stdout="GPU0:\n\tdriverID = DRIVER_ID_MESA_LLVMPIPE\n"))
    with pytest.raises(fozgraph.FozGraphError, match="no RADV"):
        fozgraph.device_limits()


def test_a_failing_vulkaninfo_is_an_error(monkeypatch):
    def boom(name, args, **kw):
        raise fozgraph.foz_mod.FozError("vulkaninfo failed")
    monkeypatch.setattr(fozgraph.foz_mod, "run_tool", boom)
    with pytest.raises(fozgraph.FozGraphError):
        fozgraph.device_limits()


def test_module_capabilities_are_read_from_varint_spirv():
    head = spirv_module(h(10), [1, SHADER_INT64, RAW_ACCESS_CHAINS_NV],
                        extensions=["SPV_NV_raw_access_chains"])
    assert fozgraph.module_capabilities(head) == {1, SHADER_INT64, RAW_ACCESS_CHAINS_NV}
    assert fozgraph.module_capabilities(b'{"shaderModules": {}}') == set()   # no NUL: unknown
    assert fozgraph.module_capabilities(head[:-30]) <= {1, SHADER_INT64, RAW_ACCESS_CHAINS_NV}


def test_an_nv_only_module_blocks_its_pipelines_and_their_linkers(tmp_path):
    got = reasons(tmp_path, [
        (4, h(11), spirv_module(h(11), [1, RAW_ACCESS_CHAINS_NV])),
        (4, h(12), spirv_module(h(12), [1, SHADER_INT64])),
        (6, h(200), graphics(library=True, modules=(11,))),
        (6, h(100), graphics(libraries=(200,), modules=())),
        (7, h(101), {"flags": 0, "layout": h(1), "stage": {"module": h(12), "stage": 32}}),
    ])
    assert got == {h(200): "unsupported-capability-module", h(100): "via-library", h(101): ""}


def test_a_capability_outside_the_judged_map_is_never_blocking(tmp_path):
    """One-sided: an unjudged capability's loss must stay visible as loss."""
    limits = fozgraph.DeviceLimits(frozenset(), frozenset({SHADER_INT64}))
    foz = write_foz(tmp_path / "corpus.foz", [*BASE,
        (4, h(11), spirv_module(h(11), [SHADER_INT64])),
        (7, h(101), {"flags": 0, "layout": h(1), "stage": {"module": h(11), "stage": 32}})])
    assert fozgraph.eligibility(foz, limits)["reason"].tolist() == [""]


REMAP = fozgraph.DeviceLimits(formats=frozenset(), capabilities=frozenset({RAW_ACCESS_CHAINS_NV}),
                              remapped=frozenset({125, D24S8}))


def test_with_the_remap_d24_pipelines_are_eligible_and_flagged(tmp_path):
    foz = write_foz(tmp_path / "corpus.foz", [*BASE,
        (5, h(50), {"attachments": [{"format": 44}, {"format": D24S8}]}),
        (6, h(200), graphics(library=True, depth=D24S8, modules=())),
        (6, h(100), graphics(libraries=(200,), modules=())),
        (6, h(101), graphics(render_pass=50)),
        (6, h(102), graphics(depth=D32S8))])
    df = fozgraph.eligibility(foz, REMAP).set_index("pipeline_hash")
    assert (df["reason"] == "").all()
    assert df["format_remapped"].to_dict() == {h(200): True, h(100): True, h(101): True,
                                               h(102): False}


def test_device_limits_move_remapped_formats_out_of_the_unsupported_set(monkeypatch):
    summary = "GPU0:\n\tdriverID = DRIVER_ID_MESA_RADV\n"
    attach = {"VkFormatProperties": {"optimalTilingFeatures": [
        "VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT"]}}
    formats = {n: attach for n in fozgraph.DEPTH_STENCIL_FORMATS if "D24" not in n}

    def fake_run(name, args, env=None, timeout=600):
        if args[0] == "--summary":
            return SimpleNamespace(stdout=summary)
        with open(args[args.index("-o") + 1], "w") as fh:
            json.dump({"capabilities": {"device": {"formats": formats, "extensions": {}}}}, fh)
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(fozgraph.foz_mod, "run_tool", fake_run)
    plain = fozgraph.device_limits()
    remapped = fozgraph.device_limits(remap_d24=True)
    assert plain.formats == {125, 129} and plain.remapped == set()
    assert remapped.formats == set() and remapped.remapped == {125, 129}


def _scan_keys(path):
    return {(tag, key) for tag, key, has, _ in fozgraph.iter_entries(path, set()) if has}


def test_subset_keeps_exactly_the_closure_byte_for_byte(tmp_path):
    src = write_foz(tmp_path / "corpus.foz", [
        (0, h(1000), {"applicationInfo": {}}),
        (1, h(900), {"flags": 0}),
        (2, h(800), {"bindings": [{"binding": 0, "immutableSamplers": [h(900)]}]}),
        (3, h(1), {"flags": 0, "setLayouts": [h(800)]}),
        (3, h(2), {"flags": 0, "setLayouts": []}),
        (4, h(10), {"varintOffset": 0}), (4, h(11), {"varintOffset": 0}),
        (5, h(50), {"attachments": [{"format": 44}]}),
        (6, h(200), graphics(library=True, modules=(10,))),
        (6, h(100), graphics(libraries=(200,), modules=(), render_pass=50)),
        (6, h(101), graphics(layout=2, modules=(11,)))])
    out = tmp_path / "subset.foz"
    counts = fozgraph.subset(src, out, {h(100)})
    assert _scan_keys(out) == {(0, h(1000)), (1, h(900)), (2, h(800)), (3, h(1)), (4, h(10)),
                               (5, h(50)), (6, h(200)), (6, h(100))}
    assert counts == {0: 1, 1: 1, 2: 1, 3: 1, 4: 1, 5: 1, 6: 2}
    original = src.read_bytes()
    body = out.read_bytes()[16:]
    while body:                                   # every copied entry is a verbatim slice
        size = struct.unpack("<I", body[40:44])[0]
        entry, body = body[:56 + size], body[56 + size:]
        assert entry in original


def test_subset_refuses_unknown_pipelines(tmp_path):
    src = write_foz(tmp_path / "corpus.foz", [*BASE, (6, h(100), graphics())])
    with pytest.raises(fozgraph.FozGraphError, match="not in"):
        fozgraph.subset(src, tmp_path / "out.foz", {h(100), h(999)})
