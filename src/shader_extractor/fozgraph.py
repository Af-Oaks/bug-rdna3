"""Which pipelines of a database this device can replay at all, read from the database.

Coverage is replayed pipelines over replayable ones, and "replayable" was first
taken to mean "carries a payload". cs2 showed that is not enough (2026-10-07):
its Steam precache, recorded on other vendors' GPUs, held 1,515,031 graphics
pipelines of which 792,249 can be built on this device. The rest are not
replayer losses:

* **missing parent** -- a linked pipeline whose graphics-pipeline-library parts
  (or derivative base) are not in the database. Nobody can build it.
* **unsupported depth/stencil format** -- a render pass or dynamic-rendering
  state with a format this device cannot attach (RADV on RDNA3 has no D24
  formats at all). The game would never create it on this GPU either.
* **via library** -- a pipeline that links a part that is itself blocked.

Counting those in the denominator made cs2 read 52.5% when the replayer built
99.7% of what this GPU can build. The classification is deliberately one-sided:
it removes from the denominator only what it can prove unbuildable, from the
database's own references and the device's own format table. Anything it cannot
prove stays eligible and counts against coverage if it is lost.

Formats other than depth/stencil attachments, missing device features and
extension gaps are not classified; their losses remain visible as loss.
"""

from __future__ import annotations

import json
import struct
import subprocess
import tempfile
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from core import util
from core.errors import TccError
from shader_extractor import foz as foz_mod

#: Bump when the classification rules change; cached tables keyed on it are rebuilt.
SCANNER_VERSION = 3   # 2: shader-module capabilities; 3: format_remapped column (2026-10-08)

_MAGIC = b"\x81FOSSILIZEDB"
_ENTRY_HEAD = 40 + 16                  # 40 hex chars of tag+hash, then PayloadHeader
_DEFLATE = 2
_ZERO = "0" * 16

TAG_LAYOUT, TAG_MODULE, TAG_RENDER_PASS = 3, 4, 5
PIPELINE_TAGS = {6: "graphics", 7: "compute", 9: "raytracing"}

_LIBRARY_BIT = 0x800                   # VK_PIPELINE_CREATE_LIBRARY_BIT_KHR
_STYPE_LIBRARY_INFO = 1000290000       # VkPipelineLibraryCreateInfoKHR
_STYPE_RENDERING_INFO = 1000044002     # VkPipelineRenderingCreateInfo

#: VkFormat values of every depth/stencil format, by vulkaninfo's name for it.
DEPTH_STENCIL_FORMATS = {
    "VK_FORMAT_D16_UNORM": 124, "VK_FORMAT_X8_D24_UNORM_PACK32": 125,
    "VK_FORMAT_D32_SFLOAT": 126, "VK_FORMAT_S8_UINT": 127,
    "VK_FORMAT_D16_UNORM_S8_UINT": 128, "VK_FORMAT_D24_UNORM_S8_UINT": 129,
    "VK_FORMAT_D32_SFLOAT_S8_UINT": 130,
}

#: SPIR-V capabilities judged against the device, by the extension that provides
#: them. All vendor-specific: vkd3d-proton emits RawAccessChainsNV on NVIDIA, and
#: modules recorded there reach Steam's precache (peak: 4,529 rejected modules).
#: A capability absent from this map is never judged -- its loss stays visible.
CAPABILITY_EXTENSIONS = {
    4212: "VK_EXT_shader_float8",                      # Float8EXT
    4213: "VK_EXT_shader_float8",                      # Float8CooperativeMatrixEXT
    5383: "VK_NV_ray_tracing_invocation_reorder",      # ShaderInvocationReorderNV
    5414: "VK_NV_raw_access_chains",                   # RawAccessChainsNV
    5430: "VK_NV_cooperative_matrix2",                 # CooperativeMatrixReductionsNV
    5431: "VK_NV_cooperative_matrix2",                 # CooperativeMatrixConversionsNV
    5432: "VK_NV_cooperative_matrix2",                 # CooperativeMatrixPerElementOperationsNV
    5433: "VK_NV_cooperative_matrix2",                 # CooperativeMatrixTensorAddressingNV
    5434: "VK_NV_cooperative_matrix2",                 # CooperativeMatrixBlockLoadsNV
    5439: "VK_NV_cooperative_matrix2",                 # TensorAddressingNV
}
_OP_EXTENSION, _OP_CAPABILITY = 10, 17
_MODULE_HEAD_BYTES = 64 * 1024         # capabilities lead the module; never needs more

