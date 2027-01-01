"""Load settings from config.yaml, with defaults for everything that is missing."""
from __future__ import annotations

import copy
import os
import re
from pathlib import Path

import yaml

from .system import IS_WINDOWS, default_game_paths

PROJECT_DIR = Path(__file__).resolve().parent.parent
_PREFIX, _GAME_ROOT = default_game_paths()      # a Wine prefix on Linux, the plain game folder on Windows

DEFAULTS: dict = {
    "channel": "LIVE",
    "paths": {
        "wine_prefix": _PREFIX,
        "game_root": _GAME_ROOT,
        "fields": "fields.yaml",
        "ships": "ships.yaml",
        "power": "power.yaml",          # your own start positions of the power pips (bridge/shippower.py)
        "razer": "bindings/razer.yaml",
        "sticks": "bindings/sticks.yaml",
        "razer_routes": "bindings/razer_routes.yaml",
        "schema": "sc.desc",
    },
    "telemetry": {
        "address": "127.0.0.1:2942",
        "reconnect_s": 2.0,
        "no_data_s": 3.0,
        "passphrase": "",          # 5.0; empty: read from the game's profile (bridge/passphrase.py)
    },
    "companion": {
        "host": "127.0.0.1",
        "port": 8000,
        "max_rate_hz": 10,
        "fader_hz": 20,
        "input_hz": 2,
        "timeout_s": 0.5,
        "surface": "",
    },
    "sticks": {
        "follow": False,       # follow the mode buttons on the sticks (read-only); off: 5.0 reports the mode
        "rescan_s": 5.0,       # how often to look again for a stick that was not found (yet)
    },
    "api": {
        "host": "127.0.0.1",
        "port": 8766,
    },
    "thresholds": {
        "hit_threshold": 0.5,
        "pulse_ms": 600,
        "hull_damaged": 75,
        "hull_critical": 25,
        "ignore_after_connect_s": 2.0,
        "boot_quiet_s": 10.0,
        "g_clamp_factor": 3.0,
        "g_clamp_max": 20.0,
        "landing_speed": 30.0,
        "cm_low_fraction": 0.25,
        "qt_spool_estimate_s": 6.0,
        "qt_travel_still_s": 0.5,
        "qt_travel_speed": None,
        "at_limit_s": 1.0,
        "at_limit_tolerance": 0.5,
        "fader_max_margin": 6,
        "caution_rotate_s": 1.0,
        "lamp_debounce_s": 0.5,
        "rad_danger": 80,        # REM/s: above what a normal undersuit clears (~81 REM/s) your suit fills up
        "drugs_warn": 30,        # % drugs in your blood: yellow from here
        "drugs_danger": 50,      # % drugs in your blood: red from here
    },
    "pages": {
        "on_foot": 1,
        "scm": 2,
        "nav": 3,
        "turret": 4,
        "salvage": 5,
        "mining": 6,
        "missile": 7,
        "refuel": 8,
        "work": 9,
        "scan": 10,
        "emotes1": 11,
        "emotes2": 12,
        "emotes3": 13,
        "emotes4": 14,
        "ground": 15,             # ground vehicles, gravlev bikes and boats
    },
    "shields": {
        "scale": "auto",
        "faces": ["front", "back", "left", "right"],
    },
    "joystick": {
        "enabled": True,
        "name": "SC Bridge",
        "keyboard_name": "SC Bridge Keyboard",
        "vjoy_device": 1,          # Windows: which vJoy device is the bridge's joystick
        "vendor": 0x1209,
        "product": 0x0001,
        "axis_max": 1023,
        "invert": [],
        "salvage_sub_scrape": ["scrape", "1", "module1", "scraper"],
        "salvage_sub_tractor": ["tractor", "2", "module2"],
    },
    "faders": {
        "learn": True,         # remember the highest/lowest position of the strips (cache/faders.json)
        "snap": 3,             # this close to the edge counts as all the way
        "left_max": None,      # fixed values win over the learned ones, e.g. left_max: 240
        "left_min": None,
        "right_max": None,
        "right_min": None,
    },
    "dash": {                     # the panel on http://127.0.0.1:<api.port>/dash/ (part of the core)
        "layout": "dashboard.yaml",
        "screens": "screens.yaml",   # screens arranged in the panel itself (bridge/screens.py), not in git
        "max_hz": 10,             # at most this many updates per second to the page
        "models": "models",       # own vehicle models for the wireframe (plugin models; models/README.md)
    },
    # the parts you switch on or off (bridge/plugins/, docs/plugins.md); restart the bridge after a change.
    # The core reads the telemetry, presses keys and serves the panel; the rest is a plugin. Some keep the
    # switch they had: the home-network panel remote.enabled, the key binding backups keybinds.backup, the
    # stick mode buttons sticks.follow
    "plugins": {
        "blackbox": True,         # the black box, the death recap, collisions
        "companion": True,        # Bitfocus Companion: the values to it, its strips back, the Razer pages
        "gamelog": True,          # Game.log: gear and helmet, respawns and notifications, why no telemetry
        "models": True,           # the ship's own shape on the panel (the wireframe block)
        "panelwin": True,         # the panel windows on this PC: with the game, /panel/toggle
        "scan": True,             # the panel's scan block (scan signatures)
        "compass": True,          # the panel's compass block (the heading)
        "party": True,            # your party in the game from Game.log: in one, how many, you lead (no names)
        "details": True,          # the rest of the telemetry on the panel: assists, quantum, surroundings, settings, perf
        "figure": True,           # the panel's body status block on foot: a figure lit by your gear, health and the rest
        "missions": True,         # what the contract you took can still give you in blueprints
        "crafting": True,         # recipes from the game files and a shopping list (the crafting window)
        "stock": True,            # what you hold, filled in by you (the inventory page), for the crafting window
        "wikelo": True,           # Wikelo's collection contracts: what each asks and gives, a tracker (the Wikelo page)
        "fleet": False,           # your ships: pledged, loaner, bought in-game (the fleet page)
        "hangarxplor": False,     # pledged ships from a HangarXPLOR export, imported on the fleet page
        "loaners": False,         # RSI's loaner list for the fleet page (asks a website, only when you press its button)
        "shipprices": False,      # where to buy a ship in the game and for how much, from UEX (asks a website, only on its button)
        "checks": False,          # test checks: log lines with a code and messages on the panel while you test
        "org": False,             # your org and rank as you fill them in (the panel, Companion)
    },
    "remote": {
        "enabled": False,         # the panel on other screens in the home network (off = 127.0.0.1 only)
        "host": "0.0.0.0",        # all network cards; or the address of one of them
        "port": 8768,             # only the panel lives here, with a key per device (python -m bridge.setup)
    },
    "game_actions": {
        "enabled": True,          # 5.0: actions straight through the game (TriggerGameAction) when possible
        "timeout_s": 1.0,
    },
    "panel": {
        "screen": None,           # monitor for python -m bridge.panel (name from --list); empty = the second one
        "windows": "",            # several monitors: "DP-2=vehicle, HDMI-A-1=combat" (monitor=screen), setup window
        "with_game": "off",       # off, show (when Star Citizen starts) or show_hide (and hide when it stops)
    },
    "devices": {                        # your setup (bridge/devices.py), chosen in the first setup
        "chosen": False,
        "count": [],
        "ignore": [],
    },
    "setup": {
        "port": 8767,                   # setup window: python -m bridge.setup (127.0.0.1 only)
        "done": False,                  # the first setup was gone through (/first)
    },
    "keybinds": {
        "backup": True,           # a backup of actionmaps.xml in backups/keybinds/ after every change
    },
    "keys": {
        "tap_ms": 60,
        "modifier_gap_ms": 15,
        "max_hold_s": 10.0,
        "refocus_game": True,     # before a key from the panel: give Star Citizen the focus (KDE)
    },
    "log": {
        "file": "logs/bridge.log",
        "level": "INFO",
    },
    "org": {                    # plugin org: your org as you fill it in (the setup window, card Your org)
        "sid": "",              # its short name (SID), as RSI shows it
        "org_name": "",         # its name
        "rank": "",             # your rank in it
    },
    "identity": {               # who you are in the game: only in memory, never in a file (bridge/privacy.py)
        "handle": "",           # your handle, for when neither the telemetry nor Game.log says it
        "show": False,          # true: the panel and Companion get it as sc_handle
    },
}


