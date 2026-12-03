"""Give the keyboard focus back to Star Citizen before a key goes out (KDE Plasma, through KWin).

Keys from the virtual keyboard go to the window that has the focus. To click the cockpit panel you
usually leave the game first (Alt+Tab, or a menu that frees the mouse), and then a key such as F1
for the mobiGlas lands in the wrong window. Buttons of the virtual joystick reach the game anyway.
So before a key from the panel goes out, the bridge asks KWin to activate the Star Citizen window,
only when another window is active. It loads a tiny KWin script for that, runs it and unloads it.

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
SCRIPT = """// Made by SC Cockpit Relay (bridge/focus.py): activate Star Citizen if another window is active.
const isGame = (w) => !!w && /star ?citizen/i.test(String(w.resourceClass) + " " + String(w.resourceName) + " " + String(w.caption));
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

    def _call(self, *args: str) -> str:
        res = self.run([self.dbus, "--session", "--print-reply", "--dest=org.kde.KWin", *args],
                       capture_output=True, text=True, timeout=2)
        if res.returncode != 0:
            raise RuntimeError((res.stderr or res.stdout).strip() or f"exit {res.returncode}")
        return res.stdout

    def __call__(self) -> bool:
        """Activate the Star Citizen window. Returns False when that is not possible here."""
        if not self.dbus or self.failed:
            return False
        with self.lock:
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
                return True
            except (OSError, RuntimeError, subprocess.SubprocessError) as err:
                self.failed = True
                log.warning("Could not give the focus back to Star Citizen through KWin (%s); "
                            "keys from the panel then go to the active window", err)
                return False
