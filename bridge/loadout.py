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
a hand are dropped after a few seconds). Names come from global.ini (python -m bridge.scdata).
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
COUNTED = {"medPen_attach": "medpens", "oxyPen_attach": "oxypens", "grenade_attach": "grenades",
           "magazine_attach": "mags"}
BODY_PORT = re.compile(r"^(Armor_\w+|backpack|weapon_attach_hand_(right|left)|wep_\w+|"
                       r"(medPen|oxyPen|grenade|magazine|utility)_attach_\d+)$")
# Which armour piece holds which pockets (the game data's item ports, 24-12-2026: rrs specialist heavy and kap
# combat light; the explorer and odyssey undersuits). Game.log names a pen or a grenade only when it goes in, not
# when you use it, nor what is already in a piece you put on: a new piece counts its pockets again from what the
# log names after it (POCKETS_KEEP_S: what came in the same go stays).
POCKETS = {"Armor_Torso": ("grenade_attach", "magazine_attach"),
           "Armor_Legs": ("medPen_attach", "oxyPen_attach", "utility_attach"),
           "Armor_Undersuit": ("magazine_attach", "utility_attach", "medPen_attach", "oxyPen_attach")}
POCKETS_KEEP_S = 1.0
EMPTY = "default"                        # 5.0: the class Game.log puts on a slot you emptied
# The armour hangs on ports of the undersuit, the backpack on a port of the core (the game data, 25-12-2026):
# what has no port on a new undersuit is taken off by the game without a line in Game.log
WORN_ON_SUIT = (("Armor_Torso", "core"), ("Armor_Arms", "arms"), ("Armor_Legs", "legs"), ("Armor_Helmet", "helmet"))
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
                 ports_of: Callable[[str], set | None] | None = None):
        self.spawn_t = 0.0
        self.pockets_note: tuple[str, str, int] | None = None   # (port, "new"/"off", pockets dropped): for GL01
        self.dropped_note: tuple[str, list[str]] | None = None  # (what, slots taken off without a line): for GL02
        self._ports_of = ports_of or (lambda cls: None)           # an undersuit's or a core's ports (gear.json)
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
            if port in POCKETS:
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
        if port in POCKETS and not again:
            self._pockets(port, "new", t, keep_same_go=True)
        if port == "Armor_Undersuit" and not again:
            self._fit_undersuit(cls)
        return True

    def _drop(self, port: str) -> bool:
        gone = self.ports.pop(port, None)
        if gone is None:
            return False
        self.items.pop(gone, None)
        return True

    def _fit_undersuit(self, cls: str) -> None:
        """A new undersuit: the armour it has no port for is off now (a flight suit), and the backpack with the
        core. What it has a port for stays: Game.log does not say whether it went over."""
        has = self._ports_of(cls)
        if has is None:
            return
        dropped = [slot for port, slot in WORN_ON_SUIT if port not in has and self._at(port) and self._drop(port)]
        if "core" in dropped and self._drop("backpack"):
            dropped.append("backpack")
        if dropped:
            self.dropped_note = (cls, dropped)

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
    def name(self, cls: str) -> str:
        if self._names is None:
            self._names = self._names_fn() if self._names_fn else {}
        return self._names.get(cls.lower()) or pretty(cls)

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
        counts = {name: 0 for name in COUNTED.values()}
        for p in self.ports:
            base = p.rsplit("_", 1)[0]
            if base in COUNTED and p[len(base) + 1:].isdigit():
                counts[COUNTED[base]] += 1
        for name, n in counts.items():
            v[f"gear_{name}"] = n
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
    "gear_medpens": "med pens on the armour", "gear_oxypens": "oxy pens on the armour",
    "gear_grenades": "grenades on the armour", "gear_mags": "spare magazines on the armour",
    "gear_tools": "tools on the armour (multitool, binoculars ...)",
}
