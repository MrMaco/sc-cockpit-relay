"""Local HTTP endpoints for Companion (Generic HTTP module), only on 127.0.0.1.

POST /key/<action>            tap (or hold for the hold_ms from razer.yaml)
POST /key/<action>?hold_ms=N  hold for a custom duration
POST /key/<action>/down       press (release with /up; released automatically after max_hold_s)
POST /key/<action>/up         release
POST /audio/up | /audio/down | /audio/mute   volume via wpctl (Windows: the volume media keys)
GET  /status                  state of the bridge (JSON)
GET  /actions                 all actions from bindings/razer.yaml (JSON)
GET  /dash/                   the own dashboard (dash/ folder, see bridge/dash.py)
GET  /dash/stream             live values for the dashboard (Server-Sent Events)
GET  /dash/layout             dashboard buttons (dashboard.yaml, JSON)
GET  /dash/whoami             this PC to the panel: buttons allowed (other screens: bridge/remote.py)
GET  /dash/state?since=<n>    the values that changed since n (for a page without EventSource)
POST /dash/screens           save a screen arranged in the panel (JSON, bridge/screens.py)

A web page in your browser must not send keys to the game: requests with an
Origin header are refused, except from the own dashboard (same origin), and so is a
foreign Host.
"""
from __future__ import annotations

import json
import logging
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from . import config
from . import dash as dashmod

log = logging.getLogger("bridge.api")

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


def audio_command(kind: str, target: str, step: str, max_volume: float) -> list[str]:
    if kind == "up":
        return ["wpctl", "set-volume", "-l", str(max_volume), target, f"{step}+"]
    if kind == "down":
        return ["wpctl", "set-volume", target, f"{step}-"]
    if kind == "mute":
        return ["wpctl", "set-mute", target, "toggle"]
    raise ValueError(kind)


def model_reply(models, path: str) -> tuple[int, Any]:
    """GET /dash/model?ship=<class>: the model of that vehicle as edges (own file, or the game's own with
    source 'game'), or 404 (the panel draws a generic one)."""
    ship = (parse_qs(urlparse(path).query).get("ship") or [""])[0]
    if models is None or not ship:
        return 404, {"error": "no own model"}
    try:
        model = models.get(ship)
    except Exception as err:  # noqa: BLE001 - a bad file must not break the panel
        log.warning("Model for %s could not be read: %s", ship, err)
        return 404, {"error": f"model could not be read: {err}"}
    if model is None:
        return 404, {"error": "no own model"}
    reply = {"file": model["file"], "edges": model["edges"]}
    reply.update({k: model[k] for k in ("source", "name", "parts", "nozzles") if model.get(k)})
    return 200, reply


def screens_reply(store, raw: bytes, length: int, ctype: str, who: str) -> tuple[int, dict]:
    """POST /dash/screens (here and on the panel for the home network): one change to screens.yaml."""
    from .screens import ScreenError

    if length > 16384:
        return 413, {"error": "request too large"}
    if not ctype.startswith("application/json"):
        return 415, {"error": "send JSON"}
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return 400, {"error": "invalid JSON"}
    try:
        return 200, store.change(body, who)
    except ScreenError as err:
        reply = {"error": str(err), "version": store.version()}
        if err.problems:
            reply["problems"] = err.problems
        return err.code, reply
    except OSError as err:
        log.error("Screens: cannot write %s: %s", store.path, err)
        return 500, {"error": f"cannot write {store.path.name}: {err}"}


