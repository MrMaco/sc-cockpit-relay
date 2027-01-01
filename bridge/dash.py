"""The panel (dashboard), part of the core: a web page served by the bridge itself on
http://127.0.0.1:8766/dash/ (Dashboard, at the end; dash/README.md describes it for users).

The page lives in the dash/ folder (HTML, CSS and JavaScript, no build step). It gets
the bridge's values through Server-Sent Events (/dash/stream): everything first, then only
what changed, at most dash.max_hz times per second. Buttons call the same
/key/<action> as Companion, so they follow the Razer routes
(bindings/razer_routes.yaml). Which buttons go where is set in dashboard.yaml.

Everything stays local: the bridge only listens on 127.0.0.1, and requests from a
browser are only accepted from its own page (same origin).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from . import config
from .i18n import LANGS

log = logging.getLogger("bridge.dash")

DASH_DIR = config.PROJECT_DIR / "dash"
NAME_OK = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".woff2": "font/woff2",
    ".json": "application/json; charset=utf-8",
}
_MISSING = object()
# the panel's themes (dash.js THEMES); maker follows the ship, the rest are styles and ship makers (a maker's
# other HUD record, bridge/makers.py THEMES: rsi_classic, mirai_classic, origin_2026; drake_classic by hand only)
THEMES = ("overhead", "glass", "maker", "aegis", "anvil", "aopoa", "argo", "banu", "cnou", "crusader", "drake",
          "drake_classic", "esperia", "gatac", "greycat", "kruger", "mirai", "mirai_classic", "misc", "origin", "origin_2026", "rsi",
          "rsi_classic", "tumbril", "vanduul")


class DashHub:
    """Last value per variable, with a sequence number so each viewer only gets changes."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._values: dict[str, Any] = {}
        self._ver: dict[str, int] = {}
        self._seq = 0
        self._closed = False

    @property
    def seq(self) -> int:
        return self._seq

    def publish(self, values: dict[str, Any] | None, once: bool = False) -> None:
        """New values. once=True: pass on an equal value again too (pulses, resets)."""
        if not values:
            return
        with self._cond:
            changed = False
            for name, value in values.items():
                if once or self._values.get(name, _MISSING) != value:
                    self._seq += 1
                    self._values[name] = value
                    self._ver[name] = self._seq
                    changed = True
            if changed:
                self._cond.notify_all()

    def snapshot(self) -> tuple[int, dict[str, Any]]:
        with self._cond:
            return self._seq, dict(self._values)

    def changes(self, since: int, timeout: float) -> tuple[int, dict[str, Any]]:
        """Wait until there is something new (or timeout) and return everything that changed after 'since'."""
        with self._cond:
            if self._seq <= since and not self._closed:
                self._cond.wait(timeout)
            return self._seq, {n: self._values[n] for n, s in self._ver.items() if s > since}

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._closed


def static_file(name: str, base: Path = DASH_DIR) -> tuple[bytes, str] | None:
    """A file from dash/ (only flat names with a known extension), or None."""
    name = name or "index.html"
    if not NAME_OK.match(name) or ".." in name or name.startswith("setup."):
        return None                     # setup.* belongs to python -m bridge.setup, not to the bridge
    ctype = TYPES.get(Path(name).suffix.lower())
    if ctype is None:
        return None
    path = base / name
    if not path.is_file():
        return None
    return path.read_bytes(), ctype


def build_id(base: Path = DASH_DIR) -> str:
    """Changes when a file in dash/ changes; the page then reloads itself."""
    import hashlib

    h = hashlib.sha1()
    for f in sorted(base.iterdir()) if base.is_dir() else []:
        if f.is_file():
            st = f.stat()
            h.update(f"{f.name}:{st.st_size}:{st.st_mtime_ns};".encode())
    return h.hexdigest()[:12]


# A group or button with "only" shows for that kind of vehicle only (one panel view for all vehicles).
ONLY = ("ship", "ground")