#: Reasons a pipeline is not eligible. The empty string means eligible.
REASONS = ("missing-parent", "missing-render-pass", "missing-layout", "missing-module",
           "unsupported-format-render-pass", "unsupported-format-dynamic-rendering",
           "unsupported-capability-module", "via-library")


class FozGraphError(TccError):
    """An unreadable database or an undeterminable device format table."""


def iter_entries(foz_path: Path, decode_tags: set[int]
                 ) -> Iterator[tuple[int, str, bool, dict | bytes | None]]:
    """Every entry of a stream archive as (tag, hash, has_payload, decoded or None).

    Only entries in `decode_tags` with a payload are decoded; the rest are skipped
    by seeking. Hash-only whitelist entries have no payload. Shader modules are
    JSON + NUL + varint SPIR-V, so they decode to the leading bytes only (enough
    for the capability section) instead of a parsed document.
    """
    with open(foz_path, "rb") as fh:
        if fh.read(16)[:12] != _MAGIC:
            raise FozGraphError(f"{foz_path} is not a Fossilize stream archive")
        while True:
            head = fh.read(_ENTRY_HEAD)
            if len(head) < _ENTRY_HEAD:
                return
            tag, key = int(head[:24], 16), head[24:40].decode("ascii")
            size, fmt, _crc, uncompressed = struct.unpack("<4I", head[40:])
            if tag not in decode_tags or not uncompressed:
                fh.seek(size, 1)
                yield tag, key, bool(uncompressed), None
                continue
            blob = fh.read(size)
            if tag == TAG_MODULE:
                head = (zlib.decompressobj().decompress(blob, _MODULE_HEAD_BYTES)
                        if fmt == _DEFLATE else blob[:_MODULE_HEAD_BYTES])
                yield tag, key, True, head
                continue
            yield tag, key, True, json.loads(zlib.decompress(blob) if fmt == _DEFLATE else blob)


def module_capabilities(head: bytes) -> set[int]:
    """OpCapability operands of one serialized shader module.

    Reads the varint-encoded words after the JSON header (Fossilize's
    `decode_varint`): five header words, then OpCapability and OpExtension, which
    SPIR-V requires to come first. A module in the older base64 form, or one that
    cannot be decoded, yields the empty set -- unknown is never treated as blocked.
    """
    nul = head.find(b"\0")
    if nul < 0:
        return set()
    try:
        info = next(iter(json.loads(head[:nul])["shaderModules"].values()))
        data = memoryview(head)[nul + 1 + int(info["varintOffset"]):]
    except (ValueError, KeyError, StopIteration, TypeError):
        return set()

    def words():
        word = shift = 0
        for byte in data:
            word |= (byte & 0x7F) << shift
            if byte & 0x80:
                shift += 7
            else:
                yield word
                word = shift = 0

    stream = words()
    caps: set[int] = set()
    try:
        for _ in range(5):
            next(stream)
        while True:
            first = next(stream)
            opcode, count = first & 0xFFFF, first >> 16
            if opcode == _OP_CAPABILITY:
                caps.add(next(stream))
            elif opcode == _OP_EXTENSION and count >= 1:
                for _ in range(count - 1):
                    next(stream)
            else:
                return caps
    except StopIteration:
        return caps


