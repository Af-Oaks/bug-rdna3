"""Read the RGP files RADV writes (Mesa src/amd/common/ac_rgp.c, pinned perf build).

What an RGP file from this driver holds, and what this module reads:

- the code-object database: one ELF per pipeline the device created, with the
  machine code (.text), one symbol per hardware stage and PAL metadata (.note,
  msgpack) giving VGPR/SGPR counts, LDS, scratch and wave size per stage. It
  lists every pipeline created so far, not the ones the captured frame used;
- queue-event timings: per command-buffer submission, GPU start/end timestamps
  (ticks of `gpu_timestamp_frequency`, from the ASIC-info chunk);
- the derived SPM database: named hardware counters sampled over the capture;
- the SQTT thread trace itself, which is NOT decoded: no decoder for the GFX11
  token format exists in Mesa or on this machine (checked 2026-10-25). Per-draw
  GPU time is therefore unavailable; see docs/plans/REPLAY_MICROBENCH_GOAL.md.

Instruction-family counts come from llvm-objdump (AMDGPU target) over the ELF
text and reuse `analysis.isa.classify`, so they mean the same as the corpus counts.
"""

from __future__ import annotations

import re
import shutil
import struct
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from analysis import isa
from core import provenance
from core.errors import TccError

MAGIC = 0x50303042
CHUNK_NAMES = {0: "asic_info", 1: "sqtt_desc", 2: "sqtt_data", 3: "api_info", 4: "reserved",
               5: "queue_event_timings", 6: "clock_calibration", 7: "cpu_info", 8: "spm_db",
               9: "code_object_database", 10: "code_object_loader_events", 11: "pso_correlation",
               12: "instrumentation_table", 128: "derived_spm_db"}
QUEUE_EVENT_TYPES = {0: "cmdbuf_submit", 1: "signal_semaphore", 2: "wait_semaphore", 3: "present"}

#: Families counted beside isa.classify's classes. A mnemonic can be in one of these
#: and in a class (v_exp_f32 is valu and trans).
EXTRA_FAMILIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("trans", re.compile(r"^v_(exp|log|rcp|rsq|sqrt|sin|cos)_(f16|f32|iflag_f32)")),
    ("barrier", re.compile(r"^s_barrier")),
    # Lane exchange proper (DPP, permlane, LDS swizzle/permute) versus reads of one
    # lane into a scalar, which ACO also emits for uniform values (readfirstlane).
    ("lane_exchange", re.compile(r"^v_permlane|_dpp(8|16)?$|^ds_(swizzle|permute|bpermute)")),
    ("lane_read", re.compile(r"^v_(readlane|readfirstlane|writelane)")),
    ("vmem_load", re.compile(r"^(buffer|global|scratch|flat|tbuffer)_load|^image_(load|sample|gather)")),
    ("vmem_store", re.compile(r"^(buffer|global|scratch|flat|tbuffer)_store|^image_store")),
    ("atomic", re.compile(r"^(buffer|global|flat|image|ds)_atomic")),
    ("sample", re.compile(r"^image_(sample|gather)")),
    ("clause", re.compile(r"^s_clause")),
)
_DISASM_LINE = re.compile(r"^\s+([a-z_][a-z0-9_]*)")
_FILE_LINE = re.compile(r"^(.*):\s+file format elf64-amdgpu$")
_SYMBOL_LINE = re.compile(r"^[0-9a-f]+ <(.+)>:$")


class RgpError(TccError):
    pass


@dataclass(frozen=True)
class Chunk:
    type: int
    name: str
    index: int
    major: int
    minor: int
    offset: int
    size: int


def read_chunks(data: bytes) -> list[Chunk]:
    """The chunk table. Raises on a wrong magic, a non-positive size or a chunk past the end;
    an unknown chunk type is kept as `unknown_<n>`, never dropped."""
    if len(data) < 56 or struct.unpack_from("<I", data, 0)[0] != MAGIC:
        raise RgpError("not an RGP file (magic)")
    offset = struct.unpack_from("<i", data, 16)[0]
    chunks = []
    while offset < len(data):
        if offset + 16 > len(data):
            raise RgpError(f"truncated chunk header at {offset}")
        ident, minor, major, size = struct.unpack_from("<IHHi", data, offset)
        if size <= 0 or offset + size > len(data):
            raise RgpError(f"chunk at {offset} has size {size}, file is {len(data)} bytes (truncated?)")
        ctype = ident & 0xFF
        chunks.append(Chunk(ctype, CHUNK_NAMES.get(ctype, f"unknown_{ctype}"), (ident >> 8) & 0xFF,
                            major, minor, offset, size))
        offset += size
    return chunks


