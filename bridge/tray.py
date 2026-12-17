"""An icon in the system tray (bottom right, next to the clock): the bridge's state at a glance, and a menu.

    python -m bridge.tray

The icon is the panel's own (a dark plate with a bar): the bar is green while the telemetry is live,
amber while the bridge waits for the game or cannot reach Companion, grey when the bridge is not
running. A left click hides the panel or brings it back. The right-click menu shows the state (bridge,
telemetry, ship or on foot, Companion, channel) and has:

    Show or hide panel      the panel window on the second monitor (bridge/panel.py)
    Open panel in browser   http://127.0.0.1:8766/dash/
    Keybinds…               your Star Citizen key bindings and their backups (python -m bridge.setup --page keybinds)
    <pages of plugins>      one per page of a plugin that is on, e.g. Missions… (plugin missions:
                            python -m bridge.setup --page missions)
    Settings…               the setup window (python -m bridge.setup)
    Restart bridge          systemctl --user restart sc-bridge (Start bridge when it is not running)
    Close this icon

It needs Qt for Python, which the bridge itself does not: `.venv/bin/pip install PySide6-Essentials`,
or the system package (pyside6 or python-pyqt6) and then run it with /usr/bin/python3. On KDE Plasma
Qt shows it through StatusNotifierItem, Plasma's own tray. `bash systemd/install.sh` starts it at login.

The icon only talks to the bridge over HTTP on 127.0.0.1 (GET /status and /dash/layout, POST
/panel/toggle) and starts everything else as a program of its own, so it keeps running while the
bridge restarts. Its texts come from dash/lang-*.json in the panel's language (dashboard.yaml
`language:`; auto = the desktop's language). It imports nothing from the bridge but bridge/i18n.py.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import system
from .i18n import LANGS, text

PROJECT = Path(__file__).resolve().parent.parent
DEFAULT_URL = "http://127.0.0.1:8766"
POLL_MS = 2000
COLOURS = {"live": "#4fdc8a", "warn": "#ffb21f", "down": "#8d989e"}


# ------------------------------------------------------------------ what the bridge says (no Qt here: tested)
def fetch(url: str, timeout: float = 0.8, post: bool = False) -> Any:
    """JSON (or text) from the bridge, or None when it does not answer."""
    req = urllib.request.Request(url, data=b"" if post else None, method="POST" if post else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
    except (urllib.error.URLError, OSError, ValueError):
        return None
    try:
        return json.loads(body)
    except ValueError:
        return body.decode("utf-8", "replace")


def desktop_language(env: dict | None = None) -> str:
    """The desktop's language from LANGUAGE / LC_ALL / LC_MESSAGES / LANG, if we have it; else English."""
    env = os.environ if env is None else env
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for part in str(env.get(var) or "").split(":"):
            code = part.strip().lower()[:2]
            if code in LANGS:
                return code
    return "en"


def choose_language(layout: Any, env: dict | None = None) -> str:
    """dashboard.yaml `language:` (from /dash/layout): English unless it names another (also without a
    bridge to ask); auto = the desktop's language."""
    want = str((layout or {}).get("language") or "en") if isinstance(layout, dict) else "en"
    return want if want in LANGS else desktop_language(env) if want == "auto" else "en"


def describe(status: Any, lang: str = "en") -> dict:
    """{"state": live/warn/down, "lines": [...], "tip": "..."} from GET /status (None = no bridge)."""
    t = lambda key, **p: text(key, lang, **p)          # noqa: E731
    if not isinstance(status, dict):
        lines = [t("tray.bridge_down")]
        return {"state": "down", "running": False, "lines": lines, "tip": lines[0]}
    v = status.get("values") or {}
    lines = []
    if status.get("connected"):
        state = "live"
        lines.append(t("tray.live"))
        if str(v.get("sc_seated")) == "1":
            ship = str(v.get("sc_ship_label") or v.get("sc_ship") or "").replace("_", " ")
            lines.append(t("tray.in_ship", ship=ship) if ship else t("tray.in_vehicle"))
        elif str(v.get("sc_on_foot")) == "1":
            lines.append(t("tray.on_foot"))
    else:
        state = "warn"
        lines.append(t("tray.waiting"))
    if status.get("companion_reachable") is False:
        state = "warn"
        lines.append(t("tray.companion_down"))
    elif status.get("companion_reachable"):
        lines.append(t("tray.companion_ok"))
    if status.get("channel"):
        lines.append(t("tray.channel", channel=str(status["channel"])))
    return {"state": state, "running": True, "lines": lines, "tip": "\n".join(lines)}


