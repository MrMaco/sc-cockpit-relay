"""Manage Star Citizen's bindings (phase 3b): the sticks and the Razer.

  python bindings.py            # = --check: shows what would change, writes nothing
  python bindings.py --apply    # writes actionmaps.xml (backup first) and bindings/razer_routes.yaml

Sticks: exactly as bindings/sticks.yaml says (that file is the instruction).
Razer:  for each action from bindings/razer.yaml (sc_action) the route that takes nothing away from
        your sticks or keyboard (see plan_razer). Only works with the extracted default profile
        (python -m bridge.scdata), because the game's default keys count too.

Rules:
  - never write while Star Citizen or the RSI Launcher is running;
  - always make a backup first;
  - js bindings of the sticks only as sticks.yaml says.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import shutil
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from . import config

ACTIONMAPS = ("user", "client", "0", "Profiles", "default", "actionmaps.xml")
RUNNING_PATTERNS = ("StarCitizen.exe", "RSI Launcher")
SIDES = {"left": "left stick", "right": "right stick"}
BRIDGE_JOYSTICK = "SC Bridge"
ROUTES_FILE = "bindings/razer_routes.yaml"

# Actions of menus, spectator and camera: bindings.py leaves those on the sticks.
UI_MAPS = {"default", "spectator", "flycam", "view_director_mode", "character_customizer", "debug",
           "ui_textfield", "ui_notification", "server_renderer", "stopwatch"}

# Own key combinations for the Razer (you never type them yourself), handed out in this order.
# No Shift: Shift + numpad becomes a navigation key with NumLock on. Combinations the desktop uses
# itself (Ctrl+Alt+Del etc.) are dropped through keyboard.FORBIDDEN.
POOL_KEYS = ["np_1", "np_2", "np_3", "np_4", "np_5", "np_6", "np_7", "np_8", "np_9", "np_0",
             "np_period", "np_divide", "np_multiply", "np_subtract", "np_add", "np_enter",
             "insert", "home", "pgup", "delete", "end", "pgdn"]
# Keys the game uses nowhere (not even with a modifier), for when the numpad is full. Not the digit row
# (on foot 1-6 are weapons, dialogue choices and radial menus; only 8 is free) and not ` (grave): that is
# the game's console key, which swallows the key before a binding sees it.
POOL_KEYS_2 = ["apostrophe", "backslash", "period", "semicolon", "8"]
POOL_MODS = ["rctrl", "rctrl+lalt"]
POOL = [f"{m}+{k}" for m in POOL_MODS for k in POOL_KEYS] + [f"{m}+{k}" for m in POOL_MODS for k in POOL_KEYS_2]
# Combinations the bridge used to hand out: they stay 'the bridge's', so they are removed cleanly.
RETIRED = ([f"{m}+{k}" for m in POOL_MODS for k in "1234567890" if k != "8"] + [f"rctrl+rshift+{k}" for k in POOL_KEYS]
           + [f"{m}+grave" for m in POOL_MODS])
HOLD_MARGIN_MS = 150


class BindingsError(Exception):
    pass


@dataclass
class Change:
    side: str                # left / right / razer
    actionmap: str
    action: str
    old: str | None          # what applies now (e.g. js1_button5 or "js1_button1 (default)"), or None
    new: str | None          # e.g. js2_button1, js1_ (= free), kb1_rctrl+np_1; None = remove own binding

    @property
    def device(self) -> str:
        return "kb" if (self.new or self.old or "").startswith("kb") else "js"

    def describe(self) -> str:
        old = self.old if self.old and self.old.strip() and not self.old.endswith("_ ") else "—"
        new = "game default" if self.new is None else ("free" if self.new.endswith("_ ") else self.new)
        return f"{self.action:44} {old:>28} → {new}"


@dataclass
class OptionChange:
    """Setting of an axis on the virtual joystick (e.g. <mining_throttle invert=\"0\"/>)."""
    instance: int
    group: str
    old: str | None
    new: str
    side: str = "razer"
    device: str = "opt"
    actionmap: str = "options"

    @property
    def action(self) -> str:
        return self.group

    def describe(self) -> str:
        old = f"invert={self.old}" if self.old is not None else "default"
        return f"{'setting ' + self.group:44} {old:>28} → invert={self.new}"


# Axes of the virtual joystick (uinput) and what the game calls them.
SC_AXES = {"x": "x", "y": "y", "z": "z", "rx": "rotx"}


# ---------------------------------------------------------------- reading actionmaps.xml
def norm(text: str) -> str:
    return " ".join((text or "").split()).lower()


def joystick_instance(root: ET.Element, product: str) -> int | None:
    """jsN of a device, by name (Product starts with that name)."""
    want = norm(product)
    for opt in root.iter("options"):
        if opt.get("type") == "joystick" and norm(opt.get("Product", "")).startswith(want):
            return int(opt.get("instance"))
    return None


def physical_joysticks(root: ET.Element) -> set[int]:
    """jsN of every real joystick in the file: all joysticks except the bridge's virtual one."""
    out = set()
    for opt in root.iter("options"):
        if opt.get("type") == "joystick" and not norm(opt.get("Product", "")).startswith(norm(BRIDGE_JOYSTICK)):
            try:
                out.add(int(opt.get("instance")))
            except (TypeError, ValueError):
                continue
    return out


def devices_seen(files) -> set[str]:
    """The joystick names (normalised) in earlier versions of actionmaps.xml (backups)."""
    seen: set[str] = set()
    for f in files:
        try:
            text = Path(f).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r'<options\b[^>]*\btype="joystick"[^>]*\bProduct="([^"]*)"', text):
            seen.add(norm(m.group(1)))
    return seen


