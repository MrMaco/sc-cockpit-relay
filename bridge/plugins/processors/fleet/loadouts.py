"""The default loadout of every vehicle, from the game database: cache/sc/loadouts.json (not in git).

python -m bridge.scdata asks this plugin for its part of the game data (Fleet.game_data); the fleet page shows
it next to a ship's model. Per vehicle class (the classes of vehicles.json, which scdata writes just before):
what the game fits it with from the factory (SEntityComponentDefaultLoadoutParams), grouped:

  {"version": 1, "build": "…", "made": <epoch>,
   "vehicles": {"GAMA_Hyun": {
       "weapons":    [{"name": "Yeng'tu Repeater", "size": 3, "grade": 1, "count": 4, "mount": "VariPuck S3 Gimbal Mount"}],
       "missiles":   [{"name": "Tempest II Missile", "size": 2, "grade": 1, "count": 8, "mount": "MSD-582 Missile Rack"}],
       "components": [{"name": "Diligence", "type": "PowerPlant", "size": 2, "grade": 3, "count": 1}, …],
       "utility":    [{"name": "Arbor MH1 Mining Laser", "type": "WeaponMining", "size": 1, "grade": 1, "count": 1}]}}}

Each item's name, type, size and grade are its own (SAttachableComponentParams.AttachDef). The grade is the
number the game keeps (the Mirage shield: 1, which the game shows as grade A). A mount (a gimbal, a turret,
a rack, a tool arm) is not listed itself: the item on it is, with the mount's name. This is the factory loadout,
not what is on your own ship: the telemetry names only your weapons (the fleet's "last seen"), nothing else.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

VERSION = 1
FILE = "loadouts.json"
MAX_DEPTH = 4
COMPONENTS = ("PowerPlant", "Cooler", "Shield", "QuantumDrive", "Radar", "LifeSupportGenerator", "JumpDrive")
WEAPONS = ("WeaponGun", "Bomb", "EMP", "QuantumInterdictionGenerator", "WeaponDefensive")
UTILITY = ("WeaponMining", "SalvageHead", "TractorBeam", "TowingBeam")
MISSILES = ("Missile",)
MOUNTS = ("Turret", "TurretBase", "UtilityTurret", "WeaponMount", "MissileLauncher", "ToolArm", "BombLauncher",
          "GroundVehicleMissileLauncher")
GROUPS = (("weapons", WEAPONS), ("missiles", MISSILES), ("components", COMPONENTS), ("utility", UTILITY))
EMPTY_NAME = re.compile(r"^(<=.*=>|@?LOC_\w*|)$", re.I)


def _components(rec: dict) -> dict[str, int]:
    return {c["_ptr"]: c["_inst"] for c in rec.get("Components") or [] if isinstance(c, dict) and "_ptr" in c}


class _Reader:
    def __init__(self, dc, labels: dict[str, str]):
        self.dc = dc
        self.labels = labels
        self.memo: dict[str, dict | None] = {}

    def item(self, entry: dict) -> dict | None:
        """An item of a loadout entry: {name, type, size, grade, own (its own loadout entries)}."""
        name = str(entry.get("entityClassName") or "")
        ref = entry.get("entityClassReference")
        key = name or str((ref or {}).get("_ref") if isinstance(ref, dict) else ref or "")
        if not key:
            return None
        if key not in self.memo:
            self.memo[key] = self._read(name, ref)
        return self.memo[key]

    def _read(self, name: str, ref) -> dict | None:
        dc, si = self.dc, self.dc.struct_index
        rec = dc.find_name(f"EntityClassDefinition.{name}", depth=0) if name else dc.find(ref, depth=0)
        if rec is None:
            return None
        ptrs = _components(rec)
        cls = str(rec.get("_record") or name).split(".", 1)[-1]
        if "SAttachableComponentParams" not in ptrs or "SAttachableComponentParams" not in si:
            return {"name": cls, "type": "", "size": None, "grade": None, "own": []}
        a = (dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=4)
             .get("AttachDef") or {})
        loc = a.get("Localization") or {}
        key = str((loc.get("Name") if isinstance(loc, dict) else "") or "").lstrip("@").lower()
        label = self.labels.get(key, "")
        kind = str(a.get("Type") or "")
        own = []
        if kind in MOUNTS:
            own = _entries(dc, ptrs)
        return {"name": label if label and not EMPTY_NAME.match(label) else cls, "type": kind,
                "size": _int(a.get("Size")), "grade": _int(a.get("Grade")), "own": own}


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _entries(dc, ptrs: dict[str, int]) -> list:
    sidx = dc.struct_index.get("SEntityComponentDefaultLoadoutParams")
    if sidx is None or "SEntityComponentDefaultLoadoutParams" not in ptrs:
        return []
    lo = dc.instance(sidx, ptrs["SEntityComponentDefaultLoadoutParams"], depth=4 + 3 * MAX_DEPTH)
    return list((lo.get("loadout") or {}).get("entries") or [])


def vehicle(rd: _Reader, entries: list) -> dict:
    """The grouped factory loadout of one vehicle (see the module's docstring)."""
    found: dict[tuple, dict] = {}

    def add(group: str, it: dict, mount: str) -> None:
        if group not in ("weapons", "missiles"):
            mount = ""                       # only weapons and missiles show their mount: two salvage arms, one row
        key = (group, it["name"], it["size"], it["grade"], it["type"], mount)
        if key in found:
            found[key]["count"] += 1
            return
        row = {"name": it["name"], "size": it["size"], "grade": it["grade"], "count": 1}
        if group in ("components", "utility"):
            row["type"] = it["type"]
        if mount:
            row["mount"] = mount
        found[key] = row

    def walk(entries, mount: str, depth: int) -> None:
        for e in entries or []:
            if not isinstance(e, dict) or not e.get("itemPortName"):
                continue
            it = rd.item(e)
            if it is None:
                continue
            sub = (e.get("loadout") or {}).get("entries") if isinstance(e.get("loadout"), dict) else None
            if it["type"] in MOUNTS:
                if depth < MAX_DEPTH:
                    walk(sub or it["own"], mount or it["name"], depth + 1)
                continue
            for group, kinds in GROUPS:
                if it["type"] in kinds:
                    add(group, it, mount)
                    break
            if depth < MAX_DEPTH and sub:          # a gun can carry an attachment, a pod its own items
                walk(sub, mount, depth + 1)

    walk(entries, "", 0)
    out: dict[str, list] = {g: [] for g, _ in GROUPS}
    for (group, *_rest), row in found.items():
        out[group].append(row)
    for rows in out.values():
        rows.sort(key=lambda r: (-(r["size"] or 0), r.get("type", ""), r["name"], r.get("mount", "")))
    return {g: rows for g, rows in out.items() if rows}


def extract(dc, labels: dict[str, str], classes: list[str], build: str = "") -> dict:
    rd = _Reader(dc, labels)
    vehicles = {}
    for cls in classes:
        rec = dc.find_name(f"EntityClassDefinition.{cls}", depth=0)
        if rec is None:
            continue
        got = vehicle(rd, _entries(dc, _components(rec)))
        if got:
            vehicles[cls] = got
    return {"version": VERSION, "build": build, "made": int(time.time()), "vehicles": vehicles}


def write(data: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


def load(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == VERSION else None