def python_for_project() -> str:
    """The project's own Python (.venv) for the setup and the panel, else this one."""
    return system.python_for_project(PROJECT, windowless=system.IS_WINDOWS)     # no console window on Windows


def start(args: list[str]) -> bool:
    """A program of its own, in the project folder, detached from the icon."""
    try:
        subprocess.Popen(args, cwd=str(PROJECT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         **system.detached())
        return True
    except OSError:
        return False


def restart_bridge() -> bool:
    """Windows has no user service: stop the running bridge and start it again, without a console."""
    for pid in system.bridge_pids():
        system.stop_process(pid)
    return start([system.python_for_project(PROJECT, windowless=True), "-m", "bridge"])


def single_instance() -> Any:
    """A lock so that autostart and a second start do not give two icons; None when one is running."""
    f = open(system.runtime_dir() / "sc-cockpit-relay-tray.lock", "a+")
    if not system.try_lock(f):
        f.close()
        return None
    return f


# ------------------------------------------------------------------ the icon (Qt)
def qt():
    """QtCore, QtGui, QtWidgets from PySide6 or PyQt6, or None."""
    for name in ("PySide6", "PyQt6"):
        try:
            mods = __import__(name, fromlist=["QtCore", "QtGui", "QtWidgets"])
            return mods.QtCore, mods.QtGui, mods.QtWidgets
        except ImportError:
            continue
    return None


def make_icon(QtCore, QtGui, colour: str, size: int = 64):
    """The panel's icon (dash/favicon.svg) drawn by hand, with the bar in the state's colour."""
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    s = size / 32.0
    for (x, y, w, h, r, c) in ((0, 0, 32, 32, 6, "#2c3338"), (7, 7, 18, 18, 3, "#191d20"), (10, 18, 12, 4, 1, colour)):
        p.setBrush(QtGui.QColor(c))
        p.drawRoundedRect(QtCore.QRectF(x * s, y * s, w * s, h * s), r * s, r * s)
    p.end()
    return QtGui.QIcon(pm)


_pages_seen: tuple = (None, [])


def plugin_pages() -> list[tuple[str, str]]:
    """The setup window's pages of the plugins that are on (Plugin.pages): [(page, title)]; config.yaml read
    again only when it changed."""
    global _pages_seen
    from . import config
    from .plugins import pages

    path = config.PROJECT_DIR / "config.yaml"
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        stamp = 0
    if _pages_seen[0] != stamp:
        try:
            found = [(page, title) for page, (_, title) in sorted(pages(config.load()).items())]
        except Exception:  # noqa: BLE001  (a broken config.yaml: the menu without them)
            found = []
        _pages_seen = (stamp, found)
    return _pages_seen[1]


class Tray:
    def __init__(self, QtCore, QtGui, QtWidgets, url: str = DEFAULT_URL):
        self.QtCore, self.QtGui, self.QtWidgets = QtCore, QtGui, QtWidgets
        self.url = url.rstrip("/")
        self.lang = "en"
        self._layout_age = 0
        self.icons = {state: make_icon(QtCore, QtGui, c) for state, c in COLOURS.items()}
        self.icon = QtWidgets.QSystemTrayIcon(self.icons["down"])
        self.menu = QtWidgets.QMenu()
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._clicked)
        self.icon.messageClicked.connect(self._message_clicked)
        self._message = None                       # what a click on the last message opens
        self._asked: set[str] = set()              # screens already announced (name + code)
        self.state: dict = {}
        self.refresh()
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.refresh)
        self.timer.start(POLL_MS)
        self.icon.show()

    def t(self, key: str, **p: Any) -> str:
        return text(key, self.lang, **p)

    # -------------------------------------------------- state
    def refresh(self) -> None:
        status = fetch(f"{self.url}/status")
        if status is not None and (self._layout_age <= 0 or not self.state.get("running")):
            self.lang = choose_language(fetch(f"{self.url}/dash/layout"))
            self._layout_age = 30                              # the language again after a minute
        elif status is None:
            self.lang = choose_language(None)
        self._layout_age -= 1
        self._announce(status)
        state = describe(status, self.lang)
        if state == self.state and self.menu.actions():
            return
        self.state = state
        self.icon.setIcon(self.icons[state["state"]])
        self.icon.setToolTip(f"SC Cockpit Relay\n{state['tip']}")
        self._build_menu()

    def _build_menu(self) -> None:
        m = self.menu
        m.clear()
        for line in self.state["lines"]:
            a = m.addAction(line)
            a.setEnabled(False)
        m.addSeparator()
        m.addAction(self.t("tray.toggle"), self.toggle_panel)
        m.addAction(self.t("tray.browser"), self.open_browser)
        m.addAction(self.t("tray.keybinds"), self.open_keybinds)
        for page, title in plugin_pages():
            key = f"tray.{page}"
            label = self.t(key)
            m.addAction(label if label != key else f"{title}…", lambda p=page: self.open_page(p))
        m.addAction(self.t("tray.settings"), self.open_settings)
        m.addSeparator()
        if self.state["running"]:
            m.addAction(self.t("tray.restart"), lambda: self.service("restart"))
        else:
            m.addAction(self.t("tray.start"), lambda: self.service("start"))
        m.addAction(self.t("tray.quit"), self.QtWidgets.QApplication.quit)

    def _announce(self, status: Any) -> None:
        """A screen in the home network asks to show the panel: say so once; a click opens the settings."""
        asking = ((status or {}).get("remote") or {}).get("asking") or [] if isinstance(status, dict) else []
        now = {f"{a.get('name')}|{a.get('code')}": a for a in asking if isinstance(a, dict)}
        for key, a in now.items():
            if key not in self._asked:
                self._message = self.open_settings
                self.icon.showMessage("SC Cockpit Relay", self.t("tray.asking", name=a.get("name"), code=a.get("code")))
        self._asked = set(now)

    def _message_clicked(self) -> None:
        if self._message:
            self._message()
        self._message = None

    # -------------------------------------------------- what the menu does
    def _clicked(self, reason) -> None:
        if reason == self.QtWidgets.QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_panel()

    def toggle_panel(self) -> None:
        if fetch(f"{self.url}/panel/toggle", post=True) is None:          # bridge not running: do it directly
            start([python_for_project(), "-m", "bridge.panel", "--toggle"])

    def open_browser(self) -> None:
        self.QtGui.QDesktopServices.openUrl(self.QtCore.QUrl(f"{self.url}/dash/"))

    def open_settings(self) -> None:
        if not start([python_for_project(), "-m", "bridge.setup"]):
            self.icon.showMessage("SC Cockpit Relay", self.t("tray.failed", what=self.t("tray.settings")))

    def open_keybinds(self) -> None:
        if not start([python_for_project(), "-m", "bridge.setup", "--page", "keybinds"]):
            self.icon.showMessage("SC Cockpit Relay", self.t("tray.failed", what=self.t("tray.keybinds")))

    def open_page(self, page: str) -> None:
        if not start([python_for_project(), "-m", "bridge.setup", "--page", page]):
            self.icon.showMessage("SC Cockpit Relay", self.t("tray.failed", what=page))

    def service(self, what: str) -> None:
        ok = restart_bridge() if system.IS_WINDOWS else \
            subprocess.run(["systemctl", "--user", what, "sc-bridge"], capture_output=True,
                           env=system.session_env()).returncode == 0
        if not ok:
            self.icon.showMessage("SC Cockpit Relay", self.t("tray.no_service"))
        self._layout_age = 0
        self.QtCore.QTimer.singleShot(1500, self.refresh)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bridge.tray", description="SC Cockpit Relay icon in the system tray")
    ap.add_argument("--url", default=DEFAULT_URL, help=f"address of the bridge (default {DEFAULT_URL})")
    args = ap.parse_args(argv)
    mods = qt()
    if mods is None:
        print("The tray icon needs Qt for Python. Install it with:\n"
              f"  {PROJECT}/.venv/bin/pip install PySide6-Essentials\n"
              "or the system package (sudo pacman -S pyside6) and start it with /usr/bin/python3 -m bridge.tray.",
              file=sys.stderr)
        return 2
    lock = single_instance()
    if lock is None:
        print("The tray icon is already running.")
        return 0
    QtCore, QtGui, QtWidgets = mods
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("SC Cockpit Relay")
    app.setDesktopFileName("sc-cockpit-relay-tray")
    app.setQuitOnLastWindowClosed(False)
    if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
        print("No system tray found on this desktop.", file=sys.stderr)
        return 1
    tray = Tray(QtCore, QtGui, QtWidgets, args.url)   # noqa: F841  (kept alive while the app runs)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
