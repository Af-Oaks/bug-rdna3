#!/usr/bin/env bash
# Append `tcc experiment progress` to a text log every N seconds while a run is alive.
#
#   setsid nohup bash scripts/progress_logger.sh A1.1 <run_id> <runner_pid> [600] &
#
# Written 2026-10-09 so a ten-hour census reports its health (bars, rate, ETA,
# busy children, efficiency per finished title) without anyone watching it.
set -u
EXP=$1; RUN=$2; PID=$3; EVERY=${4:-600}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/data/run-logs/progress.$EXP.$RUN.txt"
cd "$ROOT/src"
while :; do
    { echo "=== $(date '+%Y-%m-%d %H:%M:%S')"; "$ROOT/.venv/bin/python" -m cli experiment progress "$EXP" --run "$RUN" 2>&1; } >> "$LOG"
    kill -0 "$PID" 2>/dev/null || { echo "=== runner $PID exited $(date '+%H:%M:%S')" >> "$LOG"; break; }
    sleep "$EVERY"
done
