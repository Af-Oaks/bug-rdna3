#!/usr/bin/env bash
# Build the telemetry-only RADV `build/install_perf` next to the stock one.
#
#   bash scripts/build_mesa_perf.sh [jobs]      # default jobs: nproc - 1
#
# Why it exists (2026-10-24, user request): the pinned RADV exposes
# VK_KHR_performance_query only on GFX10.3, so on this gfx1101 there is no way to
# read wave, instruction, VALU-busy or cache-hit counters for a dispatch. The
# patches in scripts/mesa-perf-patches/ enable the query on GFX11, correct the
# one GFX11 select that moved (TCP REQ_MISS, taken from ac_spm.c's own GFX11
# table) and guard the select1 reset that segfaulted on GFX11's SQ blocks, which
# declare SPM modules but no select1 registers (found 2026-10-25, run x1). Patch
# 0003 makes the RGP capture directory configurable (AC_RGP_OUTPUT_DIR; Mesa
# hard-codes /tmp, which a game inside Steam's pressure-vessel may not share).
# They touch the query and capture paths only, not ACO.
#
# Use: counter passes only. Durations and compiled code come from the stock
# driver; `tcc microbench fp32-vopd --mode explore` additionally checks that the
# ISA compiled under this build is byte-identical to the stock one before it
# reports any counter, and checks each counter against the specimen's exact
# wave/instruction totals.
#
# lib/mesa is never modified (its tree is exported with `git archive`) and the
# stock build/install is never touched. build/mesa_perf/BUILD.json records the
# upstream commit, the patch hashes and the driver library hash.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UPSTREAM="lib/mesa"
SRC="build/mesa-perf-src"
OUT="build/mesa_perf"
PREFIX="$ROOT/build/install_perf"
PATCHES=(scripts/mesa-perf-patches/0*.patch)
EXPECTED_COMMIT="6e3d8057357e9375952343c6ed7bc4ef0237f5c7"
JOBS="${1:-$(($(nproc) - 1))}"

commit="$(git -C "$UPSTREAM" rev-parse HEAD)"
if [ "$commit" != "$EXPECTED_COMMIT" ]; then
    echo "lib/mesa is at $commit; the patch was written against $EXPECTED_COMMIT" >&2
    exit 1
fi

# The exported tree is patched once, at configure time. A changed patch set
# must therefore start from a fresh export, or BUILD.json would list patches
# that were never compiled in.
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
    # Same options as the stock build/mesa (meson introspect, 2026-10-24).
    meson setup "$OUT" "$SRC" --prefix="$PREFIX" -Dgallium-drivers= -Dvulkan-drivers=amd \
        -Dbuildtype=debugoptimized -Dllvm=enabled -Dvideo-codecs=all_free
    echo "$PATCHSET" > "$OUT/.patchset"
fi
ninja -C "$OUT" -j"$JOBS" install

python3 - "$ROOT" "$commit" "$PREFIX" "$OUT/BUILD.json" "${PATCHES[@]}" <<'PY'
import hashlib, json, sys, datetime, pathlib
root, commit, prefix, out, *patches = sys.argv[1:]
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
lib = next(pathlib.Path(prefix).rglob("libvulkan_radeon.so"))
icd = next(pathlib.Path(prefix).rglob("radeon_icd.*.json"))
json.dump({"tool": "radv-perf", "purpose": "performance counters only",
           "upstream": "lib/mesa", "upstream_commit": commit,
           "patches": {p: sha(f"{root}/{p}") for p in patches},
           "icd": str(icd), "library": str(lib), "library_sha256": sha(lib),
           "built_at": datetime.datetime.now(datetime.UTC).replace(microsecond=0).isoformat()},
          open(f"{root}/{out}", "w"), indent=2)
print(open(f"{root}/{out}").read())
PY
