#!/usr/bin/env bash
# Install (or remove) the capture "button": a GNOME custom shortcut for bin/tcc-mark.sh.
#
#   bash scripts/install_capture_hotkey.sh                # Ctrl+Shift+F9
#   bash scripts/install_capture_hotkey.sh '<Super>F9'    # another chord (GNOME accelerator syntax)
#   bash scripts/install_capture_hotkey.sh --uninstall
#
# Why (2026-10-25, user goal): option C captures the frame on screen when the key
# is pressed, so captures of one scene under different compiler profiles line
# up; a fixed frame number would not. The shortcut is handled by the compositor
# (GNOME Shell), so it works over a fullscreen game. Ctrl+Alt+F<n> is avoided:
# those switch virtual terminals. Existing custom shortcuts are kept; only the
# entry named below is added or removed, and an occupied chord is refused.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCHEMA="org.gnome.settings-daemon.plugins.media-keys"
ENTRY="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/tcc-capture-mark/"
BINDING="${1:-<Control><Shift>F9}"

command -v gsettings >/dev/null || { echo "gsettings not found: GNOME only" >&2; exit 1; }
current="$(gsettings get "$SCHEMA" custom-keybindings)"

python_list() {   # edit the gsettings string list: add|remove ENTRY
    python3 - "$1" "$current" "$ENTRY" <<'PY'
import ast, sys
op, raw, entry = sys.argv[1:]
raw = raw.removeprefix("@as ")
items = [] if raw.strip() in ("[]", "") else ast.literal_eval(raw)
items = [i for i in items if i != entry] + ([entry] if op == "add" else [])
print("[" + ", ".join(repr(i) for i in items) + "]")
PY
}

if [ "${1:-}" = "--uninstall" ]; then
    gsettings set "$SCHEMA" custom-keybindings "$(python_list remove)"
    gsettings reset-recursively "$SCHEMA.custom-keybinding:$ENTRY" 2>/dev/null || true
    echo "removed the tcc capture-mark shortcut"
    exit 0
fi

# Refuse a chord another custom shortcut already uses.
for path in $(python3 -c "import ast,sys; r=sys.argv[1].removeprefix('@as '); print(' '.join(ast.literal_eval(r) if r.strip()!='[]' else []))" "$current"); do
    [ "$path" = "$ENTRY" ] && continue
    other="$(gsettings get "$SCHEMA.custom-keybinding:$path" binding 2>/dev/null || true)"
    if [ "$other" = "'$BINDING'" ]; then
        echo "$BINDING is already bound by $path; pass another chord" >&2
        exit 1
    fi
done

chmod +x "$ROOT/bin/tcc-mark.sh"
gsettings set "$SCHEMA" custom-keybindings "$(python_list add)"
gsettings set "$SCHEMA.custom-keybinding:$ENTRY" name "tcc capture mark"
gsettings set "$SCHEMA.custom-keybinding:$ENTRY" command "$ROOT/bin/tcc-mark.sh mark"
gsettings set "$SCHEMA.custom-keybinding:$ENTRY" binding "$BINDING"
echo "installed: $BINDING -> $ROOT/bin/tcc-mark.sh mark"
gsettings get "$SCHEMA" custom-keybindings
