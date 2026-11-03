#!/usr/bin/env bash
# Build an ACO-patched RADV variant next to the stock one (Track A remedies, line A5).
#
#   bash scripts/build_mesa_aco_variant.sh <name> [jobs]     # default jobs: nproc - 1
#
# Applies scripts/aco-patches/<name>/0*.patch to a `git archive` export of the
# pinned lib/mesa and installs build/install_aco_<name>. A compiler profile selects
# it through [env] VK_ICD_FILENAMES, and every microbenchmark dispatch records the
# ICD and library hashes, so a result names the exact patched compiler.
#
# Written 2026-10-26 on the model of build_mesa_perf.sh. Unlike
# scripts/build_custom_aco.sh, it never syncs into lib/mesa: that tree backs the
# stock driver every other profile uses, and replacing it under a run is forbidden
# (.rules/PROJECT.md). build/mesa_aco_<name>/BUILD.json records the upstream commit,
# the patch hashes and the driver library hash.
set -euo pipefail

NAME="${1:?usage: build_mesa_aco_variant.sh <name> [jobs]}"
[[ "$NAME" =~ ^[a-z0-9-]+$ ]] || { echo "variant name must be [a-z0-9-]+" >&2; exit 1; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UPSTREAM="lib/mesa"
SRC="build/mesa-aco-$NAME-src"
OUT="build/mesa_aco_$NAME"
PREFIX="$ROOT/build/install_aco_$NAME"
shopt -s nullglob
PATCHES=(scripts/aco-patches/"$NAME"/0*.patch)
[ ${#PATCHES[@]} -gt 0 ] || { echo "no patches in scripts/aco-patches/$NAME/" >&2; exit 1; }
EXPECTED_COMMIT="6e3d8057357e9375952343c6ed7bc4ef0237f5c7"
JOBS="${2:-$(($(nproc) - 1))}"

commit="$(git -C "$UPSTREAM" rev-parse HEAD)"
if [ "$commit" != "$EXPECTED_COMMIT" ]; then
    echo "lib/mesa is at $commit; the patches were written against $EXPECTED_COMMIT" >&2
    exit 1
fi

# A changed patch set starts from a fresh export, so BUILD.json never lists a patch
# that was not compiled in.
PATCHSET="$(sha256sum "${PATCHES[@]}" | sha256sum | cut -d' ' -f1)"
if [ "$(cat "$OUT/.patchset" 2>/dev/null)" != "$PATCHSET" ]; then
    rm -rf "$OUT"
fi
if [ ! -f "$OUT/build.ninja" ]; then
    rm -rf "$SRC"
    mkdir -p "$SRC"
    git -C "$UPSTREAM" archive "$EXPECTED_COMMIT" | tar -x -C "$SRC"
    for patch in "${PATCHES[@]}"; do
        patch -d "$SRC" -p1 --dry-run < "$patch" >/dev/null
        patch -d "$SRC" -p1 < "$patch"
    done
    # Same options as the stock build/mesa.
    meson setup "$OUT" "$SRC" --prefix="$PREFIX" -Dgallium-drivers= -Dvulkan-drivers=amd \
        -Dbuildtype=debugoptimized -Dllvm=enabled -Dvideo-codecs=all_free
    echo "$PATCHSET" > "$OUT/.patchset"
fi
ninja -C "$OUT" -j"$JOBS" install

python3 - "$ROOT" "$NAME" "$commit" "$PREFIX" "$OUT/BUILD.json" "${PATCHES[@]}" <<'PY'
import hashlib, json, sys, datetime, pathlib
root, name, commit, prefix, out, *patches = sys.argv[1:]
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
lib = next(pathlib.Path(prefix).rglob("libvulkan_radeon.so"))
icd = next(pathlib.Path(prefix).rglob("radeon_icd.*.json"))
json.dump({"tool": f"radv-aco-{name}", "purpose": "Track A compiler remedy variant",
           "upstream": "lib/mesa", "upstream_commit": commit,
           "patches": {p: sha(f"{root}/{p}") for p in patches},
           "icd": str(icd), "library": str(lib), "library_sha256": sha(lib),
           "built_at": datetime.datetime.now(datetime.UTC).replace(microsecond=0).isoformat()},
          open(f"{root}/{out}", "w"), indent=2)
print(open(f"{root}/{out}").read())
PY
