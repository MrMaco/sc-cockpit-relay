"""Setup window for SC Cockpit Relay: game channel, the bridge service, the Star Citizen
installation and the third-party software it needs.

    python -m bridge.setup              open the setup window
    python -m bridge.setup --no-window  only start it; open http://127.0.0.1:8767/ yourself
    python -m bridge.setup --report     print the checks in the terminal and stop

The window is a small web page served by this process, not by the bridge, so it also works
while the bridge service is stopped or not installed yet. It listens on 127.0.0.1 only and
accepts changes only from its own page (Host, Origin and a token per run). It stops by itself
when its window closes, or after ten minutes in which the page asked for nothing.

What it changes, and nothing else:
- config.yaml: `channel`, `paths.wine_prefix` and `remote.enabled` (only those lines; comments stay);
- cache/remote.json: pairing codes and paired tablets/phones (bridge/remote.py);
- user.cfg of a channel: the two telemetry lines (with a backup first);
- the bridge service: through systemd/install.sh and systemctl --user;
- sc-<CHANNEL>.desc: through python -m bridge.schema.
It never installs software: for anything missing it shows the command to run yourself.
"""
from __future__ import annotations

import argparse
import datetime as dt
import http.server
import importlib.metadata
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import yaml

from . import __version__, config
from .remote import RemoteStore, home_network
from .gamefiles import GameLog, build_info, build_version, telemetry_keys, user_cfg_state  # noqa: F401

APP = "sc-cockpit-relay-setup"
SERVICE = "sc-bridge"
KNOWN_CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")
CHANNEL_OK = re.compile(r"^[A-Z][A-Z0-9-]{1,23}$")
ACTIONMAPS = "USER/Client/0/Profiles/default/actionmaps.xml"
IDLE_S = 600
PAGE_FILES = {"setup.css", "setup.js", "favicon.svg", "b612-400.woff2", "b612-700.woff2",
              "b612-mono-400.woff2", "b612-mono-700.woff2"}
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".html": "text/html; charset=utf-8"}
SKIP_DIRS = {".cache", ".git", "node_modules", ".venv", "venv", "__pycache__", ".npm", ".cargo", ".rustup",
             ".mozilla", ".thunderbird", ".Trash", "snap", "proc", ".pytest_cache"}
HIDDEN_OK = {".local", ".wine", ".steam", ".var", "share", ".games"}


class SetupError(Exception):
    """A request the setup cannot do; the message is shown to the user."""


class Busy(SetupError):
    pass