def _pipeline_refs(tag: int, info: dict) -> dict:
    """The references and formats one pipeline's create-info depends on."""
    flags = int(info.get("flags", 0))
    parents = []
    base = info.get("basePipelineHandle", _ZERO)
    if base != _ZERO:
        parents.append(base)
    depth_stencil: set[int] = set()
    for ext in info.get("pNext", []):
        if ext.get("sType") == _STYPE_LIBRARY_INFO:
            parents.extend(ext.get("libraries", []))
        elif ext.get("sType") == _STYPE_RENDERING_INFO:
            depth_stencil.update(ext.get(k, 0) for k in ("depthAttachmentFormat",
                                                          "stencilAttachmentFormat"))
    parents.extend(info.get("libraryInfo", {}).get("libraries", []))
    stages = info.get("stages") or ([info["stage"]] if "stage" in info else [])
    return {"library": bool(flags & _LIBRARY_BIT), "parents": parents,
            "render_pass": info.get("renderPass", _ZERO), "layout": info.get("layout", _ZERO),
            "modules": [s.get("module", _ZERO) for s in stages],
            "depth_stencil": depth_stencil - {0}}


def scan(foz_path: Path) -> tuple[dict[str, dict], dict[str, set[int]],
                                   dict[int, set[str]], dict[str, frozenset[int]]]:
    """Read the dependency graph: pipelines, render-pass formats, present objects,
    and the judged capabilities of every module that declares any."""
    pipelines: dict[str, dict] = {}
    render_passes: dict[str, set[int]] = {}
    present: dict[int, set[str]] = {TAG_LAYOUT: set(), TAG_MODULE: set()}
    module_caps: dict[str, frozenset[int]] = {}
    decode = {TAG_RENDER_PASS, TAG_MODULE, *PIPELINE_TAGS}
    for tag, key, has_payload, doc in iter_entries(foz_path, decode):
        if tag in present and has_payload:
            present[tag].add(key)
        if doc is None:
            continue
        if tag == TAG_MODULE:
            judged = module_capabilities(doc) & CAPABILITY_EXTENSIONS.keys()
            if judged:
                module_caps[key] = frozenset(judged)
            continue
        info = next(iter(next(v for k, v in doc.items() if k != "version").values()))
        if tag == TAG_RENDER_PASS:
            render_passes[key] = {int(a.get("format", 0)) for a in info.get("attachments", [])}
        else:
            pipelines[key] = {"tag": tag, **_pipeline_refs(tag, info)}
    return pipelines, render_passes, present, module_caps


