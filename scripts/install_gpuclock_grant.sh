#!/usr/bin/env bash
# One-time privilege grant that makes METHODOLOGY gate 4 (clock control) reachable.
#
#   sudo bash scripts/install_gpuclock_grant.sh            # apply
#   sudo bash scripts/install_gpuclock_grant.sh --dry-run  # print, change nothing
#   sudo bash scripts/install_gpuclock_grant.sh --revoke   # undo
#
# READ THIS BEFORE RUNNING IT. It is deliberately a script you execute yourself
# rather than something the tooling applies: it changes filesystem permissions on
# a kernel interface, and no agent, stored plan or skill in this repository is
# authorization for that. `tcc` never invokes this file.
#
# What it changes, and nothing else:
#
#   1. chgrp video + chmod g+w on
#      /sys/class/drm/<card>/device/power_dpm_force_performance_level
#      so the timing owner can pin `profile_peak` and restore `auto` without sudo.
#      Writing this file selects an existing DPM performance level. It does not
#      raise a voltage, lift a power limit, overclock, or disable a thermal or
#      power protection. The card's own limits still apply; `profile_peak` is a
#      level the driver already offers to any root user.
#
#   2. Installs /etc/udev/rules.d/90-tcc-gpuclock.rules so that permission is
#      reapplied when the device appears. sysfs is recreated at boot, so without
#      this the grant silently disappears and a campaign that worked yesterday
#      cannot pin today.
#
# Who can then write it: members of group `video`. On a single-user workstation
# that is the desktop user. On a shared machine, understand that this lets every
# member of `video` change the GPU performance level, and decide whether that is
# acceptable before running this. Revoke with --revoke.
#
# The group is `video` because that is the group udev already assigns to the DRM
# character devices on this distribution, so it grants nothing broader than the
# set of accounts that can already drive the GPU.

set -euo pipefail

RULE_FILE=/etc/udev/rules.d/90-tcc-gpuclock.rules
LEVEL_FILE_NAME=power_dpm_force_performance_level
AMD_VENDOR=0x1002
GROUP=video

mode=apply
case "${1:-}" in
    --dry-run) mode=dry-run ;;
    --revoke)  mode=revoke ;;
    "")        mode=apply ;;
    *) echo "usage: $0 [--dry-run|--revoke]" >&2; exit 2 ;;
esac

# Resolve the AMD card the same way core/gpuclock.find_amd_device does: by vendor
# id, requiring exactly one match. Never assume card1 -- the numbering moves.
cards=()
for card in /sys/class/drm/card*; do
    dev="$card/device"
    [ -f "$dev/vendor" ] && [ -f "$dev/$LEVEL_FILE_NAME" ] || continue
    [ "$(cat "$dev/vendor")" = "$AMD_VENDOR" ] || continue
    cards+=("$dev")
done
if [ "${#cards[@]}" -ne 1 ]; then
    echo "expected exactly one AMD GPU exposing $LEVEL_FILE_NAME, found ${#cards[@]}" >&2
    printf '  %s\n' "${cards[@]:-<none>}" >&2
    exit 1
fi
DEVICE_DIR="${cards[0]}"
LEVEL_FILE="$DEVICE_DIR/$LEVEL_FILE_NAME"
DEVICE_ID="$(cat "$DEVICE_DIR/device" 2>/dev/null || echo unknown)"

echo "card:   $(basename "$(dirname "$DEVICE_DIR")") ($DEVICE_ID)"
echo "target: $LEVEL_FILE"
echo "before: $(stat -c '%U:%G %a' "$LEVEL_FILE")  level=$(cat "$LEVEL_FILE")"
echo "mode:   $mode"
echo

if [ "$mode" = dry-run ]; then
    echo "would run:"
    echo "  chgrp $GROUP $LEVEL_FILE"
    echo "  chmod g+w $LEVEL_FILE"
    echo "  install $RULE_FILE"
    echo "  udevadm control --reload"
    echo
    echo "nothing was changed."
    exit 0
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "this must run as root: sudo bash $0 ${1:-}" >&2
    exit 1
fi

if [ "$mode" = revoke ]; then
    rm -f "$RULE_FILE"
    chgrp root "$LEVEL_FILE"
    chmod 644 "$LEVEL_FILE"
    udevadm control --reload
    echo "after:  $(stat -c '%U:%G %a' "$LEVEL_FILE")"
    echo "revoked. gate 4 is now unmet by design; ./build/venv/bin/tcc gpu env --check confirms."
    exit 0
fi

if ! getent group "$GROUP" >/dev/null; then
    echo "group $GROUP does not exist on this system" >&2
    exit 1
fi

chgrp "$GROUP" "$LEVEL_FILE"
chmod g+w "$LEVEL_FILE"

# %p is the device path, so one rule covers whichever card the GPU comes up as.
cat > "$RULE_FILE" <<EOF
# Installed by scripts/install_gpuclock_grant.sh for the TCC RDNA3 timing gate.
# Reapplies group-write on the DPM performance level, which sysfs resets at boot.
# Remove this file (or run the script with --revoke) to withdraw the grant.
SUBSYSTEM=="pci", DRIVER=="amdgpu", ACTION=="add|change", RUN+="/bin/chgrp $GROUP /sys%p/$LEVEL_FILE_NAME", RUN+="/bin/chmod g+w /sys%p/$LEVEL_FILE_NAME"
EOF
chmod 644 "$RULE_FILE"
udevadm control --reload

echo "after:  $(stat -c '%U:%G %a' "$LEVEL_FILE")  level=$(cat "$LEVEL_FILE")"
echo "rule:   $RULE_FILE"
echo
if [ -w "$LEVEL_FILE" ] || [ "$(stat -c '%a' "$LEVEL_FILE" | cut -c2)" -ge 6 ]; then
    echo "grant applied. Verify as your normal user, NOT as root:"
    echo "  ./build/venv/bin/tcc gpu env --check"
    echo "  ./build/venv/bin/tcc gpu env --prove --session <id>"
else
    echo "grant did not take effect; inspect the permissions above" >&2
    exit 1
fi
echo
echo "Group membership matters: a user must be in '$GROUP' to use this."
echo "Check with: id -nG <user> | tr ' ' '\\n' | grep -x $GROUP"
echo "A newly added user must log out and back in before it applies."