# Building blocks of the page (dash/index.html, data-block) and the screens made from them.
BLOCKS = ("readouts", "body", "gear", "figure", "shields", "fuel", "arms", "systems", "power", "pips", "model", "lamps",
          "facts", "contract", "scan", "scan_input", "scan_result", "missions", "missions_input", "missions_result", "blueprint",
          "switches", "compass", "party", "assists", "quantum", "surroundings",
          "settings", "perf")
DEFAULT_SCREENS: dict[str, dict] = {
    "all": {"title": "All in one", "widths": [1.05, 0.9, 1.5],
            "columns": [["readouts", "fuel", "systems"], ["shields", "facts", "arms", "contract"],
                        ["switches", "power"]],
            "foot": {"widths": [1.1, 1, 1.5],
                     "columns": [["contract", "readouts", "body", "facts"], ["figure", "gear"], ["switches"]]}},
    "instruments": {"title": "Instruments", "columns": [["compass", "readouts", "arms"], ["shields", "fuel", "systems"]],
                    "foot": [["readouts", "body", "facts"], ["figure", "gear"]]},
    "ship": {"title": "Components and weapons", "columns": [["pips", "systems", "fuel"], ["arms", "lamps"]],
             "foot": [["figure", "gear"], ["readouts", "body", "facts"]]},
    "buttons": {"title": "Buttons", "columns": [["switches"]]},
    "alerts": {"title": "Warnings and mission", "columns": [["contract", "missions"], ["facts", "party", "lamps"]],
               "foot": [["contract", "missions"], ["facts", "party"]]},
    "missions": {"title": "Missions", "widths": [1, 1.15, 1.15],
                 "columns": [["missions_input", "contract"], ["missions_result"], ["blueprint"]],
                 "foot": [["missions_input", "contract"], ["missions_result"], ["blueprint"]]},
    "details": {"title": "Details", "widths": [1.15, 1, 1],
                "columns": [["assists", "quantum"], ["surroundings", "perf"], ["settings"]],
                "foot": [["surroundings", "facts"], ["perf"]]},
    "model": {"title": "Ship model", "widths": [1.6, 1],
              "columns": [["model", "compass"], ["shields", "readouts", "fuel"]],
              "foot": [["figure", "gear"], ["readouts", "body", "facts"]]},
}


# Options a block can have where a screen puts it: - {block: pips, orient: vertical}. A plugin's blocks
# bring theirs (Plugin.block_options); the first value is the default.
BLOCK_OPTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "pips": {"orient": ("horizontal", "vertical")},
}


def block_options() -> dict[str, dict[str, tuple[str, ...]]]:
    """The core's block options and those the plugins declare for their blocks."""
    from .plugins import known

    out = dict(BLOCK_OPTIONS)
    for cls in known().values():
        out.update(getattr(cls, "block_options", {}) or {})
    return out


def _columns(value: Any, where: str, problems: list[str],
             options: dict[str, dict] | None = None) -> list[list[str]] | None:
    """A list of columns, each a list of block names; unknown names are dropped with a warning. A block
    can come with options ({block: name, option: value}); the good ones go into options[name]."""
    if not isinstance(value, list) or not value:
        problems.append(f"{where}: columns must be a list of lists of blocks")
        return None
    cols = []
    for col in value:
        col = col if isinstance(col, list) else [col]
        names = []
        for entry in col:
            name, opts = entry, {}
            if isinstance(entry, dict):
                name = entry.get("block")
                opts = {k: v for k, v in entry.items() if k != "block"}
            if name not in BLOCKS:
                problems.append(f"{where}: unknown block '{name}' (known: {', '.join(BLOCKS)})")
                continue
            names.append(name)
            allowed = block_options().get(name, {})
            for key, val in opts.items():
                if key in allowed and str(val) in allowed[key]:
                    if options is not None:
                        options.setdefault(name, {})[key] = str(val)
                elif key in allowed:
                    problems.append(f"{where}: {name} {key} must be one of {', '.join(allowed[key])}")
                else:
                    known = ", ".join(allowed) if allowed else "none"
                    problems.append(f"{where}: {name} has no option '{key}' (options: {known})")
        if names:
            cols.append(names)
    return cols or None