def deep_merge(base: dict, extra: dict | None) -> dict:
    """Merge 'extra' into a copy of 'base' (nested dicts are merged)."""
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load(path: str | os.PathLike | None = None) -> dict:
    """Read config.yaml (or the given file) and fill in the defaults. The file may be laid out the new way
    (core and plugins apart) or the old way, or a mix: see to_internal()."""
    p = Path(path) if path else PROJECT_DIR / "config.yaml"
    user = load_yaml(p) if p.exists() else {}
    inside, moved = to_internal(user)
    cfg = deep_merge(defaults(), inside)
    cfg["_moved"] = moved
    if IS_WINDOWS and str(cfg["paths"]["game_root"]).lower().startswith("drive_c"):
        # a config.yaml from the Linux example: on Windows there is no Wine prefix, the game folder is plain
        cfg["paths"]["wine_prefix"], cfg["paths"]["game_root"] = _PREFIX, _GAME_ROOT
    cfg["_file"] = str(p) if p.exists() else None
    return cfg


# ------------------------------------------------------------------ the file's layout (since December 2026)
# config.yaml is laid out in three parts: what matters most (channel, paths), the core (telemetry, keys,
# joystick, game_actions, dash, api, identity, advanced: {...}) and plugins: {<name>: {enabled: ..., its
# own settings}}. Inside, the bridge keeps the sections it always had (DEFAULTS), so the code reads
# cfg["companion"]["port"] as before; an older config.yaml, or a mix, works too. In both layouts the newer
# place wins. python -m bridge.config --migrate turns an older file into this layout.
SWITCHES = {"remote": ("remote", "enabled"), "keybinds": ("keybinds", "backup"), "sticks": ("sticks", "follow")}
SECTIONS = {"panelwin": "panel"}                 # a plugin whose settings live in a section of another name
SPECIAL = {                                      # (plugin, key) in the file -> where it lives inside
    ("companion", "pages"): ("pages",),
    ("companion", "faders"): ("faders",),
    ("companion", "fader_max_margin"): ("thresholds", "fader_max_margin"),
    ("models", "folder"): ("dash", "models"),
}
ADVANCED = {                                     # advanced.<group> in the file -> section inside, its keys
    "hits_and_hull": ("thresholds", ("hit_threshold", "pulse_ms", "hull_damaged", "hull_critical",
                                     "ignore_after_connect_s", "boot_quiet_s")),
    "warnings": ("thresholds", ("landing_speed", "cm_low_fraction", "lamp_debounce_s", "caution_rotate_s",
                                "g_clamp_factor", "g_clamp_max", "at_limit_s", "at_limit_tolerance",
                                "rad_danger", "drugs_warn", "drugs_danger")),
    "quantum_4x": ("thresholds", ("qt_spool_estimate_s", "qt_travel_still_s", "qt_travel_speed")),
    "reading": ("shields", ("scale", "faces")),
    "log": ("log", ("file", "level")),
}
CORE = ("telemetry", "keys", "joystick", "game_actions", "dash", "api", "identity", "devices", "setup")
OLD = {                                          # older places, and where they went
    "companion": "plugins.companion", "pages": "plugins.companion.pages",
    "faders": "plugins.companion.faders", "remote": "plugins.remote", "panel": "plugins.panelwin",
    "keybinds": "plugins.keybinds (backup is now enabled)", "sticks": "plugins.sticks (follow is now enabled)",
    "thresholds": "advanced (hits_and_hull, warnings, quantum_4x)", "shields": "advanced.reading",
    "log": "advanced.log",
}
GONE = {"audio": "the volume plugin left the bridge on 10-12-2026"}
PLUGIN_ORDER = ("companion", "gamelog", "blackbox", "panelwin", "models", "scan", "compass", "details", "figure", "party", "missions", "crafting", "stock",
                "wikelo", "fleet", "keybinds", "sticks", "remote", "org", "hangarxplor", "loaners", "shipprices", "checks")
