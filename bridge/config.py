"""Load settings from config.yaml, with defaults for everything that is missing."""
from __future__ import annotations

import copy
import os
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
        "follow": True,        # follow the mode buttons on the sticks (read-only)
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
    "setup": {
        "port": 8767,             # setup window: python -m bridge.setup (127.0.0.1 only)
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
    """Read config.yaml (or the given file) and fill in the defaults."""
    p = Path(path) if path else PROJECT_DIR / "config.yaml"
    user = load_yaml(p) if p.exists() else {}
    cfg = deep_merge(DEFAULTS, user)
    if IS_WINDOWS and str(cfg["paths"]["game_root"]).lower().startswith("drive_c"):
        # a config.yaml from the Linux example: on Windows there is no Wine prefix, the game folder is plain
        cfg["paths"]["wine_prefix"], cfg["paths"]["game_root"] = _PREFIX, _GAME_ROOT
    cfg["_file"] = str(p) if p.exists() else None
    return cfg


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
