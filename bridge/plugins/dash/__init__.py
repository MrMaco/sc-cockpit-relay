"""Plugin "dash": the panel (dashboard) on this PC, at http://127.0.0.1:<api.port>/dash/.

What it serves on the bridge's local endpoints:
  GET  /dash/                   the page and its files (dash/)
  GET  /dash/stream             live values (Server-Sent Events: "full", then "diff")
  GET  /dash/state?since=<n>    the values that changed since n (for a page without EventSource)
  GET  /dash/layout             dashboard.yaml and screens.yaml, with the blocks of plugins that are off
  GET  /dash/whoami             this PC: buttons allowed
  GET  /dash/model?ship=<class> a vehicle's model (models/, or the game's: python -m bridge.scdata)
  GET  /dash/<path>             a path of another plugin (/dash/scan)
  POST /dash/screens            a screen arranged in the panel (bridge/screens.py)
The buttons of the panel press keys through the core's /key/<action>, as Companion does.

It keeps its switch: dash.enabled in config.yaml. The panel in the home network (plugin remote) and the
scan block (plugin scan) need it. Its libraries stay in bridge/ because tools and other plugins use them
too: dash.py (value hub, streams, dashboard.yaml), screens.py, models.py, scgeom.py.
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

from .. import Plugin

log = logging.getLogger("bridge.dash")


class Dash(Plugin):
    name = "dash"
    title = "Panel"
    about = ("The cockpit panel on this PC (http://127.0.0.1:8766/dash/): live values, screens you arrange, "
             "buttons, the ship model.")
    switch = ("dash", "enabled")

    def __init__(self, host) -> None:
        super().__init__(host)
        from ... import config
        from ...dash import DASH_DIR, DashHub
        from ...models import ModelCache
        from ...scgeom import GameModels
        from ...screens import ScreenStore

        cfg = host.cfg
        self.hub = DashHub()                     # every value, for the page's stream (and the home-network panel)
        self.dash_dir = DASH_DIR
        self.max_hz = float(cfg["dash"].get("max_hz", 10))

        def data_p4k():
            gdir = config.game_dir(cfg)
            return config.find_ci(gdir, "Data.p4k") if gdir else None

        # the ship's own model: a file in models/, else the game's (python -m bridge.scdata)
        game_models = GameModels(config.resolve(config.per_channel("cache/sc", cfg["channel"])) / "vehicles.json",
                                 data_p4k)
        self.models = ModelCache(config.resolve(cfg["dash"].get("models") or "models"),
                                 config.resolve("cache/models"), game=game_models)
        # screens arranged in the panel; every panel loads the layout again after a change
        self.screens = ScreenStore(config.resolve(cfg["dash"].get("screens") or "screens.yaml"),
                                   config.resolve(cfg["dash"]["layout"]), config.resolve("backups/screens"),
                                   on_change=lambda v: self.hub.publish({"bridge_layout": v}))

    def layout(self) -> dict:
        """dashboard.yaml and screens.yaml, read again on every request (change it = reload the page)."""
        from ... import config
        from ...dash import load_layout

        cfg = self.host.cfg
        layout = load_layout(config.resolve(cfg["dash"]["layout"]), self.host.runner.actions if self.host.runner else {},
                             self.host.can_game(), config.resolve(cfg["dash"].get("screens") or "screens.yaml"))
        layout["blocks_off"] = list(self.host.blocks_off())          # blocks of plugins that are off
        return layout

    # -------------------------------------------------- the values
    def values(self, values: dict, once: bool) -> None:
        self.hub.publish(values, once=once)

    def panel(self, values: dict, once: bool) -> None:
        self.hub.publish(values, once=once)

    def start(self) -> None:
        if self.host.endpoints:
            log.info("Dashboard on http://127.0.0.1:%s/dash/", self.host.cfg["api"]["port"])

    def stop(self) -> None:
        self.hub.close()                         # ends the pages' streams: they connect again to the new bridge

    # -------------------------------------------------- the endpoints
    def get(self, path: str, request) -> bool:
        from ...dash import build_id, state_reply, static_file, stream
        from .routes import model_reply

        if urlparse(request.path).path == "/dash":          # path has lost its last slash: ask the request
            request.send_response(301)
            request.send_header("Location", "/dash/")
            request.send_header("Content-Length", "0")
            request.end_headers()
            return True
        name = urlparse(request.path).path[len("/dash/"):]
        query = urlparse(request.path).query
        routes = self.host.dash_routes()
        if name == "stream":
            request.send_response(200)
            request.send_header("Content-Type", "text/event-stream; charset=utf-8")
            request.send_header("Cache-Control", "no-cache")
            request.end_headers()

            def write(data: bytes) -> None:
                request.wfile.write(data)
                request.wfile.flush()

            try:
                stream(self.hub, write, self.max_hz, build=build_id(self.dash_dir))
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                pass  # viewer gone
        elif name == "layout":
            request.reply(200, self.layout())
        elif name == "whoami":
            request.reply(200, {"name": "this PC", "kind": "local", "buttons": True})
        elif name == "state":                    # for a page without EventSource (dash/lite.js)
            request.reply(200, state_reply(self.hub, query))
        elif name == "model":
            code, body = model_reply(self.models, request.path)
            request.reply(code, body)
        elif name in routes:                     # another plugin's (the scan block's lookup)
            code, body = routes[name](query)
            request.reply(code, body)
        elif name in self.host.dash_off():
            request.reply(404, {"error": f"the plugin for /dash/{name} is off (plugins: in config.yaml)"})
        else:
            found = static_file(name, self.dash_dir)
            if found is None:
                request.reply(404, "unknown file")
                return True
            body, ctype = found
            request.send_response(200)
            request.send_header("Content-Type", ctype)
            request.send_header("Content-Length", str(len(body)))
            request.send_header("Cache-Control", "no-cache")
            # not in a frame of another site (clickjacking), and nothing loaded from outside
            request.send_header("X-Frame-Options", "DENY")
            request.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            request.end_headers()
            request.wfile.write(body)
        return True

    def post(self, path: str, request) -> bool:
        if path != "/dash/screens":
            return False
        from .routes import screens_reply

        try:
            length = int(request.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        code, reply = screens_reply(self.screens, getattr(request, "body", b""), length,
                                    request.headers.get("Content-Type", ""), "this PC")
        request.reply(code, reply)
        return True

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from ... import config
        from ...dash import load_layout

        layout = load_layout(config.resolve(cfg["dash"]["layout"]), {}, None,
                             config.resolve(cfg["dash"].get("screens") or "screens.yaml"))
        own = sum(1 for s in layout["screens"] if s.get("origin") != "base")
        report.ok(f"http://127.0.0.1:{cfg['api']['port']}/dash/: {len(layout['screens'])} screens"
                  + (f" ({own} arranged in the panel)" if own else ""))
        for problem in [p for p in layout["problems"] if "not in bindings/razer.yaml" not in p][:5]:
            report.warn(f"dashboard.yaml: {problem}")


PLUGIN = Dash
