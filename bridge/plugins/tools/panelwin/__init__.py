"""Plugin "panelwin": the panel windows on this PC, seen from the bridge.

- Shows the panel windows when Star Citizen starts, and hides them again when it stops if you want
  (panel.with_game in config.yaml: off, show or show_hide; read again at every change of the game).
- POST /panel/toggle, /panel/show, /panel/hide: a Companion button, the tray icon.

The windows themselves are the tool python -m bridge.panel (bridge/panel.py, bridge/displays.py): one
per monitor, the KWin rules, the browser profiles. The tray and the setup window use it directly, also
while the bridge or this plugin is off. Off: the bridge does not open or hide the windows, and
/panel/... says so (the tray then runs the tool itself).
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.panel")

OPS = ("toggle", "show", "hide")


class PanelWindows(Plugin):
    name = "panelwin"
    title = "Panel windows on this PC"
    about = ("Opens the panel windows when Star Citizen starts (panel.with_game) and lets Companion and the tray "
             "show or hide them.")
    prefixes = ("panel",)                    # POST /panel/toggle (Companion buttons use it)

    def __init__(self, host) -> None:
        super().__init__(host)
        from ....panel import WithGame

        self.with_game = None if (host.replay or host.demo) else WithGame(host.config_file)

    def tick(self, now: float) -> None:
        if self.with_game is None:
            return
        done = self.with_game.tick(now)
        if done:
            log.info("Star Citizen %s: panel %s", "started" if done == "show" else "stopped",
                     "shown" if done == "show" else "hidden")

    def post(self, path: str, request) -> bool:
        """Hide or show the panel windows (bridge/panel.py), e.g. from a Companion button."""
        parts = [p for p in path.split("/") if p]
        if len(parts) != 2 or parts[1] not in OPS:
            return False
        from ....panel import spawn

        spawn(f"--{parts[1]}")
        log.info("Panel: %s", parts[1])
        request.reply(200, "ok")
        return True

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        import sys

        from ....panel import WITH_GAME, browser_command

        mode = str((cfg.get("panel") or {}).get("with_game") or "off")
        report.ok(f"with the game: {mode if mode in WITH_GAME else 'off'} (panel.with_game)")
        if sys.platform != "win32":
            from pathlib import Path

            cmd = browser_command("http://127.0.0.1/", Path("/tmp/sc-panel-check"))
            if cmd:
                report.ok(f"browser for the windows: {Path(cmd[0]).name}")
            else:
                report.warn("no Firefox or Chromium for the panel windows")


PLUGIN = PanelWindows