def action_index(root: ET.Element) -> dict[str, list[tuple[str, ET.Element]]]:
    """action name -> [(actionmap, element)]"""
    idx: dict[str, list[tuple[str, ET.Element]]] = {}
    for am in root.iter("actionmap"):
        for act in am.findall("action"):
            idx.setdefault(act.get("name"), []).append((am.get("name"), act))
    return idx


def js_options(root: ET.Element, instance: int) -> ET.Element | None:
    for opt in root.iter("options"):
        if opt.get("type") == "joystick" and opt.get("instance") == str(instance):
            return opt
    return None


def find_action(idx, am_name: str, name: str) -> ET.Element | None:
    return next((a for m, a in idx.get(name, []) if m == am_name), None)


def resolve(name: str, idx, known: dict[str, set[str]] | None = None) -> tuple[str, str]:
    """(actionmap, action) for a name from sticks.yaml or razer.yaml.

    idx   = what is in actionmaps.xml now (it only holds what differs from the defaults);
    known = all actions from the default profile (python -m bridge.scdata), or None if it is not there."""
    if "/" in name:
        am, act = name.split("/", 1)
        if any(a == am for a, _ in idx.get(act, [])):
            return am, act
        if known is not None and am not in known.get(act, set()):
            raise BindingsError(f"action {name} does not exist in the game's default profile")
        return am, act
    maps = sorted({am for am, _ in idx.get(name, [])}) or sorted((known or {}).get(name, ()))
    if not maps:
        where = "actionmaps.xml and not in the default profile" if known is not None else "actionmaps.xml"
        raise BindingsError(f"action {name} is not in {where} (write it as actionmap/action)")
    if len(maps) > 1:
        raise BindingsError(f"action {name} is in several actionmaps ({', '.join(maps)}): write actionmap/action")
    return maps[0], name


def rebind_for(act: ET.Element | None, device: str) -> ET.Element | None:
    """The <rebind> of a device kind: 'js' (joystick) or 'kb' (keyboard)."""
    if act is None:
        return None
    for rb in act.findall("rebind"):
        if rb.get("input", "").startswith(device):
            return rb
    return None


def js_rebind(act: ET.Element | None) -> ET.Element | None:
    return rebind_for(act, "js")


def known_from(defaults) -> dict[str, set[str]] | None:
    if defaults is None:
        return None
    out: dict[str, set[str]] = {}
    for am, act in defaults:
        out.setdefault(act, set()).add(am)
    return out


# ---------------------------------------------------------------- what applies now
def effective_js(idx, defaults, am: str, name: str) -> str | None:
    """The joystick binding the game uses: own binding, otherwise the default (on js1)."""
    rb = js_rebind(find_action(idx, am, name))
    if rb is not None:
        value = rb.get("input", "")
        return None if value.endswith("_ ") or value.endswith("_") else value
    info = (defaults or {}).get((am, name))
    if info and info.defaults.get("joystick"):
        return f"js1_{info.defaults['joystick'][0]}"
    return None


