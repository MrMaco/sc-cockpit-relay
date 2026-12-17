"""What every setting in config.yaml is for: one line each, by its place in the file (new layout).

config.yaml carries these as comments (python -m bridge.config --migrate writes them), and the setup
window shows them next to each setting. A setting of a plugin is "plugins.<name>.<key>"; one that every
plugin has, "plugins.*.enabled". tests/test_config_layout.py checks that every default has a line here.
"""
from __future__ import annotations

import re

HELP: dict[str, str] = {
    # what matters most
    "channel": "LIVE or PTU: the game folder, schema and routes the bridge follows",
    "paths": "where things are; relative paths start in the project folder",
    "paths.wine_prefix": "Linux: the game's Wine prefix (LUG helper default); empty on Windows",
    "paths.game_root": "the StarCitizen folder (inside the prefix on Linux)",
    "paths.schema": "the telemetry schema: python -m bridge.schema makes it",
    "paths.fields": "which telemetry field becomes which value",
    "paths.ships": "your own notes per ship (power, modules)",
    "paths.power": "your own start positions of the power pips",
    "paths.razer": "the actions behind the buttons",
    "paths.sticks": "the mode buttons on your sticks",
    "paths.razer_routes": "which button of the button device goes where",
    # the core
    "telemetry": "the game's telemetry stream",
    "telemetry.address": "where the game serves its telemetry",
    "telemetry.reconnect_s": "try again this often while the game is closed",
    "telemetry.no_data_s": "this long without data counts as no link (loading screen, menu)",
    "telemetry.passphrase": "5.0; leave it empty: the bridge reads it from the game's profile. A secret",
    "keys": "pressing keys",
    "keys.tap_ms": "how long a key is pressed on a tap",
    "keys.modifier_gap_ms": "pause between Ctrl/Alt and the key (Wine misses them otherwise)",
    "keys.max_hold_s": "safety: a key held longer than this is let go",
    "keys.refocus_game": "before a key from the panel: give Star Citizen the focus (KDE)",
    "joystick": "the bridge's own virtual joystick",
    "joystick.enabled": "make the virtual joystick (SC Bridge)",
    "joystick.name": "its name in actionmaps.xml",
    "joystick.keyboard_name": "the name of its keyboard",
    "joystick.vjoy_device": "Windows: the vJoy device that is the bridge's joystick",
    "joystick.vendor": "its USB vendor id",
    "joystick.product": "its USB product id",
    "joystick.axis_max": "the highest value of an axis",
    "joystick.invert": "axes that run the wrong way, e.g. [x]",
    "joystick.salvage_sub_scrape": "names of the salvage scraper mode",
    "joystick.salvage_sub_tractor": "names of the salvage tractor mode",
    "game_actions": "5.0: buttons straight through the game",
    "game_actions.enabled": "press through the game when it can (TriggerGameAction)",
    "game_actions.timeout_s": "how long to wait for the game's answer",
    "dash": "the panel on this PC",
    "dash.layout": "the panel's blocks and screens",
    "dash.screens": "screens you arranged in the panel itself",
    "dash.max_hz": "at most this many updates a second to the page",
    "api": "the bridge's endpoints",
    "api.host": "always 127.0.0.1: the bridge refuses anything else",
    "api.port": "the endpoints and the panel: http://127.0.0.1:<port>/dash/",
    "identity": "who you are in the game: only in memory, never in a file",
    "identity.handle": "your handle, for when neither the telemetry nor Game.log says it",
    "identity.show": "true: the panel and Companion get it as sc_handle",
    "devices": "your setup: the devices that count (chosen in the first setup)",
    "devices.chosen": "true once you chose; until then the setup window asks once",
    "devices.count": "belong to your setup: a notice when one is missing",
    "devices.ignore": "connected sometimes, but not part of your setup: no notice",
    "setup": "the setup window",
    "setup.port": "its port: python -m bridge.setup",
    "setup.done": "true after the first setup; false shows it again",
    # advanced
    "advanced": "rarely changed; the defaults come from recordings of the game",
    "advanced.hits_and_hull": "hits and hull",
    "advanced.hits_and_hull.hit_threshold": "shield drop in one frame (percentage points) that counts as a hit (5.0)",
    "advanced.hits_and_hull.pulse_ms": "how long a hit stays lit",
    "advanced.hits_and_hull.hull_damaged": "below this % the hull is damaged (amber)",
    "advanced.hits_and_hull.hull_critical": "below this % the hull is critical (red)",
    "advanced.hits_and_hull.ignore_after_connect_s": "no hits this long after the link comes",
    "advanced.hits_and_hull.boot_quiet_s": "no alarm after boarding while the shields come up",
    "advanced.warnings": "warnings",
    "advanced.warnings.landing_speed": "m/s: gear out above this speed warns",
    "advanced.warnings.cm_low_fraction": "countermeasures are almost out below this part of what you had",
    "advanced.warnings.lamp_debounce_s": "a warning lamp counts after this long (no flashes at power-up)",
    "advanced.warnings.caution_rotate_s": "MASTER CAUTION changes its text this often",
    "advanced.warnings.g_clamp_factor": "G above this many times the max ...",
    "advanced.warnings.g_clamp_max": "... or above this many G: a collision spike, shown as !!",
    "advanced.warnings.at_limit_s": "speed this long the same with the limiter on: at the limit",
    "advanced.warnings.at_limit_tolerance": "m/s of give for 'the same'",
    "advanced.warnings.rad_danger": "REM/s: radiation above what an undersuit clears",
    "advanced.warnings.drugs_warn": "% drugs in your blood: yellow from here",
    "advanced.warnings.drugs_danger": "% drugs in your blood: red from here",
    "advanced.quantum_4x": "quantum, only for 4.x (5.0 sends the real state)",
    "advanced.quantum_4x.qt_spool_estimate_s": "this long after switching to NAV counts as spooling (an estimate)",
    "advanced.quantum_4x.qt_travel_still_s": "speed frozen this long without G: a quantum jump",
    "advanced.quantum_4x.qt_travel_speed": "optional: above this speed you are always in quantum",
    "advanced.reading": "reading the telemetry",
    "advanced.reading.scale": "5.0 sends shields and hull as 0-1 or 0-100; auto decides",
    "advanced.reading.faces": "the order of the shield faces in the telemetry",
    "advanced.log": "the bridge's log",
    "advanced.log.file": "where the bridge writes what it does",
    "advanced.log.level": "INFO is enough; DEBUG to hunt a fault",
    # plugins
    "plugins": "one block each: enabled, and its own settings",
    "plugins.*.enabled": "on or off; the bridge restarts to apply it",
    "plugins.companion.host": "where Companion runs",
    "plugins.companion.port": "Companion's web port",
    "plugins.companion.max_rate_hz": "at most this many updates a second per value",
    "plugins.companion.fader_hz": "read the strips this often",
    "plugins.companion.input_hz": "read the work mode this often",
    "plugins.companion.timeout_s": "how long to wait for Companion",
    "plugins.companion.surface": "optional: your button device in Companion (for the page trigger)",
    "plugins.companion.pages": "page numbers in Companion (sc_page)",
    "plugins.companion.faders": "the strips: learn their range, how close counts as the edge, fixed values",
    "plugins.companion.fader_max_margin": "this close to the top counts as all the way",
    "plugins.panelwin.screen": "the monitor for one panel window (empty: the second one)",
    "plugins.panelwin.windows": "several monitors, e.g. \"DP-2=vehicle, HDMI-A-1=combat\"",
    "plugins.panelwin.with_game": "off, show (when Star Citizen starts) or show_hide (and hide it when it stops)",
    "plugins.remote.host": "which network card (0.0.0.0: all)",
    "plugins.remote.port": "only the panel lives here, with a key per device",
    "plugins.sticks.rescan_s": "look again this often for a stick that was not found",
    "plugins.models.folder": "your own vehicle models",
    "plugins.discord.app_id": "the Application ID of your own Discord app (Discord Developer Portal)",
    "plugins.discord.share": "what goes out: ship, doing, playtime, location, org; never your handle",
    "plugins.discord.every_s": "at most one change this often (not below 15)",
    "plugins.discord.image": "optional: an image you uploaded to your Discord app (Rich Presence art)",
    "plugins.webhook.url": "the address; a secret like a password, never in the log",
    "plugins.webhook.events": "which moments: dead, downed, respawn, spawn, enter_seat, leave_seat, contract_done, qt_arrived",
    "plugins.webhook.share": "what goes with it: ship, doing, playtime, location, org; never your handle",
}