OWN_SECTIONS = ("org",)                            # plugins whose settings are a section of their own name, inside too


def _own() -> dict:
    """The plugins of private/plugins/: the core does not know them, they bring their settings along."""
    from .plugins import own

    return own()


def defaults() -> dict:
    """DEFAULTS, with the switch and the settings of the plugins in private/plugins/."""
    extra = _own()
    if not extra:
        return DEFAULTS
    return deep_merge(DEFAULTS, {"plugins": {n: c.default for n, c in extra.items()},
                                 **{n: dict(c.own_settings) for n, c in extra.items() if c.own_settings}})


def _sections_of(tree: dict) -> set[str]:
    """Sections of their own name: known here, brought by a plugin of your own, or of a plugin in the file that
    is not here (its settings stay with its switch, for when it is back)."""
    listed = tree.get("plugins") if isinstance(tree.get("plugins"), dict) else {}
    taken = {*CORE, *SWITCHES, *SECTIONS, *SECTIONS.values(), "companion"}
    return {*OWN_SECTIONS, *_own(), *(n for n in listed if isinstance(tree.get(n), dict))} - taken


def _put(out: dict, path: tuple, value) -> None:
    node = out
    for key in path[:-1]:
        if not isinstance(node.get(key), dict):
            node[key] = {}
        node = node[key]
    if isinstance(value, dict) and isinstance(node.get(path[-1]), dict):
        node[path[-1]] = deep_merge(node[path[-1]], value)
    else:
        node[path[-1]] = copy.deepcopy(value)


