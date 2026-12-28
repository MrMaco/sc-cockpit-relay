"""Screens you arrange in the panel itself (its edit mode), kept in screens.yaml next to dashboard.yaml.

dashboard.yaml (or the built-in screens of bridge/dash.py) stays the base and is never written. What a
panel changes goes into screens.yaml, in the same form as the screens of dashboard.yaml:

    screens:
      all: {title: All in one, columns: [[readouts, fuel], [shields]], widths: [1, 1.5]}
      mining: {title: Mining, columns: [[scan, readouts], [{block: pips, orient: vertical}]]}
    hidden: [alerts]

- a screen with the name of one in dashboard.yaml replaces that one (back with "reset");
- a screen with another name is a new screen, after the ones from dashboard.yaml;
- hidden: screens of dashboard.yaml that were removed (back with "restore").

The bridge writes the file when a panel saves (POST /dash/screens, bridge/api.py and bridge/remote.py):
checked first, a backup of the previous file in backups/screens/, then written in one go. Every panel
then loads the layout again (the stream sends bridge_layout).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

import yaml

from . import config
from . import dash as dashmod

log = logging.getLogger("bridge.screens")

ID_OK = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
TITLE_MAX = 40
MAX_SCREENS = 40
MAX_COLUMNS = 6
MAX_PER_COLUMN = 20
KEEP_BACKUPS = 30
HEADER = ("# Screens you arranged in the panel (its edit mode). dashboard.yaml keeps the defaults: a screen\n"
          "# here with the name of one there replaces it, another name is a new screen, hidden ones are\n"
          "# screens of dashboard.yaml you removed. Written by the bridge; the previous file goes to\n"
          "# backups/screens/ first. You can edit it by hand too (reload the panel after).\n")


class ScreenError(Exception):
    def __init__(self, message: str, code: int = 400, problems: list[str] | None = None):
        super().__init__(message)
        self.code = code
        self.problems = problems or []


def base_screens(dashboard: Path) -> dict:
    """The screens of dashboard.yaml as written there (or the built-in ones)."""
    data = config.load_yaml(dashboard) if dashboard.exists() else {}
    raw = data.get("screens")
    return raw if isinstance(raw, dict) and raw else dashmod.DEFAULT_SCREENS


def _title(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    title = " ".join(value.split())
    if not title or len(title) > TITLE_MAX or any(ord(c) < 32 for c in title):
        return None
    return title


def _layout(value: Any, where: str, problems: list[str]) -> dict | None:
    """One layout of a screen ({columns, widths}, or only the list of columns) in the form of
    dashboard.yaml, strictly checked."""
    if isinstance(value, list):
        value = {"columns": value}
    if not isinstance(value, dict):
        problems.append(f"{where}: must be a mapping with columns")
        return None
    cols = value.get("columns")
    if not isinstance(cols, list) or not cols or not all(isinstance(c, list) and c for c in cols):
        problems.append(f"{where}: columns must be a list of lists of blocks")
        return None
    if len(cols) > MAX_COLUMNS:
        problems.append(f"{where}: at most {MAX_COLUMNS} columns")
        return None
    seen = set()
    out_cols = []
    for col in cols:
        if len(col) > MAX_PER_COLUMN:
            problems.append(f"{where}: at most {MAX_PER_COLUMN} blocks in a column")
            return None
        out = []
        for entry in col:
            name = entry.get("block") if isinstance(entry, dict) else entry
            if not isinstance(name, str) or name not in dashmod.BLOCKS:
                problems.append(f"{where}: unknown block '{name}'")
                return None
            if name in seen:
                problems.append(f"{where}: block '{name}' is there twice")
                return None
            seen.add(name)
            if isinstance(entry, dict):
                allowed = dashmod.block_options().get(name, {})
                opts = {k: v for k, v in entry.items() if k != "block"}
                for key, val in opts.items():
                    if key not in allowed or str(val) not in allowed[key]:
                        problems.append(f"{where}: {name} cannot have {key}: {val}")
                        return None
                out.append({"block": name, **{k: str(v) for k, v in opts.items()}} if opts else name)
            else:
                out.append(name)
        out_cols.append(out)
    layout: dict = {"columns": out_cols}
    widths = value.get("widths")
    if widths is not None:
        if not (isinstance(widths, list) and len(widths) == len(out_cols)
                and all(isinstance(w, (int, float)) and not isinstance(w, bool) and 0 < w <= 10 for w in widths)):
            problems.append(f"{where}: widths needs one number (0-10) per column")
            return None
        layout["widths"] = [round(float(w), 2) for w in widths]
    return layout


def check_screen(sid: str, value: Any) -> tuple[dict | None, list[str]]:
    """A screen as a panel sends it ({title, columns, widths?, foot?: {columns, widths?}}): the clean
    form for screens.yaml, or the problems."""
    problems: list[str] = []
    where = f"screens/{sid}"
    if not isinstance(sid, str) or not ID_OK.match(sid):
        return None, [f"screen name '{sid}': lower case letters, digits, - and _ (at most 32)"]
    if not isinstance(value, dict):
        return None, [f"{where}: must be a mapping"]
    title = _title(value.get("title"))
    if title is None:
        problems.append(f"{where}: a title of 1-{TITLE_MAX} characters")
    main = _layout(value, where, problems)
    screen = {"title": title, **(main or {})}
    for vid in ("foot", "vehicle"):                      # a view with a layout of its own
        own = value.get(vid)
        if own == [] or own == {"columns": []}:
            screen[vid] = []                             # nothing in this view on this screen
        elif own is not None:
            lay = _layout(own, f"{where}/{vid}", problems)
            if lay:
                screen[vid] = lay if "widths" in lay else lay["columns"]
    return (None, problems) if problems else (screen, [])


def _raw(path: Path | None) -> dict:
    """screens.yaml as written, for a change: the screens a change does not touch stay as they are (also
    one with a mistake made by hand, which the panel leaves out until it is fixed)."""
    data = config.load_yaml(path) if path is not None and path.exists() else {}
    if not isinstance(data, dict):
        raise ScreenError(f"{path.name} is not a mapping; fix it by hand first", 409)
    screens = data.get("screens") or {}
    hidden = data.get("hidden") or []
    if not isinstance(screens, dict) or not isinstance(hidden, list):
        raise ScreenError(f"{path.name}: screens must be a mapping and hidden a list; fix it by hand first", 409)
    return {"screens": {str(k): v for k, v in screens.items()}, "hidden": [str(h) for h in hidden]}


def read(path: Path, problems: list[str]) -> dict:
    """screens.yaml: {screens: {id: screen}, hidden: [id]}; what is wrong is left out with a warning."""
    own: dict = {"screens": {}, "hidden": []}
    if path is None or not path.exists():
        return own
    try:
        data = config.load_yaml(path)
    except (OSError, yaml.YAMLError) as err:
        problems.append(f"{path.name}: cannot be read ({err})")
        return own
    if not isinstance(data, dict):
        problems.append(f"{path.name}: must be a mapping")
        return own
    for sid, value in (data.get("screens") or {}).items() if isinstance(data.get("screens"), dict) else []:
        screen, bad = check_screen(str(sid), value)
        if screen is None:
            problems.extend(f"{path.name}: {p}" for p in bad)
        else:
            own["screens"][str(sid)] = screen
    hidden = data.get("hidden") or []
    own["hidden"] = [str(h) for h in hidden] if isinstance(hidden, list) else []
    return own


def merge(base: dict, own: dict) -> tuple[dict, dict]:
    """The screens to show (in order) and per screen where it comes from: 'base', 'changed' or 'new'."""
    raw: dict = {}
    origin: dict = {}
    for sid, screen in base.items():
        sid = str(sid)
        if sid in own["hidden"]:
            continue
        raw[sid] = own["screens"].get(sid, screen)
        origin[sid] = "changed" if sid in own["screens"] else "base"
    for sid, screen in own["screens"].items():
        if sid not in raw and sid not in {str(b) for b in base}:
            raw[sid] = screen
            origin[sid] = "new"
    return raw, origin


def one_line(text: Any, most: int = 200) -> str:
    """A text for a log line: one line, your home folder as ~, at most `most` characters."""
    s = " ".join(str(text).split())
    home = str(Path.home())
    if len(home) > 1:
        s = s.replace(home, "~")
    return s if len(s) <= most else s[:most - 3] + "..."


def _short(path: Path | None) -> str:
    return one_line(path) if path else "none"


def version_of(path: Path | None) -> str:
    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()[:12] if path and path.exists() else "none"
    except OSError:
        return "none"


class ScreenStore:
    """Changes from the panel to screens.yaml: one at a time, checked, with a backup first."""

    def __init__(self, path: Path, dashboard: Path, backups: Path,
                 on_change: Callable[[str], None] | None = None) -> None:
        self.path = path
        self.dashboard = dashboard
        self.backups = backups
        self.on_change = on_change
        self._lock = threading.Lock()

    def version(self) -> str:
        return version_of(self.path)

    def change(self, body: Any, who: str = "") -> dict:
        """Apply {op: save|delete|reset|restore, id, screen?, new?, version} and return {id, version}."""
        if not isinstance(body, dict):
            raise ScreenError("send a JSON object")
        op = body.get("op")
        sid = body.get("id")
        if op not in ("save", "delete", "reset", "restore"):
            raise ScreenError("op must be save, delete, reset or restore")
        if not isinstance(sid, str) or not ID_OK.match(sid):
            raise ScreenError("id: lower case letters, digits, - and _ (at most 32)")
        with self._lock:
            if body.get("version") != self.version():
                raise ScreenError("the screens were changed meanwhile; the panel loads them again", 409)
            try:
                own = _raw(self.path)
            except (OSError, yaml.YAMLError) as err:
                raise ScreenError(f"{self.path.name} cannot be read ({err}); fix it by hand first", 409) from None
            shown = read(self.path, [])                      # what the panels show
            base = base_screens(self.dashboard)
            base_ids = {str(b) for b in base}
            shown_ids = set(merge(base, shown)[0])
            if op == "save":
                screen, bad = check_screen(sid, body.get("screen"))
                if screen is None:
                    raise ScreenError("this screen cannot be saved", 400, bad)
                if body.get("new"):
                    sid = self._free_id(sid, base_ids, own)
                if sid not in base_ids and sid not in own["screens"] and len(own["screens"]) >= MAX_SCREENS:
                    raise ScreenError(f"at most {MAX_SCREENS} screens of your own")
                what = "saved (changed)" if sid in shown_ids else "saved (new)"
                own["screens"][sid] = screen
                own["hidden"] = [h for h in own["hidden"] if h != sid]
            elif op == "delete":
                raw, _ = merge(base, shown)
                if sid not in raw:
                    raise ScreenError(f"there is no screen '{sid}'", 404)
                if len(raw) <= 1:
                    raise ScreenError("the last screen stays")
                own["screens"].pop(sid, None)
                if sid in base_ids and sid not in own["hidden"]:
                    own["hidden"].append(sid)
                what = "hidden (a screen of dashboard.yaml)" if sid in base_ids else "deleted"
            elif op == "reset":
                if sid not in base_ids:
                    raise ScreenError(f"'{sid}' is not a screen of dashboard.yaml", 404)
                own["screens"].pop(sid, None)
                what = "reset to dashboard.yaml"
            else:                                            # restore
                if sid not in own["hidden"]:
                    raise ScreenError(f"'{sid}' is not hidden", 404)
                own["hidden"] = [h for h in own["hidden"] if h != sid]
                what = "restored"
            backup = self._write(own)
            version = self.version()
        # SC01 in logs/bridge.log (docs/log-codes.md): what changed, from where (never a screen's name), the backup
        kept = f"backup: {_short(backup)}" if backup else "no backup needed: screens.yaml did not exist yet"
        log.info("SC01 OK - screen %s %s, from %s; %s", sid, what, who or "this PC", kept)
        if self.on_change:
            self.on_change(version)
        return {"id": sid, "version": version}

    @staticmethod
    def _free_id(sid: str, base_ids: set, own: dict) -> str:
        taken = base_ids | set(own["screens"]) | set(own["hidden"])
        if sid not in taken:
            return sid
        for n in range(2, 1000):
            cand = f"{sid[:28]}-{n}"
            if cand not in taken:
                return cand
        raise ScreenError("no free name for this screen")

    def _write(self, own: dict) -> Path | None:
        """Write screens.yaml in one go; the backup of the previous file it made first (None: there was none)."""
        data: dict = {}
        if own["screens"]:
            data["screens"] = own["screens"]
        if own["hidden"]:
            data["hidden"] = own["hidden"]
        text = HEADER + ("\n" + yaml.safe_dump(data, sort_keys=False, allow_unicode=True,
                                                default_flow_style=None, width=110) if data else "")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        backup = self._backup() if self.path.exists() else None
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.path)
        return backup

    def _backup(self) -> Path:
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = self.backups / f"screens-{stamp}.yaml"
        n = 2
        while dest.exists():
            dest = self.backups / f"screens-{stamp}-{n}.yaml"
            n += 1
        shutil.copyfile(self.path, dest)          # its own time: the newest backups stay
        old = sorted(self.backups.glob("screens-*.yaml"), key=lambda p: p.stat().st_mtime)
        for p in old[:-KEEP_BACKUPS]:
            try:
                p.unlink()
            except OSError:
                pass
        return dest
