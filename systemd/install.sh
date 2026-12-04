#!/usr/bin/env bash
# Start the bridge and Companion automatically when you log in.
#
#   bash systemd/install.sh            # turn on (and start the bridge right away)
#   bash systemd/install.sh --off      # turn off again
#
# The bridge then runs as a user service (systemd --user); Companion starts through your
# desktop's autostart (~/.config/autostart). Bridge log: journalctl --user -u sc-bridge -f
# or logs/bridge.log in the project folder.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
units="$HOME/.config/systemd/user"
autostart="$HOME/.config/autostart"
desktop="$autostart/bitfocus-companion.desktop"
companion="${COMPANION:-$HOME/apps/companion/companion-launcher}"
apps="$HOME/.local/share/applications"
menu="$apps/sc-panel.desktop"
setup_menu="$apps/sc-cockpit-relay-setup.desktop"
toggle_menu="$apps/sc-panel-toggle.desktop"
tray_auto="$autostart/sc-cockpit-relay-tray.desktop"
tray_menu="$apps/sc-cockpit-relay-tray.desktop"
legacy_menu="$apps/sc-paneel.desktop"     # name used by older versions

# A user service (systemctl --user): run as your own user, from your desktop session.
if [[ $EUID -eq 0 ]]; then
    echo "Run this as your own user, without sudo: the bridge is a service of your user, not of root."
    exit 1
fi
# Started outside the desktop session (su, ssh, the setup window from some launchers)? Then
# XDG_RUNTIME_DIR is missing; your user's systemd may still run in /run/user/<uid>.
[[ -z "${XDG_RUNTIME_DIR:-}" && -d "/run/user/$EUID" ]] && export XDG_RUNTIME_DIR="/run/user/$EUID"
[[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "${XDG_RUNTIME_DIR:-/nonexistent}/bus" ]] \
    && export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
if ! systemctl --user show-environment >/dev/null 2>&1; then
    user="${USER:-$(id -un)}"
    echo "No systemd user session for $user here, so the bridge service cannot be set up from this place."
    echo "Run it from a terminal in your desktop session (no su or ssh), or keep a user session with:"
    echo "  loginctl enable-linger $user"
    exit 1
fi

if [[ "${1:-}" == "--off" ]]; then
    systemctl --user disable --now sc-bridge 2>/dev/null || true
    rm -f "$units/sc-bridge.service" "$desktop" "$menu" "$setup_menu" "$toggle_menu" "$legacy_menu" "$tray_auto" "$tray_menu"
    pkill -f -- "-m bridge.tray" 2>/dev/null || true
    systemctl --user daemon-reload
    echo "Off: the bridge and Companion no longer start by themselves. (A Companion autostart of your own stays.)"
    echo "The panel and the setup are no longer in the menu. To remove the KWin rule: $here/.venv/bin/python -m bridge.panel --off"
    exit 0
fi

# 1. Is the bridge running by hand right now? Stop that one first, or the service refuses (a bridge is already running).
if pgrep -f -- "-m bridge$" >/dev/null && ! systemctl --user is-active --quiet sc-bridge; then
    echo "A bridge you started yourself is still running. Stop it first (Ctrl+C in that window) and run this again."
    exit 1
fi

# 2. The bridge as a user service.
mkdir -p "$units"
sed "s|@PROJECT_DIR@|$here|g" "$here/systemd/sc-bridge.service" > "$units/sc-bridge.service"
systemctl --user daemon-reload
systemctl --user enable sc-bridge >/dev/null
systemctl --user restart sc-bridge
echo "Bridge: starts at login and is running now."

# 3. Companion at login.
if grep -rqs "companion-launcher" "$autostart" 2>/dev/null; then
    echo "Companion: already in autostart, nothing changed."
elif [[ -x "$companion" ]]; then
    mkdir -p "$autostart"
    own="$(grep -ls "companion-launcher" "$apps/"*.desktop /usr/share/applications/*.desktop 2>/dev/null | head -n1 || true)"
    if [[ -n "$own" ]]; then
        cp "$own" "$desktop"          # your own shortcut, with the same options
    else
        cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Bitfocus Companion
Comment=Companion for the Razer Stream Controller (started by SC Cockpit Relay)
Exec="$companion"
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
    fi
    echo "Companion: now starts at login ($desktop)."
else
    echo "Companion: not found at $companion. Run this again with COMPANION=/path/to/companion-launcher."
fi

# 4. The cockpit panel in the menu (opens the dashboard on the second monitor without taking focus).
mkdir -p "$apps"
rm -f "$legacy_menu"
cat > "$menu" <<EOF
[Desktop Entry]
Type=Application
Name=SC Cockpit Relay
Comment=Cockpit panel on the second monitor (keys stay with Star Citizen)
Exec=$here/.venv/bin/python -m bridge.panel
Path=$here
Icon=$here/dash/favicon.svg
Terminal=false
Categories=Game;
EOF
echo "Panel: in the menu as SC Cockpit Relay ($menu)."
cat > "$toggle_menu" <<EOF
[Desktop Entry]
Type=Application
Name=SC Cockpit Relay: show or hide panel
Comment=Hide the cockpit panel or bring it back (give it a shortcut in the system settings)
Exec=$here/.venv/bin/python -m bridge.panel --toggle
Path=$here
Icon=$here/dash/favicon.svg
Terminal=false
Categories=Game;
EOF
echo "Panel: show or hide in the menu ($toggle_menu)."

# 5. The setup window in the menu (channel, service, installation and software checks).
cat > "$setup_menu" <<EOF
[Desktop Entry]
Type=Application
Name=SC Cockpit Relay setup
Comment=Game channel, bridge service, Star Citizen installation and software checks
Exec=$here/.venv/bin/python -m bridge.setup
Path=$here
Icon=$here/dash/favicon.svg
Terminal=false
Categories=Game;Settings;
EOF
echo "Setup: in the menu as SC Cockpit Relay setup ($setup_menu)."

# 6. The icon in the system tray (bottom right): state, show or hide panel, settings. Needs Qt for Python,
#    in the project's .venv (pip install PySide6-Essentials) or from the system (pyside6 / python-pyqt6).
tray_py=""
for py in "$here/.venv/bin/python" /usr/bin/python3; do
    if [[ -x "$py" ]] && { "$py" -c "import PySide6.QtWidgets" 2>/dev/null || "$py" -c "import PyQt6.QtWidgets" 2>/dev/null; }; then
        tray_py="$py"
        break
    fi
done
if [[ -n "$tray_py" ]]; then
    mkdir -p "$autostart"
    for f in "$tray_auto" "$tray_menu"; do
        cat > "$f" <<EOF
[Desktop Entry]
Type=Application
Name=SC Cockpit Relay tray icon
Comment=State of the bridge, show or hide the panel, settings (icon in the system tray)
Exec=$tray_py -m bridge.tray
Path=$here
Icon=$here/dash/favicon.svg
Terminal=false
Categories=Game;
X-KDE-autostart-after=panel
EOF
    done
    if ! pgrep -f -- "-m bridge.tray" >/dev/null; then
        (cd "$here" && setsid "$tray_py" -m bridge.tray >/dev/null 2>&1 &)
    fi
    echo "Tray icon: starts at login and is running now ($tray_auto)."
else
    rm -f "$tray_auto" "$tray_menu"
    echo "Tray icon: needs Qt for Python first: $here/.venv/bin/pip install PySide6-Essentials (then run this again)."
fi

echo
systemctl --user --no-pager --lines=0 status sc-bridge | head -n 3 || true
