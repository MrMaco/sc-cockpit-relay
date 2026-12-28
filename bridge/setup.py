"""Setup window for SC Cockpit Relay: game channel, the bridge service, the Star Citizen
installation and the third-party software it needs.

    python -m bridge.setup              open the setup window
    python -m bridge.setup --no-window  only start it; open http://127.0.0.1:8767/ yourself
    python -m bridge.setup --report     print the checks in the terminal and stop
    python -m bridge.setup --page keybinds   open the keybinds window (bindings, backups, compare)
    python -m bridge.setup --page missions   a page of a plugin (here the plugin missions: what missions pay,
                                             your blueprints); only while that plugin is on

The window is a small web page served by this process, not by the bridge, so it also works
while the bridge service is stopped or not installed yet. It listens on 127.0.0.1 only and
accepts changes only from its own page (Host, Origin and a token per run). It stops by itself
when its window closes, or after ten minutes in which the page asked for nothing.

What it changes, and nothing else:
- config.yaml: `channel`, `paths.wine_prefix`, the plugin switches and the panel windows' settings (only
  those lines; comments stay). In a file in the new layout at the new place (`plugins.<name>.enabled`),
  in an older one where the setting already was (bridge/config.py: place_in_file);
- cache/remote.json: pairing codes, screens that ask, paired devices (bridge/plugins/links/remote/);
- what the pages of plugins write through their own code (Plugin.page_api), only while the plugin is on:
  the plugin missions cache/blueprints.json, the blueprints Game.log says you got and your ticks;
- user.cfg of a channel: the two telemetry lines (with a backup first);
- the bridge service: through systemd/install.sh and systemctl --user;
- sc-<CHANNEL>.desc: through python -m bridge.schema;
- from the keybinds window, and only with the game closed and a backup first: actionmaps.xml of a channel
  (restore a backup, copy to another channel, change single bindings) and backups/keybinds/ (bridge/keybinds.py).
It never installs software: for anything missing it shows the command to run yourself.
"""
from __future__ import annotations

import argparse
import datetime as dt
import http.server
import importlib.metadata
import importlib.util
import json
import logging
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
from urllib.parse import parse_qs, urlsplit

import yaml

from . import __version__, config, devices, keybinds, system
from .system import home_network
from .gamefiles import GameLog, build_info, build_version, explain, extra_keys, telemetry_keys, user_cfg_state  # noqa: F401

APP = "sc-cockpit-relay-setup"
SERVICE = "sc-bridge"
SERVICE_TITLES = {"install": "Install the bridge service", "remove": "Remove the bridge service",
                  "start": "Start the bridge", "stop": "Stop the bridge", "restart": "Restart the bridge"}
KNOWN_CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")
CHANNEL_OK = re.compile(r"^[A-Z][A-Z0-9-]{1,23}$")
ACTIONMAPS = "USER/Client/0/Profiles/default/actionmaps.xml"
IDLE_S = 600
IMPORT_PATH = re.compile(r"^/api/[a-z][a-z0-9_-]*/import$")   # a file imported on a plugin's page
IMPORT_LIMIT = 4 << 20                                       # a hangar export of a large fleet
# A short line with a code that says where it comes from, OK or FAIL, and what happened (docs/log-codes.md):
# "LN01 OK - loaner list fetched: 312 ships". These and warnings go into logs/setup.log, nothing else.
LOG_CODE = re.compile(r"^[A-Z]{2}\d{2} (OK|FAIL) - ")
SETUP_LOG = "setup.log"
PAGE_FILES = {"setup.css", "setup.js", "first.js", "favicon.svg", "b612-400.woff2", "b612-700.woff2",
              "b612-mono-400.woff2", "b612-mono-700.woff2", "keybinds.css", "keybinds.js", "i18n.js", "gamedata.js",
              "lang-en.json", "lang-nl.json", "lang-de.json", "lang-fr.json"}
PAGES = {"/": "setup.html", "/setup.html": "setup.html", "/keybinds": "keybinds.html", "/keybinds.html": "keybinds.html",
         "/first": "first.html", "/first.html": "first.html"}
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".html": "text/html; charset=utf-8",
         ".json": "application/json; charset=utf-8"}
SKIP_DIRS = {".cache", ".git", "node_modules", ".venv", "venv", "__pycache__", ".npm", ".cargo", ".rustup",
             ".mozilla", ".thunderbird", ".Trash", "snap", "proc", ".pytest_cache"}
HIDDEN_OK = {".local", ".wine", ".steam", ".var", "share", ".games"}


class SetupError(Exception):
    """A request the setup cannot do; the message is shown to the user."""


def reads_game(cls) -> bool:
    """Whether a plugin has its own part of Read the game files (Plugin.game_data): its card and pages offer it."""
    from .plugins import Plugin

    own = getattr(cls.game_data, "__func__", None)
    return own is not None and own is not Plugin.game_data.__func__


class Busy(SetupError):
    pass


# ------------------------------------------------------------------ config.yaml, line by line
_YAML_WORDS = {"y", "n", "yes", "no", "on", "off", "true", "false", "null", "~"}


def _literal(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_literal(str(v)) for v in value) + "]"
    plain = re.fullmatch(r"[\w./~+-]+", value) and value.lower() not in _YAML_WORDS
    if plain:
        try:
            plain = yaml.safe_load(value) == value             # "100" stays text, not the number 100
        except yaml.YAMLError:
            plain = False
    return value if plain else json.dumps(value)          # "off" stays the word, not false


_LINE = re.compile(r"^(?P<head>[ \t]*[A-Za-z_][\w-]*:)(?P<sp>[ \t]*)"
                   r"(?P<val>\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^#\r\n]*?)"
                   r"(?P<comment>[ \t]+#[^\r\n]*)?[ \t]*(?P<nl>\r?\n)?$")


def _replace_value(line: str, lit: str) -> str:
    m = _LINE.match(line)
    if m is None:
        raise SetupError(f"config.yaml: cannot change this line safely: {line.strip()}")
    comment = m["comment"] or ""
    if comment:                                  # the comment keeps its column, if the new value leaves room
        column = m.start("comment") + len(comment) - len(comment.lstrip(" \t"))
        start = len(m["head"]) + 1 + len(lit)
        comment = " " * max(2, column - start) + comment.lstrip(" \t")
    return f"{m['head']} {lit}{comment}{m['nl'] or ''}"


def _indent(line: str) -> str:
    return re.match(r"^[ \t]*", line).group(0)


def _quiet(line: str) -> bool:
    return not line.strip() or line.lstrip().startswith("#")


def _end_of_section(lines: list[str], key: str) -> int:
    """Where a new top-level section goes: a core section before the "# --- Advanced" heading of the new
    layout (bridge/config.py: file_text), so it lands among the core; anything else at the end."""
    from .config import CORE

    if key in CORE:
        for i, line in enumerate(lines):
            if line.startswith("# --- Advanced") or line.startswith("# --- Plugins") or line.startswith("advanced:") \
                    or line.startswith("plugins:"):
                while i > 0 and not lines[i - 1].strip():
                    i -= 1                      # before the blank line above the heading
                return i
    return len(lines)


def set_lines(lines: list[str], keys: tuple[str, ...], lit: str) -> list[str]:
    """Set a key at any depth (plugins.companion.port), keeping every other line as it is. A key that is
    missing is added at the end of its block; a block written on one line ({...}) is not changed."""
    out = list(lines)
    if out and not out[-1].endswith("\n"):
        out[-1] += "\n"
    lo, hi, parent = 0, len(out), None          # the block to look in, and the line that holds it
    for depth, key in enumerate(keys):
        last = depth == len(keys) - 1
        want = None if depth else ""             # the indent of this block's keys: the first one says it
        found = None
        for i in range(lo, hi):
            line = out[i]
            if _quiet(line):
                continue
            ind = _indent(line)
            if want is None:
                want = ind
            if ind == want:
                if re.match(rf"{re.escape(key)}:(\s|$)", line[len(ind):]):
                    found = i
                    break
        if found is None:
            if parent is not None:
                m = _LINE.match(out[parent])
                if m and m["val"].strip():
                    raise SetupError(f"config.yaml: cannot change this line safely: {out[parent].strip()}")
            pad = want if want is not None else (_indent(out[parent]) + "  " if parent is not None else "")
            new = [f"{pad}{'  ' * d}{k}:" + (f" {lit}\n" if depth + d == len(keys) - 1 else "\n")
                   for d, k in enumerate(keys[depth:])]
            at = lo if depth else _end_of_section(out, keys[0])     # right under the line that holds the block
            out[at:at] = new
            return out
        if last:
            out[found] = _replace_value(out[found], lit)
            return out
        own = len(_indent(out[found]))
        j = found + 1
        while j < len(out) and (_quiet(out[j]) or len(_indent(out[j])) > own):
            j += 1
        lo, hi, parent = found + 1, j, found
    return out


CONFIG_BACKUPS = "backups/config"           # next to config.yaml; the layout migration (config.py) puts its own here too
KEEP_CONFIG_BACKUPS = 50                     # the newest of the setup window's own (config-<time>-setup.yaml)
cflog = logging.getLogger("bridge.setup.config")


def _hidden(keys: tuple) -> bool:
    """A setting whose value never goes into a log: a secret of a plugin of your own, your org, who you are."""
    from . import settings

    cls = settings._owner(tuple(keys)) if len(keys) == 2 else None
    return bool(cls and keys[1] in cls.secrets) or keys[0] in ("identity", "org")


def _shown(keys: tuple, value) -> str:
    """A value for CF01: as it is, a folder with ~ for your home, nothing at all for _hidden."""
    if _hidden(keys):
        return "(value not logged)"
    if isinstance(value, str) and value:
        return home_short(value)
    return "(not set)" if value is None else json.dumps(value, ensure_ascii=False)


def backup_config(path: Path) -> str:
    """config.yaml as it is now, to backups/config/config-<time>-setup.yaml; keeps the newest
    KEEP_CONFIG_BACKUPS of those (other backups there stay). Returns the backup's place ("" for no file)."""
    if not path.exists():
        return ""
    folder = path.parent / CONFIG_BACKUPS
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = folder / f"config-{stamp}-setup.yaml"
    n = 1
    while dest.exists():                                       # two in one second
        n += 1
        dest = folder / f"config-{stamp}-{n}-setup.yaml"
    shutil.copyfile(path, dest)          # its own time (not config.yaml's), so the newest backups are the ones kept
    for old in sorted(folder.glob("config-*-setup.yaml"), key=lambda f: f.stat().st_mtime)[:-KEEP_CONFIG_BACKUPS]:
        old.unlink(missing_ok=True)
    return f"{CONFIG_BACKUPS}/{dest.name}"