# ------------------------------------------------------------------ config.yaml, line by line
def _literal(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if re.fullmatch(r"[\w./~+-]+", value) else json.dumps(value)


_LINE = re.compile(r"^(?P<head>[ \t]*[A-Za-z_][\w-]*:)(?P<sp>[ \t]*)"
                   r"(?P<val>\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^#\r\n]*?)"
                   r"(?P<comment>[ \t]+#[^\r\n]*)?[ \t]*(?P<nl>\r?\n)?$")


def _replace_value(line: str, lit: str) -> str:
    m = _LINE.match(line)
    if m is None:
        raise SetupError(f"config.yaml: cannot change this line safely: {line.strip()}")
    return f"{m['head']} {lit}{m['comment'] or ''}{m['nl'] or ''}"


def set_lines(lines: list[str], keys: tuple[str, ...], lit: str) -> list[str]:
    """Set a top-level key or a key one level down, keeping every other line as it is."""
    out = list(lines)
    if out and not out[-1].endswith("\n"):
        out[-1] += "\n"
    top = re.compile(rf"^{re.escape(keys[0])}:(\s|$)")
    if len(keys) == 1:
        for i, line in enumerate(out):
            if top.match(line):
                out[i] = _replace_value(line, lit)
                return out
        return out + [f"{keys[0]}: {lit}\n"]
    if len(keys) != 2:
        raise ValueError("only one or two levels")
    child = re.compile(rf"^([ \t]+){re.escape(keys[1])}:(\s|$)")
    for i, line in enumerate(out):
        if not top.match(line):
            continue
        indent = "  "
        j = i + 1
        while j < len(out) and (out[j].strip() == "" or out[j].lstrip().startswith("#") or out[j][:1] in " \t"):
            m = child.match(out[j])
            if m:
                out[j] = _replace_value(out[j], lit)
                return out
            if out[j].strip() and not out[j].lstrip().startswith("#") and indent == "  ":
                indent = re.match(r"^[ \t]+", out[j]).group(0)
            j += 1
        out.insert(i + 1, f"{indent}{keys[1]}: {lit}\n")
        return out
    return out + [f"{keys[0]}:\n", f"  {keys[1]}: {lit}\n"]


def edit_config(path: Path, keys: tuple[str, ...], value, example: Path | None = None) -> None:
    """Set one value in config.yaml. Only that line changes; the result is read back before it is kept."""
    if not path.exists():
        if example is not None and example.exists():
            shutil.copyfile(example, path)
        else:
            path.write_text("", encoding="utf-8")
    old = path.read_text(encoding="utf-8")
    text = "".join(set_lines(old.splitlines(keepends=True), keys, _literal(value)))
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as err:
        raise SetupError(f"config.yaml could not be changed safely: {err}") from err
    got = data
    for k in keys:
        got = got.get(k) if isinstance(got, dict) else None
    if got != value:
        raise SetupError(f"config.yaml could not be changed safely (read back {got!r}); nothing was written.")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def home_short(p: str | Path, home: Path | None = None) -> str:
    home = home or Path.home()
    s = str(p)
    h = str(home)
    return "~" + s[len(h):] if s == h or s.startswith(h + os.sep) else s


# ------------------------------------------------------------------ small readers
def parse_show(text: str) -> dict[str, str]:
    """Output of 'systemctl show' as a dict."""
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep:
            out[k.strip()] = v.strip()
    return out


def processes(proc: Path = Path("/proc")) -> list[tuple[int, list[str]]]:
    found = []
    try:
        entries = list(proc.iterdir())
    except OSError:
        return found
    for d in entries:
        if not d.name.isdigit():
            continue
        try:
            raw = (d / "cmdline").read_bytes()
        except OSError:
            continue
        if raw:
            found.append((int(d.name), [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]))
    return found


def bridge_pids(procs) -> list[int]:
    """Processes started as 'python -m bridge' (not bridge.setup or bridge.panel)."""
    pids = []
    for pid, argv in procs:
        for i, a in enumerate(argv[:-1]):
            if a == "-m" and argv[i + 1] == "bridge":
                pids.append(pid)
                break
    return pids


def game_processes(procs) -> dict:
    """Is Star Citizen or the RSI Launcher running, and from which channel folder?"""
    game, launcher, channel = False, False, None
    for _pid, argv in procs:
        line = " ".join(argv).replace("\\", "/")
        low = line.lower()
        if "starcitizen.exe" in low and "bin64" in low:
            game = True
            m = re.search(r"/([A-Za-z-]+)/Bin64/StarCitizen\.exe", line, re.IGNORECASE)
            channel = channel or (m.group(1).upper() if m else None)
        if "rsi launcher" in low:
            launcher = True
    return {"game": game, "launcher": launcher, "channel": channel}


def http_json(url: str, timeout: float = 0.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError):
        return None


def http_up(url: str, timeout: float = 0.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True          # it answered
    except OSError:
        return False


def distro(os_release: Path = Path("/etc/os-release")) -> str:
    try:
        text = os_release.read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    ids = " ".join(re.findall(r'^(?:ID|ID_LIKE)="?([^"\n]*)"?', text, re.MULTILINE)).lower().split()
    for fam in ("arch", "fedora", "debian", "ubuntu", "suse"):
        if fam in ids:
            return "debian" if fam == "ubuntu" else fam
    return ids[0] if ids else "unknown"


def joysticks(devices: Path = Path("/proc/bus/input/devices"), dev: Path = Path("/dev/input")) -> list[dict]:
    """Joysticks the kernel knows (handler jsN), and whether we may read their event device."""
    try:
        text = devices.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for block in text.split("\n\n"):
        name = re.search(r'^N: Name="(.*)"', block, re.MULTILINE)
        handlers = re.search(r"^H: Handlers=(.*)$", block, re.MULTILINE)
        if not name or not handlers:
            continue
        hs = handlers.group(1).split()
        ev = next((h for h in hs if h.startswith("event")), None)
        if not ev or not any(re.fullmatch(r"js\d+", h) for h in hs):
            continue
        if name.group(1).startswith("SC Bridge"):
            continue
        out.append({"name": name.group(1), "readable": os.access(dev / ev, os.R_OK)})
    return out


# ------------------------------------------------------------------ search for installations
def find_installs(roots: list[tuple[Path, int]], game_root: str, budget_s: float = 15.0,
                  clock: Callable[[], float] = time.monotonic) -> tuple[list[dict], bool]:
    """Wine prefixes under the given folders that hold Star Citizen. Never walks into a prefix,
    skips caches and game libraries, and stops after budget_s seconds. Returns (found, complete)."""
    found, seen = [], set()
    t0 = clock()
    stack = [(Path(r), 0, depth) for r, depth in reversed(roots)]
    while stack:
        if clock() - t0 > budget_s:
            return found, False
        d, depth, max_depth = stack.pop()
        try:
            dirs = [e for e in os.scandir(d) if e.is_dir(follow_symlinks=False)]
        except OSError:
            continue
        if any(e.name.lower() == "drive_c" for e in dirs):
            root = config.find_ci(d, game_root)
            key = str(d.resolve()) if root else None
            if root is not None and key not in seen:
                seen.add(key)
                chans = sorted(c.name.upper() for c in root.iterdir()
                               if c.is_dir() and config.find_ci(c, "Bin64/StarCitizen.exe"))
                found.append({"prefix": str(d), "root": str(root), "channels": chans})
            continue
        if depth >= max_depth:
            continue
        for e in sorted(dirs, key=lambda e: e.name, reverse=True):
            n = e.name
            if n in SKIP_DIRS or (n.startswith(".") and n not in HIDDEN_OK):
                continue
            if n.lower() == "common" and d.name.lower() == "steamapps":
                continue
            stack.append((Path(e.path), depth + 1, max_depth))
    return found, True


def search_roots(home: Path) -> list[tuple[Path, int]]:
    roots = [(home, 9)]
    user = home.name
    for base in (Path("/mnt"), Path("/media") / user, Path("/run/media") / user):
        try:
            roots += [(p, 6) for p in sorted(base.iterdir()) if p.is_dir()]
        except OSError:
            pass
    return roots


# ------------------------------------------------------------------ jobs (one at a time)
SKIP_IFACES = ("lo", "docker", "br-", "veth", "virbr", "lxc", "podman", "cni", "flannel", "vnet")


def lan_addresses(run=subprocess.run) -> list[dict]:
    """IPv4 addresses of this PC in the home network (no loopback, containers or VPN ranges)."""
    try:
        res = run(["ip", "-j", "-4", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=3)
        data = json.loads(res.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        data = []
    out = []
    for iface in data if isinstance(data, list) else []:
        name = str(iface.get("ifname") or "")
        if not name or name.startswith(SKIP_IFACES):
            continue
        for a in iface.get("addr_info") or []:
            ip = str(a.get("local") or "")
            if ip and home_network(ip) and not ip.startswith("127."):
                out.append({"iface": name, "ip": ip, "prefix": int(a.get("prefixlen") or 24)})
    if not out:                      # no 'ip' command: ask the system which address it would use
        import socket

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))          # nothing is sent; this only picks a route
                ip = s.getsockname()[0]
            if home_network(ip) and not ip.startswith("127."):
                out.append({"iface": "network", "ip": ip, "prefix": 24})
        except OSError:
            pass
    return out


def firewall(run, port: int, addrs: list[dict]) -> dict:
    """Which firewall is on, and the command that lets the home network reach the panel port."""
    def active(unit: str) -> bool:
        try:
            res = run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=3)
            return res.stdout.strip() == "active"
        except (OSError, subprocess.SubprocessError):
            return False

    import ipaddress

    nets = sorted({str(ipaddress.ip_interface(f"{a['ip']}/{a['prefix']}").network) for a in addrs}) or ["192.168.0.0/16"]
    if active("ufw"):
        return {"name": "ufw", "command": " && ".join(
            f"sudo ufw allow from {n} to any port {port} proto tcp comment 'SC Cockpit Relay panel'" for n in nets)}
    if active("firewalld"):
        return {"name": "firewalld",
                "command": f"sudo firewall-cmd --permanent --add-port={port}/tcp && sudo firewall-cmd --reload"}
    return {"name": None, "command": None}


class Jobs:
    """Runs one long task at a time (install, schema, search) and keeps its output for the page."""

    MAX_LINES = 4000

    def __init__(self, max_s: float = 900):
        self.lock = threading.Lock()
        self.job: dict | None = None
        self.seq = 0
        self.max_s = max_s

    def _new(self, title: str) -> dict:
        with self.lock:
            if self.job and self.job["running"]:
                raise Busy(f"Still busy with: {self.job['title']}")
            self.seq += 1
            self.job = {"id": self.seq, "title": title, "running": True, "rc": None,
                        "output": [], "result": None, "started": time.time(), "ended": None}
            return self.job

    def _line(self, job: dict, text: str) -> None:
        with self.lock:
            job["output"].append(text.rstrip("\n"))
            del job["output"][:-self.MAX_LINES]

    def _end(self, job: dict, rc: int, result=None) -> None:
        with self.lock:
            job.update(running=False, rc=rc, result=result, ended=time.time())

    def run(self, title: str, argv: list[str], cwd: Path, env: dict | None = None,
            after: Callable[[int], None] | None = None) -> dict:
        job = self._new(title)

        def work():
            self._line(job, "$ " + " ".join(argv))
            try:
                p = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, text=True, bufsize=1)
            except OSError as err:
                self._line(job, f"Could not start: {err}")
                self._end(job, 127)
                return
            timer = threading.Timer(self.max_s, p.kill)
            timer.start()
            for line in p.stdout:
                self._line(job, line)
            rc = p.wait()
            timer.cancel()
            if after:
                after(rc)
            self._end(job, rc)

        threading.Thread(target=work, daemon=True).start()
        return self.state()

    def call(self, title: str, fn: Callable[[Callable[[str], None]], object]) -> dict:
        job = self._new(title)

        def work():
            try:
                result = fn(lambda s: self._line(job, s))
                self._end(job, 0, result)
            except Exception as err:  # shown to the user
                self._line(job, f"Failed: {err}")
                self._end(job, 1)

        threading.Thread(target=work, daemon=True).start()
        return self.state()

    def state(self) -> dict | None:
        with self.lock:
            if not self.job:
                return None
            j = dict(self.job)
            j["output"] = list(self.job["output"])
            return j


