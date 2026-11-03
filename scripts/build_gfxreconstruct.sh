#!/usr/bin/env bash
# Build GFXReconstruct (Vulkan capture/replay) into build/install_gfxr.
#
#   bash scripts/build_gfxreconstruct.sh [jobs]     # default jobs: nproc - 1
#
# Why (2026-10-25, user goal "prepare both options"): option B records real
# game frames once and replays them under each compiler profile. Requires a dev
# build: vkd3d-proton titles must be captured with descriptor buffers disabled
# (GFXReconstruct issue #917 is open), which leaves mutable descriptors, whose
# replay assertion (issue #2941) was fixed only in September 2026.
#
# Source: build/gfxreconstruct-src, a shallow clone of the dev branch, pinned by
# EXPECTED_COMMIT below, reset to it and patched with scripts/gfxr-patches/*.patch
# on every build (0001: GFXRECON_CAPTURE_TRIGGER_FILE, so a desktop shortcut can
# start a capture; 0002: keep a sparse-binding-only queue family, without which
# vkd3d-proton replays deadlock; 0003: skip vkWaitForPresent(2)KHR, whose IDs in a
# trimmed capture refer to presents made before the capture began). build/install_gfxr/BUILD.json records the commit, the patch
# hashes, the layer manifest and the hashes of the layer library and replay tool.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
SRC="build/gfxreconstruct-src"
OUT="build/gfxreconstruct-build"
PREFIX="$ROOT/build/install_gfxr"
EXPECTED_COMMIT="a20d3dbf83df4f8e02d52e42f19f0ea060708237"   # dev, 2026-10-23
JOBS="${1:-$(($(nproc) - 1))}"

if [ ! -d "$SRC/.git" ]; then
    git clone --recursive --depth 1 --shallow-submodules -b dev \
        https://github.com/LunarG/gfxreconstruct.git "$SRC"
fi
commit="$(git -C "$SRC" rev-parse HEAD)"
if [ "$commit" != "$EXPECTED_COMMIT" ]; then
    echo "$SRC is at $commit; this script is pinned to $EXPECTED_COMMIT" >&2
    exit 1
fi

# Start from the pinned tree every time, then apply the patch set (submodules untouched).
git -C "$SRC" checkout -- framework
for p in scripts/gfxr-patches/0*.patch; do
    patch -d "$SRC" -p1 --dry-run < "$p" >/dev/null
    patch -d "$SRC" -p1 < "$p"
done

cmake -S "$SRC" -B "$OUT" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" -DBUILD_TESTING=OFF
ninja -C "$OUT" -j"$JOBS" install

python3 - "$ROOT" "$commit" "$PREFIX" scripts/gfxr-patches/0*.patch <<'PY'
import hashlib, json, sys, datetime, pathlib
root, commit, prefix, *patches = sys.argv[1:]
p = pathlib.Path(prefix)
def sha(f):
    return hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest()
layers = sorted(p.rglob("VkLayer_gfxreconstruct.json"))
libs = sorted(p.rglob("libVkLayer_gfxreconstruct.so"))
replay = sorted(p.rglob("gfxrecon-replay"))
if not (layers and libs and replay):
    sys.exit("install is missing the layer manifest, layer library or gfxrecon-replay")
# The installed manifest names the library by bare soname, which the loader can
# only find through the library search path; inside Steam's pressure-vessel it
# fails ("cannot open shared object file", 2026-10-25). A copy with an absolute
# library_path is what VK_LAYER_PATH points at.
abs_dir = p / "share" / "vulkan" / "explicit_layer.d.absolute"
abs_dir.mkdir(parents=True, exist_ok=True)
manifest = json.loads(layers[0].read_text())
manifest["layer"]["library_path"] = str(libs[0])
(abs_dir / layers[0].name).write_text(json.dumps(manifest, indent=4) + "\n")
record = {"purpose": "option B: capture and replay of real game frames",
          "upstream": "https://github.com/LunarG/gfxreconstruct", "branch": "dev",
          "commit": commit, "patches": {q: sha(pathlib.Path(root) / q) for q in patches},
          "layer_manifest": str(abs_dir / layers[0].name), "layer_dir": str(abs_dir),
          "layer_library": str(libs[0]), "layer_library_sha256": sha(libs[0]),
          "replay": str(replay[0]), "replay_sha256": sha(replay[0]),
          "built_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")}
(p / "BUILD.json").write_text(json.dumps(record, indent=2) + "\n")
print(json.dumps(record, indent=2))
PY
