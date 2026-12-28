"""Star Citizen key bindings: read them, keep snapshots, compare, restore, and change single bindings.

Used by the keybinds window (python -m bridge.setup --page keybinds) and by the bridge, which takes a
snapshot every time actionmaps.xml changes (the game writes it when you change bindings or quit).

    actionmaps.xml     <game>/<CHANNEL>/user/client/0/Profiles/default/actionmaps.xml: only what differs
                       from the game's defaults (cache/sc/defaultProfile.xml, from python -m bridge.scdata)
    snapshots          backups/keybinds/<CHANNEL>/<YYYYmmdd-HHMMSS>-<kind>.xml, notes in index.json (not in git)
    older backups      actionmaps.xml.backup-<stamp> (bindings.py) and other copies next to the file:
                       listed too, never changed

A snapshot is the file as it was, byte for byte. Kinds: auto (after a change), manual, before-restore,
before-change, before-copy. The newest AUTO_KEEP automatic ones stay; the others stay until you delete them.

Writing (restore, copy between channels, changed bindings) only when Star Citizen and the RSI Launcher are
closed, and always after a snapshot of the file as it is. Stick bindings (js) only change with an explicit
yes from the window (CLAUDE.md: never change the sticks without being asked).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import config
from .bindings import ACTIONMAPS, write as write_tree
from .scdata import device_inputs, label, parse_ini

STORE = "backups/keybinds"
AUTO_KEEP = 30
KINDS = ("auto", "manual", "before-restore", "before-change", "before-copy")
DEVICE_KINDS = {"kb": "keyboard", "mo": "mouse", "js": "joystick", "gp": "gamepad"}
DEFAULT_DEVICE = {"keyboard": "kb1", "mouse": "mo1", "joystick": "js1", "gamepad": "gp1"}
DEVICE_RE = re.compile(r"^(kb|mo|js|gp)(\d)$")
INPUT_RE = re.compile(r"^[a-z0-9_]+(\+[a-z0-9_]+)*$")
GUID = re.compile(r"\s*\{[0-9A-Fa-f-]+\}\s*$")


class KeybindsError(Exception):
    pass


# ------------------------------------------------------------------ reading
@dataclass
class Bind:
    device: str          # kb1, mo1, js2, gp1
    input: str           # without the device: "lctrl+f", "button4", "" = cleared on purpose
    extra: dict = field(default_factory=dict)        # multiTap, activationMode …


@dataclass
class Profile:
    devices: dict[str, str]                          # code -> name (from <options Product=…>)
    binds: dict[tuple[str, str], list[Bind]]         # (actionmap, action) -> own bindings

    def count(self) -> int:
        return sum(1 for bs in self.binds.values() for b in bs if b.input)


def split_input(raw: str) -> tuple[str, str] | None:
    """'js3_button4' → ('js3', 'button4'); 'js1_ ' → ('js1', '') (cleared on purpose)."""
    m = re.match(r"^((?:kb|mo|js|gp)\d)_(.*)$", raw or "")
    return (m.group(1), m.group(2).strip()) if m else None


def device_name(product: str) -> str:
    return GUID.sub("", " ".join((product or "").split()))


def read_profile(source: Path | bytes | str) -> Profile:
    """An actionmaps.xml (path, bytes or text) as devices and own bindings."""
    try:
        if isinstance(source, Path):
            root = ET.parse(source).getroot()
        else:
            root = ET.fromstring(source)
    except (ET.ParseError, OSError) as err:
        raise KeybindsError(f"not readable: {err}") from err
    devices: dict[str, str] = {}
    for opt in root.iter("options"):
        kind, inst, product = opt.get("type", ""), opt.get("instance", ""), opt.get("Product")
        prefix = next((p for p, k in DEVICE_KINDS.items() if k == kind), None)
        if prefix and inst.isdigit() and product:
            devices[f"{prefix}{inst}"] = device_name(product)
    binds: dict[tuple[str, str], list[Bind]] = {}
    for am in root.iter("actionmap"):
        for act in am.findall("action"):
            for rb in act.findall("rebind"):
                parts = split_input(rb.get("input", ""))
                if not parts:
                    continue
                extra = {k: v for k, v in rb.attrib.items() if k != "input"}
                binds.setdefault((am.get("name", ""), act.get("name", "")), []).append(Bind(parts[0], parts[1], extra))
    return Profile(devices, binds)


@dataclass
class ActionDef:
    actionmap: str
    action: str
    label: str
    group: str                                       # the actionmap's name in the game ("Spaceship - Power")
    defaults: dict[str, list[str]]                   # keyboard/mouse/joystick/gamepad -> inputs


def read_defaults(folder: Path) -> list[ActionDef]:
    """All actions of the game with their default bindings and names (cache/sc from python -m bridge.scdata)."""
    prof = folder / "defaultProfile.xml"
    if not prof.exists():
        return []
    ini = folder / "global.ini"
    labels = parse_ini(ini.read_text(encoding="utf-8-sig", errors="replace")) if ini.exists() else {}
    out = []
    for am in ET.parse(prof).getroot().iter("actionmap"):
        name = am.get("name", "")
        group = label(am.get("UILabel"), labels)
        if not group or group.startswith("@"):
            group = name.replace("_", " ").capitalize()
        for act in am.findall("action"):
            text = label(act.get("UILabel"), labels)
            out.append(ActionDef(name, act.get("name", ""), "" if text.startswith("@") else text, group,
                                 {d: device_inputs(act, d) for d in DEFAULT_DEVICE}))
    return out


def table(profile: Profile, defaults: list[ActionDef], everything: bool = False) -> dict:
    """What the game uses, per action and device: own binding, else the default.

    Rows: actions with a name in the game, plus every action with an own binding (everything=True: all).
    A cell: {"input", "source": own/default/cleared, "extra"}; "clash": the same input on another action
    in the same actionmap (the game then does one of the two)."""
    devices = {c: n for c, n in profile.devices.items() if c.startswith("js")}     # keyboard etc. by their kind
    for code in DEFAULT_DEVICE.values():
        devices.setdefault(code, "")
    known = {(d.actionmap, d.action): d for d in defaults}
    keys = list(known) + [k for k in profile.binds if k not in known]
    rows = []
    for key in keys:
        d = known.get(key)
        own = profile.binds.get(key, [])
        if not everything and not own and not (d and d.label):
            continue
        cells: dict[str, dict] = {}
        if d:
            for kind, code in DEFAULT_DEVICE.items():
                if d.defaults.get(kind):
                    cells[code] = {"input": d.defaults[kind][0], "source": "default"}
        for b in own:
            was = cells.get(b.device)
            cells[b.device] = ({"input": b.input, "source": "own", **({"extra": b.extra} if b.extra else {})}
                               if b.input else {"input": "", "source": "cleared"})
            if was:                                  # what "back to default" gives
                cells[b.device]["default"] = was["input"]
        rows.append({"actionmap": key[0], "action": key[1], "label": (d.label if d else "") or key[1],
                     "group": d.group if d else key[0], "named": bool(d and d.label), "cells": cells})
    # the same input on two actions of one actionmap
    seen: dict[tuple[str, str, str], list[int]] = {}
    for i, r in enumerate(rows):
        for code, c in r["cells"].items():
            if c["input"]:
                seen.setdefault((r["actionmap"], code, c["input"]), []).append(i)
    for (am, code, _inp), idx in seen.items():
        # only when one of them is your own: the game itself puts tap and hold actions on one key on purpose
        if len(idx) > 1 and any(rows[i]["cells"][code]["source"] == "own" for i in idx):
            for i in idx:
                rows[i]["cells"][code]["clash"] = [rows[j]["label"] for j in idx if j != i]
    order = ["kb1", "mo1"] + sorted(c for c in devices if c.startswith("js")) + sorted(
        c for c in devices if c.startswith("gp"))
    return {"devices": [{"code": c, "name": devices[c], "kind": DEVICE_KINDS[c[:2]]} for c in order if c in devices],
            "rows": rows, "own": profile.count(), "defaults": bool(defaults)}


def diff(old: Profile, new: Profile, defaults: list[ActionDef] | None = None) -> list[dict]:
    """What changed from old to new: per action and device, the binding before and after (None = default)."""
    names = {(d.actionmap, d.action): d.label for d in defaults or []}

    def flat(p: Profile) -> dict[tuple[str, str, str], Bind]:
        return {(am, act, b.device): b for (am, act), bs in p.binds.items() for b in bs}

    a, b = flat(old), flat(new)
    out = []
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key), b.get(key)
        if x and y and x.input == y.input and x.extra == y.extra:
            continue
        am, act, dev = key
        out.append({"actionmap": am, "action": act, "label": names.get((am, act)) or act, "device": dev,
                     "before": None if x is None else x.input, "after": None if y is None else y.input,
                     "device_name": new.devices.get(dev) or old.devices.get(dev) or dev})
    return out


# ------------------------------------------------------------------ snapshots
def md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


@dataclass
class Snapshot:
    id: str
    path: Path
    kind: str
    time: dt.datetime
    note: str = ""
    older: bool = False                              # a copy next to actionmaps.xml: read-only here

    def info(self) -> dict:
        try:
            data = self.path.read_bytes()
            count = read_profile(data).count()
        except (OSError, KeybindsError):
            data, count = b"", None
        return {"id": self.id, "kind": self.kind, "time": self.time.isoformat(timespec="seconds"),
                "note": self.note, "older": self.older, "file": self.path.name, "size": len(data),
                "bindings": count, "md5": md5(data) if data else ""}


class Store:
    """Snapshots of one channel's actionmaps.xml."""

    def __init__(self, folder: Path, actionmaps: Path | None, now: Callable[[], dt.datetime] = dt.datetime.now):
        self.folder = folder
        self.actionmaps = actionmaps
        self.now = now

    # -------------------------------------------------- index (notes)
    def _index(self) -> dict:
        try:
            data = json.loads((self.folder / "index.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_index(self, data: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / "index.json.tmp"
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.folder / "index.json")

    # -------------------------------------------------- listing
    def snapshots(self) -> list[Snapshot]:
        notes = self._index()
        out = []
        if self.folder.is_dir():
            for f in self.folder.glob("*.xml"):
                m = re.match(r"^(\d{8}-\d{6})-([a-z-]+)$", f.stem)
                if not m:
                    continue
                t = dt.datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
                out.append(Snapshot(f.stem, f, m.group(2), t, str(notes.get(f.stem, {}).get("note", ""))))
        if self.actionmaps is not None and self.actionmaps.parent.is_dir():
            for f in self.actionmaps.parent.iterdir():
                if f.name == self.actionmaps.name or not f.name.lower().startswith("actionmaps.xml") or not f.is_file():
                    continue
                m = re.search(r"(\d{8})-?(\d{6})", f.name)
                t = (dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S") if m
                     else dt.datetime.fromtimestamp(f.stat().st_mtime))
                kind = "bindings-tool" if ".backup-" in f.name else "copy"
                out.append(Snapshot(f"older:{f.name}", f, kind, t, "", older=True))
        return sorted(out, key=lambda s: s.time, reverse=True)

    def get(self, sid: str) -> Snapshot:
        for s in self.snapshots():
            if s.id == sid:
                return s
        raise KeybindsError(f"no snapshot {sid}")

    def latest_md5(self) -> str:
        own = [s for s in self.snapshots() if not s.older]
        return own[0].info()["md5"] if own else ""

    # -------------------------------------------------- making and removing
    def take(self, kind: str, note: str = "", force: bool = False) -> Snapshot | None:
        """A snapshot of actionmaps.xml as it is now. Without force: not when it equals the newest one."""
        if kind not in KINDS:
            raise KeybindsError(f"unknown kind {kind}")
        if self.actionmaps is None or not self.actionmaps.exists():
            raise KeybindsError("actionmaps.xml not found for this channel")
        data = self.actionmaps.read_bytes()
        if not force and md5(data) == self.latest_md5():
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        when = self.now()
        sid = f"{when:%Y%m%d-%H%M%S}-{kind}"
        while (self.folder / f"{sid}.xml").exists():                 # two in one second
            when += dt.timedelta(seconds=1)
            sid = f"{when:%Y%m%d-%H%M%S}-{kind}"
        (self.folder / f"{sid}.xml").write_bytes(data)
        if note:
            self.set_note(sid, note)
        self.pruned = self.prune() if kind == "auto" else []      # the older automatic ones it removed (KB03)
        return self.get(sid)

    def prune(self) -> list[str]:
        autos = [s for s in self.snapshots() if s.kind == "auto" and not s.older and not s.note]
        gone = []
        for s in autos[AUTO_KEEP:]:
            s.path.unlink(missing_ok=True)
            gone.append(s.id)
        return gone

    def set_note(self, sid: str, note: str) -> None:
        snap = self.get(sid)
        if snap.older:
            raise KeybindsError("older backups next to the game file keep their name")
        data = self._index()
        note = " ".join(str(note or "").split())[:80]
        if note:
            data[sid] = {"note": note}
        else:
            data.pop(sid, None)
        self._save_index(data)

    def delete(self, sid: str) -> None:
        snap = self.get(sid)
        if snap.older:
            raise KeybindsError("older backups next to the game file are not deleted from here")
        snap.path.unlink(missing_ok=True)
        data = self._index()
        if data.pop(sid, None) is not None:
            self._save_index(data)


# ------------------------------------------------------------------ writing
def check_closed(game_state: dict) -> None:
    if game_state.get("game") or game_state.get("launcher"):
        what = "Star Citizen" if game_state.get("game") else "the RSI Launcher"
        raise KeybindsError(f"{what} is running: close the game and the launcher first, "
                            "otherwise the game writes its own copy over this one")


def restore(store: Store, sid: str, game_state: dict) -> dict:
    """Put a snapshot back as actionmaps.xml (first a snapshot of the file as it is)."""
    check_closed(game_state)
    snap = store.get(sid)
    data = snap.path.read_bytes()
    read_profile(data)                                               # must be a readable actionmaps.xml
    before = store.take("before-restore", force=True)
    store.actionmaps.write_bytes(data)
    return {"saved": before.id if before else None}


def copy_channel(src: Path, dest: Store, game_state: dict) -> dict:
    """actionmaps.xml of one channel to another (LIVE → PTU), with a snapshot of the target first."""
    check_closed(game_state)
    data = src.read_bytes()
    read_profile(data)
    before = None
    if dest.actionmaps is None:
        raise KeybindsError("the target channel has no game folder")
    if dest.actionmaps.exists():
        before = dest.take("before-copy", force=True)
    dest.actionmaps.parent.mkdir(parents=True, exist_ok=True)
    dest.actionmaps.write_bytes(data)
    return {"saved": before.id if before else None}


def check_change(ch: dict) -> tuple[str, str, str, str | None]:
    """(actionmap, action, device, input) from a change of the window; input None = back to the default."""
    am, act, dev = str(ch.get("actionmap") or ""), str(ch.get("action") or ""), str(ch.get("device") or "")
    if not re.fullmatch(r"[a-z0-9_]+", am) or not re.fullmatch(r"[A-Za-z0-9_]+", act):
        raise KeybindsError("unknown action")
    if not DEVICE_RE.match(dev):
        raise KeybindsError(f"unknown device {dev}")
    mode = ch.get("mode")
    if mode == "default":
        return am, act, dev, None
    if mode == "clear":
        return am, act, dev, ""
    value = str(ch.get("input") or "").strip().lower()
    if not INPUT_RE.match(value):
        raise KeybindsError(f"not an input the game knows: {value or '(empty)'}")
    return am, act, dev, value


def apply(store: Store, changes: list[dict], game_state: dict, sticks_ok: bool = False) -> dict:
    """Change single bindings: input, cleared ("" = no binding) or back to the default (None)."""
    check_closed(game_state)
    if not changes:
        raise KeybindsError("nothing to change")
    if store.actionmaps is None or not store.actionmaps.exists():
        raise KeybindsError("actionmaps.xml not found for this channel")
    tree = ET.parse(store.actionmaps)
    root = tree.getroot()
    plan = [check_change(c) for c in changes]
    if any(dev.startswith("js") for _am, _act, dev, _inp in plan) and not sticks_ok:
        raise KeybindsError("these changes touch your sticks: confirm that in the window first")
    holder = next(root.iter("ActionProfiles"), root)
    for am, act, dev, value in plan:
        amap = next((m for m in holder.findall("actionmap") if m.get("name") == am), None)
        if amap is None:
            if value is None:
                continue
            amap = ET.SubElement(holder, "actionmap", {"name": am})
        action = next((a for a in amap.findall("action") if a.get("name") == act), None)
        if action is None:
            if value is None:
                continue
            action = ET.SubElement(amap, "action", {"name": act})
        for rb in [r for r in action.findall("rebind") if (split_input(r.get("input", "")) or ("",))[0] == dev]:
            action.remove(rb)
        if value is not None:
            ET.SubElement(action, "rebind", {"input": f"{dev}_{value}" if value else f"{dev}_ "})
        if not action.findall("rebind"):
            amap.remove(action)
        if not amap.findall("action"):
            holder.remove(amap)
    before = store.take("before-change", force=True)
    write_tree(tree, store.actionmaps)
    return {"saved": before.id if before else None, "changed": len(plan)}


# ------------------------------------------------------------------ the channels
def channels(cfg: dict) -> dict[str, Path | None]:
    """actionmaps.xml per channel folder that exists (LIVE, PTU, EPTU, TECH-PREVIEW)."""
    prefix = config.resolve(cfg["paths"]["wine_prefix"])
    root = config.find_ci(prefix, cfg["paths"]["game_root"])
    out: dict[str, Path | None] = {}
    if root is None:
        return out
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        if d.is_dir() and d.name.upper() in ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX"):
            out[d.name.upper()] = d.joinpath(*ACTIONMAPS)
    return out


def store_for(cfg: dict, channel: str, project: Path | None = None) -> Store:
    paths = channels(cfg)
    if channel not in paths:
        raise KeybindsError(f"no game folder for {channel}")
    return Store(config.resolve(f"{STORE}/{channel}", project or config.PROJECT_DIR), paths[channel])


def defaults_for(cfg: dict, channel: str, project: Path | None = None) -> list[ActionDef]:
    own = config.resolve(config.per_channel("cache/sc", channel), project or config.PROJECT_DIR)
    return read_defaults(own if (own / "defaultProfile.xml").exists()
                         else config.resolve("cache/sc", project or config.PROJECT_DIR))


class Watcher:
    """For the bridge: a snapshot of every channel's actionmaps.xml once it changed (checked now and then)."""

    def __init__(self, cfg: dict, every_s: float = 15.0, project: Path | None = None):
        self.cfg = cfg
        self.every = every_s
        self.project = project
        self.next = 0.0
        self.seen: dict[str, tuple[float, int]] = {}

    def tick(self, now: float) -> list[str]:
        if now < self.next:
            return []
        self.next = now + self.every
        made = []
        try:
            chans = channels(self.cfg)
        except OSError:
            return made
        for ch, path in chans.items():
            try:
                st = path.stat() if path else None
            except OSError:
                st = None
            if st is None:
                continue
            sig = (st.st_mtime, st.st_size)
            if self.seen.get(ch) == sig:
                continue
            self.seen[ch] = sig
            try:
                store = store_for(self.cfg, ch, self.project)
                snap = store.take("auto")                                        # nothing when it equals the newest
            except (KeybindsError, OSError):
                continue
            if snap is not None:
                gone = len(getattr(store, "pruned", []))
                made.append(f"{ch}: {snap.id}" + (f" ({gone} older automatic backups removed)" if gone else ""))
        return made


def info(store: Store, defaults: list[ActionDef]) -> dict:
    """Everything the window shows for one channel."""
    now: dict[str, Any] = {"exists": bool(store.actionmaps and store.actionmaps.exists())}
    if now["exists"]:
        st = store.actionmaps.stat()
        now.update({"changed": dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                    "bindings": read_profile(store.actionmaps).count(), "md5": md5(store.actionmaps.read_bytes())})
    return {"now": now, "snapshots": [s.info() for s in store.snapshots()], "defaults": bool(defaults)}
