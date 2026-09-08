#!/bin/sh
# tcc-launch.sh -- Steam %command% wrapper for armed-profile launches.
#
# One-time human setup per game (Steam > Properties > Launch Options):
#   /home/methos/Documents/faculdade/TCC_bug_amd/bin/tcc-launch.sh %command%
#
# CONTRACT: this script must NEVER break a launch. Every failure path ends
# in `exec "$@"` (launch the game untouched). No set -e, no set -u, no
# bashisms -- pressure-vessel runs this with /bin/sh (dash).
#
# Armed state lives in $HOME/.tcc/armed.env (flat KEY=value, written by
# `tcc arm`). $HOME because pressure-vessel mounts $HOME but not /tmp.

ARMED="$HOME/.tcc/armed.env"

# 1. Nothing armed -> untouched launch.
[ -f "$ARMED" ] || exec "$@"

_get() { grep "^$1=" "$ARMED" 2>/dev/null | head -n 1 | cut -d= -f2-; }

TCC_EXPIRES_EPOCH=$(_get TCC_EXPIRES_EPOCH)
TCC_APPID=$(_get TCC_APPID)
TCC_LOG_DIR=$(_get TCC_LOG_DIR)
[ -n "$TCC_LOG_DIR" ] || TCC_LOG_DIR="$HOME/.tcc/logs"

_note() {
    # best-effort breadcrumb even when we bail out untouched
    mkdir -p "$TCC_LOG_DIR" 2>/dev/null &&
        printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" \
            >> "$TCC_LOG_DIR/wrapper.log" 2>/dev/null
}

# 2. Stale armed profile (past TTL) -> untouched launch. Checked BEFORE any
#    export so a stale ICD can never leak into the game environment.
NOW=$(date +%s 2>/dev/null || echo 0)
case "$TCC_EXPIRES_EPOCH" in
    ''|*[!0-9]*) _note "malformed TCC_EXPIRES_EPOCH; launching untouched"; exec "$@" ;;
esac
if [ "$NOW" -gt "$TCC_EXPIRES_EPOCH" ]; then
    _note "armed profile stale (expired $TCC_EXPIRES_EPOCH, now $NOW); launching untouched"
    mv "$ARMED" "$ARMED.stale" 2>/dev/null
    exec "$@"
fi

# 3. Armed for a different game -> untouched launch, keep the armed file
#    for the game it was meant for. ($SteamAppId may be absent in some
#    pressure-vessel setups -- then TTL + one-shot are the safety nets.)
if [ -n "$SteamAppId" ] && [ -n "$TCC_APPID" ] && [ "$SteamAppId" != "$TCC_APPID" ]; then
    _note "armed for appid $TCC_APPID but launching $SteamAppId; untouched"
    exec "$@"
fi

# 4. Export sanitized KEY=value lines.
APPLIED_KEYS=""
while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
        [A-Za-z_]*=*)
            case "${line%%=*}" in
                *[!A-Za-z0-9_]*) ;;  # weird chars in key: skip
                *) export "$line" 2>/dev/null && APPLIED_KEYS="$APPLIED_KEYS ${line%%=*}" ;;
            esac
            ;;
    esac
done < "$ARMED"

# 5. Launch log.
{
    mkdir -p "$TCC_LOG_DIR" 2>/dev/null
    LOG="$TCC_LOG_DIR/launch_$(date '+%Y%m%d-%H%M%S').log"
    {
        echo "date:    $(date '+%Y-%m-%d %H:%M:%S')"
        echo "appid:   ${SteamAppId:-unknown} (armed for: ${TCC_APPID:-any})"
        echo "profile: $(_get TCC_PROFILE)"
        echo "applied:$APPLIED_KEYS"
        echo "argv:"
        for a in "$@"; do printf '  %s\n' "$a"; done
    } > "$LOG" 2>/dev/null
} 2>/dev/null

# 6. One-shot consumption (default): rename so the next launch is untouched.
if [ "$(_get TCC_ONE_SHOT)" = "1" ]; then
    mv "$ARMED" "$ARMED.used" 2>/dev/null
    mv "$HOME/.tcc/armed.json" "$HOME/.tcc/armed.json.used" 2>/dev/null
    _note "one-shot armed profile consumed"
fi

# 7. Optional exe override (e.g. Metro's standalone Benchmark.exe): replace
#    the arg whose basename matches TCC_EXE_MATCH. If nothing matches, the
#    original argv is preserved as-is.
if [ -n "$TCC_EXE_OVERRIDE" ] && [ -n "$TCC_EXE_MATCH" ] && [ $# -gt 0 ]; then
    i=0
    n=$#
    replaced=0
    while [ "$i" -lt "$n" ]; do
        a=$1
        shift
        case "$a" in
            "$TCC_EXE_MATCH"|*/"$TCC_EXE_MATCH")
                set -- "$@" "$TCC_EXE_OVERRIDE"
                replaced=1
                ;;
            *)
                set -- "$@" "$a"
                ;;
        esac
        i=$((i + 1))
    done
    _note "exe override: match=$TCC_EXE_MATCH replaced=$replaced"
fi

# 8. Hand off, through mangohud when requested and available in-container.
if [ "$TCC_MANGOHUD" = "1" ] && command -v mangohud >/dev/null 2>&1; then
    exec mangohud "$@"
fi
exec "$@"
