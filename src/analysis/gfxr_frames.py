"""What each frame of a GFXReconstruct recording asks the GPU to do, per pipeline.

`scan` streams `gfxrecon-convert --format jsonl` (never written to disk: a
200-frame AC6 recording is several GB of JSON) and keeps:

- every pipeline creation and destruction in file order, so the pipelines alive
  at any frame are known in creation order;
- per frame and per pipeline handle: binds, draws and dispatches, attributed to
  the pipeline bound on that command buffer when the command was recorded, and
  counted in the frame where the command buffer is *submitted* (vkd3d records
  ahead: by record time, AC6 frame 40 showed twice its neighbours' draws);
- per frame: submitted command buffers, presents, debug-label names.

Why creation order matters: RADV's RGP code-object list holds the live
pipelines in registration order, and its identifiers are pointer values and
RADV-internal hashes that nothing in the recording carries
(radv_sqtt_layer.c). `join_rgp` therefore joins by position and accepts the
join only if the two lists agree element by element on pipeline kind and stage
set. Counts are recorded commands, not GPU time.
"""

from __future__ import annotations

import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from core import provenance
from core.errors import TccError

_CREATE = {"vkCreateGraphicsPipelines": "graphics", "vkCreateComputePipelines": "compute",
           "vkCreateRayTracingPipelinesKHR": "ray_tracing"}
_DRAW = ("vkCmdDraw", "vkCmdDrawIndexed", "vkCmdDrawIndirect", "vkCmdDrawIndexedIndirect",
         "vkCmdDrawIndirectCount", "vkCmdDrawIndexedIndirectCount", "vkCmdDrawMeshTasksEXT",
         "vkCmdDrawMeshTasksIndirectEXT", "vkCmdDrawMeshTasksIndirectCountEXT")
_DISPATCH = ("vkCmdDispatch", "vkCmdDispatchIndirect", "vkCmdDispatchBase", "vkCmdTraceRaysKHR",
             "vkCmdTraceRaysIndirectKHR", "vkCmdTraceRaysIndirect2KHR")
_KEEP = (*_CREATE, "vkDestroyPipeline", "vkCmdBindPipeline", *_DRAW, *_DISPATCH, "vkQueueSubmit",
         "vkBeginCommandBuffer", "vkCmdExecuteCommands",
         "vkQueueSubmit2", "vkQueuePresentKHR", "vkCmdBeginDebugUtilsLabelEXT", "vkCmdInsertDebugUtilsLabelEXT")
_NEEDLES = (*[f'"name":"{n}"' for n in _KEEP], '"frame":{', '"state":{')
_STAGE_NAMES = {"VK_SHADER_STAGE_VERTEX_BIT": "vertex", "VK_SHADER_STAGE_TESSELLATION_CONTROL_BIT": "hull",
                "VK_SHADER_STAGE_TESSELLATION_EVALUATION_BIT": "domain", "VK_SHADER_STAGE_GEOMETRY_BIT": "geometry",
                "VK_SHADER_STAGE_FRAGMENT_BIT": "pixel", "VK_SHADER_STAGE_COMPUTE_BIT": "compute",
                "VK_SHADER_STAGE_TASK_BIT_EXT": "task", "VK_SHADER_STAGE_MESH_BIT_EXT": "mesh"}


class GfxrFramesError(TccError):
    pass


def _as_list(v) -> list:
    """gfxrecon-convert writes some one-element arrays as the bare element
    (vkQueueSubmit's pSubmits, 2026-10-25), others as lists."""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _chain(info: dict):
    node = info.get("pNext")
    while isinstance(node, dict):
        yield node
        node = node.get("pNext")


def _flags(info: dict) -> int:
    """Create flags, including VkPipelineCreateFlags2CreateInfo in the pNext chain
    (vkd3d sets LIBRARY_BIT there, not in the legacy field)."""
    flags = int(str(info.get("flags", "0")), 16)
    for node in _chain(info):
        if node.get("sType") == "VK_STRUCTURE_TYPE_PIPELINE_CREATE_FLAGS_2_CREATE_INFO":
            flags |= int(str(node.get("flags", "0")), 16)
    return flags


def _libraries(info: dict) -> list[int]:
    for node in _chain(info):
        if node.get("sType") == "VK_STRUCTURE_TYPE_PIPELINE_LIBRARY_CREATE_INFO_KHR":
            return _as_list(node.get("pLibraries"))
    return []


