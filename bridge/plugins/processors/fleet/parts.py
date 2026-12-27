"""The component slots of every vehicle and the components that fit them: cache/sc/parts.json (not in git).

python -m bridge.scdata asks this plugin for its part of the game data (Fleet.game_data). The fleet page's model
window lets you choose what is in your own ship's slots (the game does not say it), and saves your choice in
cache/power-fit.json, which the bridge uses for the power pips (bridge/shippower.py):

  {"version": 1, "build": "…", "made": <epoch>,
   "parts": {"POWR_S02_IASI_NameA_SCItem": {"name": "Helios IP-20", "type": "PowerPlant", "size": 2, "grade": 1,
                                            "made": 21.0, "used": 0.0, "least": 0.0}, …},
   "vehicles": {"GAMA_Hyun": {"shield_pool": 2, "slots": [
       {"port": "hardpoint_power_plant", "type": "PowerPlant", "min": 2, "max": 2,
        "factory": "POWR_JUST_S02_Diligence_SCItem", "sizes": "game"}, …]}}}

The slots are the ports the factory loadout puts a component on (power plant, shield generator, cooler, radar,
life support, quantum drive), also on an item that hangs on the vehicle (a module), with the port's path. Which
sizes a slot takes: from the port itself where the game database has it ("sizes": "game"; the Hyun: every slot
size 2 only, 25-12-2026), otherwise the size of the factory component ("sizes": "factory"): most vehicles keep
their ports in vehicle files that are encrypted in Data.p4k, which this does not read. A component: its power
segments made (a power plant), used, and the share it needs at least to start (shippower.item_power).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from ....gamedb import ATTACH, GameDB, components as _components

VERSION = 1
FILE = "parts.json"
MAX_DEPTH = 4
KINDS = ("PowerPlant", "Shield", "Cooler", "Radar", "LifeSupportGenerator", "QuantumDrive")
SYSTEMS = {"Shield": "shields", "Cooler": "coolers", "Radar": "radar", "LifeSupportGenerator": "life",
           "QuantumDrive": "quantum"}


def _class_of(db: GameDB, entry: dict) -> str:
    name = str(entry.get("entityClassName") or "")
    if not name and isinstance(entry.get("entityClassReference"), dict):
        rec = db.record(entry["entityClassReference"], 0)
        name = str((rec or {}).get("_record") or "").split(".", 1)[-1]
    return name


class _Reader:
    """Items by class: (type, size, the specs of its own ports, its own loadout entries)."""

    def __init__(self, dc, db: GameDB | None = None):
        self.dc = dc
        self.db = db or GameDB(dc)
        self.memo: dict[str, tuple | None] = {}

    def get(self, cls: str):
        if cls in self.memo:
            return self.memo[cls]
        rec = self.db.entity(cls)
        if rec is None:
            self.memo[cls] = None
            return None
        p = _components(rec)
        kind, size = "", None
        d = self.db.attach(p)
        if d:
            kind, size = str(d.get("Type") or ""), d.get("Size")
        ports: dict[str, tuple] = {}
        c = self.db.part(p, "SItemPortContainerComponentParams", 5)
        if c is not None:
            for port in c.get("Ports") or []:
                if isinstance(port, dict) and port.get("Name"):
                    types = [str(t.get("Type")) for t in port.get("Types") or [] if isinstance(t, dict)]
                    ports[str(port["Name"]).lower()] = (types, port.get("MinSize"), port.get("MaxSize"))
        own = self.db.loadout(p, 4 + 3 * MAX_DEPTH)
        self.memo[cls] = (kind, size, ports, own)
        return self.memo[cls]


def slots_of(rd: _Reader, vehicle: str) -> list[dict]:
    """The component slots of a vehicle's factory loadout (see the module's docstring)."""
    top = rd.get(vehicle)
    if top is None:
        return []
    out: list[dict] = []

    def walk(parent, entries, path, depth):
        for e in entries or []:
            if not isinstance(e, dict) or not e.get("itemPortName"):
                continue
            cls = _class_of(rd.db, e)
            it = rd.get(cls) if cls else None
            if it is None:
                continue
            port = str(e["itemPortName"])
            kind, size = it[0], it[1]
            if kind in KINDS:
                spec = parent[2].get(port.lower())
                game = bool(spec and kind in spec[0] and isinstance(spec[1], int) and isinstance(spec[2], int))
                out.append({"port": "/".join(path + [port]), "type": kind,
                            "min": spec[1] if game else size, "max": spec[2] if game else size,
                            "factory": cls, "sizes": "game" if game else "factory"})
                continue
            if depth < MAX_DEPTH:
                sub = (e.get("loadout") or {}).get("entries") if isinstance(e.get("loadout"), dict) else None
                walk(it, sub or it[3], path + [port], depth + 1)

    walk(top, top[3], [], 0)
    return out


def catalogue(dc, labels: dict[str, str], db: GameDB | None = None) -> dict[str, dict]:
    """Every component of KINDS: name, type, size, grade and its power (templates left out)."""
    from .... import shippower

    db = db or GameDB(dc, labels)
    out: dict[str, dict] = {}
    if ATTACH not in dc.struct_index:
        return out
    for _i, cls, p in db.entities():
        if "template" in cls.lower():
            continue
        if ATTACH not in p:
            continue
        d = db.attach(p)
        kind = str(d.get("Type") or "")
        if kind not in KINDS:
            continue
        made = used = least = 0.0
        res = db.part(p, "ItemResourceComponentParams", 7)
        if res is not None:
            made, used, least = shippower.item_power(res)
        loc = d.get("Localization") or {}
        key = str((loc.get("Name") if isinstance(loc, dict) else "") or "").lstrip("@").lower()
        label = labels.get(key, "")
        out[cls] = {"name": label if label and not label.startswith("<=") else cls, "type": kind,
                    "size": d.get("Size"), "grade": d.get("Grade"), "made": made, "used": used, "least": least}
    return out


def extract(dc, labels: dict[str, str], classes: list[str], build: str = "", db: GameDB | None = None) -> dict:
    from .... import shippower

    rd = _Reader(dc, db or GameDB(dc, labels))
    vehicles = {}
    for cls in classes:
        slots = slots_of(rd, cls)
        if not slots:
            continue
        rec = rd.db.entity(cls)
        _weapons, shields = shippower.pools_of(dc, _components(rec), rd.db) if rec else (0, -1)
        vehicles[cls] = {"shield_pool": shields, "slots": slots}
    return {"version": VERSION, "build": build, "made": int(time.time()), "parts": catalogue(dc, labels, rd.db),
            "vehicles": vehicles}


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


def options(slot: dict, parts: dict[str, dict]) -> list[str]:
    """The components that fit a slot: its type, a size it takes; by name."""
    lo, hi = slot.get("min"), slot.get("max")
    if not isinstance(lo, int) or not isinstance(hi, int):
        return [slot["factory"]] if slot.get("factory") in parts else []
    got = [c for c, p in parts.items() if p.get("type") == slot.get("type") and isinstance(p.get("size"), int)
           and lo <= p["size"] <= hi]
    return sorted(got, key=lambda c: (str(parts[c].get("name") or c).lower(), c))


def fit_numbers(vehicle: dict, parts: dict[str, dict], choices: dict[str, str], total: int | None = None) -> dict:
    """The power of a vehicle with the components chosen per slot ('' = empty; a slot not in choices keeps its
    factory component): {"total": segments made, system: [least, most] …} for the systems that have slots, as
    power.json has them (bridge/shippower.py). total: what your MFD shows (a crafted power plant can make more),
    instead of what the chosen power plants make."""
    from ....shippower import segments

    made = 0.0
    systems: dict[str, list[int]] = {}
    shields_seen = 0
    pool = vehicle.get("shield_pool", -1)
    for slot in vehicle.get("slots") or []:
        name = SYSTEMS.get(slot.get("type"))
        if name:
            systems.setdefault(name, [0, 0])
        cls = choices.get(slot["port"], slot.get("factory") or "")
        part = parts.get(cls) if cls else None
        if part is None:
            continue
        if slot["type"] == "PowerPlant":
            made += float(part.get("made") or 0)
        elif name and float(part.get("used") or 0) > 0:
            if name == "shields":
                if isinstance(pool, int) and 0 <= pool <= shields_seen:
                    continue                    # more generators than the shields pool powers
                shields_seen += 1
            least, most = segments(float(part["used"]), float(part.get("least") or 0))
            systems[name][0] += least
            systems[name][1] += most
    out: dict = {"total": int(total) if total else int(round(made))}
    out.update(systems)
    return out
