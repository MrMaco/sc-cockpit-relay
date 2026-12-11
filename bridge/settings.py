"""What every setting in config.yaml is for: one line each, by its place in the file (new layout).

config.yaml carries these as comments (python -m bridge.config --migrate writes them), and the setup
window shows them next to each setting. A setting of a plugin is "plugins.<name>.<key>"; one that every
plugin has, "plugins.*.enabled". tests/test_config_layout.py checks that every default has a line here.
"""
from __future__ import annotations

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
    "setup": "the setup window",
    "setup.port": "its port: python -m bridge.setup",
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
}


def help_for(path: str) -> str | None:
    """The line for a place in the file ('plugins.blackbox.enabled' also finds 'plugins.*.enabled')."""
    if path in HELP:
        return HELP[path]
    parts = path.split(".")
    if len(parts) >= 3 and parts[0] == "plugins":
        return HELP.get(".".join(["plugins", "*"] + parts[2:]))
    return None