# ------------------------------------------------------------------ the checks and actions
class Setup:
    def __init__(self, cfg_path: str | Path | None = None, project: Path = config.PROJECT_DIR,
                 run=subprocess.run, which=shutil.which, proc: Path = Path("/proc"), home: Path | None = None,
                 python: str = sys.executable):
        self.project = Path(project)
        self.cfg_path = Path(cfg_path) if cfg_path else self.project / "config.yaml"
        self.run = run
        self.which = which
        self.proc = proc
        self.home = home or Path.home()
        self.python = python
        self.jobs = Jobs()
        self._schema_cache: dict[tuple[str, int], bool] = {}
        self._logs: dict[str, GameLog] = {}
        self.distro = distro()

    # -------------------------------------------------- config
    def cfg(self) -> dict:
        return config.load(self.cfg_path)

    def path(self, rel: str) -> Path:
        return config.resolve(rel, self.project)

    def set_channel(self, channel: str) -> str:
        ch = str(channel or "").strip().upper()
        if not CHANNEL_OK.match(ch):
            raise SetupError(f"'{channel}' is not a channel name.")
        known = set(KNOWN_CHANNELS) | {c["name"] for c in self.channels(self.cfg())}
        if ch not in known:
            raise SetupError(f"No channel {ch} in the game folder.")
        edit_config(self.cfg_path, ("channel",), ch, self.project / "config.example.yaml")
        return ch

    def set_prefix(self, prefix: str) -> str:
        p = Path(os.path.expanduser(str(prefix or "").strip()))
        if not p.is_absolute() or not p.is_dir():
            raise SetupError(f"Folder not found: {prefix}")
        if config.find_ci(p, self.cfg()["paths"]["game_root"]) is None:
            raise SetupError(f"No Star Citizen in {prefix}.")
        value = home_short(p, self.home)
        edit_config(self.cfg_path, ("paths", "wine_prefix"), value, self.project / "config.example.yaml")
        return value

    # -------------------------------------------------- game
    def game_root(self, cfg: dict) -> Path | None:
        prefix = config.resolve(cfg["paths"]["wine_prefix"], self.project)
        return config.find_ci(prefix, cfg["paths"]["game_root"])

    def channels(self, cfg: dict) -> list[dict]:
        root = self.game_root(cfg)
        if root is None:
            return []
        out = []
        try:
            subs = sorted(root.iterdir())
        except OSError:
            return []
        for d in subs:
            name = d.name.upper()
            if not d.is_dir() or not CHANNEL_OK.match(name):
                continue
            exe = config.find_ci(d, "Bin64/StarCitizen.exe")
            if exe is None and name not in KNOWN_CHANNELS:
                continue
            out.append({"name": name, "dir": d, "exe": exe})
        order = {c: i for i, c in enumerate(KNOWN_CHANNELS)}
        return sorted(out, key=lambda c: (order.get(c["name"], 99), c["name"]))

    def _has_actions(self, desc: Path) -> bool | None:
        try:
            st = desc.stat()
        except OSError:
            return None
        key = (str(desc), st.st_mtime_ns)
        if key not in self._schema_cache:
            self._schema_cache[key] = b"TriggerGameAction" in desc.read_bytes()
        return self._schema_cache[key]

    def channel_info(self, cfg: dict, ch: dict) -> dict:
        name, d, exe = ch["name"], ch["dir"], ch["exe"]
        exe_mtime = exe.stat().st_mtime if exe else None

        rel = cfg["paths"].get("schema", "sc.desc")
        own = self.path(config.per_channel(rel, name))
        live = self.path(rel)
        desc = own if own.exists() else (live if name != "LIVE" and live.exists() else None)
        schema = {
            "file": own.name, "exists": own.exists(), "fallback": desc is not None and desc != own,
            "stale": bool(own.exists() and exe_mtime and exe_mtime > own.stat().st_mtime),
            "date": dt.datetime.fromtimestamp(own.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if own.exists() else None,
            "actions": self._has_actions(desc) if desc else None,
        }
        rrel = cfg["paths"].get("razer_routes", "bindings/razer_routes.yaml")
        rown = self.path(config.per_channel(rrel, name))
        routes = {"file": str(Path(rrel).parent / rown.name), "exists": rown.exists(),
                  "fallback": not rown.exists() and name != "LIVE" and self.path(rrel).exists()}
        return {
            "name": name, "dir": home_short(d, self.home), "exe": exe is not None,
            "version": build_version(d),
            "usercfg": user_cfg_state(d),
            "gamelog": self.game_log(d),
            "schema": schema, "routes": routes,
            "actionmaps": config.find_ci(d, ACTIONMAPS) is not None,
            "profile": (self.path(config.per_channel("cache/sc", name)) / "defaultProfile.xml").exists(),
        }

    def game_log(self, channel_dir: Path) -> dict:
        path = config.find_ci(channel_dir, "Game.log") or channel_dir / "Game.log"
        watcher = self._logs.setdefault(str(path), GameLog(path))
        return watcher.poll()

    def fix_user_cfg(self, channel: str) -> str:
        cfg = self.cfg()
        ch = next((c for c in self.channels(cfg) if c["name"] == str(channel).upper()), None)
        if ch is None:
            raise SetupError(f"No game folder for channel {channel}.")
        ucfg = config.find_ci(ch["dir"], "user.cfg") or ch["dir"] / "user.cfg"
        text = ucfg.read_bytes().decode("utf-8", "replace") if ucfg.exists() else ""
        nl = "\r\n" if "\r\n" in text else "\n"
        backup = None
        if ucfg.exists():
            backup = ucfg.with_name(f"{ucfg.name}.backup-{dt.datetime.now():%Y%m%d-%H%M%S}")
            shutil.copy2(ucfg, backup)
        lines = text.splitlines()
        for key in telemetry_keys(build_info(ch["dir"]).get("major")):
            hit = False
            for i, line in enumerate(lines):
                body = line.split(";", 1)[0].split("--", 1)[0]
                if "=" in body and body.split("=", 1)[0].strip().lower() == key:
                    lines[i] = f"{key} = 1"
                    hit = True
            if not hit:
                lines.append(f"{key} = 1")
        ucfg.write_bytes((nl.join(lines) + nl).encode("utf-8"))
        return f"Telemetry switched on in user.cfg of {ch['name']}." + (f" Backup: {backup.name}" if backup else "")

    # -------------------------------------------------- service
    def service(self) -> dict:
        if not self.which("systemctl"):
            return {"available": False}
        props = "LoadState,ActiveState,SubState,UnitFileState,MainPID,ActiveEnterTimestamp,MemoryCurrent,WorkingDirectory"
        try:
            res = self.run(["systemctl", "--user", "show", SERVICE, f"--property={props}"],
                           capture_output=True, text=True, timeout=5)
            p = parse_show(res.stdout)
        except (OSError, subprocess.SubprocessError):
            return {"available": False}
        installed = p.get("LoadState") == "loaded"
        mem = p.get("MemoryCurrent", "")
        workdir = p.get("WorkingDirectory") or ""
        pid = int(p.get("MainPID") or 0)
        return {
            "available": True,
            "installed": installed,
            "enabled": p.get("UnitFileState") in ("enabled", "enabled-runtime", "linked"),
            "state": p.get("ActiveState", "unknown"),
            "sub": p.get("SubState", ""),
            "pid": pid or None,
            "since": p.get("ActiveEnterTimestamp") or None,
            "memory_mb": round(int(mem) / 1048576) if mem.isdigit() else None,
            "workdir": home_short(workdir, self.home) if workdir else None,
            "this_project": (not installed) or not workdir or Path(workdir).resolve() == self.project.resolve(),
        }

    def log_lines(self, n: int = 40) -> list[str]:
        if self.which("journalctl"):
            try:
                res = self.run(["journalctl", "--user", "-u", SERVICE, "-n", str(n), "--no-pager", "-o", "short",
                                "--quiet"], capture_output=True, text=True, timeout=5)
                lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
                if lines:
                    return lines
            except (OSError, subprocess.SubprocessError):
                pass
        log = self.path(self.cfg()["log"]["file"])
        try:
            return log.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
        except OSError:
            return []

    def service_action(self, op: str) -> dict:
        install = ["bash", str(self.project / "systemd" / "install.sh")]
        cmds = {
            "install": ("Install the bridge service", install),
            "remove": ("Remove the bridge service", install + ["--off"]),
            "start": ("Start the bridge", ["systemctl", "--user", "start", SERVICE]),
            "stop": ("Stop the bridge", ["systemctl", "--user", "stop", SERVICE]),
            "restart": ("Restart the bridge", ["systemctl", "--user", "restart", SERVICE]),
        }
        if op not in cmds:
            raise SetupError(f"Unknown service action: {op}")
        title, argv = cmds[op]
        return self.jobs.run(title, argv, self.project)

    def extract_schema(self, channel: str) -> dict:
        ch = str(channel or "").upper()
        if not CHANNEL_OK.match(ch):
            raise SetupError(f"'{channel}' is not a channel name.")
        argv = [self.python, "-m", "bridge.schema", "--channel", ch, "--config", str(self.cfg_path)]
        return self.jobs.run(f"Extract the telemetry schema ({ch})", argv, self.project)

    def run_check(self) -> dict:
        return self.jobs.run("Full check", [self.python, "-m", "bridge", "--check", "--config", str(self.cfg_path)],
                             self.project)

    def search(self) -> dict:
        game_root = self.cfg()["paths"]["game_root"]

        def work(log):
            roots = search_roots(self.home)
            log("Looking in " + ", ".join(home_short(r, self.home) for r, _ in roots))
            found, complete = find_installs(roots, game_root)
            for f in found:
                log(f"Found: {home_short(f['prefix'], self.home)} ({', '.join(f['channels']) or 'no channels'})")
            if not complete:
                log("Stopped after 15 seconds; the list may not be complete.")
            if not found:
                log("No Star Citizen installation found.")
            for f in found:
                f["prefix_short"] = home_short(f["prefix"], self.home)
            return found

        return self.jobs.call("Search this PC for Star Citizen", work)

    # -------------------------------------------------- third-party software
    def _fix(self, pkg: str | None) -> str | None:
        if not pkg:
            return None
        if self.distro == "arch":
            if pkg.startswith("aur:"):
                return f"paru -S {pkg[4:]}"
            return f"sudo pacman -S --needed {pkg}"
        return None

    def software(self, cfg: dict, companion_up: bool) -> list[dict]:
        items = []
        venv_py = self.project / ".venv" / "bin" / "python"
        pip = f"{self.project}/.venv/bin/pip"

        def add(id_, name, why, need, ok, detail, fix=None, hint=None, link=None):
            items.append({"id": id_, "name": name, "why": why, "need": need, "ok": bool(ok),
                          "detail": detail, "fix": fix, "hint": hint, "link": link})

        ver = ".".join(map(str, sys.version_info[:3]))
        add("python", "Python 3.12 or newer", "runs the bridge", "required", sys.version_info >= (3, 12),
            f"Python {ver}", hint="Install a newer Python with your package manager.")
        add("venv", "Project environment (.venv)", "the service starts the bridge from it", "required",
            venv_py.exists(), home_short(venv_py, self.home) if venv_py.exists() else "not made yet",
            fix=f"python -m venv {self.project}/.venv && {pip} install -r {self.project}/requirements.txt")
        missing, have = [], []
        for mod, dist in (("grpc", "grpcio"), ("google.protobuf", "protobuf"), ("httpx", "httpx"),
                          ("yaml", "pyyaml"), ("evdev", "evdev")):
            try:
                spec = importlib.util.find_spec(mod)
            except (ImportError, ValueError):
                spec = None
            if spec is None:
                missing.append(dist)
            else:
                try:
                    have.append(f"{dist} {importlib.metadata.version(dist)}")
                except importlib.metadata.PackageNotFoundError:
                    have.append(dist)
        add("packages", "Python packages", "telemetry, Companion, virtual joystick", "required", not missing,
            ("missing: " + ", ".join(missing)) if missing else ", ".join(have),
            fix=f"{pip} install -r {self.project}/requirements.txt")
        zstd = sys.version_info >= (3, 14) or importlib.util.find_spec("zstandard") is not None
        add("zstd", "zstd support", "reads the default key profile from Data.p4k", "optional", zstd,
            "built into Python 3.14" if sys.version_info >= (3, 14) else ("zstandard installed" if zstd else "missing"),
            fix=f"{pip} install zstandard")

        exists = os.path.exists("/dev/uinput")
        writable = exists and os.access("/dev/uinput", os.W_OK)
        uinput_fix = None
        if not exists:
            uinput_fix = "sudo modprobe uinput"
        elif not writable:
            uinput_fix = ("echo 'KERNEL==\"uinput\", MODE=\"0660\", GROUP=\"input\", OPTIONS+=\"static_node=uinput\"' "
                          "| sudo tee /etc/udev/rules.d/60-uinput.rules && sudo usermod -aG input $USER")
        add("uinput", "Access to /dev/uinput", "virtual keyboard and joystick for the game", "required", writable,
            "writable" if writable else ("missing" if not exists else "not writable for you"),
            fix=uinput_fix, hint="After the group change: log out and back in." if exists and not writable else None)
        sticks = joysticks()
        unread = [s["name"] for s in sticks if not s["readable"]]
        add("sticks", "Joysticks readable", "following the mode buttons on your sticks", "recommended",
            not unread, ("no joysticks connected" if not sticks else
                         (f"cannot read: {', '.join(unread)}" if unread else
                          f"{len(sticks)} readable: " + ", ".join(s["name"] for s in sticks))),
            fix="sudo usermod -aG input $USER" if unread else None,
            hint="Log out and back in afterwards." if unread else None)

        comp = self.companion_path()
        add("companion", "Bitfocus Companion", "drives the Razer Stream Controller", "recommended",
            comp or companion_up,
            ("running" if companion_up else "installed, not running") + (f" ({home_short(comp, self.home)})" if comp else "")
            if (comp or companion_up) else "not found",
            link="https://bitfocus.io/companion",
            hint=None if (comp or companion_up) else "Not in pacman: download the Linux build from bitfocus.io.")
        browser = next((b for b in ("firefox", "chromium", "google-chrome-stable", "brave") if self.which(b)), None)
        add("browser", "Firefox or Chromium", "the cockpit panel and this window", "recommended", browser,
            browser or "none found", fix=None if browser else self._fix("firefox"))
        for id_, tools, name, why, need, pkg in (
            ("kscreen", ("kscreen-doctor",), "kscreen-doctor", "puts the panel on your second monitor", "recommended", "kscreen"),
            ("kconfig", ("kwriteconfig6", "kreadconfig6"), "kwriteconfig6", "the KWin rule that keeps focus on the game",
             "recommended", "kconfig"),
            ("dbus", ("dbus-send",), "dbus-send", "applies the KWin rule right away", "recommended", "dbus"),
            ("systemd", ("systemctl", "journalctl"), "systemd user services", "starts the bridge at login", "required", None),
            ("wpctl", ("wpctl",), "wpctl (WirePlumber)", "volume buttons", "optional", "wireplumber"),
            ("git", ("git",), "git", "updating and sharing the project", "optional", "git"),
            ("lug", ("lug-helper",), "LUG helper", "installs and manages Star Citizen on Linux", "optional", "aur:lug-helper"),
            ("evtest", ("evtest",), "evtest", "checking the virtual joystick when something is wrong", "optional", "evtest"),
        ):
            paths = [self.which(t) for t in tools]
            ok = all(paths)
            add(id_, name, why, need, ok, "found" if ok else "missing: " + ", ".join(t for t, p in zip(tools, paths) if not p),
                fix=None if ok else self._fix(pkg),
                hint=None if ok or self._fix(pkg) else f"Install {(pkg or name).removeprefix('aur:')} with your package manager.")
        return items

    def companion_path(self) -> str | None:
        for cand in (os.environ.get("COMPANION"), str(self.home / "apps/companion/companion-launcher"),
                     self.which("companion-launcher"), self.which("companion"), "/opt/companion/companion-launcher"):
            if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
        return None

    # -------------------------------------------------- cockpit panel window (bridge/panel.py)
    def panel_state(self) -> dict:
        from . import panel

        return {"running": panel.running()}

    def panel_action(self, op: str) -> dict:
        flag = {"open": "--show", "show": "--show", "hide": "--hide", "close": "--stop"}.get(op)
        if flag is None:
            raise SetupError("Unknown panel action.")
        try:
            res = self.run([sys.executable, "-m", "bridge.panel", flag], cwd=str(self.project),
                           capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError) as err:
            raise SetupError(f"The panel did not start: {err}") from err
        text = ((res.stdout or "") + (res.stderr or "")).strip().splitlines()
        if res.returncode != 0:
            raise SetupError(text[-1] if text else f"bridge.panel stopped with code {res.returncode}")
        return {"message": text[-1] if text else "Done."}

    # -------------------------------------------------- black box (bridge/blackbox.py)
    def blackbox_files(self) -> list[dict]:
        folder = self.path("logs/blackbox")
        try:
            files = sorted(folder.glob("*.jsonl.gz"), key=lambda p: p.stat().st_mtime, reverse=True)[:6]
        except OSError:
            return []
        return [{"name": p.name, "kb": max(1, p.stat().st_size // 1024)} for p in files]

    def blackbox_save(self) -> dict:
        port = self.cfg()["api"]["port"]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/blackbox", data=b"", method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                saved = (json.loads(r.read().decode("utf-8")) or {}).get("saved")
        except urllib.error.HTTPError as err:
            raise SetupError("The bridge keeps no black box right now (demo or replay).") from err
        except OSError as err:
            raise SetupError("The bridge is not running, so there is nothing to save.") from err
        if not saved:
            raise SetupError("The black box is empty: no telemetry came in during the last minute.")
        return {"message": f"Saved: logs/blackbox/{saved}"}

    # -------------------------------------------------- tablet and phone (bridge/remote.py)
    def remote_store(self) -> RemoteStore:
        return RemoteStore(self.path("cache/remote.json"))

    def set_remote(self, on: bool) -> dict:
        on = bool(on)
        edit_config(self.cfg_path, ("remote", "enabled"), on, self.project / "config.example.yaml")
        word = "on" if on else "off"
        svc = self.service()
        if svc.get("installed") and svc.get("state") in ("active", "activating"):
            return {"message": f"Home network {word}. The bridge restarts to apply it.",
                    "job": self.service_action("restart")}
        return {"message": f"Home network {word}. Start or restart the bridge to apply it."}

    def remote_pair(self) -> dict:
        cfg = self.cfg()
        if not cfg["remote"]["enabled"]:
            raise SetupError("Switch the home network on first.")
        return {"pin": self.remote_store().start_pairing(), "seconds": 300}

    def remote(self, cfg: dict, bridge: dict | None) -> dict:
        r = cfg["remote"]
        port = int(r["port"])
        addrs = lan_addresses(self.run)
        store = self.remote_store()
        listening = bool(isinstance(bridge, dict) and (bridge.get("remote") or {}).get("listening"))
        return {
            "enabled": bool(r["enabled"]), "port": port, "listening": listening,
            "addresses": [{**a, "url": f"http://{a['ip']}:{port}"} for a in addrs],
            "firewall": firewall(self.run, port, addrs) if r["enabled"] else {"name": None, "command": None},
            "devices": store.devices(), "pairing": store.pairing(),
        }

    # -------------------------------------------------- everything for the page
    def status(self) -> dict:
        cfg = self.cfg()
        procs = processes(self.proc)
        prefix = config.resolve(cfg["paths"]["wine_prefix"], self.project)
        root = self.game_root(cfg)
        chans = [self.channel_info(cfg, c) for c in self.channels(cfg)]
        svc = self.service()
        bridge = http_json(f"http://127.0.0.1:{cfg['api']['port']}/status")
        c = cfg["companion"]
        companion_up = http_up(f"http://{c['host']}:{c['port']}/")
        pids = bridge_pids(procs)
        manual = [p for p in pids if p != (svc.get("pid") or -1)]
        return {
            "app": APP, "version": __version__, "project": home_short(self.project, self.home),
            "config": {"file": home_short(self.cfg_path, self.home), "exists": self.cfg_path.exists(),
                       "channel": cfg["channel"]},
            "game": {"prefix": home_short(prefix, self.home), "prefix_exists": prefix.is_dir(),
                     "root": home_short(root, self.home) if root else None, "channels": chans,
                     **game_processes(procs)},
            "service": {**svc, "manual_pids": manual},
            "bridge": ({"up": True, "version": bridge.get("version"), "channel": bridge.get("channel"),
                        "connected": bridge.get("connected"), "frames": bridge.get("frames"),
                        "game_actions": (bridge.get("game_actions") or {}).get("count")}
                       if isinstance(bridge, dict) else {"up": False}),
            "companion": {"up": companion_up, "address": f"{c['host']}:{c['port']}"},
            "remote": self.remote(cfg, bridge),
            "blackbox": self.blackbox_files(),
            "panel": self.panel_state(),
            "software": self.software(cfg, companion_up),
            "distro": self.distro,
            "job": self.jobs.state(),
        }


# ------------------------------------------------------------------ the web server
def code_id(project: Path) -> str:
    """Changes when the code of the bridge changes; a setup that runs older code says so on its page."""
    parts = []
    for f in sorted((project / "bridge").glob("*.py")):
        try:
            parts.append(f"{f.name}:{f.stat().st_mtime_ns}")
        except OSError:
            pass
    return ";".join(parts)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, setup: Setup, port: int, page_dir: Path):
        super().__init__(("127.0.0.1", port), Handler)
        self.setup = setup
        self.page_dir = page_dir
        self.token = secrets.token_urlsafe(24)
        p = self.server_address[1]
        self.hosts = {f"127.0.0.1:{p}", f"localhost:{p}"}
        self.last = time.monotonic()
        self.code = code_id(setup.project)


class Handler(http.server.BaseHTTPRequestHandler):
    server: Server
    server_version = "sc-setup"
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        if self.headers.get("Host", "") in self.server.hosts:
            return True
        self._json(403, {"error": "refused: wrong host"})
        return False

    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            return
        self.server.last = time.monotonic()
        path = urlsplit(self.path).path
        setup = self.server.setup
        if path == "/api/ping":
            return self._json(200, {"app": APP})
        if path == "/api/status":
            return self._json(200, {**setup.status(), "outdated": code_id(setup.project) != self.server.code})
        if path == "/api/job":
            return self._json(200, {"job": setup.jobs.state()})
        if path == "/api/log":
            return self._json(200, {"lines": setup.log_lines()})
        if path in ("/", "/setup.html"):
            html = (self.server.page_dir / "setup.html").read_text(encoding="utf-8")
            html = html.replace("__SETUP_TOKEN__", self.server.token)
            return self._send(200, html.encode("utf-8"), TYPES[".html"])
        name = path.lstrip("/")
        f = self.server.page_dir / name
        if name in PAGE_FILES and f.is_file():
            return self._send(200, f.read_bytes(), TYPES[f.suffix], cache=True)
        self._json(404, {"error": "unknown path"})

    def do_POST(self):  # noqa: N802
        if not self._host_ok():
            return
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            return self._json(403, {"error": "refused: other origin"})
        if not secrets.compare_digest(self.headers.get("X-Setup-Token", ""), self.server.token):
            return self._json(403, {"error": "refused: no token"})
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._json(415, {"error": "send JSON"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= 65536:
            return self._json(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json(400, {"error": "invalid JSON"})
        self.server.last = time.monotonic()
        setup = self.server.setup
        path = urlsplit(self.path).path
        try:
            if path == "/api/channel":
                ch = setup.set_channel(body.get("channel"))
                return self._json(200, {"message": f"Channel set to {ch}.", "channel": ch})
            if path == "/api/prefix":
                p = setup.set_prefix(body.get("prefix"))
                return self._json(200, {"message": f"Game installation set to {p}."})
            if path == "/api/usercfg":
                return self._json(200, {"message": setup.fix_user_cfg(body.get("channel"))})
            if path.startswith("/api/service/"):
                return self._json(200, {"job": setup.service_action(path.rsplit("/", 1)[1])})
            if path == "/api/schema":
                return self._json(200, {"job": setup.extract_schema(body.get("channel"))})
            if path == "/api/check":
                return self._json(200, {"job": setup.run_check()})
            if path == "/api/search":
                return self._json(200, {"job": setup.search()})
            if path == "/api/panel":
                return self._json(200, setup.panel_action(str(body.get("op") or "")))
            if path == "/api/blackbox":
                return self._json(200, setup.blackbox_save())
            if path == "/api/remote/enable":
                return self._json(200, setup.set_remote(body.get("on") is True))
            if path == "/api/remote/pair":
                return self._json(200, setup.remote_pair())
            if path == "/api/remote/cancel":
                setup.remote_store().cancel_pairing()
                return self._json(200, {"message": "Pairing code cancelled."})
            if path == "/api/remote/remove":
                if not setup.remote_store().remove(str(body.get("id") or "")):
                    raise SetupError("That device is not paired.")
                return self._json(200, {"message": "Device removed. It needs a new code to come back."})
        except Busy as err:
            return self._json(409, {"error": str(err)})
        except SetupError as err:
            return self._json(400, {"error": str(err)})
        self._json(404, {"error": "unknown path"})


# ------------------------------------------------------------------ window
def window_command(url: str, profile: Path, which=shutil.which) -> list[str] | None:
    """An app window (Chromium family) or a window of its own (Firefox with its own profile)."""
    for name in ("chromium", "google-chrome-stable", "google-chrome", "brave"):
        exe = which(name)
        if exe:
            return [exe, f"--user-data-dir={profile}", f"--app={url}", "--class=sc-setup",
                    "--no-first-run", "--no-default-browser-check", "--window-size=1240,900"]
    ff = which("firefox")
    if ff:
        return [ff, "--new-instance", "--no-remote", "--profile", str(profile),
                "--class", "sc-setup", "--name", "sc-setup", url]
    xdg = which("xdg-open")
    return [xdg, url] if xdg else None


def open_window(url: str, project: Path) -> subprocess.Popen | None:
    from .panel import PREFS

    profile = config.resolve("cache/setup-browser", project)
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "user.js").write_text(PREFS.replace("SC Cockpit Relay panel", "SC Cockpit Relay setup"), encoding="utf-8")
    cmd = window_command(url, profile)
    if cmd is None:
        print(f"No browser found. Open {url} yourself.")
        return None
    try:
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as err:
        print(f"Could not open a window ({err}). Open {url} yourself.")
        return None


# ------------------------------------------------------------------ terminal report
def report(st: dict) -> str:
    out = [f"SC Cockpit Relay {st['version']} setup report", f"project: {st['project']}",
           f"config:  {st['config']['file']}" + ("" if st["config"]["exists"] else " (not made yet)"),
           f"channel: {st['config']['channel']}", ""]
    g = st["game"]
    out.append("Star Citizen")
    out.append(f"  prefix {g['prefix']}" + ("" if g["prefix_exists"] else "  (NOT FOUND)"))
    out.append(f"  game   {g['root'] or 'not found'}")
    for c in g["channels"]:
        bits = [c["version"] or "version unknown",
                "telemetry on" if c["usercfg"]["ok"] else "telemetry OFF in user.cfg",
                ("schema " + ("outdated" if c["schema"]["stale"] else "ok")) if c["schema"]["exists"]
                else ("schema from LIVE" if c["schema"]["fallback"] else "no schema"),
                "actions through the game" if c["schema"]["actions"] else "keys only",
                {"running": "telemetry service started last time", "off": "telemetry service NOT started by this build",
                 "starting": "game starting", "none": "no Game.log yet"}[c["gamelog"]["state"]]]
        out.append(f"  {c['name']:6} " + "; ".join(bits))
    out.append("  running: " + ("game" + (f" ({g['channel']})" if g["channel"] else "") if g["game"] else
                                ("RSI Launcher" if g["launcher"] else "no")))
    s = st["service"]
    out += ["", "Bridge service"]
    if not s.get("available"):
        out.append("  systemd --user is not available")
    elif not s["installed"]:
        out.append("  not installed")
    else:
        out.append(f"  {s['state']} ({s['sub']}), " + ("starts at login" if s["enabled"] else "not at login"))
        if not s["this_project"]:
            out.append(f"  runs another copy: {s['workdir']}")
    if s.get("manual_pids"):
        out.append(f"  started by hand: PID {', '.join(map(str, s['manual_pids']))}")
    b = st["bridge"]
    out.append("  bridge answers: " + (f"yes, channel {b['channel']}, game {'connected' if b['connected'] else 'not connected'}"
                                       if b["up"] else "no"))
    out += ["", "Software"]
    for it in st["software"]:
        mark = "OK  " if it["ok"] else ("MISS" if it["need"] == "required" else "--  ")
        out.append(f"  {mark} {it['name']:28} {it['detail']}")
        if not it["ok"] and it["fix"]:
            out.append(f"       fix: {it['fix']}")
        elif not it["ok"] and it["hint"]:
            out.append(f"       {it['hint']}")
    return "\n".join(out)


# ------------------------------------------------------------------ main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bridge.setup", description="SC Cockpit Relay setup window")
    ap.add_argument("--config", help="other config file")
    ap.add_argument("--port", type=int, help="port (default setup.port from config.yaml, 8767)")
    ap.add_argument("--no-window", action="store_true", help="do not open a window")
    ap.add_argument("--report", action="store_true", help="print the checks and stop")
    args = ap.parse_args(argv)

    setup = Setup(cfg_path=args.config)
    if args.report:
        print(report(setup.status()))
        return 0
    port = args.port or int(setup.cfg().get("setup", {}).get("port", 8767))
    url = f"http://127.0.0.1:{port}/"
    try:
        server = Server(setup, port, config.PROJECT_DIR / "dash")
    except OSError:
        if (http_json(url + "api/ping") or {}).get("app") == APP:
            print(f"The setup is already open on {url}")
            if not args.no_window:
                open_window(url, setup.project)
            return 0
        print(f"Port {port} is in use by another program. Choose another with --port or setup.port in config.yaml.",
              file=sys.stderr)
        return 2
    threading.Thread(target=server.serve_forever, daemon=True).start()
    say(f"Setup on {url}  (Ctrl+C stops)")
    # Closing the terminal it was started from must not leave a window without its server behind.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    win = None if args.no_window else open_window(url, setup.project)
    started = time.monotonic()
    try:
        while True:
            time.sleep(1)
            if win is not None and win.poll() is not None:
                if time.monotonic() - started < 5:
                    win = None           # handed over to a browser that was already open
                else:
                    break                # the window was closed
            if time.monotonic() - server.last > IDLE_S:
                say("No activity for ten minutes: stopping.")
                break
    except KeyboardInterrupt:
        pass
    server.shutdown()
    close_window(win)
    return 0


def say(text: str) -> None:
    try:
        print(text, flush=True)
    except OSError:               # the terminal is gone
        pass


def close_window(win: subprocess.Popen | None) -> None:
    """The window belongs to this setup: when the setup stops, the window goes too."""
    if win is None or win.poll() is not None:
        return
    try:
        os.killpg(win.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


if __name__ == "__main__":
    sys.exit(main())