def classify(pipelines: dict[str, dict], render_passes: dict[str, set[int]],
             present: dict[int, set[str]], module_caps: dict[str, frozenset[int]],
             unsupported: frozenset[int],
             unsupported_caps: frozenset[int] = frozenset(),
             remapped: frozenset[int] = frozenset()) -> pd.DataFrame:
    """One row per pipeline with a payload: hash, kind, library, reason ('' = eligible),
    and `format_remapped`: the pipeline, or a part it links, uses a format the
    replay substitutes (patch 0006), so its code is the D32 equivalent's."""
    def own(ref: dict) -> str:
        if any(p not in pipelines for p in ref["parents"]):
            return "missing-parent"
        rp = ref["render_pass"]
        if rp != _ZERO:
            if rp not in render_passes:
                return "missing-render-pass"
            if render_passes[rp] & unsupported:
                return "unsupported-format-render-pass"
        if ref["depth_stencil"] & unsupported:
            return "unsupported-format-dynamic-rendering"
        if ref["layout"] != _ZERO and ref["layout"] not in present[TAG_LAYOUT]:
            return "missing-layout"
        if any(m != _ZERO and m not in present[TAG_MODULE] for m in ref["modules"]):
            return "missing-module"
        if any(module_caps.get(m, frozenset()) & unsupported_caps for m in ref["modules"]):
            return "unsupported-capability-module"
        return ""

    reason: dict[str, str] = {}
    entered: set[str] = set()
    for start in pipelines:
        # Iterative post-order walk: a pipeline is blocked when it is itself, or when
        # any part it links is. Library chains are shallow, but recursion is not
        # relied on, and a malformed self-referencing chain cannot loop: a pipeline
        # already entered is not entered again.
        stack = [(start, False)]
        while stack:
            key, expanded = stack.pop()
            if key in reason or (key in entered and not expanded):
                continue
            ref = pipelines[key]
            mine = own(ref)
            if mine or expanded:
                reason[key] = mine or ("via-library" if any(reason.get(p) for p in ref["parents"])
                                       else "")
                continue
            entered.add(key)
            stack.append((key, True))
            stack.extend((p, False) for p in ref["parents"] if p not in reason)
    def uses_remapped(ref: dict) -> bool:
        rp = render_passes.get(ref["render_pass"], set())
        return bool((rp | ref["depth_stencil"]) & remapped)

    remap_flag = {k: uses_remapped(ref) for k, ref in pipelines.items()} if remapped else {}
    if remapped:
        # Parts are linked one level deep (libraries rarely link libraries); iterate
        # to a fixpoint so a deeper chain is still flagged, bounded by the graph size.
        changed = True
        while changed:
            changed = False
            for k, ref in pipelines.items():
                if not remap_flag[k] and any(remap_flag.get(p) for p in ref["parents"]):
                    remap_flag[k] = changed = True
    keys = list(pipelines)
    return pd.DataFrame({
        "pipeline_hash": keys,
        "kind": [PIPELINE_TAGS[pipelines[k]["tag"]] for k in keys],
        "library": [pipelines[k]["library"] for k in keys],
        "reason": [reason[k] for k in keys],
        "format_remapped": [remap_flag.get(k, False) for k in keys],
    })


@dataclass(frozen=True)
class DeviceLimits:
    """What the replay device cannot do, as far as eligibility judges it."""

    formats: frozenset[int]        # depth/stencil formats it cannot attach
    capabilities: frozenset[int]   # judged SPIR-V capabilities it does not expose
    remapped: frozenset[int] = frozenset()   # unsupported formats the replay remaps (patch 0006)

    def record(self) -> dict:
        return {"unsupported_depth_stencil_formats": sorted(self.formats),
                "unsupported_spirv_capabilities": sorted(self.capabilities),
                "remapped_depth_stencil_formats": sorted(self.remapped)}


#: Formats patch 0006 replays as their aspect-equivalent D32 format.
REMAPPABLE_FORMATS = frozenset({125, 129})     # X8_D24_UNORM_PACK32, D24_UNORM_S8_UINT


def device_limits(env: dict[str, str] | None = None, remap_d24: bool = False) -> DeviceLimits:
    """Read the replay device's limits from `vulkaninfo`, never assume them.

    Run under the replay's own environment (its ICD); the RADV device is selected
    by driver id. A depth/stencil format is unsupported when its optimal-tiling
    features lack DEPTH_STENCIL_ATTACHMENT; a judged capability is unsupported
    when the device does not expose the extension that provides it.
    """
    try:
        summary = foz_mod.run_tool("vulkaninfo", ["--summary"], env=env, timeout=60).stdout
    except (OSError, subprocess.SubprocessError, foz_mod.FozError) as exc:
        raise FozGraphError(f"vulkaninfo --summary failed: {exc}") from exc
    index, current = None, None
    for line in summary.splitlines():
        line = line.strip()
        if line.startswith("GPU") and line.endswith(":") and line[3:-1].isdigit():
            current = int(line[3:-1])
        elif line.startswith("driverID") and "DRIVER_ID_MESA_RADV" in line and current is not None:
            index = current
            break
    if index is None:
        raise FozGraphError("vulkaninfo lists no RADV device under the replay environment")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "device.json"
        try:
            foz_mod.run_tool("vulkaninfo", [f"--json={index}", "-o", str(out)], env=env, timeout=60)
            device = json.loads(out.read_text())["capabilities"]["device"]
            formats, extensions = device["formats"], set(device["extensions"])
        except (OSError, subprocess.SubprocessError, foz_mod.FozError, ValueError, KeyError) as exc:
            raise FozGraphError(f"vulkaninfo --json={index} gave no device table: {exc}") from exc
    supported = {
        value for name, value in DEPTH_STENCIL_FORMATS.items()
        if "VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT"
        in formats.get(name, {}).get("VkFormatProperties", {}).get("optimalTilingFeatures", [])
    }
    unsupported = frozenset(set(DEPTH_STENCIL_FORMATS.values()) - supported)
    remapped = unsupported & REMAPPABLE_FORMATS if remap_d24 else frozenset()
    return DeviceLimits(
        formats=unsupported - remapped,
        capabilities=frozenset(c for c, ext in CAPABILITY_EXTENSIONS.items()
                               if ext not in extensions),
        remapped=remapped)


