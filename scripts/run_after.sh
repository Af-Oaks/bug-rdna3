#!/usr/bin/env bash
# Start a command once a log file contains a marker line, if enough disk is free.
#
#   setsid nohup bash scripts/run_after.sh <log> <marker> <min_free_gb> <command...> &
#
# Written 2026-10-10 to queue a 15-thread replay behind a single-thread job
# without ever running both at once (the machine keeps one thread free).
set -u
LOG=$1; MARK=$2; MIN_GB=$3; shift 3
until grep -q "$MARK" "$LOG" 2>/dev/null; do sleep 30; done
FREE_GB=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
if [ "$FREE_GB" -lt "$MIN_GB" ]; then
    echo "run_after: only ${FREE_GB} GB free (< ${MIN_GB}); not starting: $*" >&2
    exit 1
fi
exec "$@"