def load_screens(data: Any, problems: list[str]) -> list[dict]:
    """The screens from dashboard.yaml (or the default ones), in order, 'all' first if present."""
    raw = data if isinstance(data, dict) and data else DEFAULT_SCREENS
    screens = []
    for sid, s in raw.items():
        if not isinstance(s, dict):
            problems.append(f"screens/{sid}: must be a mapping")
            continue
        options: dict[str, dict] = {}
        cols = _columns(s.get("columns"), f"screens/{sid}", problems, options)
        if cols is None:
            continue
        screen = {"id": str(sid), "title": str(s.get("title") or sid), "columns": cols}
        widths = s.get("widths")
        if widths is not None:
            if (isinstance(widths, list) and len(widths) == len(cols)
                    and all(isinstance(w, (int, float)) and 0 < w <= 10 for w in widths)):
                screen["widths"] = [float(w) for w in widths]
            else:
                problems.append(f"screens/{sid}: widths needs one number (0-10) per column")
        for vid in ("foot", "vehicle"):
            own = s.get(vid)
            if own is None:
                continue
            if own == [] or own == {"columns": []}:          # nothing in this view on this screen
                screen[vid] = []
                continue
            # a list of columns, or {columns: [...], widths: [...]}
            vcols = _columns(own.get("columns") if isinstance(own, dict) else own, f"screens/{sid}/{vid}",
                             problems, options)
            if not vcols:
                continue
            screen[vid] = vcols
            vw = own.get("widths") if isinstance(own, dict) else None
            if vw is not None:
                if (isinstance(vw, list) and len(vw) == len(vcols)
                        and all(isinstance(w, (int, float)) and 0 < w <= 10 for w in vw)):
                    screen[f"{vid}_widths"] = [float(w) for w in vw]
                else:
                    problems.append(f"screens/{sid}/{vid}: widths needs one number (0-10) per column")
        if options:
            screen["options"] = options
        screens.append(screen)
    return screens or load_screens(DEFAULT_SCREENS, problems)


def _button(entry: Any) -> dict:
    if isinstance(entry, str):
        return {"action": entry}
    if isinstance(entry, dict) and entry.get("action"):
        return dict(entry)
    raise ValueError(f"button without action: {entry!r}")


def _buttons(entries: Any, actions: dict, can_game, where: str, problems: list[str]) -> list[dict]:
    """Buttons from dashboard.yaml, completed with label, hold and route from razer.yaml."""
    buttons = []
    for entry in entries or []:
        try:
            b = _button(entry)
        except ValueError as err:
            problems.append(str(err))
            continue
        if b.get("only") not in (None, *ONLY):
            problems.append(f"{where}/{b['action']}: 'only' must be ship or ground")
            b.pop("only")
        act = actions.get(b["action"])
        if act is None:
            problems.append(f"{where}: action '{b['action']}' is not in bindings/razer.yaml")
            continue
        if True in b:  # 'on:' becomes the key True in YAML 1.1
            problems.append(f"{where}/{b['action']}: use 'lit:' instead of 'on:'")
            b["lit"] = b.pop(True)
        lit = b.get("lit", [1])
        b["lit"] = lit if isinstance(lit, list) else [lit]
        b.setdefault("label", act.label)
        b["hold_ms"] = act.hold_ms
        game = bool(can_game and act.sc_action and can_game(act.sc_action))
        b["off"] = bool(getattr(act, "off", False)) and not game
        b["game"] = game
        buttons.append(b)
    return buttons