def eligibility(foz_path: Path, limits: DeviceLimits) -> pd.DataFrame:
    """`classify` for one database, cached beside it.

    The cache key is the database's size and mtime, the scanner version and the
    device limits, so a rebuilt corpus, a rule change or another device all
    rebuild it. cs2 (5.5 GB) takes about a minute to scan once.
    """
    foz_path = Path(foz_path)
    stat = foz_path.stat()
    key = {"foz": foz_path.name, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
           "scanner_version": SCANNER_VERSION, **limits.record()}
    table = foz_path.with_name(f"{foz_path.stem}.eligibility.csv")
    sidecar = table.with_suffix(".json")
    if table.is_file() and sidecar.is_file():
        try:
            if json.loads(sidecar.read_text()) == key:
                return pd.read_csv(table, dtype={"pipeline_hash": str, "reason": str,
                                                 "format_remapped": bool},
                                   keep_default_na=False)
        except ValueError:
            pass
    df = classify(*scan(foz_path), limits.formats, limits.capabilities, limits.remapped)
    util.ensure_dir(table.parent)
    df.to_csv(table, index=False)
    sidecar.write_text(json.dumps(key, indent=2) + "\n")
    return df


TAG_APPINFO, TAG_SAMPLER, TAG_SET_LAYOUT = 0, 1, 2