def switch_place(name: str) -> tuple:
    """Where a plugin's on/off lives inside (bridge.plugins.Plugin.switch says the same)."""
    return SWITCHES.get(name, ("plugins", name))


def to_internal(user: dict) -> tuple[dict, list[str]]:
    """A config.yaml (new layout, old layout or a mix) as the sections the bridge reads, and a line for
    every older place it found (for --check)."""
    out: dict = {}
    moved: list[str] = []
    user = user if isinstance(user, dict) else {}
    for key, value in user.items():                       # first everything at its older place
        if key in ("plugins", "advanced"):
            continue
        if key in OLD:
            moved.append(f"{key}: moves to {OLD[key]}")
        elif key in GONE:
            moved.append(f"{key}: not used any more ({GONE[key]}); you can remove it")
        elif key == "dash" and isinstance(value, dict) and "models" in value:
            moved.append("dash.models: moves to plugins.models.folder")
        _put(out, (key,), value)
    for name, value in (user.get("plugins") or {}).items():   # then the new places, which win
        if not isinstance(value, dict):
            _put(out, switch_place(name), value)               # plugins: {name: true} as before
            continue
        for k, v in value.items():
            if k == "enabled":
                _put(out, switch_place(name), v)
            elif (name, k) in SPECIAL:
                _put(out, SPECIAL[(name, k)], v)
            else:
                _put(out, (SECTIONS.get(name, name), k), v)
    for group, value in (user.get("advanced") or {}).items():
        section = ADVANCED.get(group, ("thresholds", ()))[0]
        if isinstance(value, dict):
            _put(out, (section,), value)
    return out, moved


def place_in_file(path: tuple, user: dict | None = None) -> tuple:
    """Where a setting goes in config.yaml: its new place, unless the file still has the older one (then
    there, so a file is never half one way and half the other for one setting)."""
    user = user if isinstance(user, dict) else {}
    new = _new_place(path, user)
    if len(new) > 2 and new[0] == "plugins" and new[2:] != ("enabled",):
        own = (user.get("plugins") or {}).get(new[1])
        if own is not None and not isinstance(own, dict):     # plugins: {name: true}: its settings stay put
            return path
    return new


def _new_place(path: tuple, user: dict) -> tuple:
    head = path[0]
    if head == "plugins" and len(path) == 2:                      # a switch
        name = path[1]
        if not isinstance((user.get("plugins") or {}).get(name, {}), dict):
            return path
        return ("plugins", name, "enabled")
    for name, (section, key) in SWITCHES.items():
        if path == (section, key):
            return path if isinstance(user.get(section), dict) else ("plugins", name, "enabled")
    if head in OLD and isinstance(user.get(head), dict):
        return path
    if head == "dash" and path[1:] == ("models",):
        return path if "models" in (user.get("dash") or {}) else ("plugins", "models", "folder")
    if head in ("thresholds", "shields", "log"):
        for group, (section, keys) in ADVANCED.items():
            if section == head and (path[1] in keys or (head != "thresholds")):
                return ("advanced", group) + path[1:]
        if path[1:] == ("fader_max_margin",):
            return ("plugins", "companion", "fader_max_margin")
        return ("advanced", "warnings") + path[1:]
    if head in ("pages", "faders"):
        return ("plugins", "companion", head) + path[1:]
    if head == "companion":
        return ("plugins", "companion") + path[1:]
    for name, section in SECTIONS.items():
        if head == section:
            return ("plugins", name) + path[1:]
    if (head in PLUGIN_ORDER or head in _sections_of(user) or head in (user.get("plugins") or {})) \
            and head not in CORE:                          # a plugin's own section: remote, org …
        return ("plugins", head) + path[1:]
    return path