def help_for(path: str) -> str | None:
    """The line for a place in the file ('plugins.blackbox.enabled' also finds 'plugins.*.enabled')."""
    if path in HELP:
        return HELP[path]
    parts = path.split(".")
    if len(parts) >= 3 and parts[0] == "plugins":
        return HELP.get(".".join(["plugins", "*"] + parts[2:]))
    return None


# ------------------------------------------------------------------ the setup window's settings
# which settings the window shows where, as places inside the bridge (bridge/config.py: DEFAULTS); the
# window changes only these (anything else stays a line in config.yaml)
CORE_SECTIONS: dict[str, list[tuple[str, ...]]] = {
    "telemetry": [("telemetry", "address"), ("telemetry", "reconnect_s"), ("telemetry", "no_data_s"),
                  ("identity", "show")],
    "keys": [("keys", "tap_ms"), ("keys", "modifier_gap_ms"), ("keys", "max_hold_s"), ("keys", "refocus_game"),
             ("joystick", "enabled"), ("joystick", "name"), ("game_actions", "enabled"),
             ("game_actions", "timeout_s")],
    "dash": [("dash", "layout"), ("dash", "max_hz")],
}
PLUGIN_SETTINGS: dict[str, list[tuple[str, ...]]] = {
    "companion": [("companion", "host"), ("companion", "port"), ("companion", "surface"),
                  ("companion", "max_rate_hz"), ("companion", "fader_hz"), ("companion", "input_hz")],
    "remote": [("remote", "port"), ("remote", "host")],
    "sticks": [("sticks", "rescan_s")],
    "models": [("dash", "models")],
    "discord": [("discord", "app_id"), ("discord", "share"), ("discord", "every_s"), ("discord", "image")],
    "webhook": [("webhook", "url"), ("webhook", "events"), ("webhook", "share")],
}
SECRET = {("webhook", "url")}             # shown as set or not, never again as text (bridge/plugins/links/webhook)