def load_layout(path: Path, actions: dict, can_game: Callable[[str], bool] | None = None,
                screens_path: Path | None = None) -> dict:
    """Read dashboard.yaml and complete the buttons with label and route from razer.yaml.

    can_game: can the game run this action itself (5.0)? Then a button works without a route too.
    screens_path: screens.yaml, the screens arranged in the panel on top of dashboard.yaml (bridge/screens.py).
    """
    from . import screens as screenmod
    data = config.load_yaml(path) if path.exists() else {}
    views = []
    problems = []
    for vid, view in (data.get("views") or {}).items():
        groups = []
        for group in view.get("groups") or []:
            buttons = _buttons(group.get("buttons"), actions, can_game, vid, problems)
            only = group.get("only")
            if only not in (None, *ONLY):
                problems.append(f"{vid}/{group.get('title', '')}: 'only' must be ship or ground")
                only = None
            style = group.get("style")
            if style not in (None, "keys"):
                problems.append(f"{vid}/{group.get('title', '')}: 'style' can only be keys")
                style = None
            groups.append({"title": group.get("title", ""), "buttons": buttons,
                           **({"wide": True} if group.get("wide") else {}),
                           **({"only": only} if only else {}),
                           **({"style": style} if style else {})})
        views.append({"id": vid, "title": view.get("title", vid.upper()), "groups": groups})
    base = data.get("screens") if isinstance(data.get("screens"), dict) and data.get("screens") else DEFAULT_SCREENS
    own = screenmod.read(screens_path, problems)
    raw, origin = screenmod.merge(base, own)
    screens = load_screens(raw, problems)
    for scr in screens:
        scr["origin"] = origin.get(scr["id"], "base")   # base, changed (in screens.yaml) or new
    hidden = [{"id": str(h), "title": str((base.get(h) or {}).get("title") or h)}
              for h in own["hidden"] if h in base]
    theme = str(data.get("theme") or "overhead").strip().lower()
    if theme not in THEMES:
        problems.append(f"theme '{theme}' does not exist (pick one of {', '.join(THEMES)})")
        theme = "overhead"
    language = str(data.get("language") or "en").strip().lower()
    if language != "auto" and language not in LANGS:
        problems.append(f"language '{language}' does not exist (pick one of {', '.join(LANGS)} or auto)")
        language = "en"
    tablets = load_tablets(data.get("tablets"), views, actions, can_game, problems)
    for p in problems:
        log.warning("dashboard.yaml: %s", p)
    return {"views": views, "screens": screens, "tablets": tablets, "theme": theme, "language": language,
            "problems": problems, "settings": data.get("settings") or {},
            # for the panel's edit mode: removed screens, what a block can be set to, the file's version
            "hidden_screens": hidden, "block_options": {k: {o: list(v) for o, v in opts.items()}
                                                        for k, opts in block_options().items()},
            "screens_version": screenmod.version_of(screens_path)}


# ------------------------------------------------------------------ tablet screens (dash/lite.html)
# Simple screens for old tablets and phones that cannot run the panel (iPad 2 on iOS 9, Android 4):
# rows of big numbers and of buttons, from top to bottom. A readout: the variable, its unit, and when
# it turns amber or red (low: at or below; high: at or above), or a bar for a percentage.
READOUTS: dict[str, dict] = {
    "speed": {"var": "sc_speed", "key": "veh.speed", "unit": "m/s", "abs": True},
    "kmh": {"var": "sc_speed_kmh", "key": "veh.speed", "unit": "km/h"},
    "vspeed": {"var": "sc_vspeed", "key": "veh.vertical", "unit": "m/s", "sign": True, "digits": 1},
    "alt": {"var": "sc_altitude", "key": "veh.altitude", "unit": "m"},
    "g": {"var": "sc_g", "key": "veh.g_force", "unit": "G", "digits": 1, "abs": True, "high": [5, 8]},
    "shields": {"var": "sc_shield_pct", "key": "veh.shields", "unit": "%", "bar": True, "low": [40, 15]},
    "hull": {"var": "sc_hull_pct", "key": "veh.hull", "unit": "%", "bar": True, "low": [75, 25]},
    "h2": {"var": "sc_h2_pct", "key": "veh.hydrogen", "unit": "%", "bar": True, "low": [25, 10]},
    "qt": {"var": "sc_qt_fuel_pct", "key": "veh.qt_fuel", "unit": "%", "bar": True, "low": [25, 10]},
    "boost": {"var": "sc_boost_pct", "key": "veh.boost", "unit": "%", "bar": True},
    "decoy": {"var": "sc_cm_decoy", "key": "veh.decoys", "low": [2, 0]},
    "noise": {"var": "sc_cm_noise", "key": "veh.noise", "low": [2, 0]},
    "mode": {"var": "sc_master_mode", "key": "lite.mode", "text": True},
    "health": {"var": "sc_health", "key": "foot.health", "unit": "%", "low": [50, 25]},
    "o2": {"var": "sc_o2", "key": "foot.oxygen", "unit": "%", "low": [35, 15]},
    "temp": {"var": "sc_suit_temp", "key": "foot.body_temp", "unit": "°C", "digits": 1},
    "heart": {"var": "sc_heart_rate", "key": "foot.heart_rate", "unit": "BPM", "high": [140, 170]},
    "hunger": {"var": "sc_hunger", "key": "foot.nutrition", "unit": "%", "bar": True, "low": [30, 15]},
    "thirst": {"var": "sc_thirst", "key": "foot.hydration", "unit": "%", "bar": True, "low": [30, 15]},
}

