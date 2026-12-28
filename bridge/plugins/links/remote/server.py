"""The panel on other screens in the home network: tablet, phone, TV, another computer (optional, off by default).

The bridge's own endpoints (Companion, /status, the panel on this PC) stay on 127.0.0.1. This is a
second, separate listener (remote.port, 8768) that only serves the panel: its pages, its live values,
its vehicle models and its buttons. Nothing else of the bridge can be reached through it.

A device needs a key. It gets one by pairing once, in one of two ways (python -m bridge.setup →
"Other screens"):

- the device asks: it shows a 4-digit code, and you allow it in the setup window (or from the tray
  icon's message) after checking that the code is the same. Meant for TVs and screens without a
  keyboard. At most 5 open requests, one per address, each for 5 minutes;
- you click "Pair a device" in the setup window and type its 6-digit code on the device (5 minutes,
  5 tries).

The device then gets a random key in a cookie (HttpOnly) that lasts a year. Per device the setup
window says whether it may press buttons or only shows the panel ("view only"; a TV starts that
way). Removing a device locks it out at once.

Further guards: only addresses from the home network are served (private and link-local ranges); a
request whose Host is not an IP address or this computer's name is refused (against DNS rebinding);
a button press must come from the panel's own page (Origin) and can only trigger actions that are
on the panel (dashboard.yaml), and only from a device that may press buttons. It is plain HTTP:
fine inside your own home network, not for the internet. The keys are kept as hashes in
cache/remote.json, which is not in git.

/dash/start/<linux|windows|mac> gives a small starter for another computer that opens the panel
full screen in its own browser profile (starters.py); it only holds this PC's address.
"""
from __future__ import annotations

import contextlib
import datetime as dt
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

from .... import dash as dashmod
from ....system import home_network, locked

log = logging.getLogger("bridge.remote")

COOKIE = "scr_key"
ASK_COOKIE = "scr_ask"
PIN_TTL_S = 300
PIN_TRIES = 5
ASK_TTL_S = 300
ASK_MAX = 5
SEEN_EVERY_S = 300
KINDS = ("tv", "computer", "tablet", "phone")
# files a device may load before it is paired (the pairing page and what it needs)
PUBLIC_FILES = {"pair.html", "pair.js", "pair.css", "dash.css", "compat.js", "favicon.svg",
                "b612-400.woff2", "b612-700.woff2", "b612-mono-400.woff2", "b612-mono-700.woff2"}
NAME_OK = re.compile(r"[^\w .,'()+-]", re.UNICODE)
TV_UA = re.compile(r"SMART-?TV|SmartTV|Tizen|Web0S|webOS|NetCast|HbbTV|BRAVIA|VIDAA|Viera|Hisense|Philips|Saphi|"
                   r"\bAFT[A-Z0-9]|Android ?TV|GoogleTV|Google TV|Chromecast|CrKey|Roku|Opera TV|Vewd|NetRange|"
                   r"\bTV Safari\b|\bSTB\b", re.IGNORECASE)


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


def device_kind(ua: str | None) -> str:
    """tv, computer, tablet or phone, from the browser's User-Agent."""
    ua = ua or ""
    if TV_UA.search(ua):
        return "tv"
    if re.search(r"iPad|Tablet", ua) or (re.search(r"Android", ua) and not re.search(r"Mobile", ua)):
        return "tablet"
    if re.search(r"iPhone|iPod|Android|Mobile", ua):
        return "phone"
    return "computer"


def guess_name(ua: str | None, kind: str | None = None) -> str:
    """A name for the device list: "Samsung TV", "Windows PC", "Raspberry Pi" …"""
    ua = ua or ""
    kind = kind or device_kind(ua)
    if kind == "tv":
        for pat, name in ((r"Tizen|SAMSUNG", "Samsung TV"), (r"Web0S|webOS|NetCast|\bLG\b", "LG TV"),
                          (r"\bAFT", "Fire TV"), (r"BRAVIA", "Sony TV"), (r"Philips|Saphi", "Philips TV"),
                          (r"VIDAA|Hisense", "Hisense TV"), (r"Viera|Panasonic", "Panasonic TV"),
                          (r"Chromecast|CrKey|Google ?TV", "Google TV"), (r"Android", "Android TV")):
            if re.search(pat, ua, re.IGNORECASE):
                return name
        return "TV"
    if kind == "tablet":
        return "iPad" if "iPad" in ua else "Tablet"
    if kind == "phone":
        return "iPhone" if "iPhone" in ua else "Phone"
    if "Windows" in ua:
        return "Windows PC"
    if "CrOS" in ua:
        return "Chromebook"
    if re.search(r"Macintosh|Mac OS X", ua):
        return "Mac"
    if re.search(r"Linux (aarch64|armv7l|armv8)", ua):
        return "Raspberry Pi"
    return "Linux PC" if "Linux" in ua else "Computer"