def edit_config(path: Path, keys: tuple[str, ...], value, example: Path | None = None) -> None:
    """Set one value in config.yaml. Only that line changes; the result is read back before it is kept, and
    the file as it was is copied to backups/config/ first (backup_config). CF01 in logs/setup.log, also
    when it fails (docs/log-codes.md)."""
    inside = tuple(keys)
    place = ".".join(inside)
    new_file = not path.exists()
    try:
        if new_file:
            if example is not None and example.exists():
                shutil.copyfile(example, path)
            else:
                path.write_text("", encoding="utf-8")
        old = path.read_text(encoding="utf-8")
        try:
            tree = yaml.safe_load(old) or {}
            keys = config.place_in_file(inside, tree)                  # the new layout, or where it was
        except yaml.YAMLError as err:
            raise SetupError(f"config.yaml could not be read: {err}") from err
        place = ".".join(keys)
        was = tree
        for k in keys:
            was = was.get(k) if isinstance(was, dict) else None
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
        try:
            bk = "" if new_file else backup_config(path)
        except OSError as err:
            raise SetupError(f"config.yaml was not changed: no backup could be made ({err}).") from err
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except (SetupError, OSError) as err:
        cflog.warning("CF01 FAIL - config.yaml: %s: %s", place, err)
        raise
    cflog.info("CF01 OK - config.yaml: %s: %s -> %s; backup: %s", place, _shown(inside, was), _shown(inside, value),
               bk or "none (a new file)")


def home_short(p: str | Path, home: Path | None = None) -> str:
    home = home or Path.home()
    s = str(p)
    h = str(home)
    return "~" + s[len(h):] if s == h or s.startswith(h + os.sep) else s


# The other actions of the setup window (docs/log-codes.md): UC01 user.cfg, RM01 the panel on other screens,
# PN01 the panel windows, BB01 the black box, TR01 a plugin's own button. JB01 (the tasks) is in Jobs.
actlog = logging.getLogger("bridge.setup.actions")
PLAYER_TAG = re.compile(r"Player\[[^\]]*\]")
PANEL_FLAGS = {"open": ["--show"], "show": ["--show"], "hide": ["--hide"], "close": ["--stop"], "reopen": []}


def log_text(text, home: Path | None = None, most: int = 200) -> str:
    """A text for a log line: one line, your home as ~, no player name (Player[...]), at most `most` characters."""
    s = " ".join(str(text).split())
    h = str(home or Path.home())
    if len(h) > 1:
        s = s.replace(h, "~")
    s = PLAYER_TAG.sub("Player[...]", s)
    return s if len(s) <= most else s[:most - 3] + "..."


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
    """All processes with their command line (bridge/system.py: /proc on Linux, psutil on Windows)."""
    return system.processes(proc)


def bridge_pids(procs) -> list[int]:
    """Processes started as 'python -m bridge' (not bridge.setup or bridge.panel)."""
    pids = []
    for pid, argv in procs:
        for i, a in enumerate(argv[:-1]):
            if a == "-m" and argv[i + 1] == "bridge":
                pids.append(pid)
                break
    return pids


KB_OPS = {"snapshot": ("KB01", "backup made"), "note": ("KB01", "note saved"), "delete": ("KB01", "backup deleted"),
          "restore": ("KB02", "backup put back"), "copy": ("KB02", "bindings copied"),
          "apply": ("KB02", "bindings changed")}
kblog = logging.getLogger("bridge.setup.keybinds")
DEVICE_WORDS = {"kb": "keyboard", "mo": "mouse", "js": "sticks", "gp": "gamepad"}


def kb_changes_text(changes: list, sticks_ok: bool, saved) -> str:
    """For KB02: how many bindings per kind of device, whether the sticks were confirmed, the first actions."""
    from collections import Counter

    kinds = Counter(DEVICE_WORDS.get(str(c.get("device") or "")[:2], "other") for c in changes if isinstance(c, dict))
    acts = [str(c.get("action") or "") for c in changes if isinstance(c, dict)]
    shown = ", ".join(acts[:5]) + (f" and {len(acts) - 5} more" if len(acts) > 5 else "")
    return (f"{len(changes)} ({', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))})"
            f"{'; sticks confirmed' if kinds.get('sticks') and sticks_ok else ''}: {shown}; first a backup: {saved}")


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


def now_from(values: dict) -> dict:
    """What you are doing, from the bridge's last values: the overview's "Now"."""
    ship = values.get("sc_ship_label") or values.get("sc_ship_name") or ""
    if values.get("sc_on_foot"):
        doing = "on foot"
    elif values.get("sc_seated"):
        doing = " · ".join(p for p in (values.get("sc_master_mode") or "", "landed" if values.get("sc_landed") else "",
                                        values.get("sc_seat_name") or "") if p)
    else:
        doing = ""
    return {"ship": ship if values.get("sc_seated") else "", "doing": doing,
            "location": values.get("sc_location") or ""}


# the part of the setup window each "where" of attention() is (dash/setup.html)
GOTO = {"Core › Game and channel": "coreGame", "Core › Your setup": "coreSetup", "Core › Telemetry": "coreTelemetry",
        "Core › Bridge service": "coreService", "Plugins › Bitfocus Companion": "plugin-companion",
        "Plugins › Ship models": "plugin-models", "Tools": "tools"}


def attention(st: dict, cfg: dict) -> list[dict]:
    """What needs you, most urgent first: each with a level (warning, caution, info), a title, a line, the
    part of the window it is about and what to do (a POST of this window, or a command to copy)."""
    out: list[dict] = []

    def add(level, title, text, where, action=None):
        actions = action if isinstance(action, list) else [action] if action else []
        out.append({"level": level, "title": title, "text": text, "where": where,
                    "action": actions[0] if actions else None, "actions": actions, "goto": GOTO.get(where, "")})

    channel = st["config"]["channel"]
    ch = next((c for c in st["game"]["channels"] if c["name"] == channel), None)
    plugins_on = {p["id"] for p in st.get("plugins", []) if p.get("on")}
    if ch is None:
        add("warning", f"No game folder for {channel}", "Choose where Star Citizen is installed.",
            "Core › Game and channel", {"label": "Search this PC", "post": "/api/search", "body": {}})
    else:
        pp = ch.get("passphrase")
        if pp and pp.get("option_off"):
            add("warning", "Game Telemetry is off in the game", "Switch it on in the game's options; until then "
                "the game sends nothing.", "Core › Telemetry")
        elif pp and not pp.get("source"):
            add("warning", "No telemetry passphrase found", "Star Citizen 5.0 asks for one. With Game Telemetry "
                "on, the game makes one and the bridge reads it from the game's profile.", "Core › Telemetry")
        if ch.get("usercfg") and not ch["usercfg"].get("ok"):
            add("caution", "The telemetry lines are missing in user.cfg",
                "Missing: " + ", ".join(ch["usercfg"].get("missing") or []) + ". A copy of user.cfg comes first.",
                "Core › Telemetry", {"label": "Switch on", "post": "/api/usercfg", "body": {"channel": channel}})
        sc = ch.get("schema") or {}
        if not sc.get("exists"):
            add("warning", f"No telemetry schema for {channel}", "Without it the bridge cannot read the game.",
                "Core › Telemetry", {"label": "Make the schema", "post": "/api/schema", "body": {"channel": channel}})
        elif sc.get("stale"):
            add("caution", "The schema is older than the game", "The game was updated after the schema was made; "
                "new fields stay empty until you make it again.", "Core › Telemetry",
                {"label": "Make the schema", "post": "/api/schema", "body": {"channel": channel}})
        gd = ch.get("gamedata") or {}
        if "models" in plugins_on and (not gd.get("exists") or gd.get("stale")):
            add("caution", "The ship models are from before the last patch" if gd.get("exists")
                else "The game files were not read yet",
                "The ship models and their poses, the texts and the default bindings come from the game files.",
                "Plugins › Ship models", {"label": "Read the game files", "post": "/api/gamedata",
                                          "body": {"channel": channel}})
        bridge = st.get("bridge") or {}
        if st["game"].get("game") and bridge.get("up") and not bridge.get("connected"):
            why = explain(ch.get("gamelog") or {"state": "none", "closed": False}, channel) if ch.get("gamelog") else None
            add("caution", "The game runs, but no telemetry comes",
                why or "Data comes once your character has spawned; until then this is normal.", "Core › Telemetry")
    ds = st.get("devices") or {}
    if ds.get("known") and not ds.get("chosen"):
        n = sum(1 for r in ds["rows"] if r["connected"] and not r["bridge"])
        if n:
            add("info", "Choose what belongs to your setup", f"{n} {'device is' if n == 1 else 'devices are'} "
                "connected. Only the ones you choose give a notice when they are missing.", "Core › Your setup")
    shift = ds.get("shift") or {}
    for r in ds.get("missing") or []:
        stop = {"label": "It no longer counts", "post": "/api/devices", "body": {"op": "ignore", "name": r["name"]}}
        if r["name"] in (shift.get("because") or []):
            add("warning", f"Missing from your setup: {r['name']}", f"It counts in your setup. Without it the game "
                f"gives {ds['bridge']} js{shift['next']} instead of js{shift['now']} at its next start, so buttons "
                "through the virtual joystick land on other actions. Connect it before you start the game.",
                "Core › Your setup", stop)
        else:
            add("caution", f"Missing from your setup: {r['name']}", "It counts in your setup, but is not connected.",
                "Core › Your setup", stop)
    if ds.get("chosen"):
        for r in ds.get("new") or []:
            more = (" A device more can also change the joystick numbers in the game."
                    if ds.get("bridge_js") and not r.get("game_js") else "")
            add("info", f"New device: {r['name']}", "It is not part of your setup yet. Does it count?" + more,
                "Core › Your setup",
                [{"label": "It counts", "post": "/api/devices", "body": {"op": "count", "name": r["name"]}},
                 {"label": "Ignore it", "post": "/api/devices", "body": {"op": "ignore", "name": r["name"]}}])
    missing = [i["name"] for i in st.get("software") or [] if i.get("need") == "required" and not i.get("ok")]
    if missing:
        add("warning", "Required software is missing", ", ".join(missing) + ". Tools shows the command that "
            "installs it.", "Tools")
    if "companion" in plugins_on and not (st.get("companion") or {}).get("up"):
        add("caution", "Companion is not reachable", f"Nothing answers on {st['companion']['address']}. "
            "Start Companion, or switch the plugin off if you do not use it.", "Plugins › Bitfocus Companion")
    if (st.get("bridge") or {}).get("up") and st["config"].get("newer_than_bridge"):
        add("caution", "Restart the bridge to use your changes", "config.yaml changed after the bridge started.",
            "Core › Bridge service", {"label": "Restart the bridge", "post": "/api/service/restart", "body": {}})
    if cfg.get("_moved"):
        add("info", "config.yaml uses the older layout", "It works as it is. The new layout puts the core and "
            "the plugins apart; a dated copy is kept.", "Tools",
            {"label": "Copy the command", "copy": "python -m bridge.config --migrate --write"})
    order = {"warning": 0, "caution": 1, "info": 2}
    return sorted(out, key=lambda a: order[a["level"]])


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
    """The family of this Linux: arch, fedora, debian, suse; 'windows' on Windows; else its own ID."""
    if system.IS_WINDOWS:
        return "windows"
    try:
        text = os_release.read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    ids = " ".join(re.findall(r'^(?:ID|ID_LIKE)="?([^"\n]*)"?', text, re.MULTILINE)).lower().split()
    for fam in ("arch", "fedora", "debian", "ubuntu", "suse"):
        if fam in ids:
            return "debian" if fam == "ubuntu" else fam
    return ids[0] if ids else "unknown"


