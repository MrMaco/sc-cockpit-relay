"""Names of the ship's weapons, for the panel and Companion.

The telemetry lists each weapon with its class and a serial number (TOAG_LaserRepeater_S3_957435481393),
whether it has power, whether it is ready to fire and whether it is in the current weapon group. The
name comes from the game's own texts (global.ini, made by python -m bridge.scdata): item_Name<class>,
e.g. "Yeng'tu Repeater". Without global.ini the class is made readable ("Laser Repeater").

What the telemetry does not have: which power plant, coolers, shield generators or quantum drive are
fitted. Those are only on/off per system (vehicle.state.power) with a warning lamp each; Game.log does
not name them either.
"""
from __future__ import annotations

import re
from typing import Any

from .mapper import WEAPON_SLOTS as SLOTS             # sc_wpn1 .. sc_wpn8
SERIAL = re.compile(r"_\d{6,}$")                       # the serial number at the end of the name
SIZE = re.compile(r"(?i)(?:^|_)S(\d{1,2})(?=_|$)")
MAKER = re.compile(r"^[A-Za-z]{3,4}$")
CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def weapon_class(name: str) -> str:
    """TOAG_LaserRepeater_S3_957435481393 → TOAG_LaserRepeater_S3."""
    return SERIAL.sub("", str(name or "").strip())


def weapon_size(cls: str) -> int | str:
    """The size from the class (…_S3 → 3), or "" when the class does not say."""
    m = SIZE.search(cls or "")
    return int(m.group(1)) if m else ""


def weapon_pretty(cls: str) -> str:
    """A readable name from the class when global.ini has none: TOAG_LaserRepeater_S3 → Laser Repeater."""
    parts = [p for p in (cls or "").split("_") if p and not p.isdigit() and not SIZE.fullmatch("_" + p)]
    if len(parts) > 1 and MAKER.match(parts[0]):
        parts = parts[1:]
    words = [w for p in parts for w in CAMEL.split(p) if w]
    return " ".join(w[:1].upper() + w[1:] for w in words) or cls


def weapon_label(cls: str, names: dict[str, str] | None) -> str:
    """The game's name for the class (keys of loadout.load_names are in lower case), else weapon_pretty."""
    if not cls:
        return ""
    return (names or {}).get(cls.lower()) or weapon_pretty(cls)


def weapon_variables(raw: Any, names: dict[str, str] | None) -> dict[str, Any]:
    """sc_wpnN_name / _size / _group for each weapon slot ("" for an empty slot).

    The slots follow the order of the telemetry, like sc_wpnN (the state). With more than eight
    weapons the last slot stands for the rest: their name when they are all the same, else "Other weapons".
    """
    weapons = [w for w in raw if isinstance(w, dict)] if isinstance(raw, list) else []
    out: dict[str, Any] = {}
    for i in range(SLOTS):
        rest = weapons[i:] if i == SLOTS - 1 else weapons[i:i + 1]
        if not rest:
            out.update({f"sc_wpn{i + 1}_name": "", f"sc_wpn{i + 1}_size": "", f"sc_wpn{i + 1}_group": ""})
            continue
        classes = [weapon_class(w.get("name", "")) for w in rest]
        labels = {weapon_label(c, names) for c in classes}
        sizes = {weapon_size(c) for c in classes}
        out[f"sc_wpn{i + 1}_name"] = labels.pop() if len(labels) == 1 else "Other weapons"
        out[f"sc_wpn{i + 1}_size"] = sizes.pop() if len(sizes) == 1 else ""
        out[f"sc_wpn{i + 1}_group"] = 1 if any(w.get("contained_in_preset") for w in rest) else 0
    return out


DESCRIPTIONS = {
    **{f"sc_wpn{i}_name": f"text · name of weapon {i} from the game (global.ini), empty = no weapon"
       + (" (with more than 8: the rest)" if i == SLOTS else "") for i in range(1, SLOTS + 1)},
    **{f"sc_wpn{i}_size": f"number · size of weapon {i} (S1, S2 … as 1, 2 …), empty = unknown"
       for i in range(1, SLOTS + 1)},
    **{f"sc_wpn{i}_group": f"0/1 · weapon {i} is in the current weapon group (preset), empty = no weapon"
       for i in range(1, SLOTS + 1)},
}