def to_file(user: dict) -> dict:
    """An older config.yaml as the new layout: the same settings (only the ones the file has), at their
    new places, in the order of the file: what matters most, the core, advanced, plugins."""
    inside, _ = to_internal(user)
    out: dict = {}
    for key in ("channel", "paths"):
        if key in inside:
            out[key] = inside[key]
    for key in CORE:
        if key in inside:
            value = copy.deepcopy(inside[key])
            if key == "dash" and isinstance(value, dict):
                value.pop("models", None)
                value.pop("enabled", None)
            if value != {}:
                out[key] = value
    advanced: dict = {}
    for group, (section, keys) in ADVANCED.items():
        part = inside.get(section) or {}
        got = {k: part[k] for k in part if k in keys or (section != "thresholds")}
        if got:
            advanced[group] = got
    rest = {k: v for k, v in (inside.get("thresholds") or {}).items()
            if not any(k in keys for _s, keys in ADVANCED.values()) and k != "fader_max_margin"}
    if rest:
        advanced.setdefault("warnings", {}).update(rest)
    if advanced:
        out["advanced"] = advanced
    plugins: dict = {}
    for name, on in (inside.get("plugins") or {}).items():
        plugins.setdefault(name, {})["enabled"] = on
    for name, (section, key) in SWITCHES.items():
        part = dict(inside.get(section) or {})
        if key in part:
            plugins.setdefault(name, {})["enabled"] = part.pop(key)
        if part:
            plugins.setdefault(name, {}).update(part)
    for name, section in SECTIONS.items():
        if inside.get(section):
            plugins.setdefault(name, {}).update(inside[section])
    if inside.get("companion"):
        plugins.setdefault("companion", {}).update(inside["companion"])
    own_sections = _sections_of(inside)
    for name in sorted(own_sections):                     # a newer plugin with a section of its own name
        if isinstance(inside.get(name), dict) and inside[name]:
            plugins.setdefault(name, {}).update(inside[name])
    for (name, key), where in SPECIAL.items():
        node = inside
        for part in where:
            node = node.get(part) if isinstance(node, dict) else None
        if node is not None and node != {}:
            plugins.setdefault(name, {})[key] = node
    if plugins:
        order = {n: i for i, n in enumerate(PLUGIN_ORDER)}
        out["plugins"] = dict(sorted(plugins.items(), key=lambda kv: (order.get(kv[0], len(order)), kv[0])))
    known = {"channel", "paths", "plugins", "advanced", "thresholds", "shields", "log", "pages", "faders",
             "companion", "remote", "keybinds", "sticks", *CORE, *SECTIONS.values(), *own_sections}
    for key, value in inside.items():                     # anything else stays, at the end
        if key not in known:
            out[key] = value
    return out


def _scalar(value) -> str:
    text = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=10 ** 6).strip()
    return text[:-4].rstrip() if text.endswith("\n...") else text


def _emit(data: dict, path: tuple = (), indent: int = 0) -> list[str]:
    """One line per setting, nested blocks for sections, the line of bridge/settings.py as a comment."""
    from .settings import help_for

    lines = []
    for key, value in data.items():
        here = path + (str(key),)
        note = help_for(".".join(here))
        head = " " * indent + f"{key}:"
        if isinstance(value, dict) and value:
            lines.append(head if not note else f"{head:<40} # {note}")
            lines.extend(_emit(value, here, indent + 2))
        else:
            line = f"{head} {_scalar(value)}"
            lines.append(line if not note else f"{line:<40} # {note}")
    return lines


def file_text(data: dict) -> str:
    """The new layout as text, with a heading per part and a comment per setting."""
    parts = [("Most important: your game channel and where the game is", ("channel", "paths")),
             ("The core: always on", CORE),
             ("Advanced: rarely changed; the defaults come from recordings of the game", ("advanced",)),
             ("Plugins: one block each, with enabled and its own settings (bridge/plugins/<kind>/<name>/README.md)",
              ("plugins",))]
    text = ["# Settings of SC Cockpit Relay. Anything missing here gets the default from bridge/config.py.\n"]
    used = set()
    for title, keys in parts:
        block = {k: data[k] for k in keys if k in data}
        used.update(block)
        if block:
            text.append(f"\n# --- {title}\n" + "\n".join(_emit(block)) + "\n")
    rest = {k: v for k, v in data.items() if k not in used}
    if rest:
        text.append("\n# --- Not used by the bridge (left as it was)\n" + "\n".join(_emit(rest)) + "\n")
    return "".join(text)