def subset(foz_path: Path, out_path: Path, pipelines: set[str]) -> dict[int, int]:
    """Write a self-contained database holding `pipelines` and what they reference.

    The closure follows parents (libraries, derivative bases), render passes,
    pipeline layouts, their descriptor-set layouts, immutable samplers and shader
    modules. Entries are copied byte for byte, header included, so every hash and
    payload is the original. `fossilize-prune` cannot do this for library-based
    titles: it keeps every library pipeline (372k of cs2's 1.5M). Used for small,
    exact replays such as patch checks. Returns entries written per tag.
    """
    index: dict[tuple[int, str], tuple[int, int]] = {}      # (tag, hash) -> (offset, size)
    with open(foz_path, "rb") as fh:
        magic = fh.read(16)
        if magic[:12] != _MAGIC:
            raise FozGraphError(f"{foz_path} is not a Fossilize stream archive")
        while True:
            offset = fh.tell()
            head = fh.read(_ENTRY_HEAD)
            if len(head) < _ENTRY_HEAD:
                break
            tag, key = int(head[:24], 16), head[24:40].decode("ascii")
            size, _fmt, _crc, uncompressed = struct.unpack("<4I", head[40:])
            if uncompressed:
                index[(tag, key)] = (offset, _ENTRY_HEAD + size)
            fh.seek(size, 1)

        def doc(tag: int, key: str):
            offset, size = index[(tag, key)]
            fh.seek(offset)
            raw = fh.read(size)
            fmt = struct.unpack("<4I", raw[40:_ENTRY_HEAD])[1]
            body = raw[_ENTRY_HEAD:]
            data = zlib.decompress(body) if fmt == _DEFLATE else body
            return next(iter(next(v for k, v in json.loads(data).items() if k != "version").values()))

        wanted: set[tuple[int, str]] = {k for k in index if k[0] == TAG_APPINFO}
        stack = [(t, h) for h in pipelines for t in PIPELINE_TAGS if (t, h) in index]
        missing = pipelines - {h for _, h in stack}
        if missing:
            raise FozGraphError(f"{len(missing)} requested pipelines are not in {foz_path}")
        while stack:
            tag, key = stack.pop()
            if (tag, key) in wanted or (tag, key) not in index:
                continue
            wanted.add((tag, key))
            if tag in PIPELINE_TAGS:
                ref = _pipeline_refs(tag, doc(tag, key))
                stack += [(tag, p) for p in ref["parents"]]
                stack += [(TAG_MODULE, m) for m in ref["modules"] if m != _ZERO]
                if ref["layout"] != _ZERO:
                    stack.append((TAG_LAYOUT, ref["layout"]))
                if ref["render_pass"] != _ZERO:
                    stack.append((TAG_RENDER_PASS, ref["render_pass"]))
            elif tag == TAG_LAYOUT:
                stack += [(TAG_SET_LAYOUT, s) for s in doc(tag, key).get("setLayouts", [])]
            elif tag == TAG_SET_LAYOUT:
                for binding in doc(tag, key).get("bindings", []):
                    stack += [(TAG_SAMPLER, s) for s in binding.get("immutableSamplers", [])]

        counts: dict[int, int] = {}
        with open(out_path, "wb") as out:
            out.write(magic)
            for tag, key in sorted(wanted):
                offset, size = index[(tag, key)]
                fh.seek(offset)
                out.write(fh.read(size))
                counts[tag] = counts.get(tag, 0) + 1
    return counts


def write_whitelist(foz_path: Path, out_path: Path, pipelines: set[str]) -> int:
    """Write a hash-only replay whitelist: `pipelines` plus every parent they link.

    `fossilize-replay --on-disk-replay-whitelist <out> --on-disk-replay-whitelist-mask
    pipeline` then compiles only those pipelines from the full corpus, with shader
    modules and layouts still visible. Entries carry no payload (Steam's whitelist
    format), so a whitelist for cs2's 200k-pipeline iteration set is a few MB instead
    of a multi-GB subset copy. Returns the number of pipelines written.
    """
    refs: dict[tuple[int, str], list[str]] = {}
    for tag, key, _has, doc in iter_entries(foz_path, set(PIPELINE_TAGS)):
        if doc is None:
            continue
        info = next(iter(next(v for k, v in doc.items() if k != "version").values()))
        refs[(tag, key)] = _pipeline_refs(tag, info)["parents"]
    by_hash = {key: tag for tag, key in refs}
    missing = pipelines - by_hash.keys()
    if missing:
        raise FozGraphError(f"{len(missing)} requested pipelines are not in {foz_path}")
    wanted: set[tuple[int, str]] = set()
    stack = [(by_hash[h], h) for h in pipelines]
    while stack:
        item = stack.pop()
        if item in wanted or item not in refs:
            continue
        wanted.add(item)
        stack += [(item[0], p) for p in refs[item]]
    with open(out_path, "wb") as out:
        out.write(_MAGIC + b"\x00\x00\x00\x06")
        for tag, key in sorted(wanted):
            out.write(f"{tag:024x}{key}".encode("ascii") + struct.pack("<4I", 0, _DEFLATE, 0, 0))
    return len(wanted)


def summarize(df: pd.DataFrame) -> dict:
    """Counts for a manifest: eligible, and ineligible per reason."""
    counts = df["reason"].value_counts()
    return {"pipelines": len(df), "eligible": int(counts.get("", 0)),
            "ineligible": {r: int(counts[r]) for r in REASONS if r in counts.index}}
