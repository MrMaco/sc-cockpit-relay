"""Own dashboard: a web page served by the bridge itself on http://127.0.0.1:8766/dash/.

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
# the panel's themes (dash.js THEMES); maker follows the ship, the rest are styles and ship makers
THEMES = ("overhead", "glass", "maker", "aegis", "anvil", "aopoa", "argo", "banu", "cnou", "crusader", "drake",
          "esperia", "gatac", "greycat", "kruger", "mirai", "misc", "origin", "rsi", "tumbril", "vanduul")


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
BLOCKS = ("readouts", "body", "gear", "shields", "fuel", "arms", "systems", "power", "model", "lamps", "facts",
          "contract", "switches")
DEFAULT_SCREENS: dict[str, dict] = {
    "all": {"title": "All in one", "widths": [1.05, 0.9, 1.5],
            "columns": [["readouts", "fuel", "systems"], ["shields", "facts", "arms", "contract"],
                        ["switches", "power"]],
            "foot": {"widths": [1.1, 1, 1.5],
                     "columns": [["contract", "readouts", "body", "facts"], ["gear"], ["switches"]]}},
    "instruments": {"title": "Instruments", "columns": [["readouts", "arms"], ["shields", "fuel", "systems"]],
                    "foot": [["readouts", "body", "facts"], ["gear"]]},
    "ship": {"title": "Components and weapons", "columns": [["systems", "fuel"], ["arms", "lamps"]],
             "foot": [["gear"], ["readouts", "body", "facts"]]},
    "buttons": {"title": "Buttons", "columns": [["switches"]]},
    "alerts": {"title": "Warnings and mission", "columns": [["contract", "facts"], ["lamps"]]},
    "model": {"title": "Ship model", "widths": [1.6, 1],
              "columns": [["model"], ["shields", "readouts", "fuel"]],
              "foot": [["gear"], ["readouts", "body", "facts"]]},
}


def _columns(value: Any, where: str, problems: list[str]) -> list[list[str]] | None:
    """A list of columns, each a list of block names; unknown names are dropped with a warning."""
    if not isinstance(value, list) or not value:
        problems.append(f"{where}: columns must be a list of lists of blocks")
        return None
    cols = []
    for col in value:
        col = col if isinstance(col, list) else [col]
        names = []
        for name in col:
            if name in BLOCKS:
                names.append(name)
            else:
                problems.append(f"{where}: unknown block '{name}' (known: {', '.join(BLOCKS)})")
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
        cols = _columns(s.get("columns"), f"screens/{sid}", problems)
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
            # a list of columns, or {columns: [...], widths: [...]}
            vcols = _columns(own.get("columns") if isinstance(own, dict) else own, f"screens/{sid}/{vid}", problems)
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
        screens.append(screen)
    return screens or load_screens(DEFAULT_SCREENS, problems)


def _button(entry: Any) -> dict:
    if isinstance(entry, str):
        return {"action": entry}
    if isinstance(entry, dict) and entry.get("action"):
        return dict(entry)
    raise ValueError(f"button without action: {entry!r}")


def load_layout(path: Path, actions: dict, can_game: Callable[[str], bool] | None = None) -> dict:
    """Read dashboard.yaml and complete the buttons with label and route from razer.yaml.

    can_game: can the game run this action itself (5.0)? Then a button works without a route too.
    """
    data = config.load_yaml(path) if path.exists() else {}
    views = []
    problems = []
    for vid, view in (data.get("views") or {}).items():
        groups = []
        for group in view.get("groups") or []:
            buttons = []
            for entry in group.get("buttons") or []:
                try:
                    b = _button(entry)
                except ValueError as err:
                    problems.append(str(err))
                    continue
                if b.get("only") not in (None, *ONLY):
                    problems.append(f"{vid}/{b['action']}: 'only' must be ship or ground")
                    b.pop("only")
                act = actions.get(b["action"])
                if act is None:
                    problems.append(f"{vid}: action '{b['action']}' is not in bindings/razer.yaml")
                    continue
                if True in b:  # 'on:' becomes the key True in YAML 1.1
                    problems.append(f"{vid}/{b['action']}: use 'lit:' instead of 'on:'")
                    b["lit"] = b.pop(True)
                lit = b.get("lit", [1])
                b["lit"] = lit if isinstance(lit, list) else [lit]
                b.setdefault("label", act.label)
                b["hold_ms"] = act.hold_ms
                game = bool(can_game and act.sc_action and can_game(act.sc_action))
                b["off"] = bool(getattr(act, "off", False)) and not game
                b["game"] = game
                buttons.append(b)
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
    screens = load_screens(data.get("screens"), problems)
    theme = str(data.get("theme") or "overhead").strip().lower()
    if theme not in THEMES:
        problems.append(f"theme '{theme}' does not exist (pick one of {', '.join(THEMES)})")
        theme = "overhead"
    language = str(data.get("language") or "auto").strip().lower()
    if language != "auto" and language not in LANGS:
        problems.append(f"language '{language}' does not exist (pick auto or one of {', '.join(LANGS)})")
        language = "auto"
    for p in problems:
        log.warning("dashboard.yaml: %s", p)
    return {"views": views, "screens": screens, "theme": theme, "language": language, "problems": problems,
            "settings": data.get("settings") or {}}


def sse(event: str, payload: Any) -> bytes:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n".encode()


def stream(hub: DashHub, write: Callable[[bytes], None], max_hz: float, keepalive_s: float = 15.0,
           stop: Callable[[], bool] = lambda: False, build: str = "") -> None:
    """Send everything first, then changes; stops when writing fails or the hub closes."""
    seq, values = hub.snapshot()
    write(sse("full", {"seq": seq, "t": time.time(), "build": build, "values": values}))
    gap = 1.0 / max(0.5, float(max_hz))
    while not (hub.closed or stop()):
        seq2, diff = hub.changes(seq, keepalive_s)
        if hub.closed:
            break
        if diff:
            seq = seq2
            write(sse("diff", {"seq": seq, "t": time.time(), "values": diff}))
            time.sleep(gap)
        else:
            write(b": ping\n\n")