def _one(chunks: list[Chunk], name: str) -> Chunk | None:
    found = [c for c in chunks if c.name == name]
    if len(found) > 1:
        raise RgpError(f"{len(found)} {name} chunks; expected at most one")
    return found[0] if found else None


def asic_info(data: bytes, chunk: Chunk) -> dict:
    o = chunk.offset
    name = data[o + 152:o + 408].split(b"\0", 1)[0].decode("ascii", "replace")
    return {"trace_shader_core_clock_hz": struct.unpack_from("<Q", data, o + 24)[0],
            "trace_memory_clock_hz": struct.unpack_from("<Q", data, o + 32)[0],
            "gpu_name": name,
            "gpu_timestamp_frequency_hz": struct.unpack_from("<Q", data, o + 424)[0],
            "max_shader_core_clock_hz": struct.unpack_from("<Q", data, o + 432)[0]}


# -- msgpack (the subset ac_msgpack.c writes, plus the standard wider forms) ----------


def _unpack(buf: bytes, pos: int):
    b = buf[pos]
    pos += 1
    if b <= 0x7F:
        return b, pos
    if 0x80 <= b <= 0x8F or b in (0xDE, 0xDF):
        n = b & 0x0F if b <= 0x8F else struct.unpack_from(">H" if b == 0xDE else ">I", buf, pos)[0]
        pos += 0 if b <= 0x8F else (2 if b == 0xDE else 4)
        out = {}
        for _ in range(n):
            k, pos = _unpack(buf, pos)
            out[k], pos = _unpack(buf, pos)
        return out, pos
    if 0x90 <= b <= 0x9F or b in (0xDC, 0xDD):
        n = b & 0x0F if b <= 0x9F else struct.unpack_from(">H" if b == 0xDC else ">I", buf, pos)[0]
        pos += 0 if b <= 0x9F else (2 if b == 0xDC else 4)
        out = []
        for _ in range(n):
            v, pos = _unpack(buf, pos)
            out.append(v)
        return out, pos
    if 0xA0 <= b <= 0xBF or b in (0xD9, 0xDA, 0xDB):
        if b <= 0xBF:
            n = b & 0x1F
        else:
            w = {0xD9: 1, 0xDA: 2, 0xDB: 4}[b]
            n = int.from_bytes(buf[pos:pos + w], "big")
            pos += w
        return buf[pos:pos + n].decode("utf-8", "replace"), pos + n
    fixed = {0xCC: ">B", 0xCD: ">H", 0xCE: ">I", 0xCF: ">Q", 0xD0: ">b", 0xD1: ">h", 0xD2: ">i", 0xD3: ">q"}
    if b in fixed:
        return struct.unpack_from(fixed[b], buf, pos)[0], pos + struct.calcsize(fixed[b])
    if b == 0xC0:
        return None, pos
    if b in (0xC2, 0xC3):
        return b == 0xC3, pos
    if b >= 0xE0:
        return b - 0x100, pos
    raise RgpError(f"unsupported msgpack type 0x{b:02x}")


# -- ELF code objects --------------------------------------------------------------


