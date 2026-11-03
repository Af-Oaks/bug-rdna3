#!/usr/bin/env bash
# Set GPU clock profile 'standard' (see .rules/GPU_CLOCKS.md). Options: --for SECONDS, --dry-run.
exec "$(dirname "${BASH_SOURCE[0]}")/apply.sh" standard "$@"
