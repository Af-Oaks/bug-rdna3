#!/usr/bin/env bash
# Launch the quiet-run microbenchmark battery as the invoking user. Sessions, plans and
# results must stay user-owned (the quiet run executes the benchmark as the user), so only
# the gpu_quiet_run.py calls inside the orchestrator use sudo.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

if [[ $EUID -eq 0 ]]; then
    echo "run_quiet_battery.sh: run it as your user, not with sudo; it asks for sudo itself" >&2
    exit 2
fi
sudo -v   # ask for the password once, before any console switch
exec "$REPO_DIR/build/venv/bin/python" "$REPO_DIR/scripts/run_quiet_battery.py" "$@"
