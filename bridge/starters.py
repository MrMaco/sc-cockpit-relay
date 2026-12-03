"""Starters for another computer: open the cockpit panel full screen in a browser profile of its own.

Served by the home-network port (bridge/remote.py) at /dash/start/<linux|windows|mac>; the pairing page
links to them. A starter only holds the address this computer was reached at, nothing secret: the
first time, the panel on the other computer asks to be allowed (4-digit code, setup window).

Chromium-type browsers are started with --app and --start-fullscreen and their own --user-data-dir:
that keeps the pairing cookie (Edge's --kiosk would be InPrivate and forget it every time) and does
not touch the browser you use yourself. Firefox (Linux only) gets --kiosk with its own profile.
"""
from __future__ import annotations

import re

HOST_RE = re.compile(r"^(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:.]+\])(?::\d{1,5})?$")
SYSTEMS = ("linux", "windows", "mac")


class StarterError(Exception):
    pass


LINUX = r'''#!/usr/bin/env bash
# SC Cockpit Relay: the cockpit panel full screen on this computer (Linux, Raspberry Pi).
# Made by the bridge on the gaming PC; it only holds that PC's address: __URL__
#
#   bash sc-cockpit-panel.sh              open the panel full screen (F11 or Alt+F4 to leave)
#   bash sc-cockpit-panel.sh --window     open it in a window of its own
#   bash sc-cockpit-panel.sh --install    put it in the application menu
#   bash sc-cockpit-panel.sh --autostart  menu, and open it at every login (a fixed screen, a Raspberry Pi)
#   bash sc-cockpit-panel.sh --remove     take the menu entry and the autostart away again
#
# The first time, the panel shows a 4-digit code: allow this computer in the setup window on the PC.
# It uses a browser profile of its own (Chromium, Chrome, Brave, Edge, Vivaldi, else Firefox).
set -u
URL="__URL__"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/sc-cockpit-relay"
PROFILE="$DATA/panel-profile"
SELF="$DATA/sc-cockpit-panel.sh"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
AUTO="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
LABWC="${XDG_CONFIG_HOME:-$HOME/.config}/labwc/autostart"
WAYFIRE="${XDG_CONFIG_HOME:-$HOME/.config}/wayfire.ini"
mkdir -p "$DATA"

entry() {
  printf '[Desktop Entry]\nType=Application\nName=SC Cockpit panel\nComment=Cockpit panel of the gaming PC\n'
  printf 'Exec=bash "%s"\nIcon=video-display\nTerminal=false\nCategories=Game;\n' "$SELF"
}

case "${1:-}" in
  --install|--autostart)
    cp -f "$0" "$SELF" 2>/dev/null || true
    mkdir -p "$APPS"
    entry > "$APPS/sc-cockpit-panel.desktop"
    echo "In the application menu: SC Cockpit panel"
    if [ "$1" = "--autostart" ]; then
      mkdir -p "$AUTO"
      entry > "$AUTO/sc-cockpit-panel.desktop"
      if [ -d "$(dirname "$LABWC")" ] || command -v labwc >/dev/null 2>&1; then
        mkdir -p "$(dirname "$LABWC")"
        grep -qs "sc-cockpit-panel.sh" "$LABWC" || echo "bash \"$SELF\" &" >> "$LABWC"
      fi
      if [ -f "$WAYFIRE" ] && ! grep -qs "sc-cockpit-panel.sh" "$WAYFIRE"; then
        grep -q '^\[autostart\]' "$WAYFIRE" || printf '\n[autostart]\n' >> "$WAYFIRE"
        sed -i "/^\[autostart\]/a sccockpit = bash \"$SELF\"" "$WAYFIRE"
      fi
      echo "Opens at every login."
      if command -v raspi-config >/dev/null 2>&1; then
        echo "Keep the screen on: sudo raspi-config, Display Options, Screen Blanking, No."
      fi
    fi
    exit 0 ;;
  --remove)
    rm -f "$APPS/sc-cockpit-panel.desktop" "$AUTO/sc-cockpit-panel.desktop"
    [ -f "$LABWC" ] && sed -i '/sc-cockpit-panel.sh/d' "$LABWC"
    [ -f "$WAYFIRE" ] && sed -i '/sc-cockpit-panel.sh/d' "$WAYFIRE"
    echo "Menu entry and autostart removed. The browser profile stays in $PROFILE"
    exit 0 ;;
  --window|"") ;;
  *) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac

# one at a time (autostart can start it twice), and not again while it is open
exec 9>"$DATA/.lock"
command -v flock >/dev/null 2>&1 && { flock -n 9 || exit 0; }
if pgrep -f -- "$PROFILE" >/dev/null 2>&1; then
  echo "The panel is already open."
  exit 0
fi

CMD=()
for b in chromium chromium-browser google-chrome-stable google-chrome brave-browser brave \
         microsoft-edge-stable microsoft-edge vivaldi-stable vivaldi; do
  if command -v "$b" >/dev/null 2>&1; then CMD=("$b" "--user-data-dir=$PROFILE"); break; fi
done
if [ ${#CMD[@]} -eq 0 ] && command -v flatpak >/dev/null 2>&1; then
  for app in org.chromium.Chromium com.google.Chrome com.brave.Browser com.microsoft.Edge; do
    if flatpak info "$app" >/dev/null 2>&1; then
      PROFILE="$HOME/.var/app/$app/data/sc-cockpit-panel"
      CMD=(flatpak run "$app" "--user-data-dir=$PROFILE"); break
    fi
  done
fi
if [ ${#CMD[@]} -gt 0 ]; then
  mkdir -p "$PROFILE"
  CMD+=(--no-first-run --no-default-browser-check --noerrdialogs --password-store=basic
        --disable-session-crashed-bubble --disable-features=Translate "--app=$URL")
  [ "${1:-}" = "--window" ] || CMD+=(--start-fullscreen)
elif command -v firefox >/dev/null 2>&1; then
  mkdir -p "$PROFILE-firefox"
  CMD=(firefox --no-remote --profile "$PROFILE-firefox")
  if [ "${1:-}" = "--window" ]; then CMD+=(--new-window "$URL"); else CMD+=(--kiosk "$URL"); fi
else
  echo "No Chromium, Chrome, Brave, Edge, Vivaldi or Firefox found. Install one, or open $URL yourself."
  exit 1
fi
nohup "${CMD[@]}" >/dev/null 2>&1 &
disown 2>/dev/null || true
sleep 3
'''