def parse_elf(elf: bytes) -> dict:
    """Sections, symbols and the PAL metadata of one code object."""
    if elf[:4] != b"\x7fELF" or elf[4] != 2:
        raise RgpError("code object is not a 64-bit ELF")
    shoff, = struct.unpack_from("<Q", elf, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", elf, 0x3A)
    sections = []
    for i in range(shnum):
        name, stype, _, _, off, size = struct.unpack_from("<IIQQQQ", elf, shoff + i * shentsize)
        sections.append((name, stype, off, size))
    strtab_off = sections[shstrndx][2]

    def sname(n: int) -> str:
        return elf[strtab_off + n:elf.index(b"\0", strtab_off + n)].decode()

    by_name = {sname(n): (t, off, size) for n, t, off, size in sections}
    meta = None
    if ".note" in by_name:
        _, off, _ = by_name[".note"]
        namesz, descsz, _ = struct.unpack_from("<III", elf, off)
        desc = off + 12 + ((namesz + 3) & ~3)
        meta, _ = _unpack(elf[desc:desc + descsz], 0)
    symbols = []
    if ".symtab" in by_name:
        _, off, size = by_name[".symtab"]
        for p in range(off, off + size, 24):
            n, _, _, _, value, ssize = struct.unpack_from("<IBBHQQ", elf, p)
            if n:
                symbols.append({"name": sname(n), "offset": value, "size": ssize})
    return {"metadata": meta, "symbols": symbols, "text_size": by_name.get(".text", (0, 0, 0))[2]}


def code_objects(data: bytes, chunk: Chunk) -> list[bytes]:
    o = chunk.offset
    _, _, _, count = struct.unpack_from("<IIII", data, o + 16)
    pos, end, out = o + 32, o + chunk.size, []
    for i in range(count):
        if pos + 4 > end:
            raise RgpError(f"code object {i} of {count} starts past the chunk end")
        size, = struct.unpack_from("<I", data, pos)
        if pos + 4 + size > end:
            raise RgpError(f"code object {i} of {count} runs past the chunk end")
        out.append(data[pos + 4:pos + 4 + size])
        pos += 4 + size
    return out


def code_object_rows(index: int, elf: bytes) -> list[dict]:
    """One row per hardware stage of one code object."""
    info = parse_elf(elf)
    pipe = info["metadata"]["amdpal.pipelines"][0]
    api_of_hw = {}
    for api, s in pipe.get(".shaders", {}).items():
        for hw in s.get(".hardware_mapping", []):
            api_of_hw.setdefault(hw, []).append(api.lstrip("."))
    sizes = {s["name"]: s["size"] for s in info["symbols"]}
    h = pipe.get(".internal_pipeline_hash", [0, 0])
    rows = []
    for hw, st in sorted(pipe.get(".hardware_stages", {}).items()):
        rows.append({"code_object": index, "pipeline_hash": f"{h[0]:016x}", "hw_stage": hw.lstrip("."),
                     "api_stages": "+".join(sorted(api_of_hw.get(hw, []))),
                     "entry_point": st.get(".entry_point", ""), "code_bytes": sizes.get(st.get(".entry_point"), 0),
                     "vgpr_count": st.get(".vgpr_count"), "sgpr_count": st.get(".sgpr_count"),
                     "lds_size": st.get(".lds_size"), "scratch_bytes_per_wave": st.get(".scratch_memory_size"),
                     "wave_size": st.get(".wavefront_size"), "ray_tracing": ".shader_functions" in pipe})
    return rows


def objdump_tool(session) -> dict:
    exe = shutil.which("llvm-objdump")
    if not exe:
        raise RgpError("llvm-objdump not found; the AMDGPU disassembly needs it")
    with provenance.stream_recorded(session, "rgp_objdump_version", [exe, "--version"]) as out:
        version = next((line.strip() for line in out if "version" in line.lower()), "")
    return {"path": exe, "version": version, "sha256": provenance.sha256_file(Path(exe).resolve())}


def instruction_counts(session, elfs: list[bytes], mcpu: str = "gfx1101", batch: int = 400,
                       step: str = "rgp_objdump") -> list[dict[str, Counter]]:
    """Per code object, per entry symbol: counts of isa.classify classes, EXTRA_FAMILIES and `total`.
    The disassembly streams through provenance.stream_recorded; only the counts are kept."""
    exe = objdump_tool(session)["path"]
    result: list[dict[str, Counter]] = [{} for _ in elfs]
    with tempfile.TemporaryDirectory(prefix="rgp-co-") as tmp:
        for start in range(0, len(elfs), batch):
            paths = []
            for i in range(start, min(start + batch, len(elfs))):
                p = Path(tmp) / f"{i}.elf"
                p.write_bytes(elfs[i])
                paths.append(str(p))
            current, counts = None, None
            with provenance.stream_recorded(session, f"{step}_{start}", [exe, "-d", f"--mcpu={mcpu}",
                                                                         "--no-show-raw-insn", *paths]) as out:
                for line in out:
                    if m := _FILE_LINE.match(line.rstrip("\n")):
                        current = int(Path(m.group(1)).stem)
                        continue
                    if m := _SYMBOL_LINE.match(line.rstrip("\n")):
                        counts = result[current].setdefault(m.group(1), Counter())
                        continue
                    m = _DISASM_LINE.match(line)
                    if not m or counts is None:
                        continue
                    mnemonic = m.group(1)
                    cls = isa.classify(mnemonic)
                    if cls is None:
                        continue
                    counts["total"] += 1
                    counts[cls] += 1
                    for fam, pat in EXTRA_FAMILIES:
                        if pat.search(mnemonic):
                            counts[fam] += 1
            for p in paths:
                Path(p).unlink()
    return result


def pso_correlations(data: bytes, chunk: Chunk) -> list[dict]:
    """One record per registered pipeline (per shader for ray tracing), in the
    code-object order. `name` is "radv-internal" for driver meta pipelines under
    the perf build's patch 0005, empty otherwise."""
    o = chunk.offset
    _, _, size, count = struct.unpack_from("<IIII", data, o + 16)
    if size != 88:
        raise RgpError(f"PSO correlation record size {size}, expected 88")
    out = []
    for i in range(count):
        p = o + 32 + i * 88
        api, h0, _ = struct.unpack_from("<QQQ", data, p)
        out.append({"api_pso_hash": f"{api:016x}", "pipeline_hash": f"{h0:016x}",
                    "name": data[p + 24:p + 88].split(b"\0", 1)[0].decode("ascii", "replace")})
    return out


# -- timings and counters ----------------------------------------------------------


def queue_events(data: bytes, chunk: Chunk, frequency_hz: int) -> list[dict]:
    o = chunk.offset
    _n_info, info_size, n_events, _ = struct.unpack_from("<IIII", data, o + 16)
    pos = o + 32 + info_size
    out = []
    for _ in range(n_events):
        etype, cb, frame, qi, sub, _api, _cpu, g0, g1 = struct.unpack_from("<IIQIIQQQQ", data, pos)
        pos += 56
        out.append({"event": QUEUE_EVENT_TYPES.get(etype, f"unknown_{etype}"), "cb_id": cb, "frame_index": frame,
                    "queue_info_index": qi, "submit_sub_index": sub, "gpu_start_ticks": g0, "gpu_end_ticks": g1,
                    "gpu_ns": (g1 - g0) * 1e9 / frequency_hz if frequency_hz and g1 >= g0 else None})
    return out


def derived_spm(data: bytes, chunk: Chunk) -> dict:
    """Named counters over time: {"timestamps": [...], "counters": {name: [values]}}."""
    o = chunk.offset
    _, _, n_ts, n_groups, n_counters, n_components, interval = struct.unpack_from("<IIIIIII", data, o + 16)
    pos = o + 44
    ts = list(struct.unpack_from(f"<{n_ts}Q", data, pos))
    pos += 8 * n_ts
    for _ in range(n_groups):
        size, = struct.unpack_from("<I", data, pos)
        pos += size
    names = []
    for _ in range(n_counters):
        size, name_at, nlen, _, _ = struct.unpack_from("<IIIII", data, pos)
        names.append(data[pos + name_at:pos + name_at + nlen].decode("ascii", "replace"))
        pos += size
    for _ in range(n_components):
        size, = struct.unpack_from("<I", data, pos)
        pos += size
    counters = {}
    for name in names:
        counters[name] = list(struct.unpack_from(f"<{n_ts}d", data, pos))
        pos += 8 * n_ts
    return {"sample_interval": interval, "timestamps": ts, "counters": counters}


def read(path: Path) -> dict:
    """Everything this module reads from one file, except the disassembly."""
    data = Path(path).read_bytes()
    chunks = read_chunks(data)
    asic = _one(chunks, "asic_info")
    info = asic_info(data, asic) if asic else {}
    co = _one(chunks, "code_object_database")
    qe = _one(chunks, "queue_event_timings")
    spm = _one(chunks, "derived_spm_db")
    pso = _one(chunks, "pso_correlation")
    return {"path": str(path), "chunks": chunks, "asic": info,
            "code_objects": code_objects(data, co) if co else [],
            "pso": pso_correlations(data, pso) if pso else [],
            "queue_events": queue_events(data, qe, info.get("gpu_timestamp_frequency_hz", 0)) if qe else [],
            "derived_spm": derived_spm(data, spm) if spm else None}
