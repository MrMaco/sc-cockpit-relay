"""Give the keyboard focus back to Star Citizen before a key goes out (KDE Plasma, Hyprland, Sway, X11, Windows).

Keys from the virtual keyboard go to the window that has the focus. To click the cockpit panel you
usually leave the game first (Alt+Tab, or a menu that frees the mouse), and then a key such as F1
for the mobiGlas lands in the wrong window. Buttons of the virtual joystick reach the game anyway.
So before a key from the panel goes out, the bridge asks KWin to activate the Star Citizen window,
only when another window is active. On KDE Plasma it loads a tiny KWin script for that, runs it and
unloads it; on Hyprland, Sway and X11 desktops (xdotool) it asks their own tool; on Windows see windows.py.
GNOME on Wayland does not allow it: there keys from the panel go to the active window.

Turn it off with keys: {refocus_game: false} in config.yaml.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger("bridge.focus")

NAME = "sc-cockpit-relay-focus"
# The game is its program (starcitizen.exe under Wine) or a window titled exactly "Star Citizen", as on the other
# desktops (TITLE): a title that only holds the words, such as the Claude app's with a chat about Star Citizen or a
# browser tab, is not the game (focus trial, 01-01-2027: the Claude window was activated instead of the game).
SCRIPT = """// Made by SC Cockpit Relay (bridge/focus.py): activate Star Citizen if another window is active.
const isGame = (w) => !!w && (/^starcitizen(\\.exe)?$/i.test(String(w.resourceClass)) || String(w.caption) === "Star Citizen");
const six = workspace.windowList !== undefined;
const active = six ? workspace.activeWindow : workspace.activeClient;
if (!isGame(active)) {
    const list = six ? workspace.windowList() : workspace.clientList();
    for (let i = 0; i < list.length; i++) {
        if (isGame(list[i])) {
            if (six) { workspace.activeWindow = list[i]; } else { workspace.activeClient = list[i]; }
            break;
        }
    }
}
"""


class GameFocus:
    def __init__(self, script_path: Path, run=subprocess.run, which=shutil.which, settle_s: float = 0.08):
        self.path = Path(script_path)
        self.run = run
        self.settle_s = settle_s
        self.dbus = which("dbus-send")
        self.lock = threading.Lock()
        self.failed = False
        self.last = ""                  # what the last call did, for KY01 (keyboard.py)

    def _call(self, *args: str) -> str:
        res = self.run([self.dbus, "--session", "--print-reply", "--dest=org.kde.KWin", *args],
                       capture_output=True, text=True, timeout=2)
        if res.returncode != 0:
            raise RuntimeError((res.stderr or res.stdout).strip() or f"exit {res.returncode}")
        return res.stdout

    def __call__(self) -> bool:
        """Activate the Star Citizen window. Returns False when that is not possible here."""
        if not self.dbus:
            self.last = "KWin not reachable: dbus-send not found"
            return False
        if self.failed:
            self.last = "KWin gave an error earlier (see that warning), so the bridge no longer asks it"
            return False
        with self.lock:
            started = time.monotonic()
            try:
                if not self.path.exists() or self.path.read_text(encoding="utf-8") != SCRIPT:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(SCRIPT, encoding="utf-8")
                try:
                    self._call("/Scripting", "org.kde.kwin.Scripting.unloadScript", f"string:{NAME}")
                except RuntimeError:
                    pass
                self._call("/Scripting", "org.kde.kwin.Scripting.loadScript", f"string:{self.path}", f"string:{NAME}")
                self._call("/Scripting", "org.kde.kwin.Scripting.start")
                time.sleep(self.settle_s)
                self._call("/Scripting", "org.kde.kwin.Scripting.unloadScript", f"string:{NAME}")
                self.last = (f"Star Citizen asked to the front through KWin ({time.monotonic() - started:.2f} s; "
                             "KWin does not say back whether it was)")
                return True
            except (OSError, RuntimeError, subprocess.SubprocessError) as err:
                self.failed = True
                self.last = f"KWin gave an error: {err}"
                log.warning("Could not give the focus back to Star Citizen through KWin (%s); "
                            "keys from the panel then go to the active window", err)
                return False


# ------------------------------------------------------------------ other desktops
class CommandFocus:
    """Activate Star Citizen with a desktop's own tool (hyprctl, swaymsg, xdotool). False when not possible."""

    def __init__(self, desktop: str, commands: list[list[str]], run=subprocess.run, settle_s: float = 0.05):
        self.desktop = desktop
        self.commands = commands
        self.run = run
        self.settle_s = settle_s
        self.failed = False
        self.lock = threading.Lock()
        self.last = ""                  # what the last call did, for KY01 (keyboard.py)

    def __call__(self) -> bool:
        if self.failed:
            self.last = f"{self.desktop} gave an error earlier (see that warning), so the bridge no longer asks it"
            return False
        with self.lock:
            try:
                for cmd in self.commands:
                    res = self.run(cmd, capture_output=True, text=True, timeout=2)
                    if res.returncode != 0:
                        raise RuntimeError((res.stderr or res.stdout or f"exit {res.returncode}").strip())
                time.sleep(self.settle_s)
                self.last = f"Star Citizen made the active window through {self.desktop}'s own tool"
                return True
            except (OSError, RuntimeError, subprocess.SubprocessError) as err:
                self.failed = True
                self.last = f"{self.desktop} gave an error: {err}"
                log.warning("Could not give the focus back to Star Citizen on %s (%s); keys from the panel then "
                            "go to the active window", self.desktop, err)
                return False