def _stages(kind: str, info: dict) -> str:
    if kind == "compute":
        return "compute"
    if kind == "ray_tracing":
        return "ray_tracing"
    return "+".join(sorted(_STAGE_NAMES.get(s["stage"], s["stage"]) for s in _as_list(info.get("pStages"))))


def _new_cb() -> dict:
    return {"binds": Counter(), "draws": Counter(), "dispatches": Counter(), "labels": Counter()}


def scan_lines(lines) -> dict:
    """The scan over an iterable of convert JSONL lines (separated for tests)."""
    created: list[dict] = []          # file order
    by_handle: dict[int, dict] = {}
    frame = 0                         # zero-based like gfxrecon-convert; frame 0 includes the trim state
    bound: dict[tuple[int, str], int] = {}
    recorded: dict[int, dict] = defaultdict(_new_cb)
    per_frame: dict[int, dict] = defaultdict(lambda: {**_new_cb(), "submitted_cbs": 0, "submits": 0, "presents": 0})

    def submit(cb: int) -> None:
        pf = per_frame[frame]
        pf["submitted_cbs"] += 1
        for key in ("binds", "draws", "dispatches", "labels"):
            pf[key].update(recorded[cb][key])

    for line in lines:
        if not any(n in line for n in _NEEDLES):
            continue
        o = json.loads(line)
        if "frame" in o and o["frame"].get("marker_type") == "EndMarker":
            frame += 1
            continue
        f = o.get("function")
        if not f:
            continue
        name, args = f["name"], f.get("args", {})
        if name in _CREATE:
            kind = _CREATE[name]
            if f.get("return") != "VK_SUCCESS":
                continue
            infos, handles = _as_list(args["pCreateInfos"]), _as_list(args["pPipelines"])
            if len(infos) != len(handles):
                raise GfxrFramesError(f"{name}: {len(infos)} create infos but {len(handles)} pipelines")
            for info, handle in zip(infos, handles, strict=True):
                library = _flags(info) & 0x800  # VK_PIPELINE_CREATE_(2_)LIBRARY_BIT_KHR
                stages = _stages(kind, info)
                linked = _libraries(info)
                if linked:     # a linked pipeline has the stages of its libraries
                    parts = set(stages.split("+")) - {""}
                    for lib in linked:
                        parts |= set(by_handle[lib]["stages"].split("+")) - {""} if lib in by_handle else set()
                    stages = "+".join(sorted(parts))
                rec = {"handle": handle, "kind": kind, "stages": stages, "created_frame": frame,
                       "destroyed_frame": None, "library": bool(library), "order": len(created)}
                created.append(rec)
                by_handle[handle] = rec
        elif name == "vkDestroyPipeline":
            rec = by_handle.get(args.get("pipeline"))
            if rec and rec["destroyed_frame"] is None:
                rec["destroyed_frame"] = frame
        elif name == "vkBeginCommandBuffer":
            cb = args["commandBuffer"]
            recorded[cb] = _new_cb()
            for point in ("graphics", "compute", "ray_tracing"):
                bound.pop((cb, point), None)
        elif name == "vkCmdBindPipeline":
            point = "compute" if "COMPUTE" in args["pipelineBindPoint"] else (
                "ray_tracing" if "RAY_TRACING" in args["pipelineBindPoint"] else "graphics")
            bound[(args["commandBuffer"], point)] = args["pipeline"]
            recorded[args["commandBuffer"]]["binds"][args["pipeline"]] += 1
        elif name in _DRAW:
            cb = args["commandBuffer"]
            recorded[cb]["draws"][bound.get((cb, "graphics"), 0)] += 1
        elif name in _DISPATCH:
            cb = args["commandBuffer"]
            point = "ray_tracing" if "TraceRays" in name else "compute"
            recorded[cb]["dispatches"][bound.get((cb, point), 0)] += 1
        elif name == "vkCmdExecuteCommands":
            primary = recorded[args["commandBuffer"]]
            for sec in _as_list(args.get("pCommandBuffers")):
                for key in ("binds", "draws", "dispatches", "labels"):
                    primary[key].update(recorded[sec][key])
        elif name in ("vkQueueSubmit", "vkQueueSubmit2"):
            per_frame[frame]["submits"] += 1
            for sub in _as_list(args.get("pSubmits")):
                if name == "vkQueueSubmit":
                    for cb in _as_list(sub.get("pCommandBuffers")):
                        submit(cb)
                else:
                    for info in _as_list(sub.get("pCommandBufferInfos")):
                        submit(info["commandBuffer"])
        elif name == "vkQueuePresentKHR":
            per_frame[frame]["presents"] += 1
        elif name in ("vkCmdBeginDebugUtilsLabelEXT", "vkCmdInsertDebugUtilsLabelEXT"):
            label = (args.get("pLabelInfo") or {}).get("pLabelName") or ""
            recorded[args["commandBuffer"]]["labels"][label] += 1
    return {"pipelines": created, "frames": dict(sorted(per_frame.items())), "frame_count": frame}