def multi_choices(path: tuple) -> list[dict] | None:
    """The items of a list setting you pick from (what goes out, which moments): [{id, label, example}]."""
    if path[-1] == "share" and path[0] in ("discord", "webhook"):
        from .plugins.share import ITEMS

        return [{"id": k, "label": label, "example": ex} for k, (label, ex, _) in ITEMS.items()]
    if path == ("webhook", "events"):
        from .plugins.links.webhook import EVENTS

        return [{"id": k, "label": text, "example": k} for k, text in EVENTS.items()]
    return None
PAGES = ("pages",)                       # every page number of Companion is a setting of its own
GROUP_TITLES = {"hits_and_hull": "Hits and hull", "warnings": "Warnings", "quantum_4x": "Quantum (only 4.x)",
                "reading": "Reading the telemetry", "log": "Log"}
CHOICES = {("shields", "scale"): ["auto", "01", "100"], ("log", "level"): ["DEBUG", "INFO", "WARNING", "ERROR"]}
LABELS = {
    "hit_threshold": "Hit threshold", "pulse_ms": "A hit stays lit", "hull_damaged": "Hull damaged below",
    "hull_critical": "Hull critical below", "ignore_after_connect_s": "Quiet after the link comes",
    "boot_quiet_s": "Quiet after boarding", "landing_speed": "Landing speed", "cm_low_fraction": "Countermeasures low",
    "lamp_debounce_s": "Lamp filter", "caution_rotate_s": "MASTER CAUTION changes", "g_clamp_factor": "Collision spike: G times the max",
    "g_clamp_max": "Collision spike: G above", "at_limit_s": "At the limit after", "at_limit_tolerance": "At the limit: give",
    "rad_danger": "Radiation danger", "drugs_warn": "Drugs: yellow from", "drugs_danger": "Drugs: red from",
    "qt_spool_estimate_s": "Spooling takes", "qt_travel_still_s": "A jump after standing still",
    "qt_travel_speed": "Always quantum above", "scale": "Scale of shields and hull", "faces": "Order of the shield faces",
    "file": "Log file", "level": "Detail", "address": "Address", "reconnect_s": "Try again every",
    "no_data_s": "No link after", "tap_ms": "A tap lasts", "modifier_gap_ms": "Pause after Ctrl/Alt",
    "max_hold_s": "Let a key go after", "refocus_game": "Focus the game first", "enabled": "On",
    "name": "Name in the game", "timeout_s": "Wait for the game", "layout": "Layout file", "max_hz": "Updates a second",
    "host": "Address", "port": "Port", "surface": "Your button device in Companion", "max_rate_hz": "Updates a second per value",
    "fader_hz": "Read the strips", "input_hz": "Read the work mode", "rescan_s": "Look for sticks every",
    "models": "Folder with your own models",
    "app_id": "Application ID", "share": "What goes out", "every_s": "At most one change every", "image": "Image",
    "url": "Address", "events": "Moments",
}
UNITS = (("_ms", "ms"), ("_hz", "per second"), ("_s", "s"))


