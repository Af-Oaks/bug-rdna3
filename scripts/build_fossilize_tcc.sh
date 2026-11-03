#!/usr/bin/env bash
# Build the patched replayer `fossilize-replay-tcc` next to the stock one.
#
#   bash scripts/build_fossilize_tcc.sh
#
# Why it exists (found 2026-10-06): stock fossilize-replay intersects the replay
# device's features with the application's *recorded* features. Databases from
# older capture layers record no descriptor-buffer features, yet contain layouts
# that use descriptor buffers, so the replayer disables the extension and drops
# every dependent pipeline without an error. Sol Cesto replayed 211 of 1,820
# graphics pipelines because of it. The patch in scripts/fossilize-patches/
# promotes the feature only when it was not recorded -- the same workaround
# Fossilize already applies for robustness2.
#
# The stock build in build/install/bin is never modified: earlier results were
# produced with it, and replacing a shared tool under past evidence is not done.
# The patched binary gets its own name, and build/fossilize-tcc/BUILD.json
# records the upstream commit, the patch hash and the binary hash.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UPSTREAM="lib/Fossilize"
SRC="build/fossilize-tcc-src"
OUT="build/fossilize-tcc"
PATCHES=(scripts/fossilize-patches/0*.patch)
DEST="build/install/bin/fossilize-replay-tcc"
EXPECTED_COMMIT="0968a978bf700190a314ed5db7e1de2563cddb21"

commit="$(git -C "$UPSTREAM" rev-parse HEAD)"
if [ "$commit" != "$EXPECTED_COMMIT" ]; then
    echo "lib/Fossilize is at $commit; the patch was written against $EXPECTED_COMMIT" >&2
    exit 1
fi
if [ -n "$(git -C "$UPSTREAM" status --porcelain)" ]; then
    echo "lib/Fossilize has local changes; refusing to build from a dirty upstream" >&2
    exit 1
fi

rm -rf "$SRC" "$OUT"
cp -a "$UPSTREAM" "$SRC"
for patch in "${PATCHES[@]}"; do
    git -C "$SRC" apply --check "$ROOT/$patch"
    git -C "$SRC" apply "$ROOT/$patch"
done

cmake -S "$SRC" -B "$OUT" -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$OUT" --target fossilize-replay -j"$(($(nproc) - 1))"

install -m 0755 "$OUT/cli/fossilize-replay" "$DEST"

python3 - "$ROOT" "$commit" "$DEST" "$OUT/BUILD.json" "${PATCHES[@]}" <<'PY'
import hashlib, json, sys, datetime
root, commit, dest, out, *patches = sys.argv[1:]
sha = lambda p: hashlib.sha256(open(f"{root}/{p}", "rb").read()).hexdigest()
json.dump({"tool": "fossilize-replay-tcc", "upstream": "lib/Fossilize",
           "upstream_commit": commit, "patches": {p: sha(p) for p in patches},
           "binary": dest, "binary_sha256": sha(dest),
           "built_at": datetime.datetime.now(datetime.UTC).replace(microsecond=0).isoformat()},
          open(f"{root}/{out}", "w"), indent=2)
print(open(f"{root}/{out}").read())
PY
echo "installed: $DEST"