def effective_kb(idx, defaults, am: str, name: str) -> str | None:
    """The keyboard binding the game uses (without kb1_), or None."""
    rb = rebind_for(find_action(idx, am, name), "kb")
    if rb is not None:
        value = rb.get("input", "")[4:] if rb.get("input", "").startswith("kb1_") else rb.get("input", "")
        return value.strip() or None
    info = (defaults or {}).get((am, name))
    if info and info.defaults.get("keyboard"):
        return info.defaults["keyboard"][0]
    return None


# ---------------------------------------------------------------- plan: sticks
def plan_sticks(root: ET.Element, spec: dict, known: dict[str, set[str]] | None = None,
                defaults=None, seen: set[str] | None = None) -> tuple[list[Change], list[str]]:
    """seen: device names (Product) of earlier versions of your actionmaps.xml. A stick from
    sticks.yaml that is missing now but was there before is unplugged: stop, because the game
    has numbered the joysticks differently. One that was never there is not yours (sticks.yaml
    is the author's layout): its bindings are skipped. None = every missing stick stops."""
    idx = action_index(root)
    if known is None:
        known = known_from(defaults)
    notes: list[str] = []
    instances: dict[str, int] = {}
    for side, product in (spec.get("devices") or {}).items():
        n = joystick_instance(root, product)
        if n is None:
            if seen is not None and not any(s.startswith(norm(product)) for s in seen):
                notes.append(f"{product} ({side}) has never been in your actionmaps.xml: its bindings from "
                             "sticks.yaml are skipped. sticks.yaml is the author's layout; adapt it to your sticks "
                             "if you want bindings.py to set them.")
                continue
            raise BindingsError(f"{product} not found in actionmaps.xml. Unplugged? Plug it in, start the game once "
                                "and close it again. Not your stick? Take it out of bindings/sticks.yaml.")
        instances[side] = n

    # wanted: (actionmap, action) -> (side, input)
    desired: dict[tuple[str, str], tuple[str, str]] = {}
    listed: dict[str, list[str]] = {}
    for side in instances:
        inputs = spec.get(side) or {}
        listed[side] = list(inputs)
        for inp, names in inputs.items():
            for name in names or []:
                key = resolve(str(name), idx, known)
                if key in desired:
                    raise BindingsError(f"{key[1]} is in sticks.yaml twice ({desired[key][0]} {desired[key][1]} and "
                                        f"{side} {inp}); an action has only one joystick slot")
                desired[key] = (side, str(inp))

    changes: list[Change] = []
    # 1. what is on a listed input now and is wanted nowhere anymore: remove it
    for side, n in instances.items():
        for inp in listed[side]:
            full = f"js{n}_{inp}"
            for am_name, act in ((am, a) for lst in idx.values() for am, a in lst):
                rb = js_rebind(act)
                if rb is not None and rb.get("input") == full and (am_name, act.get("name")) not in desired:
                    changes.append(Change(side, am_name, act.get("name"), full, f"js{n}_ "))
            # the game's default bindings (js1 only) that are not overridden in the file
            if n == 1 and defaults:
                for (am_name, name), info in defaults.items():
                    if am_name in UI_MAPS or (am_name, name) in desired or inp not in info.defaults.get("joystick", []):
                        continue
                    if js_rebind(find_action(idx, am_name, name)) is None:
                        changes.append(Change(side, am_name, name, f"{full} (default)", f"js{n}_ "))
    # 2. put everything that is wanted in its place
    for (am_name, name), (side, inp) in desired.items():
        act = find_action(idx, am_name, name)
        if act is None and known is None:
            notes.append(f"{am_name}/{name} is not in actionmaps.xml yet and will be added; the name is not "
                         "checked (run python -m bridge.scdata first)")
        rb = js_rebind(act)
        want = f"js{instances[side]}_{inp}"
        old = rb.get("input") if rb is not None else None
        if old != want:
            shown = old
            if old is None:
                std = effective_js(idx, defaults, am_name, name)
                shown = f"{std} (default)" if std else None
            changes.append(Change(side, am_name, name, shown, want))
            managed = {f"js{n}_" for n in instances.values()}
            if old and old.startswith("js") and not any(old.startswith(m) for m in managed) and not old.endswith("_ "):
                notes.append(f"{name} was on {old} (another joystick); that binding goes, because there is only one joystick slot")
    return changes, notes


