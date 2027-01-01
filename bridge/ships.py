"""Ship profiles from ships.yaml (which industrial modes and modules a ship has), the ship's name and maker.

The name comes from the game's own texts (global.ini, made by python -m bridge.scdata): the short
name where there is one (vehicle_NameCNOU_Mustang_Alpha_short = Mustang Alpha). The class the
telemetry sends is not always a key there (ANVL_C8R_Pisces vs vehicle_NameANVL_C8R_Pisces_Rescue),
so a key that starts with the class counts too. Without global.ini: the class without its maker
and underscores (CNOU_Mustang_Alpha -> Mustang Alpha).

The maker (sc_ship_maker, the panel's theme "Ship maker (automatic)") is the game's own maker of the ship
(bridge/makers.py, cache/sc/makers.json from the game files: the Vanduul Scythe is made by Esperia there),
else the first word of the ship's name, else its class code. TH01 says which, each time you board a ship.
"""
from __future__ import annotations

import fnmatch
import logging
import re
from pathlib import Path
from typing import Callable

log = logging.getLogger("bridge.ships")

ALL_MODES = ("mining", "salvage", "refuel")
MAKER = re.compile(r"^[A-Za-z]{3,4}$")
PREFIX = "vehicle_name"


def load_vehicle_names(ini: Path) -> dict[str, str]:
    """vehicle_Name<class>[_short] -> text, from global.ini (keys in lower case)."""
    names: dict[str, str] = {}
    try:
        with open(ini, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                if line[:12].lower() != PREFIX or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip().split(",", 1)[0][12:].lstrip("_").lower()
                value = value.strip()
                if key and value and not value.startswith("@"):
                    names[key] = value
    except OSError:
        pass
    return names


# Ground vehicles, gravlev bikes and boats, by how their class or seat name starts (case-insensitive,
# * = anything). For wheeled ground vehicles Star Citizen sends no vehicle data: no vehicle block at all, only
# the seat you sit in. 4.x: a ROC-DS, December 2026 (GRIN_ROC_DS_Turret_Mining_930600597383); 5.0 (build
# 13486822, 24-12-2026): the MTC, the MDC and the ROC. A gravlev bike (Dragonfly) did send its data in 4.x;
# 5.0 and boats not tried yet. The list in ships.yaml (ground_vehicles) replaces this one. A vehicle type the
# game does send always counts.
# The MTC's driver seat is GRIN_MXC_... (5.0, 24-12-2026: Game.log gives GRIN_MTC as the vehicle).
GROUND_VEHICLES = {
    "ground": ["GRIN_ROC*", "GRIN_PTV*", "GRIN_STV*", "GRIN_UTV*", "GRIN_MTC*", "GRIN_MXC*", "GRIN_MDC*",
               "TMBL_Cyclone*", "TMBL_Nova*", "TMBL_Storm*", "TMBL_Ranger*",
               "RSI_Ursa*", "RSI_Lynx*", "ANVL_Ballista*", "ANVL_Centurion*", "ANVL_Spartan*",
               "DRAK_Mule*", "ARGO_CSV*", "ORIG_G12*"],
    "gravlev": ["DRAK_Dragonfly*", "MRAI_Pulse*", "ORIG_X1*", "XIAN_Nox*", "CNOU_HoverQuad*"],
    "boat": [],
}
VEHICLE_KINDS = ("ground", "gravlev", "boat")
# where the vehicle's class ends in a seat name: GRIN_ROC_DS | _Turret_Mining_930600597383,
# GRIN_MDC | _SCItem_SeatDashboard_Pilot_935425038141
SEAT_WORDS = ("scitem", "seat", "turret", "dashboard", "driver", "pilot", "copilot", "gunner", "passenger",
              "bench", "cockpit", "operator", "bed")


# the maker, from the first word of the game's full ship name (Mirai Fury is MISC_Fury inside the game,
# so the class code alone is not enough), else from the code; the ids are the panel's themes
MAKER_WORDS = {"aegis": "aegis", "anvil": "anvil", "aopoa": "aopoa", "argo": "argo", "banu": "banu",
               "c.o.": "cnou", "consolidated": "cnou", "crusader": "crusader", "drake": "drake",
               "esperia": "esperia", "gatac": "gatac", "greycat": "greycat", "kruger": "kruger",
               "mirai": "mirai", "misc": "misc", "origin": "origin", "rsi": "rsi", "roberts": "rsi",
               "tumbril": "tumbril", "vanduul": "vanduul"}
MAKER_CODES = {"AEGS": "aegis", "ANVL": "anvil", "XIAN": "aopoa", "XNAA": "aopoa", "ARGO": "argo",
               "BANU": "banu", "CNOU": "cnou", "CRUS": "crusader", "DRAK": "drake", "ESPR": "esperia",
               "GAMA": "gatac", "GRIN": "greycat", "KRIG": "kruger", "MRAI": "mirai", "MISC": "misc",
               "ORIG": "origin", "RSI": "rsi", "TMBL": "tumbril", "VNCL": "vanduul"}


def _name_key(class_name: str, names: dict[str, str]) -> str:
    """The global.ini key for a class: the class itself, else the shortest longer key that starts with it."""
    key = class_name.lower()
    if key in names:
        return key
    longer = sorted((k for k in names if k.startswith(key + "_") and not k.endswith("_short")), key=len)
    return longer[0] if longer else ""


def vehicle_maker(class_name: str, names: dict[str, str] | None = None) -> str:
    """The maker's theme id (drake, mirai, ...) or "" when unknown."""
    cn = (class_name or "").strip()
    if not cn:
        return ""
    names = names or {}
    key = _name_key(cn, names)
    if key:
        first = names[key].split()[0].lower() if names[key].split() else ""
        if first in MAKER_WORDS:
            return MAKER_WORDS[first]
    return MAKER_CODES.get(cn.split("_")[0].upper(), "")


def vehicle_label(class_name: str, names: dict[str, str] | None = None) -> str:
    """A readable ship name: the game's short name, else its full name, else the class tidied up."""
    cn = (class_name or "").strip()
    if not cn:
        return ""
    names = names or {}
    key = _name_key(cn, names)
    if key:
        return names.get(key + "_short") or names[key]
    parts = [p for p in cn.split("_") if p]
    if len(parts) > 1 and MAKER.match(parts[0]):
        parts = parts[1:]
    return " ".join(parts)


class Ships:
    def __init__(self, data: dict | None, names: Callable[[], dict[str, str]] | None = None,
                 makers: Callable[[], dict[str, str]] | None = None):
        self._names_from = names
        self._names: dict[str, str] | None = None
        self._makers_from = makers                  # class -> the game's maker record (bridge/makers.py)
        self._boarded = ""                          # the ship TH01 was last written for
        self._labels: dict[str, str] = {}
        self.profiles: list[tuple[str, str, dict]] = []  # (name, pattern, profile)
        for name, prof in ((data or {}).get("ships") or {}).items():
            prof = dict(prof or {})
            pattern = str(prof.get("match", name))
            self.profiles.append((name, pattern.lower(), prof))
        self._warned: set[str] = set()
        listed = (data or {}).get("ground_vehicles")
        source = listed if isinstance(listed, dict) else GROUND_VEHICLES
        self.ground_patterns = [(str(p).lower(), kind) for kind in VEHICLE_KINDS
                                for p in (source.get(kind) or []) if str(p).strip()]
        self._kinds: dict[str, str] = {}
        self._seats: dict[str, str] = {}

    def ground_type(self, name: str) -> str:
        """'ground', 'gravlev' or 'boat' when a class or seat name is in the list of ground vehicles, else ''."""
        key = (name or "").strip().lower()
        if not key:
            return ""
        if key not in self._kinds:
            self._kinds[key] = next((kind for pattern, kind in self.ground_patterns
                                     if fnmatch.fnmatchcase(key, pattern)), "")
        return self._kinds[key]

    def vehicle_from_seat(self, seat: str) -> str:
        """The vehicle's class from a seat name: the part before the first seat word or number
        (GRIN_ROC_DS_Turret_Mining_930600597383 -> GRIN_ROC_DS), shortened to a class from
        global.ini when only a shorter one is known there."""
        seat = (seat or "").strip()
        if seat not in self._seats:
            parts = seat.split("_")
            cut = seat
            for i, part in enumerate(parts[1:], 1):
                if part.isdigit() or part.lower().startswith(SEAT_WORDS):
                    cut = "_".join(parts[:i])
                    break
            low = cut.lower()
            names = self._known()
            if low not in names:
                keys = [k for k in names if not k.endswith("_short") and low.startswith(k + "_")]
                if keys:
                    cut = cut[:len(max(keys, key=len))]
            self._seats[seat] = cut
        return self._seats[seat]

    def lookup(self, class_name: str) -> tuple[str, dict] | None:
        cn = (class_name or "").lower()
        if not cn:
            return None
        for name, pattern, prof in self.profiles:
            if fnmatch.fnmatchcase(cn, pattern):
                return name, prof
        if class_name not in self._warned:
            log.info("Ship %s is not in ships.yaml: all modes stay available", class_name)
            self._warned.add(class_name)
        return None

    def _known(self) -> dict[str, str]:
        if self._names is None:
            self._names = self._names_from() if self._names_from else {}
        return self._names

    def label(self, class_name: str) -> str:
        if class_name not in self._labels:
            self._labels[class_name] = vehicle_label(class_name, self._known())
        return self._labels[class_name]

    def maker(self, class_name: str) -> str:
        return self.maker_and_why(class_name)[0]

    def maker_and_why(self, class_name: str) -> tuple[str, str]:
        """(the panel theme of the ship's maker, where it comes from): the game's own maker of the ship, else
        its name or class code."""
        key = "maker:" + class_name
        if key not in self._labels:
            from .makers import theme_of

            code = (self._makers_from() if self._makers_from else {}).get(class_name, "")
            theme = theme_of(code, MAKER_CODES) if code else ""
            if theme:
                why = f"maker {code} (game files)"
            else:
                theme = vehicle_maker(class_name, self._known())
                why = "the ship's name" + (f" (the game's maker {code} has no theme)" if code else
                                           " (no maker from the game files)")
            self._labels[key], self._labels["why:" + class_name] = theme, why
        return self._labels[key], self._labels["why:" + class_name]

    def variables(self, class_name: str, in_vehicle: bool, op_mode: str = "") -> dict:
        if not in_vehicle:
            self._boarded = ""
            return {
                "sc_ship_label": "",
                "sc_ship_maker": "",
                "sc_ship_profile": "",
                "sc_can_mining": 0, "sc_can_salvage": 0, "sc_can_refuel": 0,
                "sc_module1_name": "", "sc_module2_name": "",
            }
        found = self.lookup(class_name)
        if found is None:
            name, modes, prof = "", set(ALL_MODES), {}
        else:
            name, prof = found
            modes = set(prof.get("modes") or [])
        mining = list(prof.get("mining_modules") or ["Module 1", "Module 2"])
        salvage = list(prof.get("salvage_modules") or ["Module 1", "Module 2"])
        if op_mode == "mining" or (op_mode != "salvage" and "mining" in modes and "salvage" not in modes):
            modules = mining
        else:
            modules = salvage
        modules += ["", ""]
        theme, why = self.maker_and_why(class_name)
        if class_name and class_name != self._boarded:
            self._boarded = class_name
            if theme:
                log.info("TH01 OK - panel theme for %s: %s -> %s", class_name, why, theme)
            else:
                log.info("TH01 FAIL - panel theme for %s: %s, no maker known -> the overhead panel", class_name, why)
        return {
            "sc_ship_label": self.label(class_name),
            "sc_ship_maker": theme,
            "sc_ship_profile": name,
            "sc_can_mining": int("mining" in modes),
            "sc_can_salvage": int("salvage" in modes),
            "sc_can_refuel": int("refuel" in modes),
            "sc_module1_name": modules[0],
            "sc_module2_name": modules[1],
        }