class NoFocus:
    """A desktop that does not let another program switch windows (GNOME on Wayland): say so once."""

    def __init__(self, desktop: str):
        self.desktop = desktop
        self.said = False
        self.last = f"{desktop} does not let the bridge change the active window"

    def __call__(self) -> bool:
        if not self.said:
            self.said = True
            log.info("%s does not let the bridge make Star Citizen the active window: keys from the panel go to "
                     "the active window. Buttons through the virtual joystick are not affected.", self.desktop)
        return False


def desktop(env=None) -> str:
    """kde, hyprland, sway, gnome, x11, wayland or windows: which window manager runs this session."""
    import os
    import sys

    if sys.platform == "win32" and env is None:
        return "windows"
    env = os.environ if env is None else env
    current = (env.get("XDG_CURRENT_DESKTOP") or env.get("DESKTOP_SESSION") or "").lower()
    if env.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in current:
        return "hyprland"
    if env.get("SWAYSOCK") or "sway" in current:
        return "sway"
    if "kde" in current or env.get("KDE_FULL_SESSION"):
        return "kde"
    if "gnome" in current or "ubuntu" in current or "pop" in current:
        return "gnome" if env.get("WAYLAND_DISPLAY") else "x11"
    if env.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11" if env.get("DISPLAY") else "unknown"


TITLE = "Star Citizen"


def for_desktop(script_path: Path, env=None, which=shutil.which, run=subprocess.run):
    """The right way to give Star Citizen the focus back on this desktop."""
    d = desktop(env)
    if d == "windows":                                    # pragma: no cover - Windows
        from .windows import WindowsFocus

        return WindowsFocus()
    if d == "kde":
        return GameFocus(script_path, run=run, which=which)
    if d == "hyprland" and which("hyprctl"):
        return CommandFocus("Hyprland", [["hyprctl", "dispatch", "focuswindow", f"title:^({TITLE})$"]], run=run)
    if d == "sway" and which("swaymsg"):
        return CommandFocus("Sway", [["swaymsg", f'[title="^{TITLE}$"] focus']], run=run)
    if d == "x11" and which("xdotool"):
        return CommandFocus("X11", [["xdotool", "search", "--name", f"^{TITLE}$", "windowactivate"]], run=run)
    names = {"gnome": "GNOME", "wayland": "This Wayland desktop", "hyprland": "Hyprland without hyprctl",
             "sway": "Sway without swaymsg", "x11": "This desktop (no xdotool)", "unknown": "This desktop"}
    return NoFocus(names.get(d, "This desktop"))
