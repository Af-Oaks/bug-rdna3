#!/usr/bin/env bash
# Build VK_LAYER_TCC_drawtime and its graphics test app into build/tcc_layer/ (join tooling T1/T4/T5,
# docs/plans/JOIN_TOOLING_PLAN.md). Rebuilds from scratch every time; BUILD.json records the
# source and artifact hashes that src/layer/drawlayer.py checks before using the layer.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$REPO/src/layer"
OUT="$REPO/build/tcc_layer"
CXXFLAGS=(-O2 -std=c++17 -Wall -Wextra -Werror -Wno-missing-field-initializers)

rm -rf "$OUT"
mkdir -p "$OUT/shaders"

g++ "${CXXFLAGS[@]}" -fPIC -shared -fvisibility=hidden "$SRC/tcc_drawtime.cpp" -o "$OUT/libVkLayer_tcc_drawtime.so"

cat > "$OUT/VkLayer_tcc_drawtime.json" <<EOF
{
  "file_format_version": "1.2.0",
  "layer": {
    "name": "VK_LAYER_TCC_drawtime",
    "type": "GLOBAL",
    "library_path": "$OUT/libVkLayer_tcc_drawtime.so",
    "api_version": "1.4.341",
    "implementation_version": "1",
    "description": "TCC join tooling: per-draw GPU timestamps, pipeline statistics, in-place amplification"
  }
}
EOF

for s in "$SRC"/tests/*.vert "$SRC"/tests/*.frag "$SRC"/tests/*.comp; do
    [ -e "$s" ] || continue
    glslangValidator -V "$s" -o "$OUT/shaders/$(basename "$s").spv" >/dev/null
done
if [ -e "$SRC/tests/draw_app.cpp" ]; then
    g++ "${CXXFLAGS[@]}" "$SRC/tests/draw_app.cpp" -lvulkan -o "$OUT/draw_app"
fi

python3 - "$REPO" "$OUT" <<'EOF'
import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
repo, out = Path(sys.argv[1]), Path(sys.argv[2])
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
sources = sorted(p for p in (repo / "src/layer").rglob("*") if p.is_file() and p.suffix in {".cpp", ".vert", ".frag", ".comp"})
record = {
    "purpose": "join tooling T1/T4/T5: VK_LAYER_TCC_drawtime (docs/plans/JOIN_TOOLING_PLAN.md)",
    "sources": {str(p.relative_to(repo)): sha(p) for p in sources},
    "artifacts": {str(p.relative_to(out)): sha(p) for p in sorted(out.rglob("*")) if p.is_file() and p.name != "BUILD.json"},
    "compiler": subprocess.run(["g++", "--version"], capture_output=True, text=True).stdout.splitlines()[0],
    "manifest": str(out / "VkLayer_tcc_drawtime.json"),
    "layer_dir": str(out),
    "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
}
(out / "BUILD.json").write_text(json.dumps(record, indent=1) + "\n")
print(out / "BUILD.json")
EOF