DEFAULT_TABLETS: dict[str, dict] = {
    "flight": {"title": "Flight", "rows": [{"readouts": ["speed", "g", "shields", "hull", "h2", "qt"]},
                                           {"group": "vehicle/Flight"}, {"group": "vehicle/Quantum"}]},
    "ship": {"title": "Ship", "rows": [{"readouts": ["mode", "shields", "hull", "decoy", "noise"]},
                                       {"group": "vehicle/Power"}, {"group": "vehicle/Lights and doors"},
                                       {"group": "vehicle/Defense"}, {"group": "vehicle/Leave"}]},
    "foot": {"title": "On foot", "rows": [{"readouts": ["health", "o2", "temp", "heart", "hunger", "thirst"]},
                                          {"group": "foot/Suit"}, {"group": "foot/mobiGlas"}]},
    "emotes": {"title": "Emotes", "rows": [{"group": "foot/Emotes"}]},
}


def _group_row(group: dict) -> dict:
    return {"kind": "buttons", "title": group.get("title", ""), "buttons": group["buttons"],
            **({k: group[k] for k in ("only", "style") if group.get(k)})}


def load_tablets(data: Any, views: list[dict], actions: dict, can_game, problems: list[str]) -> list[dict]:
    """The tablet screens from dashboard.yaml (tablets:), or the default ones."""
    raw = data if isinstance(data, dict) and data else DEFAULT_TABLETS
    quiet = raw is DEFAULT_TABLETS          # your own views may lack a group of the defaults: no warning
    by_view = {v["id"]: v for v in views}
    out = []
    for sid, scr in raw.items():
        where = f"tablets/{sid}"
        if not isinstance(scr, dict) or not isinstance(scr.get("rows"), list):
            problems.append(f"{where}: needs rows (a list)")
            continue
        rows = []
        for i, row in enumerate(scr["rows"], 1):
            at = f"{where}/row {i}"
            if not isinstance(row, dict):
                problems.append(f"{at}: must be a mapping (readouts, group, view or buttons)")
                continue
            title = row.get("title")
            if "readouts" in row:
                items = []
                for name in row["readouts"] if isinstance(row["readouts"], list) else [row["readouts"]]:
                    if name in READOUTS:
                        items.append({"id": name, **READOUTS[name]})
                    else:
                        problems.append(f"{at}: unknown readout '{name}' (known: {', '.join(READOUTS)})")
                if items:
                    rows.append({"kind": "readouts", "items": items, **({"title": title} if title else {})})
            elif "group" in row:
                vid, _, gtitle = str(row["group"]).partition("/")
                view = by_view.get(vid)
                group = next((g for g in (view or {}).get("groups", [])
                              if g.get("title", "").lower() == gtitle.strip().lower()), None)
                if group is None:
                    if not quiet:
                        problems.append(f"{at}: no group '{row['group']}' in views (write view/title, e.g. vehicle/Flight)")
                    continue
                r = _group_row(group)
                if title:
                    r["title"] = title
                rows.append(r)
            elif "view" in row:
                view = by_view.get(str(row["view"]))
                if view is None:
                    problems.append(f"{at}: no view '{row['view']}' in views")
                    continue
                rows.extend(_group_row(g) for g in view.get("groups", []))
            elif "buttons" in row:
                buttons = _buttons(row["buttons"], actions, can_game, at, problems)
                if buttons:
                    rows.append({"kind": "buttons", "title": title or "", "buttons": buttons,
                                 **({"style": "keys"} if row.get("style") == "keys" else {})})
            else:
                problems.append(f"{at}: needs readouts, group, view or buttons")
        if rows:
            out.append({"id": str(sid), "title": str(scr.get("title") or sid), "rows": rows})
    if not out and raw is not DEFAULT_TABLETS:
        return load_tablets(DEFAULT_TABLETS, views, actions, can_game, problems)
    return out