class BridgeAPI:
    def __init__(self, runner, status: Callable[[], dict], cfg: dict,
                 run_cmd: Callable[[list[str]], Any] | None = None,
                 dash: "dashmod.DashHub | None" = None, layout: Callable[[], dict] | None = None,
                 dash_dir=None, models=None, blackbox=None, module=None, scan=None, screens=None):
        host = cfg["api"]["host"]
        if host not in LOCAL_HOSTS:
            raise ValueError(f"api.host must be 127.0.0.1, not {host!r} (listen locally only)")
        self.host = "127.0.0.1" if host == "localhost" else host.strip("[]")
        self.port = int(cfg["api"]["port"])
        self.runner = runner
        self.status = status
        self.audio = cfg["audio"]
        self.run_cmd = run_cmd or (lambda cmd: subprocess.run(cmd, check=False, timeout=2,
                                                              capture_output=True))
        self.server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.dash = dash
        self.layout = layout
        self.dash_dir = dash_dir or dashmod.DASH_DIR
        self.dash_hz = float((cfg.get("dash") or {}).get("max_hz", 10))
        self.models = models
        self.blackbox = blackbox            # bridge/blackbox.py: POST /blackbox saves the last minute
        # the Companion module (bridge/companion_module.py): (hub, definitions(), ModuleClients)
        self.module = module
        self.scan = scan                    # GET /dash/scan: what a scan signature is (bridge/signatures.py)
        self.screens = screens              # POST /dash/screens: screens arranged in the panel (bridge/screens.py)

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
                if raw == "/dash" or raw.startswith("/dash/"):
                    self._dash(raw)
                    return
                if raw.startswith("/companion/"):
                    self._module(raw.rstrip("/"))
                    return
                path = raw.rstrip("/")
                if path == "/status":
                    self._reply(200, api.status())
                elif path == "/actions":
                    self._reply(200, {n: {"label": a.label, "key": "+".join(a.key or []), "button": a.button,
                                          "hold_ms": a.hold_ms, "sc_action": a.sc_action,
                                          **({"choose": {"by": a.choose_var, "map": a.choose}} if a.choose else {})}
                                      for n, a in api.runner.actions.items()})
                elif path.startswith("/key/") or path.startswith("/audio/"):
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
                if parts == ["dash", "screens"]:
                    self._screens(raw, length)
                elif len(parts) >= 2 and parts[0] == "key":
                    self._key(parts[1], parts[2] if len(parts) > 2 else "tap", query)
                elif len(parts) == 2 and parts[0] == "audio":
                    self._audio(parts[1])
                elif len(parts) == 2 and parts[0] == "panel" and parts[1] in ("toggle", "show", "hide"):
                    # hide or show the panel windows (bridge/panel.py), e.g. from a Companion button
                    from .panel import spawn

                    spawn(f"--{parts[1]}")
                    log.info("Panel: %s", parts[1])
                    self._reply(200, "ok")
                elif parts == ["blackbox"]:
                    if api.blackbox is None:
                        self._reply(404, "no black box (demo or replay)")
                        return
                    path = api.blackbox.save_now("manual")
                    self._reply(200, {"saved": path.name if path else None})
                else:
                    self._reply(404, "unknown path")

            def _screens(self, raw: bytes, length: int) -> None:
                if api.screens is None:
                    self._reply(404, {"error": "the dashboard is off (dash.enabled in config.yaml)"})
                    return
                code, reply = screens_reply(api.screens, raw, length, self.headers.get("Content-Type", ""),
                                            "this PC")
                self._reply(code, reply)

            def _dash(self, raw: str) -> None:
                if api.dash is None:
                    self._reply(404, "the dashboard is off (dash.enabled in config.yaml)")
                    return
                if raw == "/dash":
                    self.send_response(301)
                    self.send_header("Location", "/dash/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                name = raw[len("/dash/"):]
                if name == "stream":
                    self._stream()
                elif name == "layout":
                    self._reply(200, api.layout() if api.layout else {"views": []})
                elif name == "whoami":
                    self._reply(200, {"name": "this PC", "kind": "local", "buttons": True})
                elif name == "state":                    # for a page without EventSource (dash/lite.js)
                    self._reply(200, dashmod.state_reply(api.dash, urlparse(self.path).query))
                elif name == "model":
                    code, body = model_reply(api.models, self.path)
                    self._reply(code, body)
                elif name == "scan":
                    self._reply(200, api.scan(urlparse(self.path).query) if api.scan else {"ready": False})
                else:
                    found = dashmod.static_file(name, api.dash_dir)
                    if found is None:
                        self._reply(404, "unknown file")
                        return
                    body, ctype = found
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-cache")
                    # not in a frame of another site (clickjacking), and nothing loaded from outside
                    self.send_header("X-Frame-Options", "DENY")
                    self.send_header("Content-Security-Policy",
                                     "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
                    self.end_headers()
                    self.wfile.write(body)

            def _module(self, path: str) -> None:
                """The Companion module: its variable definitions and a stream of their values."""
                if api.module is None:
                    self._reply(404, "no Companion module support here (demo or replay without values)")
                    return
                hub, definitions, clients = api.module
                if path == "/companion/variables":
                    defs = definitions()
                    from .companion_module import LABEL, version

                    self._reply(200, {"version": version(defs), "label": LABEL, "variables": defs})
                    return
                if path != "/companion/stream":
                    self._reply(404, "use /companion/variables or /companion/stream")
                    return
                from .companion_module import plain, version

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()

                def write(data: bytes) -> None:
                    self.wfile.write(data)
                    self.wfile.flush()

                with clients:
                    log.info("Companion module connected (%d)", clients.count)
                    try:
                        dashmod.stream(hub, write, api.dash_hz, build=version(definitions()), convert=plain)
                    except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                        pass  # module gone
                log.info("Companion module disconnected")

            def _stream(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()

                def write(data: bytes) -> None:
                    self.wfile.write(data)
                    self.wfile.flush()

                try:
                    dashmod.stream(api.dash, write, api.dash_hz, build=dashmod.build_id(api.dash_dir))
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    pass  # viewer gone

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

            def _audio(self, kind: str) -> None:
                if sys.platform == "win32":                    # pragma: no cover - Windows: media keys
                    from .windows import volume

                    if not volume(kind):
                        self._reply(404, "use /audio/up, /audio/down or /audio/mute")
                        return
                    self._reply(200, "ok")
                    return
                try:
                    cmd = audio_command(kind, api.audio["target"], api.audio["step"], api.audio["max_volume"])
                except ValueError:
                    self._reply(404, "use /audio/up, /audio/down or /audio/mute")
                    return
                try:
                    api.run_cmd(cmd)
                except (OSError, subprocess.SubprocessError) as err:
                    log.warning("wpctl failed: %s", err)
                    self._reply(500, f"wpctl failed: {err}")
                    return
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
        log.info("Endpoints for Companion on http://127.0.0.1:%d and http://localhost:%d (/key/<action>, /audio/…)",
                 self.port, self.port)
        if self.dash is not None:
            log.info("Dashboard on http://127.0.0.1:%d/dash/", self.port)

    def stop(self) -> None:
        if self.dash is not None:
            self.dash.close()
        if self.module is not None:
            self.module[0].close()          # ends the module's stream: it connects again to the new bridge
        for srv in (self.server, getattr(self, "server6", None)):
            if srv:
                srv.shutdown()
                srv.server_close()


class _ThreadingHTTPServer6(ThreadingHTTPServer):
    address_family = socket.AF_INET6
