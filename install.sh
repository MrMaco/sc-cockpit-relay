#!/usr/bin/env bash
# SC Cockpit Relay: install or update on Linux, on any distro (CachyOS, Arch, Fedora, Nobara, Bazzite,
# SteamOS, Ubuntu, Pop!_OS, Mint, Debian, openSUSE …). From the project folder:
#
#   bash install.sh                 everything: environment, access to /dev/uinput, service, menu, tray icon
#   bash install.sh --no-service    only the environment (.venv) and its packages
#   bash install.sh --off           the bridge no longer starts by itself (systemd/install.sh --off)
#
# Python: uv (astral.sh, into ~/.local/bin, no sudo) makes .venv with Python 3.12 or newer and fetches that
# Python itself when the system has none, so it works the same on distros with an older Python and on
# read-only systems. A .venv that already has Python 3.12+ stays; only its packages are updated.
# The only step that asks for your password is the udev rule for /dev/uinput, and only when it is needed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
venv="$here/.venv"
py="$venv/bin/python"

if [[ $EUID -eq 0 ]]; then
    echo "Run this as your own user, without sudo: the bridge, its .venv and its service belong to your user."
    echo "It asks for your password itself where it needs to (the udev rule for /dev/uinput)."
    exit 1
fi

if [[ "${1:-}" == "--off" ]]; then
    exec bash "$here/systemd/install.sh" --off
fi

say() { printf '\n== %s\n' "$*"; }

find_uv() {
    command -v uv 2>/dev/null && return 0
    for c in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
        [[ -x "$c" ]] && { echo "$c"; return 0; }
    done
    return 1
}

venv_ok() {
    [[ -x "$py" ]] && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null
}

# 1. uv and the environment
uv="$(find_uv || true)"
if [[ -z "$uv" ]]; then
    say "uv is not installed: getting it from astral.sh (into ~/.local/bin, no sudo)"
    if command -v curl >/dev/null; then
        curl -LsSf https://astral.sh/uv/install.sh | sh
    elif command -v wget >/dev/null; then
        wget -qO- https://astral.sh/uv/install.sh | sh
    else
        echo "Neither curl nor wget is installed. Install one of them, or uv itself, and run this again."
        exit 1
    fi
    uv="$(find_uv)"
fi

if venv_ok; then
    say "Environment: $("$py" --version) in .venv stays"
else
    say "Environment: making .venv with Python 3.12 or newer"
    [[ -e "$venv" ]] && mv "$venv" "$venv.old-$(date +%Y%m%d-%H%M%S)"
    "$uv" venv --python ">=3.12" "$venv"
fi

say "Packages"
if [[ "$(uname -m)" == "x86_64" ]] && "$uv" pip show --python "$py" evdev >/dev/null 2>&1; then
    "$uv" pip uninstall --python "$py" evdev        # evdev-binary takes its place: no compiler needed
fi
"$uv" pip install --python "$py" -r "$here/requirements.txt"
"$uv" pip install --python "$py" "PySide6-Essentials>=6.6" \
    || echo "The tray icon's Qt could not be installed; the bridge works without it."

# 2. /dev/uinput: the virtual keyboard and joystick
if [[ ! -w /dev/uinput ]]; then
    say "/dev/uinput is not writable for you"
    echo "The bridge needs it for its virtual keyboard and joystick. This adds a udev rule and puts you in"
    echo "the input group (asks for your password once; log out and back in afterwards):"
    rule='KERNEL=="uinput", MODE="0660", GROUP="input", OPTIONS+="static_node=uinput"'
    echo "  echo '$rule' | sudo tee /etc/udev/rules.d/60-uinput.rules"
    echo "  sudo modprobe uinput && sudo udevadm control --reload && sudo udevadm trigger"
    echo "  sudo usermod -aG input $USER"
    read -r -p "Do it now? [y/N] " answer || answer=""
    if [[ "$answer" =~ ^[YyJj] ]]; then
        echo "$rule" | sudo tee /etc/udev/rules.d/60-uinput.rules >/dev/null
        echo uinput | sudo tee /etc/modules-load.d/uinput.conf >/dev/null
        sudo modprobe uinput || true
        sudo udevadm control --reload && sudo udevadm trigger || true
        getent group input >/dev/null || sudo groupadd --system input
        sudo usermod -aG input "$USER"
        echo "Done. Log out and back in (or restart) once, then the bridge has its virtual devices."
    fi
fi

# 3. the service, the menu entries and the tray icon
if [[ "${1:-}" == "--no-service" ]]; then
    say "Done (no service). Start by hand: $py -m bridge"
    exit 0
fi
# Started outside the desktop session (su, ssh, some launchers)? Then find your user's systemd yourself.
[[ -z "${XDG_RUNTIME_DIR:-}" && -d "/run/user/$EUID" ]] && export XDG_RUNTIME_DIR="/run/user/$EUID"
[[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "${XDG_RUNTIME_DIR:-/nonexistent}/bus" ]] \
    && export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
if ! command -v systemctl >/dev/null || ! systemctl --user show-environment >/dev/null 2>&1; then
    say "No systemd user session here: start the bridge yourself with $py -m bridge"
    echo "For the service: run this again from a terminal in your desktop session,"
    echo "or keep a user session with: loginctl enable-linger ${USER:-$(id -un)}"
    exit 0
fi
bash "$here/systemd/install.sh"
say "Done. The setup window: $py -m bridge.setup (also in the application menu)"