def block_actions() -> dict[str, tuple[str, ...]]:
    """Buttons a block draws itself (not in dashboard.yaml's views): the power distribution's -, +, MIN,
    MAX and RESET (dash/mod-pips.js)."""
    from .shippower import ACTIONS as PIP_ACTIONS

    return {"pips": tuple(PIP_ACTIONS)}


def placed_blocks(layout: dict) -> set[str]:
    """The blocks on any screen of the layout, in a vehicle or on foot."""
    found = set()
    for screen in layout.get("screens", []) or []:
        for part in ("columns", "foot"):
            for column in screen.get(part) or []:
                if isinstance(column, list):
                    found |= {b for b in column if isinstance(b, str)}
    return found


def layout_actions(layout: dict) -> set[str]:
    """Every action a button of the layout can send: the views, the tablet screens, and the buttons of the
    blocks on a screen (the power distribution's)."""
    found = {b["action"] for v in layout.get("views", []) for g in v.get("groups", []) for b in g.get("buttons", [])}
    found |= {b["action"] for s in layout.get("tablets", []) for r in s.get("rows", [])
              for b in r.get("buttons", [])}
    placed = placed_blocks(layout)
    for block, actions in block_actions().items():
        if block in placed:
            found |= set(actions)
    return found


def state_reply(hub: "DashHub", query: str) -> dict:
    """GET /dash/state?since=<seq>: the values that changed (all of them without since), for a page
    that cannot use the stream (no EventSource): it asks again every second."""
    try:
        since = max(0, int((parse_qs(query).get("since") or ["0"])[0]))
    except ValueError:
        since = 0
    if since == 0 or since > hub.seq:               # first time, or the bridge started again
        seq, values = hub.snapshot()
        return {"seq": seq, "full": True, "values": values}
    seq, diff = hub.changes(since, 0)
    return {"seq": seq, "full": False, "values": diff}


def sse(event: str, payload: Any) -> bytes:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n".encode()


def stream(hub: DashHub, write: Callable[[bytes], None], max_hz: float, keepalive_s: float = 15.0,
           stop: Callable[[], bool] = lambda: False, build: str = "",
           convert: Callable[[Any], Any] | None = None) -> None:
    """Send everything first, then changes; stops when writing fails or the hub closes."""
    seq, values = hub.snapshot()
    if convert:
        values = {k: convert(v) for k, v in values.items()}
    write(sse("full", {"seq": seq, "t": time.time(), "build": build, "values": values}))
    gap = 1.0 / max(0.5, float(max_hz))
    while not (hub.closed or stop()):
        seq2, diff = hub.changes(seq, keepalive_s)
        if hub.closed:
            break
        if diff:
            seq = seq2
            if convert:
                diff = {k: convert(v) for k, v in diff.items()}
            write(sse("diff", {"seq": seq, "t": time.time(), "values": diff}))
            time.sleep(gap)
        else:
            write(b": ping\n\n")


