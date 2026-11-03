#!/usr/bin/env bash
# Check that a replayer survives a child that dies before reporting progress.
#
#   bash scripts/check_replayer_restart.sh [replayer] [corpus.foz]
#
# Why (2026-10-09): upstream master mode abandons a child's whole remaining range
# when the child dies without a progress report (a timeout handled off the
# compiling thread does this). 007firstlight lost 2.1% to one such death; in cs2
# a range is ~100k pipelines. Patch 0007 retries the same range up to twice.
#
# The check replays a small corpus with 2 children three times: undisturbed,
# and with the first child sent SIGSEGV as soon as it exists (before any
# progress). It passes when the killed run has exactly the undisturbed rows.
# First result (slaythespire2): unpatched 2,741 of 5,367 rows; with 0007 5,367,
# statistics identical.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
R="${1:-$ROOT/build/install/bin/fossilize-replay-tcc}"
FOZ="${2:-$ROOT/data/corpus/slaythespire2/corpus.foz}"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
export VK_ICD_FILENAMES="$ROOT/build/install/share/vulkan/icd.d/radeon_icd.x86_64.json"
export RADV_DEBUG=nocache MESA_SHADER_CACHE_DIR="$OUT/cache"

replay() {  # $1 = output name, $2 = 1 to kill the first child early
    "$R" "$FOZ" --master-process --num-threads 2 --timeout-seconds 300 \
        --enable-pipeline-stats "$OUT/$1.csv" > "$OUT/$1.log" 2>&1 &
    local master=$!
    if [ "$2" = 1 ]; then
        for _ in $(seq 1 2000); do
            child=$(pgrep -P "$master" | head -1 || true)
            if [ -n "$child" ]; then kill -SEGV "$child"; break; fi
            sleep 0.01
        done
    fi
    wait "$master"
    # Rows without the input path and timing columns, sorted, for comparison.
    python3 - "$OUT/$1.csv" <<'PY'
import csv, sys
rows = list(csv.reader(open(sys.argv[1])))
head = [h.strip() for h in rows[0]]
drop = {head.index(c) for c in ("Database", "PSO wall duration (ns)", "PSO duration (ns)",
                                 "Stage duration (ns)") if c in head}
body = sorted(tuple(v for i, v in enumerate(r) if i not in drop) for r in rows[1:])
open(sys.argv[1] + ".cmp", "w").write("\n".join(map(repr, body)))
print(len(body))
PY
}

base=$(replay base 0)
killed=$(replay killed 1)
echo "undisturbed rows: $base   child killed early: $killed"
grep -E "terminated before|Retrying the same range" "$OUT/killed.log" || true
if cmp -s "$OUT/base.csv.cmp" "$OUT/killed.csv.cmp"; then
    echo "PASS: the killed child's range was replayed, statistics identical"
else
    echo "FAIL: rows were lost or differ"; exit 1
fi
