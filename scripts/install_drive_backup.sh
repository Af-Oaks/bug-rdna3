#!/usr/bin/env bash
# Install the Drive backup triggers (owner: src/experiment/drive_backup.py):
#   * .git/hooks/post-commit  -> a detached backup after every commit
#   * systemd user timer      -> a daily backup at 03:30 (data changes without commits)
# Idempotent. Remove with: scripts/install_drive_backup.sh --uninstall
set -euo pipefail
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
UV=$(command -v uv)
HOOK="$ROOT/.git/hooks/post-commit"
UNIT_DIR="$HOME/.config/systemd/user"
RUN="$UV run --project $ROOT python $ROOT/scripts/drive_backup.py"

if [[ ${1:-} == --uninstall ]]; then
    rm -f "$HOOK"
    systemctl --user disable --now tcc-drive-backup.timer 2>/dev/null || true
    rm -f "$UNIT_DIR/tcc-drive-backup.service" "$UNIT_DIR/tcc-drive-backup.timer"
    systemctl --user daemon-reload
    echo "drive backup triggers removed"; exit 0
fi

cat > "$HOOK" <<HOOK
#!/bin/sh
# Drive backup after each commit (scripts/install_drive_backup.sh). Detached: never slows git.
setsid nohup $RUN --trigger post-commit >/dev/null 2>&1 < /dev/null &
HOOK
chmod +x "$HOOK"

mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/tcc-drive-backup.service" <<UNIT
[Unit]
Description=TCC_bug_amd backup to Google Drive (scripts/drive_backup.py)

[Service]
Type=oneshot
ExecStart=$RUN --trigger timer
Nice=15
IOSchedulingClass=idle
# 75 = GPU lease held: not a failure, the next trigger resumes.
SuccessExitStatus=75
UNIT
cat > "$UNIT_DIR/tcc-drive-backup.timer" <<UNIT
[Unit]
Description=Daily TCC_bug_amd backup to Google Drive

[Timer]
OnCalendar=*-*-* 03:30
Persistent=true
RandomizedDelaySec=10min

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now tcc-drive-backup.timer
echo "installed: $HOOK and tcc-drive-backup.timer"
systemctl --user list-timers tcc-drive-backup.timer --no-pager
