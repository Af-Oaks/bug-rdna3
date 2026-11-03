#!/usr/bin/env bash
# Optional: let scripts/clock/<profile>.sh run without a password, for you and for agents.
#
#   sudo bash scripts/install_gpu_clock_helper.sh            # install or refresh
#   sudo bash scripts/install_gpu_clock_helper.sh --dry-run  # print, change nothing
#   sudo bash scripts/install_gpu_clock_helper.sh --revoke   # remove both files
#   sudo bash scripts/install_gpu_clock_helper.sh --allow-quiet-runs  # install + quiet runs (below)
#
# READ THIS BEFORE RUNNING IT. It is the user's action; no agent, plan or skill runs it.
# It changes exactly two things:
#
#   1. Copies scripts/gpu_quiet_run.py to /usr/local/libexec/tcc-gpu/gpu_quiet_run.py,
#      owned by root and not writable by you, with its repository path pinned. Editing the
#      repository copy afterwards does NOT change what runs as root; re-run this script
#      after reviewing a change to refresh it.
#   2. Installs /etc/sudoers.d/tcc-gpu-clock (checked with visudo) allowing the invoking
#      user to run, without a password, ONLY these six exact commands:
#         /usr/bin/python3 -I /usr/local/libexec/tcc-gpu/gpu_quiet_run.py --set <profile>
#      for profile in max, standard, both6, auto.
#      Anything else (quiet runs, --for, --restore, other arguments) still asks for a password.
#
#   With --allow-quiet-runs (user decision 2026-11-02: the agent runs the battery in batches),
#   the rule also allows, without a password, quiet runs of the pinned copy:
#         /usr/bin/python3 -I $DEST --profiles *    (a quiet run; profiles checked by the script)
#         /usr/bin/python3 -I $DEST --calibrate *   (the 10 s reference load)
#         /usr/bin/python3 -I $DEST --dry-run *     (read-only preflight)
#      The benchmark command after `--` still runs as you; as root the script only closes
#      listed network apps (never games), detaches the console, writes clock limits within
#      its profiles and restores everything (watchdog). --restore accepts only state files
#      in the root-only /run/tcc-gpu-quiet. Remove it all with --revoke.
#
# What that permits: any process running as you (including an agent) can switch the GPU
# between these clock profiles. --set refuses during an active quiet run, never exceeds
# +6% over the measured reference, and writes only frequency limits and the DPM level.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$REPO/scripts/gpu_quiet_run.py"
DEST_DIR=/usr/local/libexec/tcc-gpu
DEST="$DEST_DIR/gpu_quiet_run.py"
SUDOERS=/etc/sudoers.d/tcc-gpu-clock
PROFILES=(max standard both6 auto)

mode=apply
quiet_runs=0
case "${1:-}" in
    --dry-run) mode=dry-run ;;
    --revoke)  mode=revoke ;;
    --allow-quiet-runs) mode=apply; quiet_runs=1 ;;
    "")        mode=apply ;;
    *) echo "usage: $0 [--dry-run|--revoke|--allow-quiet-runs]" >&2; exit 2 ;;
esac

user="${SUDO_USER:-}"
if [ "$mode" != dry-run ] && { [ "$(id -u)" -ne 0 ] || [ -z "$user" ] || [ "$user" = root ]; }; then
    echo "run it with sudo from your own account: sudo bash $0 ${1:-}" >&2
    exit 1
fi
user="${user:-$(id -un)}"

rule="$user ALL=(root) NOPASSWD: "
first=1
for p in "${PROFILES[@]}"; do
    [ $first -eq 1 ] || rule+=", "
    rule+="/usr/bin/python3 -I $DEST --set $p"
    first=0
done
if [ "$quiet_runs" -eq 1 ]; then
    for m in --profiles --calibrate --dry-run; do
        rule+=", /usr/bin/python3 -I $DEST $m *"
    done
fi

echo "source:  $SRC ($(sha256sum "$SRC" | cut -c1-16)…)"
echo "copy to: $DEST (root:root 0755, repository path pinned to $REPO)"
echo "sudoers: $SUDOERS"
echo "  $rule"
echo "mode:    $mode"
echo

if [ "$mode" = dry-run ]; then
    echo "nothing was changed."
    exit 0
fi

if [ "$mode" = revoke ]; then
    rm -f "$SUDOERS" "$DEST"
    rmdir "$DEST_DIR" 2>/dev/null || true
    echo "removed. scripts/clock/*.sh now ask for a password again."
    exit 0
fi

grep -q "TCC-REPO-LINE" "$SRC" || { echo "pin marker missing in $SRC; refusing" >&2; exit 1; }
install -d -o root -g root -m 0755 "$DEST_DIR"
tmp="$(mktemp "$DEST_DIR/.gpu_quiet_run.XXXXXX")"
sed "s|^REPO = SELF.parent.parent  # TCC-REPO-LINE.*|REPO = Path(\"$REPO\")  # pinned by install_gpu_clock_helper.sh|" \
    "$SRC" > "$tmp"
grep -q "^REPO = Path(\"$REPO\")" "$tmp" || { rm -f "$tmp"; echo "pinning failed; refusing" >&2; exit 1; }
chown root:root "$tmp"
chmod 0755 "$tmp"
mv -f "$tmp" "$DEST"
/usr/bin/python3 -I "$DEST" --self-test

stmp="$(mktemp /etc/sudoers.d/.tcc-gpu-clock.XXXXXX)"
printf '# Installed by %s/scripts/install_gpu_clock_helper.sh; remove with --revoke.\n%s\n' "$REPO" "$rule" > "$stmp"
chmod 0440 "$stmp"
if ! visudo -cf "$stmp" >/dev/null; then
    rm -f "$stmp"
    echo "visudo rejected the rule; nothing installed in sudoers" >&2
    exit 1
fi
mv -f "$stmp" "$SUDOERS"

echo
echo "installed. Copy SHA-256: $(sha256sum "$DEST" | cut -c1-64)"
echo "Check as $user, without a password:  sudo -n /usr/bin/python3 -I $DEST --set auto"
echo "Then: scripts/clock/max.sh … scripts/clock/auto.sh"
if [ "$quiet_runs" -eq 1 ]; then
    echo "Quiet runs: ./scripts/run_quiet_battery.sh now uses $DEST without a password."
fi
