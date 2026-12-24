"""Where the armour hangs, from the game data: cache/sc/gear.json (not in git).

python -m bridge.scdata asks the plugin for its part of the game data (GameLogPlugin.game_data → index()).
In Star Citizen the armour hangs on ports of the undersuit (Armor_Torso, Armor_Arms, Armor_Legs, Armor_Helmet)
and the backpack on a port of the core. A flight suit has fewer of those ports (the MRAI flight suit only
Armor_Helmet; the Navy and BASL ones Armor_Torso and Armor_Helmet, 25-12-2026), so the game takes off what
has no place on it, and Game.log does not say so. bridge/loadout.py uses this to drop what cannot be worn:

  {"version": 1, "build": "…", "made": <epoch>,
   "ports": {"mrai_flightsuit_01_05_01": ["Armor_Helmet"], "rrs_specialist_heavy_core_04_03_01": ["backpack"], …}}

Per undersuit and core (lower case class): which of PORTS it has.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

VERSION = 1
FILE = "gear.json"
PORTS = ("Armor_Torso", "Armor_Arms", "Armor_Legs", "Armor_Helmet", "backpack")
TYPES = ("Char_Armor_Undersuit", "Char_Armor_Torso")
_NAME = re.compile(r'"Name": "([^"]+)"')


def index(dc, build: str = "") -> dict:
    from ....scgeom import _components

    si = dc.struct_index
    ports: dict[str, list[str]] = {}
    if "SAttachableComponentParams" in si:
        for i in dc.records_of("EntityClassDefinition"):
            if "/characters/human/" not in dc.text(dc.records[i][1]).lower():
                continue
            rec = dc.record(i, depth=0)
            ptrs = _components(rec)
            if "SAttachableComponentParams" not in ptrs:
                continue
            a = dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=3)
            if str((a.get("AttachDef") or {}).get("Type") or "") not in TYPES:
                continue
            key = next((k for k in ptrs if "ItemPortContainer" in k and k in si), None)
            names = set(_NAME.findall(json.dumps(dc.instance(si[key], ptrs[key], depth=6)))) if key else set()
            ports[str(rec.get("_record") or "").split(".", 1)[-1].lower()] = [p for p in PORTS if p in names]
    return {"version": VERSION, "build": build, "made": int(time.time()), "ports": ports}


def write(data: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


class Ports:
    """ports_of(class) for bridge.loadout.Loadout: the ports of PORTS an undersuit or a core has, or None when
    gear.json does not know it (then nothing is dropped). gear.json is read again when it changed."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._stamp = None
        self._ports: dict[str, list[str]] = {}

    def __call__(self, cls: str) -> set[str] | None:
        try:
            stamp = self.path.stat().st_mtime_ns
        except OSError:
            return None
        if stamp != self._stamp:
            self._stamp = stamp
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            self._ports = data.get("ports") or {} if data.get("version") == VERSION else {}
        got = self._ports.get(str(cls or "").lower())
        return set(got) if got is not None else None
