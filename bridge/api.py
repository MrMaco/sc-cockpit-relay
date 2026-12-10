"""The core's local endpoints, only on 127.0.0.1: pressing keys, the state, the panel and the plugins' own.

POST /key/<action>            tap (or hold for the hold_ms from razer.yaml)
POST /key/<action>?hold_ms=N  hold for a custom duration
POST /key/<action>/down       press (release with /up; released automatically after max_hold_s)
POST /key/<action>/up         release
GET  /status                  state of the bridge (JSON)
GET  /actions                 all actions from bindings/razer.yaml (JSON)
GET  /dash/...                the panel (bridge/dash.py: Dashboard), POST /dash/screens
GET  /<prefix>/...            a plugin's own (bridge/plugins/), for example:
POST /<prefix>/...              /companion/stream the Companion module, /blackbox the black box,
                                /panel/toggle the windows
A plugin that is off answers 404 and says so.

A web page in your browser must not send keys to the game: requests with an Origin header are refused,
except from the own panel (same origin, http://127.0.0.1:<port>/dash/), and so is a foreign Host.
"""
from __future__ import annotations

import json
import logging
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("bridge.api")

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


class BridgeAPI:
    def __init__(self, runner, status: Callable[[], dict], cfg: dict, plugins=(), plugin_names=(), dashboard=None):
        host = cfg["api"]["host"]
        if host not in LOCAL_HOSTS:
            raise ValueError(f"api.host must be 127.0.0.1, not {host!r} (listen locally only)")
        self.host = "127.0.0.1" if host == "localhost" else host.strip("[]")
        self.port = int(cfg["api"]["port"])
        self.runner = runner
        self.status = status
        self.server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        # the plugins that are on (bridge/plugins/): GET and POST /<prefix>/... are theirs
        from .plugins import prefixes_of

        self.plugins = {prefix: p for p in plugins for prefix in prefixes_of(p)}
        self.plugin_names = set(plugin_names) | set(self.plugins)      # every plugin's prefix, also when off
        self.dashboard = dashboard              # the panel (bridge/dash.py): /dash/...

    def own_origin(self, origin: str) -> bool:
        """Does this request come from the own dashboard (http://127.0.0.1:<port>)?"""
        try:
            u = urlparse(origin)
            return (u.scheme == "http" and (u.hostname or "") in {"127.0.0.1", "localhost", "::1"}
                    and u.port == self.port)
        except ValueError:
            return False

    def start(self) -> None:
        api = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "SCBridge"

            def log_message(self, fmt, *args):  # quiet; own logging below
                log.debug("%s %s", self.address_string(), fmt % args)

            def reply(self, code: int, body: Any, ctype: str = "text/plain; charset=utf-8") -> None:
                """For the plugins (Plugin.get)."""
                self._reply(code, body, ctype)

            def _reply(self, code: int, body: Any, ctype: str = "text/plain; charset=utf-8") -> None:
                data = body if isinstance(body, bytes) else (
                    json.dumps(body, ensure_ascii=False, indent=1).encode() if not isinstance(body, str)
                    else body.encode("utf-8"))
                if not isinstance(body, (str, bytes)):
                    ctype = "application/json; charset=utf-8"
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _allowed(self) -> bool:
                origin = self.headers.get("Origin")
                if origin and not api.own_origin(origin):
                    self._reply(403, "refused: requests from a browser are not allowed")
                    return False
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                if host and host not in LOCAL_HOSTS:
                    self._reply(403, "refused: localhost only")
                    return False
                return True

            def do_GET(self):
                if not self._allowed():
                    return
                raw = urlparse(self.path).path
                first = raw.strip("/").split("/", 1)[0]
                if first == "dash" and api.dashboard is not None:
                    self._dash("get")
                    return
                if first in api.plugin_names:
                    self._plugin(first, raw.rstrip("/"))
                    return
                path = raw.rstrip("/")
                if path == "/status":
                    self._reply(200, api.status())
                elif path == "/actions":
                    self._reply(200, {n: {"label": a.label, "key": "+".join(a.key or []), "button": a.button,
                                          "hold_ms": a.hold_ms, "sc_action": a.sc_action,
                                          **({"choose": {"by": a.choose_var, "map": a.choose}} if a.choose else {})}
                                      for n, a in api.runner.actions.items()})
                elif path.startswith("/key/"):
                    self._reply(405, "use POST")
                else:
                    self._reply(404, "unknown path")

            def do_POST(self):
                if not self._allowed():
                    return
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = 0
                raw = self.rfile.read(min(length, 16384)) if length > 0 else b""
                url = urlparse(self.path)
                parts = [p for p in url.path.split("/") if p]
                query = parse_qs(url.query)
                if len(parts) >= 2 and parts[0] == "key":
                    self._key(parts[1], parts[2] if len(parts) > 2 else "tap", query)
                elif parts and parts[0] == "dash" and api.dashboard is not None:     # /dash/screens
                    self.body = raw
                    self._dash("post", "/" + "/".join(parts))
                elif parts and parts[0] in api.plugin_names:         # /blackbox, /panel/toggle …
                    self.body = raw
                    self._plugin(parts[0], "/" + "/".join(parts), "post")
                else:
                    self._reply(404, "unknown path")

            def _dash(self, method: str, path: str = "") -> None:
                """The panel: GET /dash/..., POST /dash/screens."""
                try:
                    if method == "get":
                        api.dashboard.get(self)
                    elif not api.dashboard.post(path, self):
                        self._reply(404, "unknown path of the panel")
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception:  # a broken screens.yaml must not take the endpoints down
                    log.exception("Panel: %s %s failed", method.upper(), self.path)
                    try:
                        self._reply(500, "the panel failed; see the bridge's log")
                    except OSError:
                        pass

            def _plugin(self, name: str, path: str, method: str = "get") -> None:
                """GET or POST /<name>/...: the plugin's own; a plugin that is off says so."""
                plugin = api.plugins.get(name)
                if plugin is None:
                    self._reply(404, f"the plugin for /{name} is off (plugins: in config.yaml)")
                    return
                try:
                    if not getattr(plugin, method)(path, self):
                        self._reply(404, f"unknown path of the plugin {plugin.name}")
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception:  # a plugin must not take the endpoints down
                    log.exception("Plugin %s: %s %s failed", plugin.name, method.upper(), path)
                    try:
                        self._reply(500, f"the plugin {plugin.name} failed; see the bridge's log")
                    except OSError:
                        pass

            def _key(self, name: str, mode: str, query: dict) -> None:
                if mode not in ("tap", "down", "up"):
                    self._reply(404, "use /key/<action>, /key/<action>/down or /key/<action>/up")
                    return
                if not api.runner.has(name):
                    self._reply(404, f"unknown action '{name}' (see bindings/razer.yaml)")
                    return
                hold = None
                if "hold_ms" in query:
                    try:
                        hold = int(query["hold_ms"][0])
                    except ValueError:
                        self._reply(400, "hold_ms must be a number")
                        return
                source = "panel" if self.headers.get("Origin") else "companion"   # the panel page sends an Origin
                api.runner.trigger(name, mode=mode, hold_ms=hold, source=source)
                log.info("Action %s (%s) from %s", name, mode if hold is None else f"{hold} ms",
                         "the panel" if source == "panel" else "Companion")
                self._reply(200, "ok")

        self.server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, name="api", daemon=True)
        self._thread.start()
        # 'localhost' may point to ::1 as well; listen there too (still local only).
        self.server6 = None
        if self.host == "127.0.0.1" and socket.has_ipv6:
            try:
                self.server6 = _ThreadingHTTPServer6(("::1", self.port), Handler)
                self.server6.daemon_threads = True
                threading.Thread(target=self.server6.serve_forever, name="api6", daemon=True).start()
            except OSError:
                self.server6 = None
        log.info("Endpoints on http://127.0.0.1:%d and http://localhost:%d (/key/<action>, /status, /dash/, the plugins')",
                 self.port, self.port)

    def stop(self) -> None:
        for srv in (self.server, getattr(self, "server6", None)):
            if srv:
                srv.shutdown()
                srv.server_close()


class _ThreadingHTTPServer6(ThreadingHTTPServer):
    address_family = socket.AF_INET6
