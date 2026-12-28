"""Plugin "keybinds": a backup of your key bindings after every change.

When the game (or you) changes actionmaps.xml of a channel, a copy goes to backups/keybinds/<CHANNEL>/
(bridge/keybinds.py), so a patch or a reset in the game can be undone in the keybinds window. Not with
--replay or --demo. It keeps its switch: keybinds.backup in config.yaml.
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.keybinds")


class KeybindBackups(Plugin):
    name = "keybinds"
    title = "Key binding backups"
    about = "A copy of your key bindings (actionmaps.xml) in backups/keybinds/ every time they change."
    switch = ("keybinds", "backup")

    def __init__(self, host) -> None:
        super().__init__(host)
        from ....keybinds import Watcher

        self.watch = None if (host.replay or host.demo) else Watcher(host.cfg)

    def tick(self, now: float) -> None:
        if self.watch is None:
            return
        for made in self.watch.tick(now):
            log.info("KB03 OK - key bindings changed (game or by hand): backup %s", made)

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from .... import config
        from ....keybinds import STORE

        folder = config.resolve(STORE) / str(cfg["channel"]).upper()
        n = len(list(folder.glob("*.xml"))) if folder.is_dir() else 0
        report.ok(f"backups in {folder}" + (f" ({n} kept)" if n else " (none yet)"))


PLUGIN = KeybindBackups