def public_device(d: dict) -> dict:
    """A device as the setup window and the panel see it (older entries: buttons allowed)."""
    kind = d.get("kind") if d.get("kind") in KINDS else "screen"
    return {"id": d.get("id"), "name": d.get("name"), "added": d.get("added"), "seen": d.get("seen"),
            "kind": kind, "buttons": d.get("buttons") is not False}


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
        with self._mem, locked(self.path.with_name(self.path.name + ".lock")):
            yield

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
        asks = data.get("asks")
        data["asks"] = [a for a in asks if isinstance(a, dict) and a.get("id") and a.get("hash")] \
            if isinstance(asks, list) else []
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
            return {"devices": [], "pairing": None, "asks": []}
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
        return [public_device(d) for d in self.snapshot()["devices"]]

    def set_buttons(self, device_id: str, on: bool) -> bool:
        """May this device press buttons (True) or only show the panel (False)?"""
        with self._locked():
            data = self._read()
            found = False
            for d in data["devices"]:
                if d["id"] == device_id:
                    d["buttons"] = bool(on)
                    found = True
            if found:
                self._write(data)
            return found

    def asks(self) -> list[dict]:
        """Devices that asked to show the panel and wait for an answer in the setup window."""
        now = self.clock()
        return [{"id": a["id"], "code": a.get("code", ""), "name": a.get("name", ""), "kind": a.get("kind", "computer"),
                 "ip": a.get("ip", ""), "seconds_left": int(a["expires"] - now)}
                for a in self.snapshot().get("asks", [])
                if a.get("state") == "waiting" and float(a.get("expires") or 0) > now]

    def answer(self, ask_id: str, allow: bool, buttons: bool = False) -> bool:
        """Allow (view only or with buttons) or refuse a device that asked."""
        with self._locked():
            data = self._read()
            ask = next((a for a in data["asks"] if a["id"] == ask_id and a.get("state") == "waiting"
                        and float(a.get("expires") or 0) > self.clock()), None)
            if ask is None:
                return False
            ask["state"] = "allowed" if allow else "refused"
            ask["buttons"] = bool(buttons)
            ask["expires"] = self.clock() + 60                     # the device picks it up within seconds
            self._write(data)
            return True

    # -------------------------------------------------- bridge side
    def _new_device(self, data: dict, name: Any, kind: str, buttons: bool) -> tuple[dict, str]:
        token = secrets.token_urlsafe(32)
        now = self.clock()
        device = {"id": "d" + secrets.token_hex(4), "name": clean_name(name), "hash": _hash(token),
                  "kind": kind if kind in KINDS else "computer", "buttons": bool(buttons),
                  "added": _iso(now), "seen": _iso(now), "seen_t": now}
        data["devices"].append(device)
        return device, token

    def pair(self, pin: str, name: str, kind: str = "computer") -> tuple[dict, str]:
        """Check the code; on success a new device and its key (the key itself is not stored).
        A TV starts as view only; the others may press buttons (change it in the setup window)."""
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
            device, token = self._new_device(data, name, kind, kind != "tv")
            data["pairing"] = None
            self._write(data)
        return device, token

    def ask(self, name: Any, kind: str, ip: str) -> tuple[dict, str]:
        """A device asks to show the panel: a code for its screen and a secret for its cookie."""
        secret = secrets.token_urlsafe(24)
        with self._locked():
            data = self._read()
            now = self.clock()
            data["asks"] = [a for a in data["asks"] if float(a.get("expires") or 0) > now and a.get("ip") != ip]
            if sum(1 for a in data["asks"] if a.get("state") == "waiting") >= ASK_MAX:
                raise PairError("Too many screens are waiting. Answer them in the setup window first.", 429)
            codes = {a.get("code") for a in data["asks"]}
            code = f"{secrets.randbelow(10_000):04d}"
            while code in codes:
                code = f"{secrets.randbelow(10_000):04d}"
            ask = {"id": "a" + secrets.token_hex(4), "hash": _hash(secret), "code": code, "name": clean_name(name),
                   "kind": kind if kind in KINDS else "computer", "ip": ip, "state": "waiting",
                   "expires": now + ASK_TTL_S}
            data["asks"].append(ask)
            self._write(data)
        return ask, secret

    def ask_state(self, secret: str | None) -> tuple[dict, str | None]:
        """How the request of this device stands: waiting, paired (with its new key), refused or gone."""
        if not secret:
            return {"state": "gone"}, None
        h = _hash(secret)
        with self._locked():
            data = self._read()
            ask = next((a for a in data["asks"] if hmac.compare_digest(a["hash"], h)), None)
            now = self.clock()
            if ask is None or float(ask.get("expires") or 0) <= now:
                if ask is not None:
                    data["asks"].remove(ask)
                    self._write(data)
                return {"state": "gone"}, None
            if ask["state"] == "waiting":
                return {"state": "waiting", "code": ask["code"], "seconds_left": int(ask["expires"] - now)}, None
            data["asks"].remove(ask)
            if ask["state"] != "allowed":
                self._write(data)
                return {"state": "refused"}, None
            device, token = self._new_device(data, ask.get("name"), ask.get("kind", "computer"), ask.get("buttons"))
            self._write(data)
            return {"state": "paired", "name": device["name"], "buttons": device["buttons"]}, token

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
    return dashmod.layout_actions(layout)