def _label(path: tuple) -> str:
    key = path[-1]
    if path[0] == "pages":
        return key.replace("_", " ")
    if path == ("game_actions", "enabled"):
        return "Buttons through the game (5.0)"
    if path == ("joystick", "enabled"):
        return "Virtual joystick"
    if path == ("identity", "show"):
        return "Your handle to Companion (sc_handle)"
    if path == ("joystick", "name"):
        return "Its name in the game"
    return LABELS.get(key, key.replace("_", " ").capitalize())


def _unit(path: tuple) -> str:
    for suffix, unit in UNITS:
        if path[-1].endswith(suffix):
            return unit
    return {"hull_damaged": "%", "hull_critical": "%", "landing_speed": "m/s", "at_limit_tolerance": "m/s",
            "qt_travel_speed": "m/s", "rad_danger": "REM/s", "drugs_warn": "%", "drugs_danger": "%",
            "hit_threshold": "points", "g_clamp_max": "G", "g_clamp_factor": "×"}.get(path[-1], "")


def _kind(path: tuple, default) -> str:
    if path in SECRET:
        return "secret"
    if multi_choices(path) is not None:
        return "multi"
    if path in CHOICES:
        return "choice"
    if isinstance(default, bool):
        return "bool"
    if isinstance(default, int):
        return "int"
    if isinstance(default, float):
        return "float"
    if isinstance(default, list):
        return "list"
    if default is None:
        return "number" if path[-1] in ("qt_travel_speed",) else "text"
    return "text"


def _get(tree: dict, path: tuple):
    for part in path:
        tree = tree.get(part) if isinstance(tree, dict) else None
    return tree


def editable() -> set[tuple]:
    """Every place the window may change."""
    from .config import ADVANCED, DEFAULTS

    out = {p for ps in CORE_SECTIONS.values() for p in ps} | {p for ps in PLUGIN_SETTINGS.values() for p in ps}
    out |= {("pages", k) for k in DEFAULTS["pages"]}
    for section, keys in ADVANCED.values():
        out |= {(section, k) for k in keys}
    return out


