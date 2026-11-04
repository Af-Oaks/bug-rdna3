"""Environment for VK_LAYER_TCC_drawtime (join tooling T1/T4/T5, docs/plans/JOIN_TOOLING_PLAN.md).

The layer (src/layer/tcc_drawtime.cpp, built by scripts/build_layer.sh into build/tcc_layer/)
is loaded through the Vulkan loader's environment: VK_LAYER_PATH + VK_INSTANCE_LAYERS. This
module checks that the built library still matches the recorded sources and returns the
environment for one run. `serial` isolation is RADV's own `syncshaders` debug flag (wait for
idle after every draw/dispatch), merged into any RADV_DEBUG the profile already sets.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from core import paths
from core.errors import TccError

LAYER_NAME = "VK_LAYER_TCC_drawtime"
MODES = ("overlap", "serial", "off")


class DrawLayerError(TccError):
    pass


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_record() -> dict:
    """The layer build, refused when its sources or artifacts changed since `build_layer.sh`."""
    root = paths.repo_root()
    path = root / "build/tcc_layer/BUILD.json"
    if not path.is_file():
        raise DrawLayerError("no layer build; run `bash scripts/build_layer.sh`")
    record = json.loads(path.read_text(encoding="utf-8"))
    for rel, digest in record["sources"].items():
        if not (root / rel).is_file() or _sha(root / rel) != digest:
            raise DrawLayerError(f"layer source changed since the build: {rel}; rebuild")
    for rel, digest in record["artifacts"].items():
        if _sha(root / "build/tcc_layer" / rel) != digest:
            raise DrawLayerError(f"layer artifact changed on disk: {rel}; rebuild")
    current = sorted(str(p.relative_to(root)) for p in (root / "src/layer").rglob("*")
                     if p.is_file() and p.suffix in {".cpp", ".vert", ".frag", ".comp"})
    if current != sorted(record["sources"]):
        raise DrawLayerError("layer source set changed since the build; rebuild")
    return record


def parse_amplify(spec: str | None) -> tuple[str, int] | None:
    """`<16-hex driver pipeline hash>:<K>` -> (hash, K)."""
    if not spec:
        return None
    m = re.fullmatch(r"([0-9a-fA-F]{1,16}):([1-9][0-9]*)", spec)
    if not m:
        raise DrawLayerError(f"amplify spec must be <hash hex>:<K>, got {spec!r}")
    return m.group(1).lower().zfill(16), int(m.group(2))


def env(out: Path, mode: str = "overlap", frames: str | None = None, amplify: str | None = None,
        base_radv_debug: str | None = None, top: str | None = None, isa: bool = False,
        counters: int | None = None, counters_scope: str = "command_buffer",
        counters_pipelines: str | None = None) -> dict[str, str]:
    """Loader and layer variables for one run writing into `out` (created here)."""
    if mode not in MODES:
        raise DrawLayerError(f"mode must be one of {MODES}")
    if frames is not None and not re.fullmatch(r"\d+-\d+", frames):
        raise DrawLayerError(f"frames must be a-b, got {frames!r}")
    record = build_record()
    out.mkdir(parents=True, exist_ok=False)
    e = {"VK_LAYER_PATH": record["layer_dir"], "VK_INSTANCE_LAYERS": LAYER_NAME,
         "TCC_DRAWTIME_OUT": str(out), "TCC_DRAWTIME_MODE": "off" if mode == "off" else "timestamps"}
    if frames:
        e["TCC_DRAWTIME_FRAMES"] = frames
    if top is not None:
        if top not in ("first", "all"):
            raise DrawLayerError("top must be first or all")
        e["TCC_DRAWTIME_TOP"] = top
    if isa:
        e["TCC_DRAWTIME_ISA"] = "1"     # capture each executable's ACO assembly (cost model, T2)
    if counters is not None:
        # Counter mode (T4): one VK_KHR_performance_query group per run, timestamps off.
        if counters < 0 or counters_scope not in ("command_buffer", "draw"):
            raise DrawLayerError("counters must be a group index >= 0 and scope command_buffer or draw")
        e["TCC_COUNTERS"] = str(int(counters))
        if counters_scope == "draw":
            e["TCC_COUNTERS_SCOPE"] = "draw"
        if counters_pipelines:
            if not re.fullmatch(r"[0-9a-fA-F]{1,16}(,[0-9a-fA-F]{1,16})*", counters_pipelines):
                raise DrawLayerError("counters_pipelines must be comma-separated driver hashes")
            e["TCC_COUNTERS_PIPELINES"] = counters_pipelines
    amp = parse_amplify(amplify)
    if amp:
        e["TCC_AMPLIFY"] = f"{amp[0]}:{amp[1]}"
    if mode == "serial":
        # Isolated draws: RADV waits for idle after each one; both timestamps per draw give its span.
        flags = [f for f in (base_radv_debug or "").split(",") if f]
        e["RADV_DEBUG"] = ",".join([*flags, "syncshaders"])
        e["TCC_DRAWTIME_TOP"] = "all"
    return e
