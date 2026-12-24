"""What you wear and carry on foot, from Game.log.

The telemetry has no gear at all. Game.log does write a line each time an item is attached to a slot
of your character, at spawn and when it moves:

    <AttachmentReceived> Player[name] Attachment[<class>_<id>, <class>, <id>] Status[persistent] Port[Armor_Helmet]

Taking the helmet off puts it in a hand (Port[weapon_attach_hand_left]); putting it on again gives
Port[Armor_Helmet]. Drawing a rifle moves it from wep_stocked_2 to weapon_attach_hand_right, and back
when you stow it. A magazine that goes into the weapon leaves its slot on the armour. A new spawn
starts with Port[Body_ItemPort] and the whole loadout again.

What the log does not tell: an item put away in the backpack or dropped, or a med pen used up. So an
item in a hand stays there until something else takes its place (med pens, grenades and magazines in
a hand are dropped after a few seconds). Names come from global.ini (python -m bridge.scdata): by the
class, or by the name key the game files give the item (gear.json: a glow stick's class is
Carryable_1H_CU_Glowstick_Blue, its name key un_portable_light_1_a_cyan, "Cyan QuikFlarePro").

The pockets count what is in them, not the kind of slot: the log names the item (a med pen can sit in an
oxy pen slot, a glow stick in a grenade slot, a salvage canister in a magazine slot, 25-12-2026).
"""
from __future__ import annotations

import datetime as dt
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("bridge.loadout")

LINE = re.compile(r"^<(?P<t>[^>]+)>.*?<AttachmentReceived> Player\[[^\]]*\] Attachment\[(?P<att>[^\]]*)\]"
                  r".*?Port\[(?P<port>[^\]]*)\]")
SPAWN_PORT = "Body_ItemPort"
ARMOUR = (("helmet", "Armor_Helmet", "Helmet"), ("core", "Armor_Torso", "Core"), ("arms", "Armor_Arms", "Arms"),
          ("legs", "Armor_Legs", "Legs"), ("undersuit", "Armor_Undersuit", "Undersuit"),
          ("backpack", "backpack", "Backpack"))
HANDS = ("weapon_attach_hand_right", "weapon_attach_hand_left")
# The pockets on the panel: which slots, and what an item is by the game files' type (gear.json). A slot's own
# kind counts only for an item the game files do not know.
POCKET_ROWS = (("pens", ("medPen_attach", "oxyPen_attach")), ("throwables", ("grenade_attach",)),
               ("ammo", ("magazine_attach",)))
MEDPEN, OXYPEN = "FPS_Consumable/MedPack", "FPS_Consumable/OxygenCap"
BODY_PORT = re.compile(r"^(Armor_\w+|backpack|weapon_attach_hand_(right|left)|wep_\w+|"
                       r"(medPen|oxyPen|grenade|magazine|utility)_attach_\d+)$")
# Which armour piece holds which pockets (the game data's item ports, 24-12-2026: rrs specialist heavy and kap
# combat light; the explorer and odyssey undersuits). Game.log names a pen or a grenade only when it goes in, not
# when you use it, nor what is already in a piece you put on: a new piece counts its pockets again from what the
# log names after it (POCKETS_KEEP_S: what came in the same go stays). The undersuit's pockets go with everything
# else when it changes (SUIT below).
POCKETS = {"Armor_Torso": ("grenade_attach", "magazine_attach"),
           "Armor_Legs": ("medPen_attach", "oxyPen_attach", "utility_attach")}
POCKETS_KEEP_S = 1.0
EMPTY = "default"                        # 5.0: the class Game.log puts on a slot you emptied
# Another undersuit or flight suit, or none: the game takes off everything else you wear (armour, helmet,
# backpack, the weapons on it and what is in its pockets) without a line in Game.log (seen in the game, 25-12-2026).
# What is in your hands stays, and what came in the same go (SUIT_KEEP_S: a whole loadout put on at once).
SUIT = "Armor_Undersuit"
SUIT_KEEP_S = 1.0
HOOK = "helmethook_attach"               # a helmet hung at the hip: not on your head
SHORT_LIVED = re.compile(r"consumable|gren|_mag$|_mag_|vial", re.I)    # gone from the hand once used
HAND_TTL_S = 15.0
MAKERS = re.compile(r"^[a-z]{3,4}$")


