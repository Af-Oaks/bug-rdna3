#!/usr/bin/env bash
# Apply one GPU clock profile and leave it set: scripts/clock/<profile>.sh [--for SECONDS] [--dry-run]
# Rules: .rules/GPU_CLOCKS.md. Timings taken under a profile set this way are exploratory only;
# confirmatory timing uses a quiet run (scripts/gpu_quiet_run.py), which requires level `auto` first.
#
# Uses the root-owned helper installed by scripts/install_gpu_clock_helper.sh when present
# (passwordless for exactly `--set <profile>`, so an agent can call it with `sudo -n`).
# Otherwise it runs the repository copy through sudo, which asks the user for a password.
set -euo pipefail
profile="${1:?usage: apply.sh <standard|standard-od|sclk6|mclk6|both6|auto> [--for S] [--dry-run]}"
shift
helper=/usr/local/libexec/tcc-gpu/gpu_quiet_run.py
repo_copy="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/gpu_quiet_run.py"
for arg in "$@"; do
    if [ "$arg" = "--dry-run" ]; then
        exec /usr/bin/python3 -I "$repo_copy" --set "$profile" "$@"
    fi
done
if [ -f "$helper" ]; then
    echo "using root-owned helper $helper" >&2
    exec sudo /usr/bin/python3 -I "$helper" --set "$profile" "$@"
fi
echo "root-owned helper not installed; running the repository copy with sudo (password prompt)" >&2
exec sudo /usr/bin/python3 -I "$repo_copy" --set "$profile" "$@"