def distro_name(os_release: Path = Path("/etc/os-release")) -> str:
    """PRETTY_NAME of this Linux (CachyOS, Bazzite, Pop!_OS …), or Windows."""
    if system.IS_WINDOWS:
        return "Windows"
    try:
        m = re.search(r'^PRETTY_NAME="?([^"\n]*)"?', os_release.read_text(encoding="utf-8"), re.MULTILINE)
    except OSError:
        return "Linux"
    return m.group(1) if m else "Linux"


def immutable(os_release: Path = Path("/etc/os-release"), ostree: Path = Path("/run/ostree-booted")) -> str | None:
    """'ostree' (Bazzite, Silverblue, Kinoite …: rpm-ostree), 'steamos' (read-only system) or None."""
    try:
        text = os_release.read_text(encoding="utf-8").lower()
    except OSError:
        text = ""
    if re.search(r'^id="?steamos', text, re.MULTILINE):
        return "steamos"
    if ostree.exists() or re.search(r'^(id|variant_id)="?(bazzite|silverblue|kinoite|aurora|bluefin)', text, re.MULTILINE):
        return "ostree"
    return None


# a tool's package per family (None: comes with that desktop, or no package to name with confidence)
PACKAGES = {
    "firefox": {"arch": "firefox", "fedora": "firefox", "debian": "firefox", "suse": "MozillaFirefox"},
    "kscreen": {"arch": "kscreen"}, "kconfig": {"arch": "kconfig"}, "dbus": {"arch": "dbus"},
    "git": {f: "git" for f in ("arch", "fedora", "debian", "suse")},
    "evtest": {f: "evtest" for f in ("arch", "fedora", "debian", "suse")},
    "xdotool": {f: "xdotool" for f in ("arch", "fedora", "debian", "suse")},
}
DESKTOP_NAMES = {"kde": "KDE Plasma", "hyprland": "Hyprland", "sway": "Sway", "gnome": "GNOME (Wayland)",
                 "x11": "X11 desktop", "wayland": "Wayland desktop", "unknown": "unknown", "windows": "Windows"}
DESKTOP_WORKS = {"kde": "panel never takes the focus; focus back through KWin",
                 "hyprland": "focus back through hyprctl", "sway": "focus back through swaymsg",
                 "x11": "focus back through xdotool",
                 "gnome": "GNOME does not let other programs switch windows"}
INSTALL = {"arch": "sudo pacman -S --needed {}", "fedora": "sudo dnf install {}", "debian": "sudo apt install {}",
           "suse": "sudo zypper install {}"}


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


WINDOWS_PLACES = ("Program Files/Roberts Space Industries/StarCitizen", "Roberts Space Industries/StarCitizen",
                  "Games/Roberts Space Industries/StarCitizen", "Games/StarCitizen", "StarCitizen")


def find_installs_windows(drives: str = "CDEFGHIJKLMNOPQRSTUVWXYZ", exists=os.path.isdir) -> list[dict]:
    """Windows: the RSI Launcher's usual library folders on every drive. 'prefix' is the game folder."""
    found = []
    for d in drives:
        for place in WINDOWS_PLACES:
            root = Path(f"{d}:/") / place
            if not exists(str(root)):
                continue
            try:
                chans = sorted(c.name.upper() for c in root.iterdir()
                               if c.is_dir() and config.find_ci(c, "Bin64/StarCitizen.exe"))
            except OSError:
                chans = []
            found.append({"prefix": root.as_posix(), "root": root.as_posix(), "channels": chans,
                          "prefix_short": root.as_posix()})
    return found


# ------------------------------------------------------------------ jobs (one at a time)
SKIP_IFACES = ("lo", "docker", "br-", "veth", "virbr", "lxc", "podman", "cni", "flannel", "vnet")