def pretty(cls: str) -> str:
    """A readable name from a class when global.ini has none: rrs_specialist_heavy_core_04_03_01 → Specialist Heavy Core."""
    parts = [p for p in cls.split("_") if p and not p.isdigit()]
    if len(parts) > 1 and MAKERS.match(parts[0]):
        parts = parts[1:]
    return " ".join(p.capitalize() for p in parts) or cls


_NAMES_CACHE: dict[str, tuple[float, dict[str, str]]] = {}


def load_names(ini: Path) -> dict[str, str]:
    """item_Name_<class> (or item_Name<class>) → name, from global.ini.

    Read once per file (the gear on foot and the ship's weapons share it); again after the file changed."""
    try:
        mtime = Path(ini).stat().st_mtime
    except OSError:
        return {}
    hit = _NAMES_CACHE.get(str(ini))
    if hit and hit[0] == mtime:
        return hit[1]
    names: dict[str, str] = {}
    try:
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                if not line[:9].lower() == "item_name" or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip().split(",", 1)[0][9:].lstrip("_").lower()
                value = value.strip()
                if key and value and not value.startswith("@"):
                    names[key] = value
    except OSError:
        return names
    _NAMES_CACHE[str(ini)] = (mtime, names)
    return names


def _when(stamp: str) -> float:
    try:
        return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


