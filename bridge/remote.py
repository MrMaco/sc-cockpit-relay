"""The panel on a tablet or phone in the home network (optional, off by default).

The bridge's own endpoints (Companion, /status, the panel on this PC) stay on 127.0.0.1. This is a
second, separate listener (remote.port, 8768) that only serves the panel: its pages, its live values,
its vehicle models and its buttons. Nothing else of the bridge can be reached through it.

A device needs a key. It gets one by pairing once with a code from the setup window
(python -m bridge.setup → "Tablet and phone"):

- the code has 6 digits, works for 5 minutes and allows 5 tries;
- the device then gets a random key in a cookie (HttpOnly) that lasts a year;
- the setup window lists the devices; removing one locks it out at once.

Further guards: only addresses from the home network are served (private and link-local ranges); a
request whose Host is not an IP address or this computer's name is refused (against DNS rebinding);
a button press must come from the panel's own page (Origin) and can only trigger actions that are
on the panel (dashboard.yaml). It is plain HTTP: fine inside your own home network, not for the
internet. The keys are kept as hashes in cache/remote.json, which is not in git.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from . import dash as dashmod

log = logging.getLogger("bridge.remote")

COOKIE = "scr_key"
PIN_TTL_S = 300
PIN_TRIES = 5
SEEN_EVERY_S = 300
# files a device may load before it is paired (the pairing page and what it needs)
PUBLIC_FILES = {"pair.html", "pair.js", "pair.css", "dash.css", "favicon.svg",
                "b612-400.woff2", "b612-700.woff2", "b612-mono-400.woff2", "b612-mono-700.woff2"}
NAME_OK = re.compile(r"[^\w .,'()+-]", re.UNICODE)


class PairError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _now() -> float:
    return time.time()


def _iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t).isoformat(timespec="seconds")


def _hash(text: str, salt: str = "") -> str:
    return hashlib.sha256(f"{salt}:{text}".encode()).hexdigest()


def clean_name(name: Any) -> str:
    text = NAME_OK.sub("", str(name or "")).strip()
    return text[:40] or "Device"


# ------------------------------------------------------------------ devices and pairing (shared file)
class RemoteStore:
    """cache/remote.json: the paired devices and an open pairing code. Used by the bridge and the setup."""

    def __init__(self, path: Path, clock: Callable[[], float] = _now):
        self.path = Path(path)
        self.clock = clock
        self._cache: tuple[int, dict] | None = None
        self._mem = threading.Lock()

    @contextlib.contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._mem, open(self.path.with_name(self.path.name + ".lock"), "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        devices = data.get("devices")
        data["devices"] = [d for d in devices if isinstance(d, dict) and d.get("id") and d.get("hash")] \
            if isinstance(devices, list) else []
        if not isinstance(data.get("pairing"), dict):
            data["pairing"] = None
        return data

    def _write(self, data: dict) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, self.path)
        self._cache = None

    def snapshot(self) -> dict:
        """The current contents, read again only when the file changed."""
        try:
            mtime = self.path.stat().st_mtime_ns
        except OSError:
            return {"devices": [], "pairing": None}
        if self._cache is None or self._cache[0] != mtime:
            self._cache = (mtime, self._read())
        return self._cache[1]

    # -------------------------------------------------- setup side
    def start_pairing(self) -> str:
        pin = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(8)
        with self._locked():
            data = self._read()
            data["pairing"] = {"salt": salt, "hash": _hash(pin, salt), "expires": self.clock() + PIN_TTL_S,
                               "tries": 0}
            self._write(data)
        return pin

    def cancel_pairing(self) -> None:
        with self._locked():
            data = self._read()
            data["pairing"] = None
            self._write(data)

    def pairing(self) -> dict:
        p = self.snapshot().get("pairing")
        left = (p["expires"] - self.clock()) if p else 0
        return {"active": bool(p) and left > 0 and p.get("tries", 0) < PIN_TRIES, "seconds_left": max(0, int(left))}

    def remove(self, device_id: str) -> bool:
        with self._locked():
            data = self._read()
            before = len(data["devices"])
            data["devices"] = [d for d in data["devices"] if d["id"] != device_id]
            self._write(data)
            return len(data["devices"]) != before

    def devices(self) -> list[dict]:
        return [{k: d.get(k) for k in ("id", "name", "added", "seen")} for d in self.snapshot()["devices"]]

    # -------------------------------------------------- bridge side
    def pair(self, pin: str, name: str) -> tuple[dict, str]:
        """Check the code; on success a new device and its key (the key itself is not stored)."""
        pin = re.sub(r"\D", "", str(pin or ""))
        with self._locked():
            data = self._read()
            p = data.get("pairing")
            if not p or p.get("expires", 0) < self.clock():
                raise PairError("No pairing code is open. Click 'Pair a device' in the setup window on the PC.", 409)
            if p.get("tries", 0) >= PIN_TRIES:
                raise PairError("Too many wrong codes. Make a new code in the setup window.", 429)
            if not hmac.compare_digest(_hash(pin, p["salt"]), p["hash"]):
                p["tries"] = p.get("tries", 0) + 1
                self._write(data)
                left = PIN_TRIES - p["tries"]
                raise PairError(f"Wrong code ({left} {'try' if left == 1 else 'tries'} left)." if left
                                else "Wrong code. Make a new code in the setup window.", 403)
            token = secrets.token_urlsafe(32)
            now = self.clock()
            device = {"id": "d" + secrets.token_hex(4), "name": clean_name(name), "hash": _hash(token),
                      "added": _iso(now), "seen": _iso(now), "seen_t": now}
            data["devices"].append(device)
            data["pairing"] = None
            self._write(data)
        return device, token

    def device_for(self, token: str | None) -> dict | None:
        if not token:
            return None
        h = _hash(token)
        found = None
        for d in self.snapshot()["devices"]:
            if hmac.compare_digest(d["hash"], h):
                found = d
        return found

    def touch(self, device_id: str) -> None:
        """Remember when a device was last seen (at most every few minutes a write)."""
        d = next((x for x in self.snapshot()["devices"] if x["id"] == device_id), None)
        if d is None or self.clock() - float(d.get("seen_t") or 0) < SEEN_EVERY_S:
            return
        with self._locked():
            data = self._read()
            for x in data["devices"]:
                if x["id"] == device_id:
                    x["seen_t"] = self.clock()
                    x["seen"] = _iso(x["seen_t"])
            self._write(data)


# ------------------------------------------------------------------ who may connect
def home_network(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_link_local or ip.is_loopback


def host_ok(host_header: str, names: set[str]) -> bool:
    """Host must be an IP address or one of this computer's names (not someone else's domain)."""
    host = host_header.strip().lower()
    if host.startswith("["):
        host = host[1:host.find("]")] if "]" in host else ""
    elif host.count(":") == 1:
        host = host.split(":", 1)[0]
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return host in names


def own_names(extra: list[str] | None = None) -> set[str]:
    name = socket.gethostname().lower()
    names = {name, f"{name}.local", f"{name}.lan", f"{name}.home"}
    return names | {str(x).lower() for x in (extra or [])}


def panel_actions(layout: dict) -> set[str]:
    return {b["action"] for v in layout.get("views", []) for g in v.get("groups", []) for b in g.get("buttons", [])}


# ------------------------------------------------------------------ the listener
class RemoteServer:
    def __init__(self, cfg: dict, hub, layout: Callable[[], dict], runner, store: RemoteStore,
                 models=None, dash_dir: Path | None = None):
        r = cfg["remote"]
        self.host = str(r.get("host") or "0.0.0.0")
        self.port = int(r.get("port") or 8768)
        self.names = own_names(r.get("hostnames"))
        self.hub = hub
        self.layout = layout
        self.runner = runner
        self.store = store
        self.models = models
        self.dash_dir = dash_dir or dashmod.DASH_DIR
        self.hz = float((cfg.get("dash") or {}).get("max_hz", 10))
        self.server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        remote = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "SCBridge-remote"

            def log_message(self, fmt, *args):
                log.debug("%s %s", self.address_string(), fmt % args)

            # -------------------------------------------------- replies
            def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None,
                      cache: bool = False) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache" if cache else "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code: int, obj: Any, extra: dict | None = None) -> None:
                self._send(code, json.dumps(obj).encode(), "application/json; charset=utf-8", extra)

            def _redirect(self, where: str) -> None:
                self.send_response(302)
                self.send_header("Location", where)
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

            # -------------------------------------------------- guards
            def _guard(self) -> bool:
                if not home_network(self.client_address[0]):
                    self._json(403, {"error": "only devices in the home network"})
                    return False
                if not host_ok(self.headers.get("Host", ""), remote.names):
                    self._json(403, {"error": "use the address from the setup window"})
                    return False
                return True

            def _same_origin(self) -> bool:
                origin = self.headers.get("Origin")
                if origin != f"http://{self.headers.get('Host', '')}":
                    self._json(403, {"error": "refused: not from the panel page"})
                    return False
                return True

            def _token(self) -> str | None:
                try:
                    jar = SimpleCookie(self.headers.get("Cookie", ""))
                except CookieError:
                    return None
                return jar[COOKIE].value if COOKIE in jar else None

            def _device(self) -> dict | None:
                device = remote.store.device_for(self._token())
                if device is not None:
                    remote.store.touch(device["id"])
                return device

            # -------------------------------------------------- GET
            def do_GET(self):  # noqa: N802
                if not self._guard():
                    return
                path = urlparse(self.path).path
                if path in ("/", "/dash"):
                    return self._redirect("/dash/" if self._device() else "/dash/pair.html")
                if not path.startswith("/dash/"):
                    return self._json(404, {"error": "unknown path"})
                name = path[len("/dash/"):]
                if name in PUBLIC_FILES:
                    return self._file(name)
                device = self._device()
                if device is None:
                    if name in ("", "index.html"):
                        return self._redirect("/dash/pair.html")
                    return self._json(401, {"error": "this device is not paired"})
                if name == "whoami":
                    return self._json(200, {"name": device["name"]})
                if name == "stream":
                    return self._stream(device)
                if name == "layout":
                    return self._json(200, remote.layout())
                if name == "model":
                    from .api import model_reply

                    code, body = model_reply(remote.models, self.path)
                    return self._json(code, body)
                return self._file(name)

            def _file(self, name: str) -> None:
                found = dashmod.static_file(name, remote.dash_dir)
                if found is None:
                    return self._json(404, {"error": "unknown file"})
                body, ctype = found
                self._send(200, body, ctype, cache=True)

            def _stream(self, device: dict) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                token = self._token()

                def write(data: bytes) -> None:
                    self.wfile.write(data)
                    self.wfile.flush()

                log.info("Panel opened on %s (%s)", device["name"], self.client_address[0])
                try:
                    dashmod.stream(remote.hub, write, remote.hz, build=dashmod.build_id(remote.dash_dir),
                                   stop=lambda: remote.store.device_for(token) is None)
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    pass

            # -------------------------------------------------- POST
            def do_POST(self):  # noqa: N802
                if not self._guard() or not self._same_origin():
                    return
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    size = -1
                if not 0 <= size <= 4096:
                    return self._json(413, {"error": "request too large"})
                raw = self.rfile.read(size) if size else b""
                url = urlparse(self.path)
                parts = [p for p in url.path.split("/") if p]
                if parts == ["dash", "pair"]:
                    return self._pair(raw)
                device = self._device()
                if device is None:
                    return self._json(401, {"error": "this device is not paired"})
                if len(parts) in (2, 3) and parts[0] == "key":
                    return self._key(device, parts[1], parts[2] if len(parts) == 3 else "tap", parse_qs(url.query))
                self._json(404, {"error": "unknown path"})

            def _pair(self, raw: bytes) -> None:
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._json(415, {"error": "send JSON"})
                try:
                    body = json.loads(raw or b"{}")
                    if not isinstance(body, dict):
                        raise ValueError
                except ValueError:
                    return self._json(400, {"error": "invalid JSON"})
                try:
                    device, token = remote.store.pair(body.get("pin"), body.get("name"))
                except PairError as err:
                    log.warning("Pairing from %s refused: %s", self.client_address[0], err)
                    return self._json(err.code, {"error": str(err)})
                log.info("Device paired: %s (%s)", device["name"], self.client_address[0])
                cookie = f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"
                self._json(200, {"name": device["name"]}, {"Set-Cookie": cookie})

            def _key(self, device: dict, name: str, mode: str, query: dict) -> None:
                if mode not in ("tap", "down", "up"):
                    return self._json(404, {"error": "use /key/<action>, /key/<action>/down or /key/<action>/up"})
                if name not in panel_actions(remote.layout()) or not remote.runner.has(name):
                    return self._json(403, {"error": f"'{name}' is not a button on the panel"})
                hold = None
                if "hold_ms" in query:
                    try:
                        hold = max(0, min(10_000, int(query["hold_ms"][0])))
                    except ValueError:
                        return self._json(400, {"error": "hold_ms must be a number"})
                remote.runner.trigger(name, mode=mode, hold_ms=hold, source="panel")
                log.info("Action %s (%s) from %s", name, mode if hold is None else f"{hold} ms", device["name"])
                self._send(200, b"ok", "text/plain; charset=utf-8")

        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET

        class Server(ThreadingHTTPServer):
            address_family = family
            daemon_threads = True

        self.server = Server((self.host, self.port), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, name="remote", daemon=True).start()
        log.info("Panel for the home network on port %d (%s); devices pair through the setup window",
                 self.port, self.host)

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
