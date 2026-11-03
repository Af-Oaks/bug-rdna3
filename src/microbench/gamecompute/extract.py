"""Extract a title's recorded compute pipelines into executable manifests.

Why (2026-10-25, user decision "compute pipelines only"): the static study
replays every pipeline but never runs one. This turns each recorded compute
pipeline of a corpus into the exact objects the game created -- SPIR-V, entry
point, specialization data, set layouts with their flags, binding flags and
mutable type lists, push-constant size and pipeline creation flags -- so the
runner can recreate it unchanged and dispatch it on null descriptors.

Each pipeline lands in data/microbench/gamecompute/<game>/<pipeline_hash>/ as
`shader.spv` (validated by spirv-val) and `pipeline.txt`, a line-oriented
manifest the C++ runner reads without a JSON parser:

    entry <name>
    pipeline_flags <u32>
    flags2 <u64>                 (VkPipelineCreateFlags2CreateInfoKHR, 0 if absent)
    push <bytes>
    pushrange <offset> <size> <stageFlags>     (one per recorded range)
    spec_entry <constantID> <offset> <size>    (zero or more)
    spec_data <hex>                            (absent without specialization)
    set <index> <flags> <bindings>
    binding <binding> <type> <count> <stageFlags> <bindingFlags>
    mutable <binding> <n> <type>...            (only for MUTABLE_EXT bindings)
"""

from __future__ import annotations

import base64
import json
import struct
import zlib
from pathlib import Path

from core import paths, provenance, util
from core.errors import TccError

_MAGIC = b"\x81FOSSILIZEDB"
_HEAD = 40 + 16
_DEFLATE = 2
TAG_SET_LAYOUT, TAG_PIPELINE_LAYOUT, TAG_MODULE, TAG_COMPUTE = 2, 3, 4, 7
STYPE_BINDING_FLAGS = 1000161000           # VkDescriptorSetLayoutBindingFlagsCreateInfo
STYPE_MUTABLE_LISTS = 1000351002           # VkMutableDescriptorTypeCreateInfoEXT
STYPE_FLAGS2 = 1000470005                  # VkPipelineCreateFlags2CreateInfoKHR
DESCRIPTOR_MUTABLE = 1000351000


class ExtractError(TccError):
    pass


def root() -> Path:
    return paths.data_dir() / "microbench" / "gamecompute"


def decode_varint(buffer: bytes, words: int) -> list[int]:
    """Fossilize's SPIR-V encoding: one little-endian base-128 varint per word."""
    out, offset = [], 0
    for _ in range(words):
        w, shift = 0, 0
        while True:
            if offset >= len(buffer) or shift >= 32:
                raise ExtractError("truncated or oversized varint in a shader module")
            byte = buffer[offset]
            offset += 1
            w |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                break
        out.append(w)
    if offset != len(buffer):
        raise ExtractError("varint stream longer than the module's codeSize")
    return out