def one(cfg: dict, path: tuple) -> dict:
    """One setting for the window: where it is, what it is called and for, its value and its default."""
    from .config import DEFAULTS, place_in_file

    default = _get(DEFAULTS, path)
    value = _get(cfg, path)
    file_place = ".".join(place_in_file(path, {}))
    kind = _kind(path, default)
    out = {"path": ".".join(path), "file": file_place, "label": _label(path), "help": help_for(file_place) or "",
           "unit": _unit(path), "kind": kind, "choices": multi_choices(path) if kind == "multi" else CHOICES.get(path),
           "value": value, "default": default, "changed": value != default}
    if kind == "secret":                         # never back out to the window: only whether it is set
        out.update(value="", default="", set=bool(value), changed=bool(value))
    return out


def describe(cfg: dict) -> dict:
    """All the window's settings: the core's sections, advanced in its groups, and per plugin."""
    from .config import ADVANCED, DEFAULTS

    advanced = [{"id": group, "title": GROUP_TITLES.get(group, group),
                 "settings": [one(cfg, (section, k)) for k in keys if k in DEFAULTS.get(section, {})]}
                for group, (section, keys) in ADVANCED.items()]
    plugins = {name: [one(cfg, p) for p in ps] for name, ps in PLUGIN_SETTINGS.items()}
    plugins["companion"] += [one(cfg, ("pages", k)) for k in DEFAULTS["pages"]]
    return {"core": {name: [one(cfg, p) for p in ps] for name, ps in CORE_SECTIONS.items()},
            "advanced": advanced, "plugins": plugins}


def coerce(path: str, raw):
    """A value from the window for a setting, checked against what its default is. Raises ValueError."""
    from .config import DEFAULTS

    parts = tuple(str(path or "").split("."))
    if parts not in editable():
        raise ValueError(f"'{path}' cannot be changed here; it stays in config.yaml")
    default = _get(DEFAULTS, parts)
    kind = _kind(parts, default)
    text = "" if raw is None else str(raw).strip()
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        raise ValueError("on or off")
    if kind == "choice":
        if text not in CHOICES[parts]:
            raise ValueError("one of " + ", ".join(CHOICES[parts]))
        return text
    if kind == "multi":
        ids = [c["id"] for c in multi_choices(parts)]
        items = [str(x).strip() for x in raw] if isinstance(raw, list) else [p.strip() for p in text.split(",")]
        items = [x for x in items if x]
        wrong = [x for x in items if x not in ids]
        if wrong:
            raise ValueError(f"unknown: {', '.join(wrong)}; one or more of {', '.join(ids)}")
        return [x for x in ids if x in items]          # in the window's order, each once
    if kind == "secret":
        if not text:
            return ""
        if not re.fullmatch(r"https?://[^\s/]+\S{0,490}", text):
            raise ValueError("an address that starts with https://")
        return text
    if kind in ("int", "float", "number"):
        if kind == "number" and text == "":
            return None
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            raise ValueError("a number") from None
        if value < 0 or value != value or value > 1e7:
            raise ValueError("a number from 0")
        if kind == "int":
            if value != int(value):
                raise ValueError("a whole number")
            return int(value)
        return value
    if kind == "list":
        items = [p.strip() for p in text.split(",") if p.strip()]
        if not items and default:
            raise ValueError("at least one")
        return items
    if len(text) > 300 or "\n" in text:
        raise ValueError("one short line")
    if parts == ("discord", "app_id") and text and not text.isdigit():
        raise ValueError("the Application ID: only digits")
    if parts == ("telemetry", "address") and not re.fullmatch(r"[\w.\-]+:\d{1,5}", text):
        raise ValueError("host:port, e.g. 127.0.0.1:2942")
    return text