class Loadout:
    """The slots of your character, kept up to date from AttachmentReceived lines."""

    def __init__(self, names: Callable[[], dict[str, str]] | None = None, clock: Callable[[], float] = time.time,
                 ports_of: Callable[[str], set | None] | None = None,
                 item_of: Callable[[str], tuple[str, str] | None] | None = None):
        self.spawn_t = 0.0
        self.pockets_note: tuple[str, str, int] | None = None   # (port, "new"/"off", pockets dropped): for GL01
        self.dropped_note: tuple[str, list[str]] | None = None  # (what, what was taken off without a line): for GL02
        self._ports_of = ports_of or (lambda cls: None)           # a core's ports (gear.json)
        self._item_of = item_of or (lambda cls: None)             # an item's (type/subtype, name key) (gear.json)
        self._names_fn = names
        self._names: dict[str, str] | None = None
        self.clock = clock
        self.reset()

    def reset(self) -> None:
        self.items: dict[str, dict] = {}       # id → {"cls", "port", "t"}
        self.ports: dict[str, str] = {}        # port → id
        self.last_helmet = ""                  # class of the last helmet seen (to name it when it is off)

    # -------------------------------------------------- reading
    def feed(self, line: str) -> bool:
        """One line of Game.log; True when it changed the loadout."""
        if "<AttachmentReceived>" not in line:
            return False
        m = LINE.search(line)
        if not m:
            return False
        parts = [p.strip() for p in m.group("att").split(",")]
        cls = parts[1] if len(parts) > 1 and parts[1] else parts[0]
        item = parts[2] if len(parts) > 2 and parts[2] else parts[0]
        port = m.group("port")
        t = _when(m.group("t"))
        if port == SPAWN_PORT:                 # a new character in the world: everything comes again
            self.reset()
            self.spawn_t = t                   # for the death recap: a spawn after going down = respawn
            return True
        if cls.lower() == EMPTY:               # the slot is empty now (5.0): what was in it is gone
            gone = self.ports.pop(port, None)
            was = self.items.pop(gone, None) if gone is not None else None
            if port == SUIT:
                self._change_suit("undersuit taken off", t)
            elif port in POCKETS:
                self._pockets(port, "off", t, keep_same_go=False)
            if port == "Armor_Torso" and was and "backpack" in (self._ports_of(was["cls"]) or ()) and self._drop("backpack"):
                self.dropped_note = ("core taken off", ["backpack"])
            return True
        old = self.items.get(item)
        again = old is not None and old["port"] == port and self.ports.get(port) == item   # named once more
        if old is not None and self.ports.get(old["port"]) == item:
            del self.ports[old["port"]]        # it moved away from where it was
        if port == HOOK and "helmet" in cls.lower():
            head = self.ports.get("Armor_Helmet")       # a helmet hung at the hip: your head is empty now
            if head is not None and head != item:
                self._drop("Armor_Helmet")
            self.last_helmet = cls
        if not BODY_PORT.match(port):          # into a weapon, a helmet, a mobiGlas ...: not on you as such
            self.items.pop(item, None)
            return True
        other = self.ports.get(port)
        if other is not None and other != item:
            self.items.pop(other, None)        # the slot had something else: that is gone now
        self.items[item] = {"cls": cls, "port": port, "t": t}
        self.ports[port] = item
        if port == "Armor_Helmet" or "helmet" in cls.lower():
            self.last_helmet = cls
        if port == SUIT and not again:
            self._change_suit("undersuit changed", t)
        elif port in POCKETS and not again:
            self._pockets(port, "new", t, keep_same_go=True)
        return True

    def _drop(self, port: str) -> bool:
        gone = self.ports.pop(port, None)
        if gone is None:
            return False
        self.items.pop(gone, None)
        return True

    def _change_suit(self, why: str, t: float) -> None:
        """Another undersuit, or none: everything else on you is off now, but what is in your hands and what came
        in the same go. Not right after a spawn: that names it all. dropped_note says what went (GL02)."""
        if t - self.spawn_t <= 2.0:
            return
        armour = {port: key for key, port, _label in ARMOUR}
        slots, back, pockets = [], 0, 0
        sidearm = False
        for port, i in sorted(self.ports.items()):
            it = self.items.get(i)
            if port == SUIT or port in HANDS or not BODY_PORT.match(port) or (it and it["t"] >= t - SUIT_KEEP_S):
                continue
            self._drop(port)
            if port in armour:
                slots.append(port)
            elif port == "wep_sidearm":
                sidearm = True
            elif port.startswith("wep_"):
                back += 1
            else:
                pockets += 1
        parts = [key for key, port, _label in ARMOUR if port in slots]
        if sidearm:
            parts.append("sidearm")
        if back:
            parts.append("weapon on the back" if back == 1 else f"{back} weapons on the back")
        if pockets:
            parts.append("1 pocket item" if pockets == 1 else f"{pockets} pocket items")
        self.dropped_note = (why, parts)

    def _pockets(self, port: str, why: str, t: float, keep_same_go: bool) -> None:
        """A piece with pockets came or went: its kind of pockets are counted again from what the log names
        from now on (a new piece keeps what came in the same go). Not right after a spawn: that names them all."""
        kinds = POCKETS[port]
        before = t - POCKETS_KEEP_S if keep_same_go else float("inf")
        dropped = 0
        for p, i in list(self.ports.items()):
            base, _, n = p.rpartition("_")
            it = self.items.get(i)
            if base in kinds and n.isdigit() and it is not None and it["t"] < before:
                del self.ports[p]
                self.items.pop(i, None)
                dropped += 1
        if t - self.spawn_t > 2.0:
            self.pockets_note = (port, why, dropped)

    # -------------------------------------------------- what it adds up to
    def known_name(self, cls: str) -> str:
        """The English name from global.ini, by the class or the item's name key (gear.json); '' when neither."""
        if self._names is None:
            self._names = self._names_fn() if self._names_fn else {}
        got = self._names.get(cls.lower())
        if got:
            return got
        item = self._item_of(cls)
        return self._names.get(item[1]) or "" if item and item[1] else ""

    def name(self, cls: str) -> str:
        return self.known_name(cls) or pretty(cls)

    def _at(self, port: str) -> dict | None:
        item = self.ports.get(port)
        return self.items.get(item) if item else None

    def _in_hands(self) -> list[dict]:
        out = []
        now = self.clock()
        for port in HANDS:
            it = self._at(port)
            if it and not (SHORT_LIVED.search(it["cls"]) and now - it["t"] > HAND_TTL_S):
                out.append(it)
        return out

    def classes(self) -> dict[str, str]:
        """The class name of what is in each armour slot (ARMOUR), '' when it is empty."""
        out = {}
        for key, port, _label in ARMOUR:
            it = self._at(port)
            out[key] = it["cls"] if it else ""
        return out

    def helmet(self) -> str:
        """on (on your head), hand (in a hand), off (taken off, not in a hand) or none (no helmet seen)."""
        if self._at("Armor_Helmet"):
            return "on"
        if any("helmet" in it["cls"].lower() for it in self._in_hands()):
            return "hand"
        return "off" if self.last_helmet else "none"

    def _pocket_values(self) -> dict[str, Any]:
        """gear_pockets: per row (POCKET_ROWS) [name, count] in slot order, name '' for an item that global.ini
        does not name (the panel then says "2 pens"); and the numbers gear_medpens, gear_oxypens (by what the item
        is, by the slot when the game files do not know it), gear_grenades and gear_mags (all in those slots)."""
        rows: dict[str, dict[str, int]] = {row: {} for row, _bases in POCKET_ROWS}
        row_of = {base: row for row, bases in POCKET_ROWS for base in bases}
        med = oxy = 0
        slots = []
        for p, i in self.ports.items():
            base, _, n = p.rpartition("_")
            if base in row_of and n.isdigit() and i in self.items:
                slots.append((base, int(n), self.items[i]["cls"]))
        for base, _n, cls in sorted(slots):
            name = self.known_name(cls)
            rows[row_of[base]][name] = rows[row_of[base]].get(name, 0) + 1
            kind = (self._item_of(cls) or ("",))[0]
            if kind == MEDPEN or (not kind and base == "medPen_attach"):
                med += 1
            elif kind == OXYPEN or (not kind and base == "oxyPen_attach"):
                oxy += 1
        return {"gear_pockets": {row: [[name, n] for name, n in got.items()] for row, got in rows.items()},
                "gear_medpens": med, "gear_oxypens": oxy,
                "gear_grenades": sum(rows["throwables"].values()), "gear_mags": sum(rows["ammo"].values())}

    def values(self) -> dict[str, Any]:
        """For the panel: gear_* values (text) and sc_helmet when the log knows it."""
        v: dict[str, Any] = {}
        for key, port, _label in ARMOUR:
            it = self._at(port)
            v[f"gear_{key}"] = self.name(it["cls"]) if it else ""
        hands = self._in_hands()
        helmet = self.helmet()
        v["gear_helmet_state"] = helmet
        if helmet in ("hand", "off"):
            v["gear_helmet"] = self.name(self.last_helmet)
        v["gear_hands"] = ", ".join(self.name(it["cls"]) for it in hands if "helmet" not in it["cls"].lower())
        holsters = sorted((p, self.items[i]) for p, i in self.ports.items() if p.startswith("wep_"))
        v["gear_sidearm"] = ", ".join(self.name(it["cls"]) for p, it in holsters if p == "wep_sidearm")
        v["gear_back"] = ", ".join(self.name(it["cls"]) for p, it in holsters if p != "wep_sidearm")
        v.update(self._pocket_values())
        v["gear_tools"] = ", ".join(self.name(self.items[i]["cls"]) for p, i in sorted(self.ports.items())
                                    if p.startswith("utility_attach_"))
        v["gear_known"] = 1 if self.items else 0
        return v


GEAR_VARIABLES = {
    "gear_known": "0/1 · the loadout is known from Game.log",
    "gear_helmet": "helmet name (on your head or in a hand)",
    "gear_helmet_state": "on · hand · off · none (from Game.log)",
    "gear_core": "core (torso armour)", "gear_arms": "arm armour", "gear_legs": "leg armour",
    "gear_undersuit": "undersuit", "gear_backpack": "backpack",
    "gear_hands": "what is in your hands (not the helmet)",
    "gear_sidearm": "weapon on the hip", "gear_back": "weapons on the back",
    "gear_pockets": "pens, throwables and ammo in the pockets: per row [name, count] ('' = not named in global.ini)",
    "gear_medpens": "MedPens in the pockets", "gear_oxypens": "OxyPens in the pockets",
    "gear_grenades": "throwables in the grenade slots (grenades, glow sticks ...)",
    "gear_mags": "what is in the magazine slots (magazines, batteries, canisters ...)",
    "gear_tools": "tools on the armour (multitool, binoculars ...)",
}