# ------------------------------------------------------------------ the listener
class RemoteServer:
    def __init__(self, cfg: dict, hub, layout: Callable[[], dict], runner, store: RemoteStore,
                 dash_dir: Path | None = None, routes: Callable[[], dict] | None = None,
                 screens=None, off: Callable[[], set] | None = None):
        r = cfg["remote"]
        self.host = str(r.get("host") or "0.0.0.0")
        self.port = int(r.get("port") or 8768)
        self.names = own_names(r.get("hostnames"))
        self.hub = hub
        self.layout = layout
        self.runner = runner
        self.store = store
        self.routes = routes or dict    # GET /dash/<name> the plugins answer (scan, model): name -> fn(query)
        self.off = off or set           # GET /dash/<name> of plugins that are off
        self.screens = screens          # screens arranged in the panel (bridge/screens.py)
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
            def _send(self, code: int, body: bytes, ctype: str, extra: dict | list | None = None,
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
                for k, v in (extra.items() if isinstance(extra, dict) else extra or []):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code: int, obj: Any, extra: dict | list | None = None) -> None:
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
                if origin is None:                   # older browsers (iOS 9) may leave it out: the page's address
                    ref = urlparse(self.headers.get("Referer") or "")
                    origin = f"{ref.scheme}://{ref.netloc}" if ref.scheme and ref.netloc else None
                if origin != f"http://{self.headers.get('Host', '')}":
                    self._json(403, {"error": "refused: not from the panel page"})
                    return False
                return True

            def _cookie(self, name: str) -> str | None:
                try:
                    jar = SimpleCookie(self.headers.get("Cookie", ""))
                except CookieError:
                    return None
                return jar[name].value if name in jar else None

            def _token(self) -> str | None:
                return self._cookie(COOKIE)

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
                if name.startswith("start/"):
                    return self._starter(name[len("start/"):])
                device = self._device()
                if device is None:
                    if name in ("", "index.html", "lite.html"):
                        return self._redirect("/dash/pair.html")
                    return self._json(401, {"error": "this device is not paired"})
                if name == "whoami":
                    d = public_device(device)
                    return self._json(200, {"name": d["name"], "kind": d["kind"], "buttons": d["buttons"]})
                if name == "stream":
                    return self._stream(device)
                if name == "state":                  # for a page without EventSource
                    return self._json(200, dashmod.state_reply(remote.hub, urlparse(self.path).query))
                if name == "layout":
                    return self._json(200, remote.layout())
                route = remote.routes().get(name)
                if route is not None:                # a plugin's (the scan lookup, a ship model)
                    code, body = route(urlparse(self.path).query)
                    return self._json(code, body)
                if name in remote.off():
                    return self._json(404, {"error": f"the plugin for /dash/{name} is off"})
                return self._file(name)

            def _starter(self, system: str) -> None:
                from .starters import StarterError, starter

                try:
                    filename, body, ctype = starter(system, self.headers.get("Host", ""))
                except StarterError as err:
                    return self._json(404, {"error": str(err)})
                self._send(200, body, ctype, {"Content-Disposition": f'attachment; filename="{filename}"'})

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

                log.info("RM02 OK - the panel opened on a screen on the home network")
                try:
                    dashmod.stream(remote.hub, write, remote.hz, build=dashmod.build_id(remote.dash_dir),
                                   stop=lambda: remote.store.device_for(token) is None)
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    pass

            # -------------------------------------------------- POST
            def do_POST(self):  # noqa: N802
                if not self._guard() or not self._same_origin():
                    return
                url = urlparse(self.path)
                parts = [p for p in url.path.split("/") if p]
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    size = -1
                if not 0 <= size <= (16384 if parts == ["dash", "screens"] else 4096):
                    return self._json(413, {"error": "request too large"})
                raw = self.rfile.read(size) if size else b""
                if parts == ["dash", "pair"]:
                    return self._pair(raw)
                if parts == ["dash", "ask"]:
                    return self._ask(raw)
                if parts == ["dash", "ask", "check"]:
                    return self._ask_check()
                device = self._device()
                if device is None:
                    return self._json(401, {"error": "this device is not paired"})
                if len(parts) in (2, 3) and parts[0] == "key":
                    return self._key(device, parts[1], parts[2] if len(parts) == 3 else "tap", parse_qs(url.query))
                if parts == ["dash", "screens"]:
                    return self._screens(device, raw, size)
                self._json(404, {"error": "unknown path"})

            def _screens(self, device: dict, raw: bytes, size: int) -> None:
                # arranging the screens is for the devices that may press buttons too
                if device.get("buttons") is False:
                    return self._json(403, {"error": "this screen only shows the panel; allow buttons for it "
                                                     "in the setup window to arrange screens"})
                if remote.screens is None:
                    return self._json(404, {"error": "arranging screens is not available"})
                code, reply = dashmod.screens_reply(remote.screens, raw, size, self.headers.get("Content-Type", ""),
                                                    "a screen on the home network")   # never its name (SC01)
                self._json(code, reply)

            def _body(self, raw: bytes) -> dict | None:
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    self._json(415, {"error": "send JSON"})
                    return None
                try:
                    body = json.loads(raw or b"{}")
                    if not isinstance(body, dict):
                        raise ValueError
                except ValueError:
                    self._json(400, {"error": "invalid JSON"})
                    return None
                return body

            def _ask(self, raw: bytes) -> None:
                body = self._body(raw)
                if body is None:
                    return
                ua = self.headers.get("User-Agent", "")
                kind = device_kind(ua)
                try:
                    ask, secret = remote.store.ask(body.get("name") or guess_name(ua, kind), kind,
                                                   self.client_address[0])
                except PairError as err:
                    log.warning("RM02 FAIL - a screen on the home network could not ask to show the panel: %s", err)
                    return self._json(err.code, {"error": str(err)})
                log.info("RM02 OK - a screen on the home network asks to show the panel; answer in the setup window "
                         "(its code is not logged)")
                cookie = f"{ASK_COOKIE}={secret}; Path=/; Max-Age={ASK_TTL_S}; HttpOnly; SameSite=Lax"
                self._json(200, {"code": ask["code"], "name": ask["name"], "kind": ask["kind"],
                                 "seconds_left": ASK_TTL_S}, {"Set-Cookie": cookie})

            def _ask_check(self) -> None:
                state, token = remote.store.ask_state(self._cookie(ASK_COOKIE))
                if token is None:
                    return self._json(200, state)
                log.info("RM02 OK - a screen on the home network is paired: %s",
                         "with buttons" if state["buttons"] else "view only")
                self._json(200, state, [
                    ("Set-Cookie", f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"),
                    ("Set-Cookie", f"{ASK_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")])

            def _pair(self, raw: bytes) -> None:
                body = self._body(raw)
                if body is None:
                    return
                try:
                    device, token = remote.store.pair(body.get("pin"), body.get("name"),
                                                      device_kind(self.headers.get("User-Agent", "")))
                except PairError as err:
                    log.warning("RM02 FAIL - pairing of a screen on the home network refused: %s", err)
                    return self._json(err.code, {"error": str(err)})
                log.info("RM02 OK - a screen on the home network is paired with the pairing code")
                cookie = f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"
                self._json(200, {"name": device["name"]}, {"Set-Cookie": cookie})

            def _key(self, device: dict, name: str, mode: str, query: dict) -> None:
                if mode not in ("tap", "down", "up"):
                    return self._json(404, {"error": "use /key/<action>, /key/<action>/down or /key/<action>/up"})
                if device.get("buttons") is False:
                    return self._json(403, {"error": "this screen only shows the panel; allow buttons for it "
                                                     "in the setup window"})
                if name not in panel_actions(remote.layout()) or not remote.runner.has(name):
                    log.warning("RM03 FAIL - button %s from a screen on the home network refused: not a button on "
                                "the panel", name)
                    return self._json(403, {"error": f"'{name}' is not a button on the panel"})
                hold = None
                if "hold_ms" in query:
                    try:
                        hold = max(0, min(10_000, int(query["hold_ms"][0])))
                    except ValueError:
                        return self._json(400, {"error": "hold_ms must be a number"})
                remote.runner.trigger(name, mode=mode, hold_ms=hold, source="panel")
                log.info("RM03 OK - action %s (%s) from a screen on the home network", name,
                         mode if hold is None else f"held {hold} ms")
                self._send(200, b"ok", "text/plain; charset=utf-8")

        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET

        class Server(ThreadingHTTPServer):
            address_family = family
            daemon_threads = True

        self.server = Server((self.host, self.port), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, name="remote", daemon=True).start()
        log.info("RM02 OK - the panel for the home network listens on port %d (%s); screens pair through the "
                 "setup window", self.port, self.host)

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