# ---------------------------------------------------------------- plan: Razer
@dataclass
class Route:
    action: str                   # name in razer.yaml
    sc: str                       # actionmap/action, or ""
    kind: str                     # button / key / key_game / off
    value: str | int | None = None
    hold_ms: int = 0
    lost: str | None = None       # key that is taken off the keyboard
    shared: list[str] = field(default_factory=list)   # other Razer actions with the same SC action

    def as_yaml(self) -> dict:
        if self.kind == "off":
            return {"unbound": True}
        out: dict = {"button": self.value} if self.kind == "button" else {"key": self.value}
        if self.hold_ms:
            out["hold_ms"] = self.hold_ms
        return out

    def describe(self) -> str:
        if self.kind == "off":
            return f"{self.action:24} —  (no action in the game)"
        how = {"button": f"js3 button {self.value}", "key": f"key {self.value}",
               "key_game": f"key {self.value} (the game's)"}[self.kind]
        if self.hold_ms:
            how += f", {self.hold_ms} ms"
        return f"{self.action:24} {how:38} {self.sc}"


def sendable(key: str | None) -> bool:
    from .keyboard import parse_combo

    if not key:
        return False
    try:
        parse_combo(key)
        return True
    except Exception:
        return False


def same_key(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return sorted(p.strip().lower() for p in a.split("+")) == sorted(p.strip().lower() for p in b.split("+"))


def plan_razer(root: ET.Element, razer: dict, defaults, sticks_spec: dict,
               button_count: int = 56) -> tuple[list[Change], dict[str, Route], list[str]]:
    """Route per Razer action, on an actionmaps.xml in which the sticks are already right.

    - the SC action is on a stick (js1/js2): keyboard; the game's key if it can be
      sent and is unique within its actionmap, otherwise an own combination;
    - otherwise, if it has a default key: a js3 button (the keyboard keeps its key);
    - otherwise: an own combination (nothing is lost)."""
    if defaults is None:
        raise BindingsError("the default profile is missing: run python -m bridge.scdata first")
    idx = action_index(root)
    known = known_from(defaults)
    bridge = joystick_instance(root, BRIDGE_JOYSTICK)
    if bridge is None:
        raise BindingsError(f"the virtual joystick '{BRIDGE_JOYSTICK}' is not in actionmaps.xml "
                            "(start the bridge, then the game once)")
    # Every real joystick counts, not only those in sticks.yaml: an action on someone's own stick
    # goes through the keyboard, so the stick keeps it (an action has one joystick slot).
    sticks = physical_joysticks(root)

    # Keys already in use (so own combinations do not clash). The combinations from
    # POOL belong to the bridge: they do not count as 'in use' nor as 'the game's key'.
    ours = set(POOL) | set(RETIRED)

    def game_kb(am: str, name: str) -> str | None:
        """A key of the game or your own; a combination the bridge set earlier does not count."""
        rb = rebind_for(find_action(idx, am, name), "kb")
        if rb is not None:
            value = rb.get("input", "")[4:].strip()
            return None if not value or value in ours else value
        keys = defaults[(am, name)].defaults.get("keyboard") or [] if (am, name) in defaults else []
        return keys[0] if keys else None

    used_keys = {game_kb(am, name) for (am, name) in defaults}
    used_keys |= {rb.get("input", "")[4:] for lst in idx.values() for _, a in lst
                  for rb in a.findall("rebind") if rb.get("input", "").startswith("kb1_")} - ours
    pool = [c for c in POOL if sendable(c) and not any(same_key(c, u) for u in used_keys if u)]
    # (own combinations and buttons are handed out per action below)

    actions = (razer or {}).get("actions") or {}
    groups: dict[tuple[str, str], list[str]] = {}
    routes: dict[str, Route] = {}
    for name, entry in actions.items():
        entry = entry or {}
        if entry.get("choose") or entry.get("sequence"):
            continue
        sc = str(entry.get("sc_action") or "")
        if not sc:
            routes[name] = Route(name, "", "off")
            continue
        key = resolve(sc, idx, known)
        if key not in defaults:
            raise BindingsError(f"razer.yaml, {name}: {sc} is not in the default profile")
        groups.setdefault(key, []).append(name)

    changes: list[Change] = []
    notes: list[str] = []
    planned: set[tuple[str, str, str]] = set()   # (am, action, device) this plan sets

    # 1. decide the kind of route per SC action
    plans = []
    for (am, sc_name), names in groups.items():
        info = defaults[(am, sc_name)]
        hold = max(int(actions[n].get("hold_ms", 0) or 0) for n in names)
        need = int(info.press_threshold * 1000) + HOLD_MARGIN_MS if info.press_threshold > 0 else 0
        hold_ms = need if need > hold else 0
        js = effective_js(idx, defaults, am, sc_name)
        kb = game_kb(am, sc_name)
        act = find_action(idx, am, sc_name)
        if kb is None and rebind_for(act, "kb") is not None:
            info_kb = info.defaults.get("keyboard") or []
            kb = info_kb[0] if info_kb else None   # our combination is on it: the default key counts
        on_stick = bool(js) and any(js.startswith(f"js{n}_") for n in sticks)
        prefer_game = any(str(actions[n].get("prefer", "")) == "game_key" for n in names)
        others = [n2 for (m2, n2) in defaults if m2 == am and n2 != sc_name and same_key(game_kb(m2, n2), kb)] if kb else []
        if kb and sendable(kb) and (prefer_game or (on_stick and not others)):
            kind = "key_game"     # send the game's own key; nothing changes in actionmaps.xml
        elif on_stick or not kb:
            kind = "key"          # own combination
        else:
            kind = "button"       # js3 button
        plans.append(dict(am=am, sc=sc_name, names=names, kind=kind, kb=kb, js=js, hold_ms=hold_ms,
                          game_key_ok=bool(kb and sendable(kb) and not others),
                          lost=kb if kind == "key" and on_stick else None,
                          cur_kb=rebind_for(act, "kb"), cur_js=js_rebind(act)))

    # 2. whoever already has an own button or combination keeps it (so nothing shifts for a new action)
    taken_buttons: set[int] = set()
    taken_combos: set[str] = set()
    prefix = f"js{bridge}_button"
    for p in plans:
        if p["kind"] == "key" and p["cur_kb"] is not None:
            combo = p["cur_kb"].get("input", "")[4:]
            if combo in pool and combo not in taken_combos:
                p["value"] = combo
                taken_combos.add(combo)
                continue
        # keep an own js3 button; also an action without a key that got a button earlier (combinations used up)
        if (p["kind"] == "button" or (p["kind"] == "key" and not p["lost"])) and p["cur_js"] is not None:
            inp = p["cur_js"].get("input", "")
            if inp.startswith(prefix) and inp[len(prefix):].isdigit():
                n = int(inp[len(prefix):])
                if 1 <= n <= button_count and n not in taken_buttons:
                    p["value"] = n
                    p["kind"] = "button"
                    taken_buttons.add(n)

    # 3a. Not enough buttons on the virtual joystick for everything (someone whose sticks carry few
    # actions)? Then actions whose own key can be sent as it is use that key instead, from the end of
    # the list: nothing changes in actionmaps.xml for them and your keyboard keeps the key.
    open_buttons = [p for p in plans if "value" not in p and p["kind"] == "button"]
    open_keys = [p for p in plans if "value" not in p and p["kind"] == "key"]
    free_b = button_count - len(taken_buttons)
    free_c = len([c for c in pool if c not in taken_combos])
    short = len(open_buttons) + max(0, len(open_keys) - free_c) - free_b
    for p in reversed(open_buttons):
        if short <= 0:
            break
        if p["game_key_ok"]:
            p["kind"] = "key_game"
            short -= 1

    # 3. the rest gets the first free one
    free_buttons = (n for n in range(1, button_count + 1) if n not in taken_buttons)
    free_combos = (c for c in pool if c not in taken_combos)
    for p in plans:
        if "value" in p or p["kind"] == "key_game":
            continue
        first, second = (free_buttons, free_combos) if p["kind"] == "button" else (free_combos, free_buttons)
        value = next(first, None)
        if value is None and p["kind"] == "key" and not p["lost"]:
            # combinations used up: a js3 button loses nothing either (an action with a default key
            # never gets a combination, because that would take the key off your keyboard)
            value = next(second, None)
            if value is not None:
                p["kind"] = "button"
        if value is None:
            raise BindingsError(f"no room left on the virtual joystick ({button_count} buttons) or in the own "
                                f"key combinations for {p['names'][0]}")
        p["value"] = value

    # 4. routes and changes
    for p in plans:
        am, sc_name, kind = p["am"], p["sc"], p["kind"]
        sc_full = f"{am}/{sc_name}"
        if kind == "key_game":
            route = Route(p["names"][0], sc_full, "key_game", p["kb"], p["hold_ms"])
        elif kind == "button":
            route = Route(p["names"][0], sc_full, "button", p["value"], p["hold_ms"])
            want = f"js{bridge}_button{p['value']}"
            if p["cur_js"] is None or p["cur_js"].get("input") != want:
                changes.append(Change("razer", am, sc_name, p["js"], want))
            planned.add((am, sc_name, "js"))
        else:
            route = Route(p["names"][0], sc_full, "key", p["value"], p["hold_ms"], lost=p["lost"])
            want = f"kb1_{p['value']}"
            if p["cur_kb"] is None or p["cur_kb"].get("input") != want:
                old = p["cur_kb"].get("input") if p["cur_kb"] is not None else (f"kb1_{p['kb']}" if p["kb"] else None)
                changes.append(Change("razer", am, sc_name, old, want))
            planned.add((am, sc_name, "kb"))
        route.shared = p["names"][1:]
        for n in p["names"]:
            routes[n] = Route(n, route.sc, route.kind, route.value, route.hold_ms, route.lost, route.shared)

    # axes (the strips)
    for axis, ax in ((razer or {}).get("axes") or {}).items():
        ax = ax or {}
        sc = str(ax.get("sc_action") or "")
        sc_axis = SC_AXES.get(str(axis))
        if not sc:
            continue
        if not sc_axis:
            raise BindingsError(f"razer.yaml, axis {axis}: unknown axis (choose from {', '.join(SC_AXES)})")
        am, name = resolve(sc, idx, known)
        if (am, name) not in defaults:
            raise BindingsError(f"razer.yaml, axis {axis}: {sc} is not in the default profile")
        js = effective_js(idx, defaults, am, name)
        if js and any(js.startswith(f"js{n}_") for n in sticks):
            notes.append(f"axis {axis}: {am}/{name} is on {js} (a stick); the strip does not get it")
            continue
        want = f"js{bridge}_{sc_axis}"
        cur = js_rebind(find_action(idx, am, name))
        if cur is None or cur.get("input") != want:
            changes.append(Change("razer", am, name, js, want))
        planned.add((am, name, "js"))
        group = defaults[(am, name)].option_group
        if "invert" in ax and group:
            opt = js_options(root, bridge)
            el = opt.find(group) if opt is not None else None
            old = el.get("invert") if el is not None else None
            new = "1" if ax["invert"] else "0"
            if old != new:
                changes.append(OptionChange(bridge, group, old, new))

    # old Razer bindings that are no longer in the plan: remove them, then the default applies again
    for lst in idx.values():
        for am, act in lst:
            name = act.get("name")
            rb = js_rebind(act)
            if rb is not None and rb.get("input", "").startswith(f"js{bridge}_") and not rb.get("input").endswith("_ ") \
                    and (am, name, "js") not in planned:
                changes.append(Change("razer", am, name, rb.get("input"), None))
            kb_rb = rebind_for(act, "kb")
            if kb_rb is not None and kb_rb.get("input", "")[4:] in ours and (am, name, "kb") not in planned:
                changes.append(Change("razer", am, name, kb_rb.get("input"), None))

    routes = {n: routes[n] for n in actions if n in routes}   # order of razer.yaml
    for r in {r.sc: r for r in routes.values() if r.lost}.values():
        what = f"the mouse ({r.lost})" if not sendable(r.lost) else f"the key {r.lost}"
        notes.append(f"{r.sc}: {what} is dropped; the action is on a stick and the Razer now uses {r.value}")
    return changes, routes, notes


def routes_yaml(routes: dict[str, Route]) -> str:
    stamp = dt.datetime.now().strftime("%d-%m-%Y %H:%M")
    lines = [f"# Made by python bindings.py --apply ({stamp}). Do not edit by hand:",
             "# change bindings/razer.yaml and run bindings.py again.",
             "routes:"]
    for name, r in routes.items():
        body = ", ".join(f"{k}: {v!r}" if isinstance(v, str) else f"{k}: {str(v).lower() if isinstance(v, bool) else v}"
                         for k, v in r.as_yaml().items()).replace("'", '"')
        comment = f"  # {r.sc}" if r.sc else ""
        lines.append(f"  {name}: {{{body}}}{comment}")
    return "\n".join(lines) + "\n"


def routes_body(text: str) -> str:
    """Content without the header line with the date (for comparing)."""
    return "\n".join(line for line in text.splitlines() if not line.startswith(("# Made by", "# Gemaakt door")))  # (older files had a Dutch header)


# ---------------------------------------------------------------- writing
def actionmap_element(root: ET.Element, name: str) -> ET.Element:
    """The <actionmap name=…> block; new under ActionProfiles if it is not there yet."""
    for am in root.iter("actionmap"):
        if am.get("name") == name:
            return am
    parent = next((p for p in root.iter() if p.find("actionmap") is not None), None)
    if parent is None:
        parent = root.find(".//ActionProfiles")
    return ET.SubElement(parent if parent is not None else root, "actionmap", {"name": name})


def apply_changes(root: ET.Element, changes: list) -> None:
    idx = action_index(root)
    for ch in changes:
        if isinstance(ch, OptionChange):
            opt = js_options(root, ch.instance)
            if opt is None:
                parent = root.find(".//ActionProfiles")
                opt = ET.SubElement(parent if parent is not None else root, "options",
                                    {"type": "joystick", "instance": str(ch.instance)})
            el = opt.find(ch.group)
            if el is None:
                el = ET.SubElement(opt, ch.group)
            el.set("invert", ch.new)
            continue
        act = find_action(idx, ch.actionmap, ch.action)
        if ch.new is None:   # remove own binding: the game default applies again
            rb = rebind_for(act, ch.device)
            if rb is not None:
                act.remove(rb)
            continue
        if act is None:   # action was not in the file yet (it only had the default binding)
            act = ET.SubElement(actionmap_element(root, ch.actionmap), "action", {"name": ch.action})
            idx.setdefault(ch.action, []).append((ch.actionmap, act))
        rb = rebind_for(act, ch.device)
        if rb is None:
            rb = ET.SubElement(act, "rebind")
        rb.set("input", ch.new)
        if ch.new.endswith("_ "):
            for attr in [k for k in rb.attrib if k != "input"]:   # e.g. multiTap belongs to the old button
                del rb.attrib[attr]


# ---------------------------------------------------------------- safety and writing
def game_running(procs=None) -> list[str]:
    """Command lines of Star Citizen or the RSI Launcher that are running (Linux and Windows)."""
    from .system import processes

    me = os.getpid()
    out = []
    for pid, argv in processes() if procs is None else procs:
        line = " ".join(argv)
        if pid != me and any(p.lower() in line.lower() for p in RUNNING_PATTERNS):
            out.append(f"{pid} {line}")
    return out


def backup(path: Path) -> Path:
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.backup-{stamp}")
    shutil.copy2(path, dest)
    return dest


def write(tree: ET.ElementTree, path: Path) -> None:
    ET.indent(tree, space=" ")
    tree.write(path, encoding="utf-8", xml_declaration=False, short_empty_elements=True)


def actionmaps_path(cfg: dict) -> Path | None:
    gdir = config.game_dir(cfg)
    return config.find_ci(gdir, *ACTIONMAPS) if gdir else None


# ---------------------------------------------------------------- opdrachtregel
def report(changes: list[Change], notes: list[str]) -> str:
    if not changes:
        return "Sticks: nothing to do, they are already as bindings/sticks.yaml says."
    lines = []
    for side, title in SIDES.items():
        mine = [c for c in changes if c.side == side]
        if mine:
            lines.append(f"\n{title} ({len(mine)} changes):")
            lines += ["  " + c.describe() for c in mine]
    if notes:
        lines.append("\nNote:")
        lines += [f"  - {n}" for n in notes]
    return "\n".join(lines)


def report_razer(changes: list[Change], routes: dict[str, Route], notes: list[str], routes_changed: bool) -> str:
    by = {k: [r for r in routes.values() if r.kind == k] for k in ("button", "key", "key_game", "off")}
    lines = [f"\nRazer: {len(routes)} actions — {len(by['button'])} through js3, "
             f"{len(by['key']) + len(by['key_game'])} through the keyboard, {len(by['off'])} without a game action"]
    lines += ["  " + r.describe() for r in routes.values() if r.kind != "off"]
    if by["off"]:
        lines.append("  Without a game action (the button does nothing): " + ", ".join(r.action for r in by["off"]))
    if changes:
        lines.append(f"\n  {len(changes)} changes in actionmaps.xml for the Razer:")
        lines += ["    " + c.describe() for c in changes]
    elif not routes_changed:
        lines.append("  Nothing to do: the Razer is already set up like this.")
    if notes:
        lines.append("\n  Note:")
        lines += [f"    - {n}" for n in notes]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bindings.py", description="Update Star Citizen bindings of the sticks and the Razer")
    ap.add_argument("--apply", action="store_true", help="really write (otherwise only show)")
    ap.add_argument("--file", help="another actionmaps.xml (default: the one of the channel in config.yaml)")
    ap.add_argument("--sticks", default="bindings/sticks.yaml", help="file with the wanted stick bindings")
    ap.add_argument("--razer", default=None, help="file with the Razer actions (default from config.yaml)")
    ap.add_argument("--routes", help="where the Razer routes go (default per channel, e.g. razer_routes-PTU.yaml)")
    ap.add_argument("--sticks-only", action="store_true", help="only the sticks, not the Razer")
    ap.add_argument("--defaults", help="folder with the default profile (default cache/sc, or cache/sc-PTU for PTU)")
    ap.add_argument("--config", help="other config file")
    args = ap.parse_args(argv)

    cfg = config.load(args.config)
    path = Path(args.file) if args.file else actionmaps_path(cfg)
    if not path or not path.exists():
        print(f"actionmaps.xml not found ({path or 'game folder unknown'}).")
        return 2
    sticks_file = config.resolve(args.sticks)
    if sticks_file.exists():
        spec = config.load_yaml(sticks_file)
    else:                                   # your own layout; bindings/examples/ has one to start from
        spec = {}
        print(f"No {args.sticks}: the sticks stay as they are. To start from an example, copy one from "
              "bindings/examples/ and adapt it to your sticks.")
    tree = ET.parse(path)
    from .scdata import defaults_index

    defaults = defaults_index(config.resolve(args.defaults or config.per_channel("cache/sc", cfg["channel"])))
    routes_path = config.resolve(args.routes) if args.routes else config.channel_path(
        cfg, cfg["paths"].get("razer_routes", ROUTES_FILE), fallback=False)
    razer_changes: list[Change] = []
    routes: dict[str, Route] = {}
    razer_notes: list[str] = []
    from .keybinds import STORE

    earlier = list(config.resolve(STORE).glob("*/*.xml")) + list(path.parent.glob(path.name + ".backup-*"))
    try:
        changes, notes = plan_sticks(tree.getroot(), spec, defaults=defaults, seen=devices_seen(earlier))
        if not args.sticks_only and defaults is not None:
            work = copy.deepcopy(tree.getroot())
            apply_changes(work, changes)
            razer = config.load_yaml(config.resolve(args.razer or cfg["paths"]["razer"]))
            razer_changes, routes, razer_notes = plan_razer(work, razer, defaults, spec)
    except BindingsError as err:
        print(f"Error: {err}")
        return 2

    new_routes = routes_yaml(routes) if routes else ""
    old_routes = routes_path.read_text(encoding="utf-8") if routes_path.exists() else ""
    routes_changed = bool(routes) and routes_body(new_routes) != routes_body(old_routes)

    print(f"File: {path}")
    print(report(changes, notes))
    if routes:
        print(report_razer(razer_changes, routes, razer_notes, routes_changed))
    elif not args.sticks_only:
        print("\nRazer: skipped, the default profile is missing (run python -m bridge.scdata first).")
    all_changes = changes + razer_changes
    if not all_changes and not routes_changed:
        return 0
    if not args.apply:
        print("\nOnly checked. Happy with it? Close Star Citizen and the RSI Launcher and run: python bindings.py --apply")
        return 0

    running = game_running()
    if running:
        print("\nNot written: Star Citizen or the RSI Launcher is still running:")
        print("\n".join(f"  {line}" for line in running))
        return 3
    if all_changes:
        saved = backup(path)
        apply_changes(tree.getroot(), all_changes)
        write(tree, path)
        print(f"\nWritten: {path.name}. Backup: {saved}")
        print("To undo, rename that file back to actionmaps.xml (with the game closed).")
    if routes_changed:
        routes_path.write_text(new_routes, encoding="utf-8")
        print(f"Razer routes written: {routes_path} (restart the bridge to use them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
