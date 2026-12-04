#!/usr/bin/env bash
# Collects the running state of SC Cockpit Relay into diagnose.txt, for a bug report.
# Read-only: it sends no keys and changes nothing.   Run:  bash diagnose.sh
here="$(cd "$(dirname "$0")" && pwd)"
out="$here/diagnose.txt"
api="http://127.0.0.1:8766"
section() { printf '\n== %s\n' "$1"; }
{
    echo "SC Cockpit Relay diagnose, $(date '+%Y-%m-%d %H:%M:%S %Z')"
    section "user session (systemctl --user needs it)"
    printf 'user %s (uid %s), XDG_RUNTIME_DIR=%s, DBUS_SESSION_BUS_ADDRESS=%s\n' \
        "${USER:-?}" "$(id -u)" "${XDG_RUNTIME_DIR:-<not set>}" "${DBUS_SESSION_BUS_ADDRESS:-<not set>}"
    ls -ld "/run/user/$(id -u)" 2>&1
    loginctl show-user "$(id -un)" -p State -p Linger 2>&1
    printf 'systemd --user: %s\n' "$(systemctl --user is-system-running 2>&1)"
    section "bridge service"
    systemctl --user status sc-bridge --no-pager -n 0 2>&1 | head -n 12
    section "processes (start time and command)"
    ps -eo pid,lstart,args | grep -E -- '-m bridge|companion|StarCitizen\.exe|RSI Launcher|sc-panel|sc-setup' | grep -v grep | cut -c1-220
    section "listening ports"
    ss -ltnp 2>/dev/null | grep -E ':(8766|8767|8000|2942)\b' || echo "none of 8766, 8767, 8000, 2942"
    section "bridge /status"
    curl -s -m 3 "$api/status" | head -c 1200 || echo "no answer"
    echo
    section "bridge pages"
    for p in /dash/ /dash/dash.js /dash/layout /actions; do
        printf '%-16s %s\n' "$p" "$(curl -s -m 3 -o /dev/null -w '%{http_code} %{size_download} bytes %{time_total}s' "$api$p")"
    done
    section "setup window server"
    curl -s -m 3 http://127.0.0.1:8767/api/ping || echo "not running"
    echo
    section "Companion"
    printf 'web:      %s\n' "$(curl -s -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/)"
    printf 'sc_page:  %s\n' "$(curl -s -m 3 http://127.0.0.1:8000/api/custom-variable/sc_page/value)"
    section "virtual devices"
    grep -B1 -A4 'SC Bridge' /proc/bus/input/devices | grep -E '^(N|H):'
    section "bridge log (journal)"
    journalctl --user -u sc-bridge -n 80 --no-pager 2>&1 | cut -c1-240
    section "setup report"
    "$here/.venv/bin/python" -m bridge.setup --report 2>&1
} > "$out" 2>&1
echo "Written: $out"
