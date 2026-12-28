"""Plugin "remote": the panel on other screens in the home network (tablet, phone, TV, another computer).

A second listener next to the bridge's own endpoints (remote.port, 8768): only the panel, its pages,
live values, vehicle models and buttons, for devices you paired in the setup window (server.py), and
starters for other computers (starters.py). The pairing store is cache/remote.json; the setup window
manages it also while the bridge is stopped.

It keeps its own switch: remote.enabled in config.yaml (the setup window's "Other screens" and its
Plugins section both set it). It serves the core's panel (bridge/dash.py: its values, layout and
screens, and the plugins' /dash/<name> such as the scan lookup and the ship models) and needs the local
endpoints (not with --no-api).
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.remote")


class Remote(Plugin):
    name = "remote"
    title = "Panel on other screens"
    about = ("The panel on a tablet, phone, TV or another computer in your home network (port 8768), for "
             "devices you pair here.")
    default = False
    outbound = True      # the panel for other devices in your home network
    switch = ("remote", "enabled")

    def __init__(self, host) -> None:
        super().__init__(host)
        self.server = None
        if not host.endpoints:             # RM02 in logs/bridge.log (docs/log-codes.md)
            log.warning("RM02 FAIL - the panel for the home network did not start: the bridge runs with --no-api")
            return
        from .... import config
        from .server import RemoteServer, RemoteStore

        self.store = RemoteStore(config.resolve("cache/remote.json"))
        panel = host.dashboard                   # the core's panel: its values, layout and screens
        self.server = RemoteServer(host.cfg, panel.hub, panel.layout, host.runner, self.store,
                                   routes=host.dash_routes, screens=panel.screens, off=host.dash_off)

    def start(self) -> None:
        if self.server is None:
            return
        try:
            self.server.start()
        except OSError as err:
            from ....screens import one_line

            log.warning("RM02 FAIL - the panel for the home network did not start: port %s cannot be opened (%s)",
                        self.host.cfg["remote"]["port"], one_line(err))
            self.server = None

    def stop(self) -> None:
        if self.server is not None:
            self.server.stop()

    def status(self) -> dict:
        listening = bool(self.server is not None and self.server.server)
        return {"remote": {"listening": listening, "port": self.server.port if self.server else None,
                           "asking": self._asks()}}

    def _asks(self) -> list[dict]:
        """Screens in the home network that wait to be allowed (for the tray icon's message)."""
        if self.server is None:
            return []
        try:
            return [{"name": a["name"], "code": a["code"]} for a in self.store.asks()]
        except (OSError, KeyError):
            return []

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from .... import config
        from .server import RemoteStore

        devices = RemoteStore(config.resolve("cache/remote.json")).devices()
        with_buttons = sum(1 for d in devices if d.get("buttons"))
        report.ok(f"port {cfg['remote']['port']}; {len(devices)} paired device(s), {with_buttons} with buttons")


PLUGIN = Remote