# ------------------------------------------------------------------ the panel in the core
SCREEN_DONE = {"save": "saved", "delete": "deleted", "reset": "reset", "restore": "restored"}


def screens_reply(store, raw: bytes, length: int, ctype: str, who: str) -> tuple[int, dict]:
    """POST /dash/screens (here and on the panel for the home network): one change to screens.yaml.
    Every refusal is an SC01 FAIL line in logs/bridge.log (the OK line comes from ScreenStore.change);
    `who` is "this PC" or "a screen on the home network", never a screen's name."""
    from .screens import ID_OK, ScreenError, one_line

    def fail(what: str, why: str) -> None:
        log.warning("SC01 FAIL - %s, from %s: %s", what, who, one_line(why))

    if length > 16384:
        fail("screen not changed", "request too large")
        return 413, {"error": "request too large"}
    if not ctype.startswith("application/json"):
        fail("screen not changed", "not sent as JSON")
        return 415, {"error": "send JSON"}
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        fail("screen not changed", "invalid JSON")
        return 400, {"error": "invalid JSON"}
    op, sid = (body.get("op"), body.get("id")) if isinstance(body, dict) else (None, None)
    what = (f"screen {sid} not {SCREEN_DONE[op]}" if op in SCREEN_DONE and isinstance(sid, str) and ID_OK.match(sid)
            else "screen not changed")
    try:
        return 200, store.change(body, who)
    except ScreenError as err:
        reply = {"error": str(err), "version": store.version()}
        why = str(err)
        if err.problems:
            reply["problems"] = err.problems
            why += f" ({len(err.problems)} {'problem' if len(err.problems) == 1 else 'problems'}, the first: {err.problems[0]})"
        fail(what, why)
        return err.code, reply
    except OSError as err:
        fail(what, f"cannot write {store.path.name}: {err}")
        return 500, {"error": f"cannot write {store.path.name}: {err}"}