def migrate(path: Path, write: bool = False, backups: Path | None = None) -> tuple[str, Path | None]:
    """config.yaml in the new layout: (the new text, the backup made). Writes only with write=True, after
    a dated backup, and only when the new file gives the bridge the very same settings."""
    import datetime as dt

    old_text = path.read_text(encoding="utf-8")
    user = yaml.safe_load(old_text) or {}
    new_text = file_text(to_file(user))
    same = deep_merge(DEFAULTS, to_internal(user)[0]) == deep_merge(DEFAULTS, to_internal(yaml.safe_load(new_text))[0])
    if not same:
        raise ValueError("the new layout would not give the same settings; nothing was changed")
    if not write:
        return new_text, None
    folder = backups or resolve("backups/config")
    folder.mkdir(parents=True, exist_ok=True)
    backup = folder / f"config-{dt.datetime.now():%Y%m%d-%H%M%S}.yaml"
    backup.write_text(old_text, encoding="utf-8")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new_text, encoding="utf-8")
    os.replace(tmp, path)
    return new_text, backup


SECRETS = ("passphrase", "url")                 # never printed: the telemetry passphrase, a plugin's secret address


def _hide_secrets(line: str) -> str:
    return re.sub(r"\b(" + "|".join(SECRETS) + r"):(\s*)[^\s#].*", r"\1:\2<hidden>", line)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import difflib

    ap = argparse.ArgumentParser(prog="python -m bridge.config",
                                 description="config.yaml in the new layout: the core and the plugins apart")
    ap.add_argument("--migrate", action="store_true", help="show how config.yaml looks in the new layout")
    ap.add_argument("--write", action="store_true", help="with --migrate: save it (a dated backup comes first)")
    ap.add_argument("--config", help="another file than config.yaml")
    args = ap.parse_args(argv)
    path = Path(args.config) if args.config else PROJECT_DIR / "config.yaml"
    if not args.migrate:
        ap.print_help()
        return 0
    if not path.exists():
        print(f"{path} does not exist: nothing to move (config.example.yaml is already in the new layout).")
        return 1
    try:
        new_text, backup = migrate(path, write=args.write)
    except (ValueError, yaml.YAMLError, OSError) as err:
        print(f"Not moved: {err}")
        return 1
    old = path.read_text(encoding="utf-8") if not args.write else backup.read_text(encoding="utf-8")
    for line in difflib.unified_diff(old.splitlines(), new_text.splitlines(), str(path), "new layout",
                                     lineterm="", n=1):
        print(_hide_secrets(line))
    for note in to_internal(yaml.safe_load(old) or {})[1]:
        print(f"  {note}")
    if args.write:
        print(f"Saved. The old file is kept as {backup}.")
    else:
        print("Nothing was written. Save it with: python -m bridge.config --migrate --write")
    return 0


def per_channel(rel: str, channel: str | None) -> str:
    """Name for another channel: sc.desc -> sc-PTU.desc, cache/sc -> cache/sc-PTU (LIVE stays the same)."""
    if not channel or channel.upper() == "LIVE":
        return str(rel)
    p = Path(rel)
    return str(p.with_name(f"{p.stem}-{channel.upper()}{p.suffix}"))


def channel_path(cfg: dict, rel: str, fallback: bool = True) -> Path:
    """The file of the active channel; if it does not exist (yet), the LIVE one (as a fallback)."""
    own = resolve(per_channel(rel, cfg.get("channel")))
    if own.exists() or not fallback:
        return own
    return resolve(rel)


def resolve(path: str | os.PathLike, base: Path = PROJECT_DIR) -> Path:
    """Path from the config: expand ~, relative paths from the project folder."""
    p = Path(os.path.expanduser(str(path)))
    return p if p.is_absolute() else base / p


def find_ci(base: Path, *parts: str) -> Path | None:
    """Find a path case-insensitively (Wine folders have varying capitals on Linux)."""
    cur = base
    if not cur.exists():
        return None
    for part in parts:
        for sub in Path(part).parts:
            exact = cur / sub
            if exact.exists():
                cur = exact
                continue
            try:
                match = next((c for c in cur.iterdir() if c.name.lower() == sub.lower()), None)
            except (NotADirectoryError, PermissionError):
                return None
            if match is None:
                return None
            cur = match
    return cur


def game_dir(cfg: dict) -> Path | None:
    """Folder of the chosen channel (LIVE or PTU), or None if it does not exist.
    On Windows wine_prefix is empty and game_root the full folder (C:/Program Files/...)."""
    prefix = resolve(cfg["paths"]["wine_prefix"] or "/")
    return find_ci(prefix, cfg["paths"]["game_root"], cfg["channel"])


if __name__ == "__main__":
    raise SystemExit(main())