WINDOWS = r'''@echo off
rem SC Cockpit Relay: the cockpit panel full screen on this computer (Windows).
rem Made by the bridge on the gaming PC; it only holds that PC's address: __URL__
rem
rem Double-click to open. F11 leaves full screen, Alt+F4 closes it.
rem To open it at every login: press Win+R, type shell:startup and put a copy of this file there.
rem The first time, the panel shows a 4-digit code: allow this computer in the setup window on the PC.
rem It uses a browser profile of its own (Chrome, Brave or Edge), so your own browser stays as it is.
setlocal
set "URL=__URL__"
set "PROFILE=%LOCALAPPDATA%\SC Cockpit Relay\panel-profile"
set "B="
for %%P in ("%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" "%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe" "%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe") do if not defined B if exist %%P set "B=%%~P"
if not defined B goto nobrowser
start "" "%B%" --app="%URL%" --start-fullscreen --user-data-dir="%PROFILE%" --no-first-run --no-default-browser-check --disable-features=Translate
exit /b 0
:nobrowser
echo No Chrome, Brave or Edge found. Opening the panel in your browser: press F11 for full screen.
start "" "%URL%"
exit /b 1
'''

MAC = r'''#!/bin/bash
# SC Cockpit Relay: the cockpit panel full screen on this Mac.
# Made by the bridge on the gaming PC; it only holds that PC's address: __URL__
#
# Run it from Terminal:  bash ~/Downloads/sc-cockpit-panel.command
# Leave full screen with Ctrl+Cmd+F, close with Cmd+Q.
# The first time, the panel shows a 4-digit code: allow this Mac in the setup window on the PC.
# It uses a browser profile of its own (Chrome, Edge, Brave, Chromium or Vivaldi), else Safari.
URL="__URL__"
PROFILE="$HOME/Library/Application Support/SC Cockpit Relay/panel-profile"
for app in "Google Chrome" "Microsoft Edge" "Brave Browser" "Chromium" "Vivaldi"; do
  if [ -d "/Applications/$app.app" ] || [ -d "$HOME/Applications/$app.app" ]; then
    mkdir -p "$PROFILE"
    open -na "$app" --args "--user-data-dir=$PROFILE" --no-first-run --no-default-browser-check \
      --disable-features=Translate --start-fullscreen "--app=$URL"
    exit 0
  fi
done
echo "No Chrome, Edge or Brave found: opening Safari. Press Ctrl+Cmd+F for full screen."
open -a Safari "$URL"
'''


def starter(system: str, host: str) -> tuple[str, bytes, str]:
    """(file name, contents, content type) of the starter for linux, windows or mac."""
    host = (host or "").strip()
    if not HOST_RE.match(host):
        raise StarterError("unknown address")
    url = f"http://{host}/dash/"
    if system == "linux":
        return "sc-cockpit-panel.sh", LINUX.replace("__URL__", url).encode(), "text/x-shellscript; charset=utf-8"
    if system == "windows":
        text = WINDOWS.replace("__URL__", url)
        return "sc-cockpit-panel.cmd", text.replace("\n", "\r\n").encode(), "application/octet-stream"
    if system == "mac":
        return "sc-cockpit-panel.command", MAC.replace("__URL__", url).encode(), "text/x-shellscript; charset=utf-8"
    raise StarterError(f"no starter for {system!r}: linux, windows or mac")