def own_plugins() -> list[str]:
    """The names of the plugins in private/plugins/ (their part of GET /status goes to the window too)."""
    from .plugins import own

    return list(own())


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
                logging.getLogger("bridge.setup.jobs").warning("JB01 FAIL - %s: not started: still busy with: %s",
                                                               title, self.job["title"])
                raise Busy(f"Still busy with: {self.job['title']}")
            self.seq += 1
            self.job = {"id": self.seq, "title": title, "running": True, "rc": None,
                        "output": [], "result": None, "started": time.time(), "ended": None}
            return self.job

    def _line(self, job: dict, text: str) -> None:
        line = text.rstrip("\n")
        with self.lock:
            job["output"].append(line)
            del job["output"][:-self.MAX_LINES]
        if LOG_CODE.match(line):                  # a line with a code (GD01 of Read the game files): setup.log too
            log = logging.getLogger("bridge.setup.jobs")
            (log.info if " OK - " in line[:10] else log.warning)(line)

    def _end(self, job: dict, rc: int, result=None) -> None:
        ended = time.time()
        with self.lock:
            took = ended - job["started"]
            out = list(job["output"])
        log = logging.getLogger("bridge.setup.jobs")       # JB01: every task ends with a line in logs/setup.log,
        if rc == 0:                                         # written before the page can see that it ended
            log.info("JB01 OK - %s: done in %.1f s", job["title"], took)
        else:
            last = next((s for s in reversed(out) if s.strip() and not s.startswith("$ ")), "")
            log.warning("JB01 FAIL - %s: stopped with code %s after %.1f s; last line: %s", job["title"], rc, took,
                        log_text(last) if last else "(no output)")
        with self.lock:
            job.update(running=False, rc=rc, result=result, ended=ended)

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
                 python: str = sys.executable, session=None, survey=None):
        self.project = Path(project)
        self.cfg_path = Path(cfg_path) if cfg_path else self.project / "config.yaml"
        self.run = run
        self.which = which
        # (environment for systemctl --user, problem in words or None); tests give their own
        self.session = session or (lambda: (system.session_env(), system.session_problem()))
        self.proc = proc
        self.input_devices = proc / "bus" / "input" / "devices"         # your setup's joysticks (bridge/devices.py)
        self.home = home or Path.home()
        self.python = python
        self.jobs = Jobs()
        self._schema_cache: dict[tuple[str, int], bool] = {}
        self._fields_cache: dict[str, tuple] = {}
        self._monitors: tuple[float, dict] | None = None
        self.survey = survey or self._survey
        self._logs: dict[str, GameLog] = {}
        self._page_apis: dict[str, object] = {}
        self.distro = distro()
        self.distro_name = distro_name()
        self.immutable = None if system.IS_WINDOWS else immutable()
        from .focus import desktop

        self.desktop = desktop()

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
        if system.IS_WINDOWS:                        # pragma: no cover - Windows: the game folder itself
            return self.set_game_folder(prefix)
        p = Path(os.path.expanduser(str(prefix or "").strip()))
        if not p.is_absolute() or not p.is_dir():
            raise SetupError(f"Folder not found: {prefix}")
        if config.find_ci(p, self.cfg()["paths"]["game_root"]) is None:
            raise SetupError(f"No Star Citizen in {prefix}.")
        value = home_short(p, self.home)
        edit_config(self.cfg_path, ("paths", "wine_prefix"), value, self.project / "config.example.yaml")
        return value

    def set_game_folder(self, folder: str) -> str:
        """Windows: the StarCitizen folder (with LIVE, PTU …) goes into paths.game_root; no Wine prefix."""
        p = Path(str(folder or "").strip())
        if not p.is_absolute() or not p.is_dir() or not any(config.find_ci(p, c, "Bin64/StarCitizen.exe")
                                                            for c in KNOWN_CHANNELS):
            raise SetupError(f"No Star Citizen in {folder}.")
        edit_config(self.cfg_path, ("paths", "wine_prefix"), "", self.project / "config.example.yaml")
        edit_config(self.cfg_path, ("paths", "game_root"), p.as_posix(), self.project / "config.example.yaml")
        return p.as_posix()

    # -------------------------------------------------- game
    def game_root(self, cfg: dict) -> Path | None:
        prefix = config.resolve(cfg["paths"]["wine_prefix"] or "/", self.project)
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

    def _schema_fields(self, desc: Path) -> dict:
        """What the last extraction changed (against .previous) and the power distribution fields."""
        from . import schema as schema_mod

        prev = desc.with_suffix(desc.suffix + ".previous")
        try:
            stamp = (desc.stat().st_mtime_ns, prev.stat().st_mtime_ns if prev.exists() else 0)
        except OSError:
            return {"changes": None, "power": []}
        hit = self._fields_cache.get(str(desc))
        if hit and hit[0] == stamp:
            return hit[1]
        types = schema_mod.load_types(desc)
        old = schema_mod.load_types(prev) if prev.exists() else None
        diff = schema_mod.changes(old, types) if types is not None and old is not None else None
        if diff and any(diff.values()):
            diff["since"] = dt.datetime.fromtimestamp(prev.stat().st_mtime).strftime("%Y-%m-%d")
        else:
            diff = None
        out = {"changes": diff, "power": schema_mod.power_levels(types) if types else []}
        self._fields_cache[str(desc)] = (stamp, out)
        return out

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
            **(self._schema_fields(own) if own.exists() else {"changes": None, "power": []}),
        }
        rrel = cfg["paths"].get("razer_routes", "bindings/razer_routes.yaml")
        rown = self.path(config.per_channel(rrel, name))
        routes = {"file": str(Path(rrel).parent / rown.name), "exists": rown.exists(),
                  "fallback": not rown.exists() and name != "LIVE" and self.path(rrel).exists()}
        return {
            "name": name, "dir": home_short(d, self.home), "exe": exe is not None,
            "version": build_version(d),
            "usercfg": user_cfg_state(d),
            "passphrase": self.passphrase_info(cfg, d),
            "gamelog": self.game_log(d),
            "schema": schema, "routes": routes,
            "actionmaps": config.find_ci(d, ACTIONMAPS) is not None,
            "profile": (self.path(config.per_channel("cache/sc", name)) / "defaultProfile.xml").exists(),
            "gamedata": self.game_data(name, exe_mtime),
        }

    def game_data(self, channel: str, exe_mtime: float | None) -> dict:
        """What python -m bridge.scdata read from Data.p4k for this channel (vehicles.json), and whether
        the game changed since."""
        f = self.path(config.per_channel("cache/sc", channel)) / "vehicles.json"
        try:
            made = f.stat().st_mtime
        except OSError:
            return {"exists": False, "stale": False, "date": None}
        return {"exists": True, "stale": bool(exe_mtime and exe_mtime > made),
                "date": dt.datetime.fromtimestamp(made).strftime("%Y-%m-%d %H:%M")}

    def read_game_data(self, channel: str) -> dict:
        """python -m bridge.scdata for a channel (none: the setup's): the default key bindings, the texts, and every
        part of the game data (the core's and every plugin's that is on)."""
        ch = str(channel or self.cfg().get("channel") or "LIVE").upper()
        found = next((c for c in self.channels(self.cfg()) if c["name"] == ch), None)
        if found is None:
            name = ch if CHANNEL_OK.match(ch) else "?"
            self.not_started(f"Read the game files ({name})", f"No game folder for channel {name}.")
            raise SetupError(f"No game folder for channel {channel}.")
        argv = [self.python, "-m", "bridge.scdata", "--game-dir", str(found["dir"]), "--config", str(self.cfg_path)]
        return self.jobs.run(f"Read the game files ({ch})", argv, self.project)

    @staticmethod
    def passphrase_info(cfg: dict, channel_dir: Path) -> dict | None:
        """5.0: where the telemetry passphrase comes from (never the passphrase), and whether the game's own
        option Game Telemetry is off. None before 5.0, which has no passphrase."""
        major = build_info(channel_dir).get("major")
        if major is None or major < 5:
            return None
        from . import passphrase as pp

        profile = pp.profile_file(channel_dir)
        enabled = pp.profile_attribute(profile, "GameTelemetryEnabled") if profile else None
        source = pp.Passphrase(cfg.get("telemetry", {}).get("passphrase") or "", lambda: channel_dir).source
        return {"source": source, "option_off": enabled in ("0", "false")}

    def game_log(self, channel_dir: Path) -> dict:
        path = config.find_ci(channel_dir, "Game.log") or channel_dir / "Game.log"
        watcher = self._logs.setdefault(str(path), GameLog(path))
        return watcher.poll()

    def fix_user_cfg(self, channel: str) -> str:
        """The button Switch on: the telemetry lines in user.cfg of a channel, after a backup next to it. UC01 in
        logs/setup.log, also when it fails: the channel, the lines it set, the backup; never the file's other lines."""
        name = str(channel or "").upper()
        name = name if CHANNEL_OK.match(name) else "?"
        try:
            ch, done, backup = self._fix_user_cfg(name)
        except (SetupError, OSError) as err:
            actlog.warning("UC01 FAIL - user.cfg (%s): %s", name, log_text(err, self.home))
            raise
        actlog.info("UC01 OK - user.cfg (%s): telemetry on: %s; backup: %s", ch["name"], ", ".join(done),
                    backup.name if backup else "none (a new file)")
        return f"Telemetry switched on in user.cfg of {ch['name']}." + (f" Backup: {backup.name}" if backup else "")

    def _fix_user_cfg(self, channel: str) -> tuple[dict, list[str], Path | None]:
        cfg = self.cfg()
        ch = next((c for c in self.channels(cfg) if c["name"] == channel), None)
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
        major = build_info(ch["dir"]).get("major")
        done = []
        for key in telemetry_keys(major) + extra_keys(major):
            hit = False
            for i, line in enumerate(lines):
                body = line.split(";", 1)[0].split("--", 1)[0]
                if "=" in body and body.split("=", 1)[0].strip().lower() == key:
                    lines[i] = f"{key} = 1"
                    hit = True
            if not hit:
                lines.append(f"{key} = 1")
            done.append(f"{key} ({'set to 1' if hit else 'added'})")
        ucfg.write_bytes((nl.join(lines) + nl).encode("utf-8"))
        return ch, done, backup

    # -------------------------------------------------- service
    def service(self) -> dict:
        if system.IS_WINDOWS:
            return self._windows_service()
        if not self.which("systemctl"):
            return {"available": False}
        senv, problem = self.session()
        if problem:
            return {"available": False, "problem": problem}
        props = "LoadState,ActiveState,SubState,UnitFileState,MainPID,ActiveEnterTimestamp,MemoryCurrent,WorkingDirectory"
        try:
            res = self.run(["systemctl", "--user", "show", SERVICE, f"--property={props}"],
                           capture_output=True, text=True, timeout=5, env=senv)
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

    def startup_link(self) -> Path:
        """Windows: the shortcut in the Startup folder that starts the bridge at login (install.ps1)."""
        appdata = Path(os.environ.get("APPDATA") or self.home / "AppData" / "Roaming")
        return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "SC Cockpit Relay bridge.lnk"

    def _windows_service(self) -> dict:
        pids = system.bridge_pids(processes(self.proc))
        linked = self.startup_link().exists()
        return {"available": True, "installed": linked, "enabled": linked, "kind": "windows",
                "state": "active" if pids else "inactive", "sub": "", "pid": pids[0] if pids else None,
                "since": None, "memory_mb": None, "workdir": None, "this_project": True}

    def log_lines(self, n: int = 40) -> list[str]:
        if self.which("journalctl"):
            try:
                res = self.run(["journalctl", "--user", "-u", SERVICE, "-n", str(n), "--no-pager", "-o", "short",
                                "--quiet"], capture_output=True, text=True, timeout=5, env=self.session()[0])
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

    def not_started(self, title: str, why) -> None:
        """JB01 FAIL for a task that did not start (Jobs logs the one refused because another task runs)."""
        logging.getLogger("bridge.setup.jobs").warning("JB01 FAIL - %s: not started: %s", title,
                                                       log_text(why, self.home))

    def service_action(self, op: str) -> dict:
        try:
            return self._service_action(op)
        except Busy:
            raise
        except SetupError as err:
            known = op in SERVICE_TITLES
            self.not_started(SERVICE_TITLES[op] if known else "The bridge service", err if known else "unknown action")
            raise

    def _service_action(self, op: str) -> dict:
        if system.IS_WINDOWS:
            return self._windows_action(op)
        install = ["bash", str(self.project / "systemd" / "install.sh")]
        cmds = {
            "install": install,
            "remove": install + ["--off"],
            "start": ["systemctl", "--user", "start", SERVICE],
            "stop": ["systemctl", "--user", "stop", SERVICE],
            "restart": ["systemctl", "--user", "restart", SERVICE],
        }
        if op not in cmds:
            raise SetupError(f"Unknown service action: {op}")
        senv, problem = self.session()
        if problem:
            raise SetupError(problem)
        return self.jobs.run(SERVICE_TITLES[op], cmds[op], self.project, env=senv)

    def _windows_action(self, op: str) -> dict:
        """Windows has no user service: install.ps1 for the shortcuts, start and stop the process itself."""
        ps = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.project / "install.ps1")]
        if op == "install":
            return self.jobs.run("Start the bridge at login", ps + ["-NoSetup"], self.project)
        if op == "remove":
            return self.jobs.run("Stop starting the bridge at login", ps + ["-Off"], self.project)
        if op not in ("start", "stop", "restart"):
            raise SetupError(f"Unknown service action: {op}")

        def work(log):
            if op in ("stop", "restart"):
                for pid in system.bridge_pids(processes(self.proc)):
                    log(f"Stopping the bridge (PID {pid})")
                    system.stop_process(pid)
                time.sleep(1)
            if op in ("start", "restart"):
                exe = system.python_for_project(self.project, windowless=True)
                subprocess.Popen([exe, "-m", "bridge"], cwd=str(self.project), stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, **system.detached())
                log("Bridge started.")
            return None

        return self.jobs.call({"start": "Start the bridge", "stop": "Stop the bridge",
                               "restart": "Restart the bridge"}[op], work)

    def extract_schema(self, channel: str) -> dict:
        ch = str(channel or "").upper()
        if not CHANNEL_OK.match(ch):
            self.not_started("Extract the telemetry schema (?)", "not a channel name")
            raise SetupError(f"'{channel}' is not a channel name.")
        argv = [self.python, "-m", "bridge.schema", "--channel", ch, "--config", str(self.cfg_path)]
        return self.jobs.run(f"Extract the telemetry schema ({ch})", argv, self.project)

    def run_check(self) -> dict:
        return self.jobs.run("Full check", [self.python, "-m", "bridge", "--check", "--config", str(self.cfg_path)],
                             self.project)

    def search(self) -> dict:
        game_root = self.cfg()["paths"]["game_root"]

        if system.IS_WINDOWS:                            # pragma: no cover - Windows: the usual folders per drive
            def work_windows(log):
                found = find_installs_windows()
                for f in found:
                    log(f"Found: {f['root']} ({', '.join(f['channels']) or 'no channels'})")
                if not found:
                    log("No Star Citizen installation found in the usual folders.")
                return found

            return self.jobs.call("Search this PC for Star Citizen", work_windows)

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
        """The command that installs this tool here, or None (then the hint says where it comes from)."""
        if not pkg:
            return None
        if pkg.startswith("aur:"):
            return f"paru -S {pkg[4:]}" if self.distro == "arch" and not self.immutable else None
        name = (PACKAGES.get(pkg) or {}).get(self.distro, pkg if self.distro == "arch" else None)
        if not name:
            return None
        if self.immutable == "steamos":
            return None                                   # read-only system: no packages
        if self.immutable == "ostree":
            return f"rpm-ostree install {name}  (then restart)"
        tpl = INSTALL.get(self.distro)
        return tpl.format(name) if tpl else None

    def software(self, cfg: dict, companion_up: bool) -> list[dict]:
        if system.IS_WINDOWS:
            return self._windows_software(cfg, companion_up)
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
            fix=f"bash {self.project}/install.sh")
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
            fix=f"bash {self.project}/install.sh --no-service")
        zstd = sys.version_info >= (3, 14) or importlib.util.find_spec("zstandard") is not None
        add("zstd", "zstd support", "reads the game's files in Data.p4k (key profile, scan signatures, ship models)",
            "optional", zstd,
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
        add("companion", "Bitfocus Companion", "drives your button board (Stream Deck, Razer Stream Controller …)", "recommended",
            comp or companion_up,
            ("running" if companion_up else "installed, not running") + (f" ({home_short(comp, self.home)})" if comp else "")
            if (comp or companion_up) else "not found",
            link="https://bitfocus.io/companion",
            hint=None if (comp or companion_up) else "Not in pacman: download the Linux build from bitfocus.io.")
        browser = next((b for b in ("firefox", "chromium", "google-chrome-stable", "brave") if self.which(b)), None)
        add("browser", "Firefox or Chromium", "the cockpit panel and this window", "recommended", browser,
            browser or "none found", fix=None if browser else self._fix("firefox"))
        add("desktop", "Desktop: " + DESKTOP_NAMES.get(self.desktop, self.desktop), "focus back to the game for "
            "keys from the panel", "recommended", self.desktop in ("kde", "hyprland", "sway", "x11"),
            DESKTOP_WORKS.get(self.desktop, "keys from the panel go to the active window"),
            hint=None if self.desktop in ("kde", "hyprland", "sway", "x11") else
            "Buttons through the virtual joystick work everywhere; for keys, click the game first, or use the "
            "Razer or another screen.")
        kde = self.desktop == "kde"
        for id_, tools, name, why, need, pkg in (
            *((("kscreen", ("kscreen-doctor",), "kscreen-doctor", "puts the panel on your second monitor", "recommended", "kscreen"),
               ("kconfig", ("kwriteconfig6", "kreadconfig6"), "kwriteconfig6", "the KWin rule that keeps focus on the game",
                "recommended", "kconfig"),
               ("dbus", ("dbus-send",), "dbus-send", "applies the KWin rule right away", "recommended", "dbus"))
              if kde else ()),
            *((("xdotool", ("xdotool",), "xdotool", "gives the focus back to the game", "recommended", "xdotool"),)
              if self.desktop == "x11" else ()),
            ("systemd", ("systemctl", "journalctl"), "systemd user services", "starts the bridge at login", "required", None),
            ("git", ("git",), "git", "updating and sharing the project", "optional", "git"),
            *((("lug", ("lug-helper",), "LUG helper", "installs and manages Star Citizen on Linux", "optional",
                "aur:lug-helper"),) if self.distro == "arch" else ()),
            ("evtest", ("evtest",), "evtest", "checking the virtual joystick when something is wrong", "optional", "evtest"),
        ):
            paths = [self.which(t) for t in tools]
            ok = all(paths)
            add(id_, name, why, need, ok, "found" if ok else "missing: " + ", ".join(t for t, p in zip(tools, paths) if not p),
                fix=None if ok else self._fix(pkg),
                hint=None if ok or self._fix(pkg) else f"Install {(pkg or name).removeprefix('aur:')} with your package manager.")
        if self.immutable:
            add("immutable", f"{self.distro_name}: read-only system", "everything of the bridge stays in its own "
                "folder (.venv)", "optional", True, "nothing has to be installed in the system for the bridge",
                hint="Missing tools: rpm-ostree install (and a restart), a Flatpak, or Homebrew."
                if self.immutable == "ostree" else "SteamOS keeps its system read-only: use the desktop mode tools.")
        return items

    def _windows_software(self, cfg: dict, companion_up: bool) -> list[dict]:  # pragma: no cover - Windows
        from . import windows

        items = []

        def add(id_, name, why, need, ok, detail, fix=None, hint=None, link=None):
            items.append({"id": id_, "name": name, "why": why, "need": need, "ok": bool(ok),
                          "detail": detail, "fix": fix, "hint": hint, "link": link})

        py = system.venv_python(self.project)
        add("python", "Python 3.12 or newer", "runs the bridge", "required", sys.version_info >= (3, 12),
            "Python " + ".".join(map(str, sys.version_info[:3])))
        add("venv", "Project environment (.venv)", "the bridge starts from it", "required", py.exists(),
            str(py) if py.exists() else "not made yet",
            fix=f"powershell -ExecutionPolicy Bypass -File \"{self.project / 'install.ps1'}\"")
        missing = [d for m, d in (("grpc", "grpcio"), ("google.protobuf", "protobuf"), ("httpx", "httpx"),
                                  ("yaml", "pyyaml"), ("psutil", "psutil")) if importlib.util.find_spec(m) is None]
        add("packages", "Python packages", "telemetry, Companion", "required", not missing,
            ("missing: " + ", ".join(missing)) if missing else "all there",
            fix=f"\"{py}\" -m pip install -r \"{self.project / 'requirements.txt'}\"" if missing else None)
        vjoy = windows.describe()["vjoy"]
        add("vjoy", "vJoy", "the touch strips as axes in the game (speed limiter, mining power)", "recommended", vjoy,
            "installed" if vjoy else "not installed", link="https://github.com/BrunnerInnovation/vJoy/releases",
            hint=None if vjoy else "Install the signed vJoy for Windows 10/11 and give device 1 the axes X, Y, Z and "
            "Rx and 32 buttons (vJoyConf). Keys work without it.")
        comp = next((p for p in (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Companion" / "Companion.exe",
                                 Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "companion" / "Companion.exe")
                     if p.exists()), None)
        add("companion", "Bitfocus Companion", "drives your button board (Stream Deck, Razer Stream Controller …)", "recommended", comp or companion_up,
            "running" if companion_up else ("installed, not running" if comp else "not found"),
            link="https://bitfocus.io/companion",
            hint=None if (comp or companion_up) else "With a Razer Stream Controller: close Razer Synapse and Loupedeck first.")
        from .panel import win_browser

        b = win_browser()
        add("browser", "Edge or Chrome", "the cockpit panel and this window", "recommended", b, b or "none found")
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

        cfg = self.cfg()
        p = cfg.get("panel") or {}
        with_game = str(p.get("with_game") or "off")
        return {"running": panel.running(), "windows": panel.parse_windows(p.get("windows")),
                "with_game": with_game if with_game in panel.WITH_GAME else "off", **self.monitors()}

    def set_with_game(self, value) -> dict:
        """panel.with_game: show the panel windows when Star Citizen starts (and hide them when it stops)."""
        from . import panel

        value = str(value or "")
        if value not in panel.WITH_GAME:
            raise SetupError("Choose off, show or show_hide.")
        edit_config(self.cfg_path, ("panel", "with_game"), value, self.project / "config.example.yaml")
        return {"message": {"off": "The panel no longer comes up with the game.",
                            "show": "The panel comes up when Star Citizen starts.",
                            "show_hide": "The panel comes up when Star Citizen starts and hides when it stops."}[value]}

    def _survey(self) -> dict:
        from . import displays

        return displays.survey(None if system.IS_WINDOWS else self.desktop, self.run)

    def monitors(self, fresh: bool = False) -> dict:
        """Monitors with their touchscreens (bridge/displays.py), at most every 15 s: it asks the desktop."""
        now = time.monotonic()
        if fresh or self._monitors is None or now - self._monitors[0] > 15:
            try:
                found = self.survey()
            except Exception as err:                     # noqa: BLE001 - shown, not fatal
                logging.getLogger(__name__).warning("Monitors not read: %s", err)
                found = {"desktop": self.desktop, "monitors": [], "loose": [], "hint": ""}
            self._monitors = (now, found)
        found = self._monitors[1]
        return {**found, "screens": self.screens(),
                "placement": found.get("desktop") in ("kde", "hyprland", "sway", "windows")}

    def screens(self) -> list[dict]:
        """The screens from dashboard.yaml (id and title), for the monitor choice."""
        from . import dash

        problems: list[str] = []
        try:
            data = config.load_yaml(config.resolve(self.cfg()["dash"]["layout"]))
        except Exception:                                # noqa: BLE001 - no layout: the built-in screens
            data = {}
        raw = data.get("screens") if isinstance(data, dict) else None
        return [{"id": s["id"], "title": s["title"]} for s in dash.load_screens(raw, problems)]

    def save_windows(self, wins) -> dict:
        """panel.windows from the setup page: [{output, screen}], an empty screen = no panel there."""
        from . import panel

        if not isinstance(wins, list):
            raise SetupError("No monitors given.")
        ids = {s["id"] for s in self.screens()}
        keep = []
        for w in wins:
            if not isinstance(w, dict):
                continue
            out, scr = str(w.get("output") or "").strip(), str(w.get("screen") or "").strip()
            if not scr:
                continue
            if not re.fullmatch(r"[\w.:\\-]+", out):
                raise SetupError(f"'{out}' is not a monitor name.")
            if scr not in ids:
                raise SetupError(f"There is no screen '{scr}' in dashboard.yaml.")
            keep.append({"output": out, "screen": scr})
        edit_config(self.cfg_path, ("panel", "windows"), panel.format_windows(keep),
                    self.project / "config.example.yaml")
        if panel.running():
            self.panel_action("reopen")
            return {"message": f"Saved; the panel opens again on {len(keep)} monitor{'s' if len(keep) != 1 else ''}."
                    if keep else "Saved; the panel opens again on one monitor."}
        return {"message": "Saved. Open the panel to see it." if keep
                else "Saved: one panel window, on the second monitor."}

    def panel_action(self, op: str) -> dict:
        """Open, show, hide, close or reopen the panel; PN01 in logs/setup.log, also when it fails."""
        what = op if op in PANEL_FLAGS else "(unknown action)"
        try:
            out = self._panel_action(op)
        except SetupError as err:
            actlog.warning("PN01 FAIL - panel %s: %s", what, log_text(err, self.home))
            raise
        actlog.info("PN01 OK - panel %s: %s", what, log_text(out["message"], self.home))
        return out

    def _panel_action(self, op: str) -> dict:
        flag = PANEL_FLAGS.get(op)
        if flag is None:
            raise SetupError("Unknown panel action.")
        try:
            res = self.run([sys.executable, "-m", "bridge.panel", *flag], cwd=str(self.project),
                           capture_output=True, text=True, timeout=40)
        except (OSError, subprocess.SubprocessError) as err:
            raise SetupError(f"The panel did not start: {err}") from err
        text = ((res.stdout or "") + (res.stderr or "")).strip().splitlines()
        if res.returncode != 0:
            raise SetupError(text[-1] if text else f"bridge.panel stopped with code {res.returncode}")
        return {"message": text[-1] if text else "Done."}

    # -------------------------------------------------- black box (bridge/plugins/processors/blackbox/)
    def blackbox_files(self) -> list[dict]:
        folder = self.path("logs/blackbox")
        try:
            files = sorted(folder.glob("*.jsonl.gz"), key=lambda p: p.stat().st_mtime, reverse=True)[:6]
        except OSError:
            return []
        return [{"name": p.name, "kb": max(1, p.stat().st_size // 1024)} for p in files]

    def blackbox_save(self) -> dict:
        """Save the last minute of the black box; BB01 in logs/setup.log, also when there is nothing to save."""
        try:
            saved = self._blackbox_save()
        except SetupError as err:
            actlog.warning("BB01 FAIL - black box not saved: %s", err)
            raise
        actlog.info("BB01 OK - black box saved: logs/blackbox/%s", saved)
        return {"message": f"Saved: logs/blackbox/{saved}"}

    def _blackbox_save(self) -> str:
        port = self.cfg()["api"]["port"]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/blackbox", data=b"", method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                saved = (json.loads(r.read().decode("utf-8")) or {}).get("saved")
        except urllib.error.HTTPError as err:
            if b"off" in (err.read() or b""):
                raise SetupError("The black box is off: switch its plugin on under Plugins.") from err
            raise SetupError("The bridge keeps no black box right now (demo or replay).") from err
        except OSError as err:
            raise SetupError("The bridge is not running, so there is nothing to save.") from err
        if not saved:
            raise SetupError("The black box is empty: no telemetry came in during the last minute.")
        return str(saved)

    # -------------------------------------------------- other screens (bridge/plugins/links/remote/)
    # -------------------------------------------------- plugins (bridge/plugins/, docs/plugins.md)
    def plugins(self, cfg: dict) -> list[dict]:
        """Every plugin with its kind (its folder), the data kinds it offers and wants, and the wants nothing
        that is on can answer (missing: with the plugins that could); by kind, then as in config.yaml."""
        from .plugins import KINDS, catalogue, known, needs, on

        from .config import PLUGIN_ORDER

        classes = known()
        order = {n: i for i, n in enumerate(PLUGIN_ORDER)}           # the same order as in config.yaml
        kinds = {k: i for i, k in enumerate(KINDS.values())}
        lost: dict[str, list] = {}
        for m in catalogue.missing(classes, cfg, on):
            lost.setdefault(m["plugin"], []).append(
                {"kind": m["kind"], "could": [classes[c].title for c in m["could"]]})
        return [{"id": name, "title": cls.title or name, "about": cls.about, "on": on(cfg, cls),
                 "kind": cls.kind, "offers": sorted(cls.offers), "wants": sorted(cls.wants),
                 "missing": lost.get(name, []),
                 "outbound": bool(getattr(cls, "outbound", False)),
                 "note": cls.note, "try": cls.try_label, "settings": bool(cls.own_settings),
                 "pages": [{"id": page, "title": title} for page, title in cls.pages.items()],
                 "reads_game": reads_game(cls),
                 "needs": [classes[r].title if r in classes else r for r in needs(cfg, cls, classes)]}
                for name, cls in sorted(classes.items(), key=lambda kv: (kinds.get(kv[1].kind, len(kinds)),
                                                                        order.get(kv[0], len(order)), kv[0]))]

    def set_plugins(self, wanted: dict) -> dict:
        """Several switches at once (the first setup): one restart of the bridge, not one per plugin."""
        from .plugins import known, on as is_on, switch_of

        classes = known()
        if not isinstance(wanted, dict) or not wanted:
            raise SetupError("Which plugins?")
        unknown = [n for n in wanted if n not in classes]
        if unknown:
            raise SetupError(f"There is no plugin '{unknown[0]}'.")
        cfg = self.cfg()
        changed = [n for n, v in wanted.items() if bool(v) != is_on(cfg, classes[n])]
        for name in changed:
            edit_config(self.cfg_path, switch_of(classes[name]), bool(wanted[name]), self.project / "config.example.yaml")
        if not changed:
            return {"message": "Plugins: nothing changed."}
        svc = self.service()
        if svc.get("installed") and svc.get("state") in ("active", "activating"):
            return {"message": f"Plugins: {len(changed)} switched. The bridge restarts to apply it.",
                    "job": self.service_action("restart")}
        return {"message": f"Plugins: {len(changed)} switched."}

    def first_done(self) -> dict:
        edit_config(self.cfg_path, ("setup", "done"), True, self.project / "config.example.yaml")
        return {"message": "The first setup is done."}

    def set_plugin(self, name, on: bool) -> dict:
        from .plugins import known, switch_of

        plugin = known().get(str(name or ""))
        if plugin is None:
            raise SetupError(f"There is no plugin '{name}'.")
        on = bool(on)
        edit_config(self.cfg_path, switch_of(plugin), on, self.project / "config.example.yaml")
        word = "on" if on else "off"
        svc = self.service()
        if svc.get("installed") and svc.get("state") in ("active", "activating"):
            return {"message": f"{plugin.title} {word}. The bridge restarts to apply it.",
                    "job": self.service_action("restart")}
        return {"message": f"{plugin.title} {word}. Start or restart the bridge to apply it."}

    def remote_store(self):
        """The pairing store of the plugin remote; SetupError without that plugin."""
        try:
            from .plugins.links.remote.server import RemoteStore
        except ModuleNotFoundError:
            raise SetupError("The plugin remote (the panel on other screens) is not here.") from None
        return RemoteStore(self.path("cache/remote.json"))

    def set_setting(self, path, value) -> dict:
        """One setting from the window (bridge/settings.py says which, and checks the value)."""
        from . import settings

        name = str(path or "")
        try:
            got = settings.coerce(name, value)
        except ValueError as err:
            raise SetupError(f"{name}: {err}.") from None
        edit_config(self.cfg_path, tuple(name.split(".")), got, self.project / "config.example.yaml")
        label = settings.one(self.cfg(), tuple(name.split(".")))["label"]
        return {"message": f"{label}: saved. The bridge uses it after a restart."}

    # -------------------------------------------------- a plugin's own button (Plugin.try_it)
    def try_plugin(self, name) -> dict:
        """The button on a plugin's card; the plugin need not be on, nor the bridge."""
        from .plugins import known

        cls = known().get(str(name or ""))
        if cls is None or not cls.try_label:
            actlog.warning("TR01 FAIL - a plugin's button: there is no such button")
            raise SetupError(f"There is nothing to try for '{name}'.")
        # TR01: only which plugin and whether it worked; never its text, which can hold an address
        try:
            message = cls.try_it(self.cfg())
        except (ValueError, OSError) as err:
            actlog.warning("TR01 FAIL - the button of plugin %s: it reported an error (shown on screen)", cls.name)
            raise SetupError(f"{cls.title}: {err}") from None
        except Exception:
            actlog.warning("TR01 FAIL - the button of plugin %s: it stopped with an error", cls.name)
            raise
        actlog.info("TR01 OK - the button of plugin %s: done", cls.name)
        return {"message": message}

    def set_remote(self, on: bool) -> dict:
        on = bool(on)
        edit_config(self.cfg_path, ("remote", "enabled"), on, self.project / "config.example.yaml")
        word = "on" if on else "off"
        svc = self.service()
        if svc.get("installed") and svc.get("state") in ("active", "activating"):
            return {"message": f"Home network {word}. The bridge restarts to apply it.",
                    "job": self.service_action("restart")}
        return {"message": f"Home network {word}. Start or restart the bridge to apply it."}

    # RM01 in logs/setup.log for each of these, also when it fails: what happened only. Never the pairing code
    # (it is secret) nor what the screen says about itself (its name, its address).
    def remote_pair(self) -> dict:
        try:
            if not self.cfg()["remote"]["enabled"]:
                raise SetupError("Switch the home network on first.")
            pin = self.remote_store().start_pairing()
        except (SetupError, OSError) as err:
            actlog.warning("RM01 FAIL - pairing code not made: %s", log_text(err, self.home))
            raise
        actlog.info("RM01 OK - pairing code made, valid for 300 s (the code is not logged)")
        return {"pin": pin, "seconds": 300}

    def remote_cancel(self) -> dict:
        try:
            self.remote_store().cancel_pairing()
        except (SetupError, OSError) as err:
            actlog.warning("RM01 FAIL - pairing code not cancelled: %s", log_text(err, self.home))
            raise
        actlog.info("RM01 OK - pairing code cancelled")
        return {"message": "Pairing code cancelled."}

    def remote_answer(self, ask_id, allow: bool, buttons: bool) -> dict:
        """Allow (with buttons or view only) or refuse a screen that asked to show the panel."""
        how = ("allowed with buttons" if buttons else "allowed, view only") if allow else "refused"
        try:
            if not self.remote_store().answer(str(ask_id or ""), allow, buttons):
                raise SetupError("That screen is no longer waiting: let it ask again.")
        except (SetupError, OSError) as err:
            actlog.warning("RM01 FAIL - a screen that asked, not %s: %s", how, log_text(err, self.home))
            raise
        actlog.info("RM01 OK - a screen that asked: %s", how)
        return {"message": ("Allowed with buttons. The screen opens the panel in a moment." if buttons else
                            "Allowed, view only. The screen opens the panel in a moment.") if allow else "Refused."}

    def remote_buttons(self, device_id, on: bool) -> dict:
        """May a paired screen press buttons, or only show the panel?"""
        how = "buttons allowed" if on else "view only"
        try:
            if not self.remote_store().set_buttons(str(device_id or ""), on):
                raise SetupError("That device is not paired.")
        except (SetupError, OSError) as err:
            actlog.warning("RM01 FAIL - a paired screen, not %s: %s", how, log_text(err, self.home))
            raise
        actlog.info("RM01 OK - a paired screen: %s", how)
        return {"message": "Buttons allowed on that device." if on else "That device now only shows the panel."}

    def remote_remove(self, device_id) -> dict:
        try:
            if not self.remote_store().remove(str(device_id or "")):
                raise SetupError("That device is not paired.")
        except (SetupError, OSError) as err:
            actlog.warning("RM01 FAIL - a paired screen not removed: %s", log_text(err, self.home))
            raise
        actlog.info("RM01 OK - a paired screen removed (it needs a new pairing code to come back)")
        return {"message": "Device removed. It needs a new code to come back."}

    def remote(self, cfg: dict, bridge: dict | None) -> dict | None:
        """The state of the panel on other screens; None without the plugin remote."""
        try:
            store = self.remote_store()
        except SetupError:
            return None
        r = cfg["remote"]
        port = int(r["port"])
        addrs = lan_addresses(self.run)
        listening = bool(isinstance(bridge, dict) and (bridge.get("remote") or {}).get("listening"))
        return {
            "enabled": bool(r["enabled"]), "port": port, "listening": listening,
            "addresses": [{**a, "url": f"http://{a['ip']}:{port}"} for a in addrs],
            "firewall": firewall(self.run, port, addrs) if r["enabled"] else {"name": None, "command": None},
            "devices": store.devices(), "pairing": store.pairing(), "asks": store.asks(),
        }

    # -------------------------------------------------- keybinds window (bridge/keybinds.py)
    def language(self) -> str:
        """`language:` from dashboard.yaml (the panel's), for the keybinds, missions and crafting windows:
        English unless it names another; auto = the browser's."""
        try:
            data = yaml.safe_load(self.path("dashboard.yaml").read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return "en"
        return str(data.get("language") or "en") if isinstance(data, dict) else "en"

    def kb_channel(self, channel) -> str:
        cfg = self.cfg()
        chans = keybinds.channels(cfg)
        ch = str(channel or cfg["channel"]).strip().upper()
        if ch not in chans:
            if not chans:
                raise SetupError("No Star Citizen installation found: set it under Star Citizen installation.")
            ch = cfg["channel"] if cfg["channel"] in chans else next(iter(chans))
        return ch

    # -------------------------------------------------- pages of plugins (Plugin.pages, Plugin.page_api)
    def plugin_pages(self) -> dict[str, tuple]:
        """The pages of the plugins that are on: page -> (plugin class, title)."""
        from .plugins import pages

        return pages(self.cfg())

    def plugin_page_files(self) -> set[str]:
        return {f for cls, _ in self.plugin_pages().values() for f in cls.page_files}

    def page_api(self, name: str):
        """/api/<name>/... of a plugin that is on and has pages: its object (made once per window), else None."""
        cls = next((c for c, _ in self.plugin_pages().values() if c.name == name), None)
        if cls is None:
            return None
        if name not in self._page_apis:
            self._page_apis[name] = cls.page_api(self)
        return self._page_apis[name]

    # -------------------------------------------------- your setup (bridge/devices.py)
    def game_joysticks(self, ch: str) -> dict[int, str]:
        """{1: 'Thrustmaster T.16000M', …}: the joystick numbers in this channel's actionmaps.xml."""
        try:
            path = self.kb_store(ch).actionmaps
            key = (str(path), path.stat().st_mtime) if path else None
        except (OSError, AttributeError, keybinds.KeybindsError):
            return {}
        if key is None:
            return {}
        if getattr(self, "_game_js", (None,))[0] != key:
            try:
                found = devices.game_numbers(keybinds.read_profile(path).devices)
            except keybinds.KeybindsError:
                found = {}
            self._game_js = (key, found)
        return self._game_js[1]

    def devices_state(self, cfg: dict) -> dict:
        now = devices.connected(self.input_devices) if not system.IS_WINDOWS else None
        return devices.state(cfg, now, self.game_joysticks(cfg["channel"]), cfg["joystick"].get("name", "SC Bridge"),
                             bool(cfg["joystick"].get("enabled", True)))

    def set_devices(self, body: dict) -> dict:
        """op count / ignore / forget with a name, or op choose with whole count and ignore lists (first setup)."""
        cfg = self.cfg()
        op = str(body.get("op") or "")
        if op == "choose":
            count = [devices.tidy(str(n)) for n in body.get("count") or [] if str(n).strip()]
            ignore = [devices.tidy(str(n)) for n in body.get("ignore") or [] if str(n).strip()]
            message = f"Your setup: {len(count)} {'device counts' if len(count) == 1 else 'devices count'}."
        else:
            name = str(body.get("name") or "").strip()
            if not name or len(name) > 120 or "\n" in name:
                raise SetupError("Which device?")
            try:
                count, ignore = devices.choose(cfg, op, name)
            except ValueError as err:
                raise SetupError(str(err)) from None
            message = {"count": f"{devices.tidy(name)} counts now.", "ignore": f"{devices.tidy(name)}: no notices.",
                       "forget": f"{devices.tidy(name)} is forgotten."}[op]
        example = self.project / "config.example.yaml"
        edit_config(self.cfg_path, ("devices", "count"), count, example)
        edit_config(self.cfg_path, ("devices", "ignore"), ignore, example)
        if not cfg["devices"].get("chosen"):
            edit_config(self.cfg_path, ("devices", "chosen"), True, example)
        return {"message": message}

    def kb_store(self, ch: str) -> keybinds.Store:
        return keybinds.store_for(self.cfg(), ch, self.project)

    def kb_defaults(self, ch: str) -> list:
        own = self.path(config.per_channel("cache/sc", ch)) / "defaultProfile.xml"
        prof = own if own.exists() else self.path("cache/sc") / "defaultProfile.xml"
        key = (str(prof), prof.stat().st_mtime if prof.exists() else 0)
        if getattr(self, "_kb_defaults", (None,))[0] != key:
            self._kb_defaults = (key, keybinds.read_defaults(prof.parent))
        return self._kb_defaults[1]

    def kb_profile(self, ch: str, ref: str) -> keybinds.Profile:
        """'now' (this channel's file), 'LIVE:now' (another channel's) or a snapshot id."""
        ref = str(ref or "now")
        if ref.endswith(":now"):
            ch, ref = self.kb_channel(ref.split(":")[0]), "now"
        store = self.kb_store(ch)
        if ref == "now":
            if store.actionmaps is None or not store.actionmaps.exists():
                raise SetupError(f"{ch} has no actionmaps.xml yet: start the game once on {ch}.")
            return keybinds.read_profile(store.actionmaps)
        return keybinds.read_profile(store.get(ref).path)

    def kb_state(self, channel) -> dict:
        ch = self.kb_channel(channel)
        store = self.kb_store(ch)
        roles = {}
        try:
            sticks = yaml.safe_load(self.path("bindings/sticks.yaml").read_text(encoding="utf-8")) or {}
            roles = {side: str(name) for side, name in (sticks.get("devices") or {}).items()}
        except (OSError, yaml.YAMLError, AttributeError):
            pass
        return {"channels": list(keybinds.channels(self.cfg())), "channel": ch, "language": self.language(),
                "game": game_processes(processes(self.proc)), "sticks": roles,
                **keybinds.info(store, self.kb_defaults(ch))}

    def kb_table(self, channel, ref, everything: bool) -> dict:
        ch = self.kb_channel(channel)
        return keybinds.table(self.kb_profile(ch, ref), self.kb_defaults(ch), everything)

    def kb_diff(self, channel, a, b) -> dict:
        ch = self.kb_channel(channel)
        return {"changes": keybinds.diff(self.kb_profile(ch, a), self.kb_profile(ch, b), self.kb_defaults(ch))}

    def kb_post(self, op: str, body: dict) -> dict:
        """An action of the keybinds window. Each one leaves a line with a code in logs/setup.log, also when it
        is refused (docs/log-codes.md): KB01 the backups (made, note, deleted), KB02 what writes actionmaps.xml
        (put back, copied, bindings changed). Names the game and the bridge make only: never a note's text."""
        ch = self.kb_channel(body.get("channel"))
        code, what = KB_OPS.get(op, ("KB01", op))
        writes = code == "KB02"
        try:
            out = self._kb_post(op, body, ch)
        except (SetupError, keybinds.KeybindsError, OSError) as err:
            if writes:
                kblog.warning("KB02 FAIL - %s (%s): %s", what, ch, err)
            else:
                kblog.warning("KB01 FAIL - %s (%s): %s", what, ch, err)
            raise
        if writes:
            kblog.info("KB02 OK - %s (%s): %s", what, ch, out.pop("_log", ""))
        else:
            kblog.info("KB01 OK - %s (%s): %s", what, ch, out.pop("_log", ""))
        return out

    def _kb_post(self, op: str, body: dict, ch: str) -> dict:
        store = self.kb_store(ch)
        game = game_processes(processes(self.proc))
        if op == "snapshot":
            note = str(body.get("note") or "")
            snap = store.take("manual", note, force=True)
            return {"message": f"Backup made: {snap.id}.", "id": snap.id,
                    "_log": f"{snap.id}" + (" with a note" if note.strip() else "")}
        if op == "note":
            sid = str(body.get("id") or "")
            store.set_note(sid, str(body.get("note") or ""))
            return {"message": "Note saved.", "_log": f"{sid}"}
        if op == "delete":
            sid = str(body.get("id") or "")
            store.delete(sid)
            return {"message": "Backup deleted.", "_log": f"{sid}"}
        if op == "restore":
            sid = str(body.get("id") or "")
            out = keybinds.restore(store, sid, game)
            return {"message": "Backup put back.", **out,
                    "_log": f"{sid} is actionmaps.xml now; first a backup of the file as it was: {out.get('saved')}"}
        if op == "copy":
            dest = self.kb_channel(body.get("to"))
            if dest == ch:
                raise SetupError("Pick another channel to copy to.")
            out = keybinds.copy_channel(store.actionmaps, self.kb_store(dest), game)
            return {"message": f"{ch} copied to {dest}.", **out,
                    "_log": f"to {dest}; first a backup of {dest}'s file: {out.get('saved') or 'none (it had none)'}"}
        if op == "apply":
            changes = body.get("changes")
            if not isinstance(changes, list) or len(changes) > 200:
                raise SetupError("Send the changes as a list (at most 200).")
            sticks = body.get("sticks_ok") is True
            out = keybinds.apply(store, changes, game, sticks_ok=sticks)
            return {"message": "Bindings saved.", **out, "_log": kb_changes_text(changes, sticks, out.get("saved"))}
        raise SetupError("unknown keybinds request")

    # -------------------------------------------------- everything for the page
    def _newer_than_bridge(self, bridge) -> bool:
        """Was config.yaml changed after the running bridge started (so it does not use the change yet)?"""
        started = bridge.get("started") if isinstance(bridge, dict) else None
        try:
            return bool(started) and self.cfg_path.stat().st_mtime > float(started) + 1
        except (OSError, TypeError, ValueError):
            return False

    @staticmethod
    def _settings(cfg: dict) -> dict:
        from . import settings

        return settings.describe(cfg)

    def status(self) -> dict:
        cfg = self.cfg()
        procs = processes(self.proc)
        prefix = config.resolve(cfg["paths"]["wine_prefix"], self.project)
        root = self.game_root(cfg)
        chans = [self.channel_info(cfg, c) for c in self.channels(cfg)]
        svc = self.service()
        bridge = http_json(f"http://127.0.0.1:{cfg['api']['port']}/status")
        c = cfg["companion"]
        plugins = self.plugins(cfg)
        companion_on = any(p["id"] == "companion" and p["on"] for p in plugins)
        companion_up = companion_on and http_up(f"http://{c['host']}:{c['port']}/")
        pids = bridge_pids(procs)
        manual = [p for p in pids if p != (svc.get("pid") or -1)]
        out = {
            "app": APP, "version": __version__, "project": home_short(self.project, self.home),
            "config": {"file": home_short(self.cfg_path, self.home), "exists": self.cfg_path.exists(),
                       "channel": cfg["channel"], "newer_than_bridge": self._newer_than_bridge(bridge),
                       "first_done": bool(cfg["setup"].get("done"))},
            "settings": self._settings(cfg),
            "devices": self.devices_state(cfg),
            "files": {"sticks": cfg["paths"].get("sticks", "bindings/sticks.yaml"),
                      "sticks_exists": self.path(cfg["paths"].get("sticks", "bindings/sticks.yaml")).exists()},
            "game": {"prefix": home_short(prefix, self.home), "prefix_exists": prefix.is_dir(),
                     "root": home_short(root, self.home) if root else None, "channels": chans,
                     **game_processes(procs)},
            "service": {**svc, "manual_pids": manual},
            "bridge": ({"up": True, "version": bridge.get("version"), "channel": bridge.get("channel"),
                        "connected": bridge.get("connected"), "frames": bridge.get("frames"),
                        "started": bridge.get("started"),
                        "game_actions": (bridge.get("game_actions") or {}).get("count"),
                        "now": now_from(bridge.get("values") or {}),
                        "links": {k: bridge.get(k) for k in ("org", "missions", *own_plugins())
                                  if isinstance(bridge.get(k), dict)}}
                       if isinstance(bridge, dict) else {"up": False}),
            "companion": {"up": companion_up, "address": f"{c['host']}:{c['port']}", "plugin": companion_on},
            "plugins": plugins,
            "remote": self.remote(cfg, bridge),
            "blackbox": self.blackbox_files(),
            "panel": self.panel_state(),
            "software": self.software(cfg, companion_up),
            "distro": self.distro,
            "job": self.jobs.state(),
        }
        out["attention"] = attention(out, cfg)
        return out


# ------------------------------------------------------------------ the web server
def code_id(project: Path) -> str:
    """Changes when the code of the bridge changes; a setup that runs older code says so on its page."""
    parts = []
    for f in sorted((project / "bridge").rglob("*.py")):          # the plugins' code too
        try:
            parts.append(f"{f.relative_to(project).as_posix()}:{f.stat().st_mtime_ns}")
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
        if path.startswith("/api/keybinds"):
            q = parse_qs(urlsplit(self.path).query)
            arg = lambda k, d="": (q.get(k) or [d])[0]           # noqa: E731
            try:
                if path == "/api/keybinds":
                    return self._json(200, setup.kb_state(arg("channel")))
                if path == "/api/keybinds/table":
                    return self._json(200, setup.kb_table(arg("channel"), arg("ref", "now"), arg("all") == "1"))
                if path == "/api/keybinds/diff":
                    return self._json(200, setup.kb_diff(arg("channel"), arg("a", "now"), arg("b", "now")))
            except (SetupError, keybinds.KeybindsError) as err:
                return self._json(400, {"error": str(err)})
            return self._json(404, {"error": "unknown path"})
        if path.startswith("/api/"):                  # a page of a plugin asks its own code
            name, _, rest = path[5:].partition("/")
            api = setup.page_api(name)
            if api is not None:
                q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                return self._plugin_call(lambda: api.get(rest, q))
        page = path.strip("/").removesuffix(".html")
        if path not in PAGES and page in setup.plugin_pages():
            html = (self.server.page_dir / f"{page}.html").read_text(encoding="utf-8")
            return self._send(200, html.replace("__SETUP_TOKEN__", self.server.token).encode("utf-8"), TYPES[".html"])
        if path in PAGES:
            html = (self.server.page_dir / PAGES[path]).read_text(encoding="utf-8")
            html = html.replace("__SETUP_TOKEN__", self.server.token)
            return self._send(200, html.encode("utf-8"), TYPES[".html"])
        name = path.lstrip("/")
        f = self.server.page_dir / name
        if (name in PAGE_FILES or name in setup.plugin_page_files()) and f.is_file():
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
        # a file you import on a plugin's page (POST /api/<plugin>/import: a hangar export) may be larger
        limit = IMPORT_LIMIT if IMPORT_PATH.match(urlsplit(self.path).path) else 65536
        if not 0 <= size <= limit:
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
            if path == "/api/plugins/try":
                return self._json(200, setup.try_plugin(body.get("id")))
            if path == "/api/devices":
                return self._json(200, setup.set_devices(body))
            if path == "/api/setting":
                return self._json(200, setup.set_setting(body.get("path"), body.get("value")))
            if path == "/api/gamedata":
                return self._json(200, {"job": setup.read_game_data(body.get("channel"))})
            if path == "/api/check":
                return self._json(200, {"job": setup.run_check()})
            if path == "/api/search":
                return self._json(200, {"job": setup.search()})
            if path == "/api/panel":
                op = str(body.get("op") or "")
                if op == "save":
                    return self._json(200, setup.save_windows(body.get("windows")))
                if op == "with_game":
                    return self._json(200, setup.set_with_game(body.get("value")))
                if op == "rescan":
                    return self._json(200, {"message": "Monitors read again.", "panel": {**setup.monitors(fresh=True)}})
                return self._json(200, setup.panel_action(op))
            if path == "/api/blackbox":
                return self._json(200, setup.blackbox_save())
            if path == "/api/plugins":
                if "set" in body:
                    return self._json(200, setup.set_plugins(body.get("set")))
                return self._json(200, setup.set_plugin(body.get("id"), body.get("on") is True))
            if path == "/api/first":
                return self._json(200, setup.first_done())
            if path == "/api/remote/enable":
                return self._json(200, setup.set_remote(body.get("on") is True))
            if path == "/api/remote/pair":
                return self._json(200, setup.remote_pair())
            if path == "/api/remote/cancel":
                return self._json(200, setup.remote_cancel())
            if path.startswith("/api/keybinds/"):
                return self._json(200, setup.kb_post(path.rsplit("/", 1)[1], body))
            if path == "/api/remote/answer":
                return self._json(200, setup.remote_answer(body.get("id"), body.get("allow") is True,
                                                           body.get("buttons") is True))
            if path == "/api/remote/buttons":
                return self._json(200, setup.remote_buttons(body.get("id"), body.get("on") is True))
            if path == "/api/remote/remove":
                return self._json(200, setup.remote_remove(body.get("id")))
            if path.startswith("/api/"):              # a page of a plugin tells its own code
                name, _, rest = path[5:].partition("/")
                api = setup.page_api(name)
                if api is not None:
                    return self._plugin_call(lambda: api.post(rest, body))
        except Busy as err:
            return self._json(409, {"error": str(err)})
        except (SetupError, keybinds.KeybindsError) as err:
            return self._json(400, {"error": str(err)})
        self._json(404, {"error": "unknown path"})

    def _plugin_call(self, fn) -> None:
        """A plugin's page API: a dict back; ValueError (or SetupError) a 400 with its text, LookupError a 404."""
        try:
            return self._json(200, fn())
        except LookupError:
            return self._json(404, {"error": "unknown path"})
        except (ValueError, SetupError, keybinds.KeybindsError) as err:
            return self._json(400, {"error": str(err)})


# ------------------------------------------------------------------ window
def window_command(url: str, profile: Path, which=shutil.which) -> list[str] | None:
    """An app window (Chromium family) or a window of its own (Firefox with its own profile)."""
    if system.IS_WINDOWS:                             # pragma: no cover - Edge is always there
        from .panel import win_browser

        exe = win_browser()
        return [exe, f"--user-data-dir={profile}", f"--app={url}", "--no-first-run", "--no-default-browser-check",
                "--window-size=1240,900"] if exe else None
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
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.detached())
    except OSError as err:
        print(f"Could not open a window ({err}). Open {url} yourself.")
        return None


# ------------------------------------------------------------------ terminal report
def report(st: dict) -> str:
    out = [f"SC Cockpit Relay {st['version']} setup report", f"project: {st['project']}",
           f"config:  {st['config']['file']}" + ("" if st["config"]["exists"] else " (not made yet)"),
           f"channel: {st['config']['channel']}", ""]
    att = st.get("attention") or []                     # the same order as the window: what needs you first
    out.append("Attention needed" if att else "Attention needed: nothing")
    for a in att:
        mark = {"warning": "WARN", "caution": "NOTE", "info": "info"}[a["level"]]
        todo = (a.get("action") or {}).get("copy") or (a.get("action") or {}).get("label") or ""
        out.append(f"  {mark} {a['title']} ({a['where']})" + (f": {todo}" if todo else ""))
    out.append("")
    on = [p["title"] for p in st.get("plugins") or [] if p.get("on")]
    off = [p["title"] for p in st.get("plugins") or [] if not p.get("on")]
    if on or off:
        out += ["Plugins", f"  on:  {', '.join(on) or 'none'}", f"  off: {', '.join(off) or 'none'}", ""]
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
    from .plugins import pages as plugin_pages

    ap.add_argument("--page", choices=("setup", "keybinds", *sorted(plugin_pages())), default="setup",
                    help="open this page (keybinds: your Star Citizen key bindings; the others are pages of "
                         "plugins, only while the plugin is on: missions, what missions pay and your blueprints)")
    args = ap.parse_args(argv)

    setup = Setup(cfg_path=args.config)
    if args.report:
        print(report(setup.status()))
        return 0
    setup_logging(setup)
    port = args.port or int(setup.cfg().get("setup", {}).get("port", 8767))
    if args.page not in ("setup", "keybinds") and args.page not in setup.plugin_pages():
        print(f"The page '{args.page}' comes with a plugin that is off: switch it on under Plugins.")
        args.page = "setup"
    url = f"http://127.0.0.1:{port}/" + ("" if args.page == "setup" else args.page)
    try:
        server = Server(setup, port, config.PROJECT_DIR / "dash")
    except OSError:
        if (http_json(f"http://127.0.0.1:{port}/api/ping") or {}).get("app") == APP:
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
    if hasattr(signal, "SIGHUP"):                     # not on Windows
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


class _CodeOrWarning(logging.Filter):
    """What logs/setup.log keeps: warnings and errors, and the short lines with a code (LOG_CODE)."""

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno >= logging.WARNING or bool(LOG_CODE.match(record.getMessage()))


def setup_logging(setup: "Setup") -> Path | None:
    """The setup window's own log, next to the bridge's (logs/setup.log): the bridge and the setup window are
    two processes, and Python's logging does not support two processes writing one file. 1 MB, 3 old copies,
    the bridge log's format. Warnings still go to the terminal as before."""
    import logging.handlers

    root = logging.getLogger()
    if any(getattr(h, "_sc_setup_log", False) for h in root.handlers):
        return None
    root.setLevel(logging.INFO)
    term = logging.StreamHandler(sys.stderr)
    term.setLevel(logging.WARNING)
    term.setFormatter(logging.Formatter("%(message)s"))
    term._sc_setup_log = True
    root.addHandler(term)
    path = setup.path(str(setup.cfg().get("log", {}).get("file") or "logs/bridge.log")).parent / SETUP_LOG
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    except OSError as err:
        logging.getLogger(__name__).warning("Cannot log to %s: %s", path, err)
        return None
    fh.setLevel(logging.INFO)
    fh.addFilter(_CodeOrWarning())
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    fh._sc_setup_log = True
    root.addHandler(fh)
    return path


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
        if system.IS_WINDOWS:                         # pragma: no cover
            win.terminate()
        else:
            os.killpg(win.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


if __name__ == "__main__":
    sys.exit(main())