def read_corpus(foz_path: Path) -> dict[int, dict[str, object]]:
    """Every payload entry of the four tags, keyed by tag then hash (modules as SPIR-V bytes)."""
    found: dict[int, dict[str, object]] = {t: {} for t in (TAG_SET_LAYOUT, TAG_PIPELINE_LAYOUT,
                                                         TAG_MODULE, TAG_COMPUTE)}
    with open(foz_path, "rb") as fh:
        if fh.read(16)[:12] != _MAGIC:
            raise ExtractError(f"{foz_path} is not a Fossilize stream archive")
        while True:
            head = fh.read(_HEAD)
            if len(head) < _HEAD:
                break
            tag, key = int(head[:24], 16), head[24:40].decode("ascii")
            size, fmt, _crc, uncompressed = struct.unpack("<4I", head[40:])
            if tag not in found or not uncompressed:
                fh.seek(size, 1)
                continue
            blob = fh.read(size)
            raw = zlib.decompress(blob) if fmt == _DEFLATE else blob
            if tag == TAG_MODULE:
                meta, _, varint = raw.partition(b"\0")
                info = json.loads(meta)["shaderModules"][key]
                start = int(info["varintOffset"])
                words = decode_varint(varint[start:start + int(info["varintSize"])], int(info["codeSize"]) // 4)
                found[tag][key] = struct.pack(f"<{len(words)}I", *words)
                continue
            doc = json.loads(raw)
            for section in ("setLayouts", "pipelineLayouts", "computePipelines"):
                found[tag].update(doc.get(section, {}))
    return found


def manifest(pipeline: dict, layouts: dict, sets: dict) -> list[str]:
    """The runner's line manifest for one compute pipeline (see the module docstring)."""
    stage = pipeline["stage"]
    lines = [f"entry {stage['name']}", f"pipeline_flags {int(pipeline.get('flags', 0))}"]
    flags2 = next((int(n["flags"]) for n in pipeline.get("pNext", []) if n["sType"] == STYPE_FLAGS2), 0)
    lines.append(f"flags2 {flags2}")
    layout = layouts[pipeline["layout"]]
    lines.append(f"push {max((int(r['offset']) + int(r['size']) for r in layout['pushConstantRanges']), default=0)}")
    for r in layout["pushConstantRanges"]:
        lines.append(f"pushrange {int(r['offset'])} {int(r['size'])} {int(r['stageFlags'])}")
    spec = stage.get("specializationInfo")
    if spec:
        for e in spec["mapEntries"]:
            lines.append(f"spec_entry {int(e['constantID'])} {int(e['offset'])} {int(e['size'])}")
        lines.append(f"spec_data {base64.b64decode(spec['data']).hex()}")
    for index, set_hash in enumerate(layout["setLayouts"]):
        s = sets[set_hash]
        flags = next((n["bindingFlags"] for n in s.get("pNext", []) if n["sType"] == STYPE_BINDING_FLAGS), None)
        mutable = next((n["mutableDescriptorTypeLists"] for n in s.get("pNext", [])
                        if n["sType"] == STYPE_MUTABLE_LISTS), None)
        lines.append(f"set {index} {int(s['flags'])} {len(s['bindings'])}")
        for i, b in enumerate(s["bindings"]):
            lines.append(f"binding {int(b['binding'])} {int(b['descriptorType'])} {int(b['descriptorCount'])} "
                         f"{int(b['stageFlags'])} {int(flags[i]) if flags else 0}")
            if int(b["descriptorType"]) == DESCRIPTOR_MUTABLE:
                types = mutable[i] if mutable and i < len(mutable) else []
                lines.append(f"mutable {int(b['binding'])} {len(types)} " + " ".join(str(int(t)) for t in types))
    return lines


def extract(session, game: str) -> dict:
    corpus = paths.data_dir() / "corpus" / game / "corpus.foz"
    if not corpus.is_file():
        raise ExtractError(f"no merged corpus for {game}: {corpus}")
    found = read_corpus(corpus)
    out_dir = root() / game
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, skipped = [], {}
    for phash, p in sorted(found[TAG_COMPUTE].items()):
        module = found[TAG_MODULE].get(p["stage"]["module"])
        if module is None or p["layout"] not in found[TAG_PIPELINE_LAYOUT]:
            skipped[phash] = "missing module or layout"
            continue
        layout = found[TAG_PIPELINE_LAYOUT][p["layout"]]
        if any(s not in found[TAG_SET_LAYOUT] for s in layout["setLayouts"]):
            skipped[phash] = "missing set layout"
            continue
        d = out_dir / phash
        d.mkdir(exist_ok=True)
        spv = d / "shader.spv"
        spv.write_bytes(module)
        if provenance.run_recorded(session, f"gamecompute_spirv_val_{game}_{phash}",
                                   # vkd3d-proton relies on scalarBlockLayout (Vulkan 1.2,
                                   # supported here); without the flag 37 of 132 AC6 modules
                                   # fail only the default std430 alignment rules.
                                   ["spirv-val", "--target-env", "vulkan1.3", "--scalar-block-layout",
                                    str(spv)], timeout=60).returncode:
            skipped[phash] = "spirv-val rejected the decoded module"
            continue
        (d / "pipeline.txt").write_text("\n".join(manifest(p, found[TAG_PIPELINE_LAYOUT],
                                                           found[TAG_SET_LAYOUT])) + "\n", encoding="utf-8")
        rows.append({"pipeline_hash": phash, "module_hash": p["stage"]["module"],
                     "spv_sha256": provenance.sha256_file(spv), "dir": str(d)})
    record = {"game": game, "corpus": str(corpus), "corpus_sha256": provenance.sha256_file(corpus),
              "pipelines": rows, "skipped": skipped}
    util.write_json(out_dir / "extract.json", record)
    return record