class Dashboard:
    """The panel on this PC, part of the core: the page (dash/), its live values, the layout and the
    screens arranged in the panel itself. bridge/main.py makes one; the local endpoints (bridge/api.py)
    pass /dash/... to it, and the panel for the home network (plugin remote) uses its hub, layout and
    screens. Plugins add to it: a block (Plugin.blocks, on no screen while that plugin is off) and an
    answer at GET /dash/<name> (Plugin.dash_paths: the scan lookup, the ship models).

      GET  /dash/                   the page and its files (dash/)
      GET  /dash/stream             live values (Server-Sent Events: "full", then "diff")
      GET  /dash/state?since=<n>    the values that changed since n (for a page without EventSource)
      GET  /dash/layout             dashboard.yaml and screens.yaml, without the blocks of plugins that are off
      GET  /dash/whoami             this PC: buttons allowed
      GET  /dash/<name>             a plugin's answer (/dash/scan, /dash/model)
      POST /dash/screens            a screen arranged in the panel (bridge/screens.py)
    """

    def __init__(self, cfg: dict, runner=None, can_game: Callable[[], Any] = lambda: None,
                 routes: Callable[[], dict] = dict, blocks_off: Callable[[], list] = list,
                 off: Callable[[], set] = set) -> None:
        from .screens import ScreenStore

        self.cfg = cfg
        self.runner = runner
        self.can_game = can_game
        self.routes = routes                    # GET /dash/<name> of the plugins that are on: name -> fn(query)
        self.blocks_off = blocks_off            # blocks of plugins that are off
        self.off = off                          # GET /dash/<name> of plugins that are off
        self.hub = DashHub()                    # every value, for the pages' streams (and the home-network panel)
        self.dash_dir = DASH_DIR
        d = cfg["dash"]
        self.max_hz = float(d.get("max_hz", 10))
        self.screens = ScreenStore(config.resolve(d.get("screens") or "screens.yaml"), config.resolve(d["layout"]),
                                   config.resolve("backups/screens"),
                                   on_change=lambda v: self.hub.publish({"bridge_layout": v}))

    def layout(self) -> dict:
        """dashboard.yaml and screens.yaml, read again on every request (change it = reload the page)."""
        d = self.cfg["dash"]
        layout = load_layout(config.resolve(d["layout"]), self.runner.actions if self.runner else {},
                             self.can_game(), config.resolve(d.get("screens") or "screens.yaml"))
        layout["blocks_off"] = list(self.blocks_off())
        return layout

    def publish(self, values: dict, once: bool = False) -> None:
        self.hub.publish(values, once=once)

    def close(self) -> None:
        self.hub.close()                        # ends the pages' streams: they connect again to the new bridge

    # -------------------------------------------------- the endpoints
    def get(self, request) -> None:
        """GET /dash and /dash/...; request is the endpoints' handler (request.reply(code, body))."""
        from urllib.parse import urlparse

        url = urlparse(request.path)
        if url.path == "/dash":                 # without its last slash the page's own paths go wrong
            request.send_response(301)
            request.send_header("Location", "/dash/")
            request.send_header("Content-Length", "0")
            request.end_headers()
            return
        name = url.path[len("/dash/"):]
        routes = self.routes()
        if name == "stream":
            request.send_response(200)
            request.send_header("Content-Type", "text/event-stream; charset=utf-8")
            request.send_header("Cache-Control", "no-cache")
            request.end_headers()

            def write(data: bytes) -> None:
                request.wfile.write(data)
                request.wfile.flush()

            try:
                stream(self.hub, write, self.max_hz, build=build_id(self.dash_dir))
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                pass  # viewer gone
        elif name == "layout":
            request.reply(200, self.layout())
        elif name == "whoami":
            request.reply(200, {"name": "this PC", "kind": "local", "buttons": True})
        elif name == "state":                   # for a page without EventSource (dash/lite.js)
            request.reply(200, state_reply(self.hub, url.query))
        elif name in routes:                    # a plugin's answer (the scan lookup, a ship model)
            code, body = routes[name](url.query)
            request.reply(code, body)
        elif name in self.off():
            request.reply(404, {"error": f"the plugin for /dash/{name} is off (plugins: in config.yaml)"})
        else:
            found = static_file(name, self.dash_dir)
            if found is None:
                request.reply(404, "unknown file")
                return
            body, ctype = found
            request.send_response(200)
            request.send_header("Content-Type", ctype)
            request.send_header("Content-Length", str(len(body)))
            request.send_header("Cache-Control", "no-cache")
            # not in a frame of another site (clickjacking), and nothing loaded from outside
            request.send_header("X-Frame-Options", "DENY")
            request.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            request.end_headers()
            request.wfile.write(body)

    def post(self, path: str, request) -> bool:
        """POST /dash/screens: a screen arranged in the panel. False: not a path of the panel."""
        if path != "/dash/screens":
            return False
        try:
            length = int(request.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        code, reply = screens_reply(self.screens, getattr(request, "body", b""), length,
                                    request.headers.get("Content-Type", ""), "this PC")
        request.reply(code, reply)
        return True

    @staticmethod
    def check(cfg: dict, report) -> None:
        """python -m bridge --check: the panel's section."""
        d = cfg["dash"]
        layout = load_layout(config.resolve(d["layout"]), {}, None, config.resolve(d.get("screens") or "screens.yaml"))
        own = sum(1 for s in layout["screens"] if s.get("origin") != "base")
        report.ok(f"http://127.0.0.1:{cfg['api']['port']}/dash/: {len(layout['screens'])} screens"
                  + (f" ({own} arranged in the panel)" if own else ""))
        for problem in [p for p in layout["problems"] if "not in bindings/razer.yaml" not in p][:5]:
            report.warn(f"dashboard.yaml: {problem}")
        if d.get("enabled") is False:
            report.warn("dash.enabled is no longer used: the panel is part of the core")
