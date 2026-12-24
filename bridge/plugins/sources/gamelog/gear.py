"""What the gear on foot is, from the game data: cache/sc/gear.json (not in git).

python -m bridge.scdata asks the plugin for its part of the game data (GameLogPlugin.game_data → index()).
bridge/loadout.py uses it for two things Game.log does not say:

- the ports of every core: the backpack hangs on a port of the core ("backpack"), so a core taken off takes
  the backpack with it;
- what an item in a pocket is: its type and subtype (AttachDef Type/SubType) and its name key in global.ini,
  which is not always its class (the game files, 25-12-2026: crlf_consumable_healing_01 is
  FPS_Consumable/MedPack, "MedPen (Hemozal)"; Carryable_1H_CU_Glowstick_Blue is WeaponPersonal/Grenade with
  the name key un_portable_light_1_a_cyan, "Cyan QuikFlarePro"; grin_tool_resource_salvage_repair_01_filled is
  WeaponAttachment/Magazine, grin_tool_01_salvage_mag, "Cambio SRT Canister").

  {"version": 1, "build": "…", "made": <epoch>,
   "ports": {"rrs_specialist_heavy_core_04_03_01": ["backpack"], …},
   "items": {"crlf_consumable_healing_01": ["FPS_Consumable/MedPack", "crlf_consumable_healing_01"], …}}

Classes in lower case; a name key as bridge.loadout.load_names keeps it (no item_Name, lower case).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

VERSION = 1
FILE = "gear.json"
PORTS = ("backpack",)
TYPES = ("Char_Armor_Torso",)
# what the pockets take (the item ports of the cores, legs and undersuits, 25-12-2026)
ITEM_TYPES = ("FPS_Consumable", "WeaponAttachment", "WeaponPersonal", "FPS_Deployable", "RemovableChip")
_NAME = re.compile(r'"Name": "([^"]+)"')


def index(dc, build: str = "") -> dict:
    from ....scgeom import _components

    si = dc.struct_index
    ports: dict[str, list[str]] = {}
    items: dict[str, list[str]] = {}
    if "SAttachableComponentParams" in si:
        for i in dc.records_of("EntityClassDefinition"):
            rec = dc.record(i, depth=0)
            ptrs = _components(rec)
            if "SAttachableComponentParams" not in ptrs:
                continue
            a = dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=3)
            d = a.get("AttachDef") or {}
            kind = str(d.get("Type") or "")
            cls = str(rec.get("_record") or "").split(".", 1)[-1].lower()
            if kind in ITEM_TYPES:
                items[cls] = [f"{kind}/{d.get('SubType') or ''}", name_key((d.get("Localization") or {}).get("Name"))]
                continue
            if kind not in TYPES or "/characters/human/" not in dc.text(dc.records[i][1]).lower():
                continue
            key = next((k for k in ptrs if "ItemPortContainer" in k and k in si), None)
            names = set(_NAME.findall(json.dumps(dc.instance(si[key], ptrs[key], depth=6)))) if key else set()
            ports[cls] = [p for p in PORTS if p in names]
    return {"version": VERSION, "build": build, "made": int(time.time()), "ports": ports, "items": items}


def name_key(loc) -> str:
    """@item_NameXyz (an AttachDef's Localization Name) → xyz, as bridge.loadout.load_names keys global.ini."""
    key = str(loc or "").lstrip("@")
    if key.lower().startswith("item_name"):
        key = key[9:].lstrip("_")
    return key.lower()


def write(data: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


class _File:
    """gear.json, read again when it changed; {} when it is missing or of another version."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._stamp = None
        self.data: dict = {}

    def get(self) -> dict | None:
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
            self.data = data if data.get("version") == VERSION else {}
        return self.data


class Ports:
    """ports_of(class) for bridge.loadout.Loadout: the ports of PORTS a core has, or None when gear.json does not
    know it (then nothing is dropped)."""

    def __init__(self, path: Path, file: _File | None = None):
        self.file = file or _File(path)

    def __call__(self, cls: str) -> set[str] | None:
        got = ((self.file.get() or {}).get("ports") or {}).get(str(cls or "").lower())
        return set(got) if got is not None else None


class Items:
    """item_of(class) for bridge.loadout.Loadout: (type/subtype, name key) of a pocket item, or None when gear.json
    does not know it (then the slot's own kind counts)."""

    def __init__(self, path: Path, file: _File | None = None):
        self.file = file or _File(path)

    def __call__(self, cls: str) -> tuple[str, str] | None:
        got = ((self.file.get() or {}).get("items") or {}).get(str(cls or "").lower())
        return (str(got[0]), str(got[1])) if got else None