def scan(session, capture_file: Path, last_frame: int, convert_exe: str | Path) -> dict:
    """Stream frames 0..last_frame of a recording through gfxrecon-convert (recorded step)."""
    argv = [str(convert_exe), "--format", "jsonl", "--output", "stdout", "--frame-range", f"0-{int(last_frame)}",
            str(capture_file)]
    try:
        with provenance.stream_recorded(session, f"gfxr_scan_{Path(capture_file).stem}", argv) as lines:
            return scan_lines(lines)
    except subprocess.CalledProcessError as exc:
        raise GfxrFramesError(f"gfxrecon-convert failed (rc={exc.returncode}) on {capture_file}") from exc


def alive_at(pipelines: list[dict], frame: int) -> list[dict]:
    """Pipelines created at or before `frame` and not destroyed before it, in creation order.
    Pipeline libraries are excluded: RADV registers only linked pipelines."""
    return [p for p in pipelines if p["created_frame"] <= frame and not p["library"]
            and (p["destroyed_frame"] is None or p["destroyed_frame"] > frame)]


def _rgp_kind(stage_rows: list[dict]) -> tuple[str, str]:
    if any(r["ray_tracing"] for r in stage_rows):
        return "ray_tracing", "ray_tracing"
    apis = sorted({a for r in stage_rows for a in r["api_stages"].split("+") if a})
    if apis == ["compute"]:
        return "compute", "compute"
    return "graphics", "+".join(apis)


INTERNAL_NAME = "radv-internal"


def _as_rgp_lists(kind: str, stages: str) -> tuple[str, str]:
    """RADV merges the vertex shader into the hull (LS+HS) or geometry (ES+GS) stage
    on GFX11, and RGP then lists no separate vertex shader; compare the same way."""
    parts = set(stages.split("+")) - {""}
    if kind == "graphics" and parts & {"hull", "geometry"}:
        parts.discard("vertex")
    return kind, "+".join(sorted(parts))


def join_rgp(alive: list[dict], code_object_rows: list[list[dict]], pso_names: list[str] | None = None) -> dict:
    """Position join of live pipelines and RGP code objects, accepted only on full agreement.

    `code_object_rows[i]` are rgp.code_object_rows for code object i and
    `pso_names[i]` its PSO-correlation name. Code objects named INTERNAL_NAME
    (driver meta pipelines, perf-build patch 0005) are set aside first: vk_meta
    creates them lazily between the application's pipelines (2026-10-25, AC6:
    28 of 3,302). Each ray-tracing pipeline registers one code object per
    shader; consecutive RT code objects are collapsed into one before comparing.
    """
    if pso_names is not None and len(pso_names) != len(code_object_rows):
        raise GfxrFramesError(f"{len(pso_names)} PSO records for {len(code_object_rows)} code objects")
    internal = [i for i, n in enumerate(pso_names or []) if n == INTERNAL_NAME]
    skip = set(internal)
    rgp_seq: list[tuple[str, str, list[int]]] = []
    for i, rows in enumerate(code_object_rows):
        if i in skip:
            continue
        kind, stages = _rgp_kind(rows)
        if kind == "ray_tracing" and rgp_seq and rgp_seq[-1][0] == "ray_tracing":
            rgp_seq[-1][2].append(i)
            continue
        rgp_seq.append((kind, stages, [i]))
    mismatches = []
    for pos, (p, r) in enumerate(zip(alive, rgp_seq, strict=False)):
        if _as_rgp_lists(p["kind"], p["stages"]) != (r[0], r[1]):
            mismatches.append({"position": pos, "gfxr": (p["kind"], p["stages"]), "rgp": (r[0], r[1])})
    ok = not mismatches and len(alive) == len(rgp_seq)
    return {"accepted": ok, "gfxr_alive": len(alive), "rgp_pipelines": len(rgp_seq), "internal": internal,
            "mismatches": mismatches[:20], "mismatch_count": len(mismatches),
            "map": {p["handle"]: r[2] for p, r in zip(alive, rgp_seq, strict=True)} if ok else {}}
