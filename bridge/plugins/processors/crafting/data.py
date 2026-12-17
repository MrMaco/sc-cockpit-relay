"""Crafting recipes from the game's own data: what each blueprint needs, and what quality does to the item.

In the game database (Data/Game2.dcb) a blueprint is a CraftingBlueprintRecord:
  blueprint.category                      a BlueprintCategoryRecord (FPSArmours, VehicleWeaponsS3 …)
  blueprint.processSpecificData           CraftingProcess_Creation: entityClass, the item it makes (the one
                                          GenericCraftingProcess_Dismantle is no recipe)
  blueprint.tiers[0].recipe.costs:
    craftTime                             TimeValue_Partitioned: days, hours, minutes, seconds
    mandatoryCost                         CraftingCost_Select: count (how many of its slots the game asks
                                          for) and options, the slots. A slot is a CraftingCost_Select with a
                                          name (nameInfo.displayName, @crafting_ui_slotname_…) and its cost:
      CraftingCost_Resource               resource (ResourceType), quantity (SStandardCargoUnit), minQuality
      CraftingCost_Item                   entityClass, quantity (pieces), minQuality
    and its context, CraftingCostContext_ResultGameplayPropertyModifiers: the stats the quality of that
    material moves, each a gameplayPropertyRecord (CraftingGameplayPropertyDef) with valueRanges:
      …_Linear                            from startQuality to endQuality the stat is multiplied by
                                          modifierAtStart … modifierAtEnd
      …_LinearIntegerAdditive             … a whole number is added (the pips of a power plant)
    Outside every range the stat stays as it is (×1).
  tiers[].research and optionalCosts are empty in 4.10.

A stat only changes when the item has it (STAT_NEEDS): armour protection needs SCItemSuitArmorParams,
temperature and radiation SCItemClothingParams … A backpack has neither, so the quality of its materials does
nothing although 9 backpack recipes list armour stats. Quality runs from 0 to 1,000. Per slot this works out:
  effect   none (no stat the item has), line (a factor) or steps (whole numbers)
  zero     the 0-point: the lowest quality from which none of its stats is below normal any more. A stat that
           two slots change counts with both slots at the same quality (their factors multiplied, their steps
           added: how the game adds them up is not in the files)
  best     per stat the lowest quality at which it is at its most: 1,000 for a line, the start of the top
           step for steps (a small power plant has all its pips from 900), so asking more buys nothing
  odd      a curve that runs against the way that stat usually goes (4.10: three armour panels start at 9.0
           where the others start at 0.85), so the page does not trust it
Which way is better for a stat (higher or lower) is the way most of its curves go as the quality rises.

python -m bridge.scdata asks this plugin for its part of the game data (Crafting.game_data); this writes
cache/sc/crafting.json (not in git), which the crafting window (window.py) and the shopping list (shop.py) use.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

FILE = "crafting.json"
VERSION = 2                      # 2: best, the quality from which a stat is at its most
Q_MAX = 1000
NO_REF = "00000000000000000000000000000000"
EMPTY_TEXT = re.compile(r"^(<=.*=>|@?LOC_\w+|)$", re.I)

# which component an item needs for a stat to change; the rest are weapon stats (SCItemWeaponComponentParams)
STAT_NEEDS = {
    "Armor_DamageMitigation": "SCItemSuitArmorParams",
    "Armor_TemperatureMin": "SCItemClothingParams",
    "Armor_TemperatureMax": "SCItemClothingParams",
    "Armor_RadiationDissipation": "SCItemClothingParams",
    "Armor_RadiationCapacity": "SCItemClothingParams",
    "Health_MaxHealth": "SHealthComponentParams",
    "Shield_MaxHealth": "SCItemShieldGeneratorParams",
    "Quantum_Speed": "SCItemQuantumDriveParams",
    "Quantum_FuelRequirement": "SCItemQuantumDriveParams",
    "Radar_MinAimAssistDistance": "SCItemRadarComponentParams",
    "Radar_MaxAimAssistDistance": "SCItemRadarComponentParams",
    "ItemResource_PowerGeneration": "ItemResourceComponentParams",
    "ItemResource_CoolantGeneration": "ItemResourceComponentParams",
    "Weapon_HullScraping_Efficiency": "EntityComponentAttachableModifierParams",
    "Weapon_HullScraping_Radius": "EntityComponentAttachableModifierParams",
    "Weapon_HullScraping_Speed": "EntityComponentAttachableModifierParams",
}
WEAPON = "SCItemWeaponComponentParams"

# AttachDef.Type -> the kind of item, for what counts as important (shop.py TICKED)
KIND_OF = {
    "WeaponPersonal": "fps_weapon", "Grenade": "fps_weapon", "WeaponAttachment": "fps_attachment",
    "WeaponGun": "ship_weapon", "Turret": "ship_weapon", "MissileLauncher": "ship_weapon", "Missile": "ship_weapon",
    "WeaponMining": "mining_laser", "MiningModifier": "mining_module",
    "Char_Armor_Helmet": "armour", "Char_Armor_Torso": "armour", "Char_Armor_Arms": "armour",
    "Char_Armor_Legs": "armour", "Char_Armor_Backpack": "backpack", "Char_Armor_Undersuit": "undersuit",
    "PowerPlant": "power_plant", "Cooler": "cooler", "Shield": "shield", "QuantumDrive": "quantum_drive",
    "Radar": "radar", "TractorBeam": "tractor", "SalvageHead": "tractor", "SalvageModifier": "salvage_modifier",
    "DockingCollar": "docking_collar",
}
KINDS = ("fps_weapon", "fps_attachment", "ship_weapon", "mining_laser", "mining_module", "armour", "backpack",
         "undersuit", "power_plant", "cooler", "shield", "quantum_drive", "radar", "tractor", "salvage_modifier",
         "docking_collar", "other")


def kind_of(attach_type: str) -> str:
    if attach_type.startswith("Char_Clothing_"):
        return "armour"
    return KIND_OF.get(attach_type, "other")


def _ref(v: Any) -> str | None:
    rid = v.get("_ref") if isinstance(v, dict) else None
    return rid if rid and rid != NO_REF else None


def _short(record_name: Any) -> str:
    return str(record_name or "").split(".", 1)[-1]


def words(name: str) -> str:
    """volt_sniper_energy_01 → volt sniper energy 01; SupportStructure → Support Structure."""
    s = re.sub(r"[_\s]+", " ", str(name or "")).strip()
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return re.sub(r"\s+", " ", s)


def text_of(key: Any, labels: dict[str, str]) -> str:
    """A text key (@Name) in global.ini; '' for none or a placeholder."""
    if not isinstance(key, str) or not key.strip():
        return ""
    k = key.strip()
    s = labels.get(k.lstrip("@").lower(), "" if k.startswith("@") else k).strip()
    return "" if EMPTY_TEXT.match(s) else s


# ---------------------------------------------------------------- curves
def curve_of(ranges: list) -> list[list]:
    """valueRanges as [[from, to, at_start, at_end, add]]: add 1 for whole numbers added, 0 for a factor."""
    out = []
    for v in ranges or []:
        if not isinstance(v, dict) or "endQuality" not in v:
            continue
        add = str(v.get("_type") or "").endswith("IntegerAdditive")
        a = v.get("additiveModifierAtStart" if add else "modifierAtStart")
        b = v.get("additiveModifierAtEnd" if add else "modifierAtEnd")
        try:
            out.append([int(v.get("startQuality") or 0), int(v.get("endQuality") or 0),
                        round(float(a if a is not None else (0 if add else 1)), 4),
                        round(float(b if b is not None else (0 if add else 1)), 4), int(add)])
        except (TypeError, ValueError):
            continue
    return out


def at(curve: list[list], q: float) -> tuple[float, float]:
    """(factor, added) of one curve at quality q; outside every range ×1 and +0."""
    f, plus = 1.0, 0.0
    for lo, hi, a, b, add in curve:
        if lo <= q <= hi:
            x = (q - lo) / (hi - lo) if hi > lo else 0.0
            v = a + x * (b - a)
            if add:
                plus = round(v)
            else:
                f = v
    return f, plus


def rises(curve: list[list]) -> int:
    """+1 when the curve's factor is higher at 1,000 than at 0, -1 when lower, 0 when flat (or only steps)."""
    lin = [r for r in curve if not r[4]]
    if not lin:
        return 0
    f0, _ = at(lin, 0)
    f1, _ = at(lin, Q_MAX)
    return (f1 > f0) - (f1 < f0)


def zero_point(curves: list[list[list]], better: int) -> int | None:
    """The lowest quality from which the stat is never below normal (curves of slots at the same quality:
    factors multiplied, steps added; better: +1 when a higher factor is better, -1 when lower). None: it is
    below normal even at 1,000."""
    lowest = 0
    for q in range(Q_MAX, -1, -1):
        f, plus = 1.0, 0.0
        for c in curves:
            cf, cp = at(c, q)
            f *= cf
            plus += cp
        bad = plus < 0 or (f < 1 - 1e-6 if better >= 0 else f > 1 + 1e-6)
        if bad:
            lowest = q + 1
            break
    return None if lowest > Q_MAX else lowest


def best_point(curve: list[list], better: int) -> int:
    """The lowest quality at which one curve gives the most (more is better for steps, and for a factor the way
    better says): 1,000 for a line, the start of the top step for steps."""
    def worth(q: int) -> float:
        f, plus = at(curve, q)
        return plus * 1000 + (f if better >= 0 else -f)
    top = max(worth(q) for q in range(Q_MAX + 1))
    return next(q for q in range(Q_MAX + 1) if worth(q) >= top - 1e-9)


# ---------------------------------------------------------------- reading the game database
class Reader:
    def __init__(self, dc, labels: dict[str, str]):
        self.dc, self.labels = dc, labels
        self.items: dict[str, dict | None] = {}
        self.names: dict[str, str] = {}
        self.materials: dict[str, dict] = {}
        self.stats: dict[str, dict] = {}
        self.stat_ids: dict[str, str] = {}

    def text(self, key) -> str:
        return text_of(key, self.labels)

    def name_of(self, ref) -> str:
        rid = _ref(ref)
        if not rid:
            return ""
        if rid not in self.names:
            self.names[rid] = _short((self.dc.find(rid, depth=0) or {}).get("_record"))
        return self.names[rid]

    def item(self, ref) -> dict | None:
        """{cls, name, type, kind, size, grade, has: [components]} of an item; None if it is not there."""
        rid = _ref(ref)
        if not rid:
            return None
        if rid not in self.items:
            self.items[rid] = self._item(rid)
        return self.items[rid]

    def _item(self, rid: str) -> dict | None:
        rec = self.dc.find(rid, depth=0)
        if rec is None:
            return None
        cls = _short(rec.get("_record"))
        ptrs = {c["_ptr"]: c["_inst"] for c in rec.get("Components") or [] if isinstance(c, dict) and "_ptr" in c}
        out = {"cls": cls, "name": "", "type": "", "size": None, "grade": None, "has": sorted(ptrs)}
        si = self.dc.struct_index
        if "SAttachableComponentParams" in ptrs and "SAttachableComponentParams" in si:
            a = self.dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=3)
            d = (a or {}).get("AttachDef") or {}
            out["type"] = str(d.get("Type") or "")
            out["name"] = self.text((d.get("Localization") or {}).get("Name"))
            for k in ("size", "grade"):
                v = d.get(k.capitalize())
                out[k] = v if isinstance(v, int) and not isinstance(v, bool) else None
        if not out["name"]:
            out["name"] = (self.labels.get(f"item_name_{cls.lower()}") or self.labels.get(f"item_name{cls.lower()}")
                           or words(cls))
        out["kind"] = kind_of(out["type"])
        return out

    def material(self, ref) -> str:
        """The id of a ResourceType (Titanium), kept with its name in self.materials."""
        rid = _ref(ref)
        if not rid:
            return ""
        rec = self.dc.find(rid, depth=0) or {}
        mid = _short(rec.get("_record")) or rid
        if mid not in self.materials:
            self.materials[mid] = {"name": self.text(rec.get("displayName")) or words(mid)}
        return mid

    def stat(self, ref) -> str:
        """The id of a CraftingGameplayPropertyDef without GPP_ (Weapon_Damage), kept in self.stats."""
        rid = _ref(ref)
        if not rid:
            return ""
        if rid not in self.stat_ids:
            rec = self.dc.find(rid, depth=1) or {}
            sid = _short(rec.get("_record")).removeprefix("GPP_") or rid
            self.stat_ids[rid] = sid
            if sid not in self.stats:
                show = _short((rec.get("displayTransformation") or {}).get("_type")).removeprefix(
                    "CraftingDisplayTransformation_")
                self.stats[sid] = {"name": self.text(rec.get("propertyName")) or words(sid),
                                   "unit": self.text(rec.get("unitFormat")), "show": show}
        return self.stat_ids[rid]


def _seconds(t: dict | None) -> int:
    t = t or {}
    try:
        return int(round(float(t.get("days") or 0) * 86400 + float(t.get("hours") or 0) * 3600
                         + float(t.get("minutes") or 0) * 60 + float(t.get("seconds") or 0)))
    except (TypeError, ValueError):
        return 0


def _cost(rd: Reader, slot: dict) -> tuple[dict | None, int]:
    """(what the slot costs, its minimum quality): {"material", "scu"} or {"item", "item_name", "count"}."""
    found = []

    def walk(o):
        for x in (o or {}).get("options") or []:
            if not isinstance(x, dict):
                continue
            if x.get("_type") == "CraftingCost_Select":
                walk(x)
            else:
                found.append(x)
    walk(slot)
    for x in found:
        q = int(x.get("minQuality") or 0)
        q = q if q > 1 else 0            # quality starts at 1: a minimum of 1 asks nothing
        if x.get("_type") == "CraftingCost_Resource":
            scu = float(((x.get("quantity") or {}).get("standardCargoUnits")) or 0)
            return {"material": rd.material(x.get("resource")), "scu": round(scu, 4)}, q
        if x.get("_type") == "CraftingCost_Item":
            it = rd.item(x.get("entityClass")) or {}
            return {"item": it.get("cls") or "", "item_name": it.get("name") or "", "count": int(x.get("quantity") or 1)}, q
    return None, 0


def _modifiers(rd: Reader, slot: dict) -> list[tuple[str, list]]:
    out = []
    for cx in slot.get("context") or []:
        mods = ((cx or {}).get("gameplayPropertyModifiers") or {}).get("gameplayPropertyModifiers") or []
        for m in mods:
            if not isinstance(m, dict):
                continue
            c = curve_of(m.get("valueRanges"))
            sid = rd.stat(m.get("gameplayPropertyRecord"))
            if c and sid:
                out.append((sid, c))
    return out


def extract(dc, labels: dict[str, str], build: str = "") -> dict:
    """Every recipe that makes an item, with its slots, their costs and what quality does in each."""
    rd = Reader(dc, labels)
    raw: dict[str, dict] = {}
    for i in dc.records_of("CraftingBlueprintRecord"):
        rec = dc.record(i, depth=14) or {}
        bp = rec.get("blueprint") or {}
        proc = bp.get("processSpecificData") or {}
        if proc.get("_type") != "CraftingProcess_Creation":
            continue
        item = rd.item(proc.get("entityClass"))
        tiers = [t for t in bp.get("tiers") or [] if isinstance(t, dict)]
        if item is None or not tiers:
            continue
        costs = ((tiers[0].get("recipe") or {}).get("costs") or {})
        mand = costs.get("mandatoryCost") or {}
        slots = []
        for s in mand.get("options") or []:
            if not isinstance(s, dict):
                continue
            cost, minq = _cost(rd, s)
            if cost is None:
                continue
            info = s.get("nameInfo") or {}
            slots.append({"id": str(info.get("debugName") or ""),
                          "name": rd.text(info.get("displayName")) or words(str(info.get("debugName") or "").title()),
                          **cost, "min": minq, "mods": _modifiers(rd, s)})
        if not slots:
            continue
        name = _short(rec.get("_record") or dc.record_name(i))
        raw[name] = {"item": item, "category": rd.name_of(bp.get("category")),
                     "time": _seconds(costs.get("craftTime")), "pick": int(mand.get("count") or len(slots)),
                     "slots": slots}

    # which way is better for each stat: the way most of its curves go as the quality rises
    votes: dict[str, int] = {}
    for b in raw.values():
        for s in b["slots"]:
            for sid, c in s["mods"]:
                votes[sid] = votes.get(sid, 0) + rises(c)
    better = {sid: (1 if v >= 0 else -1) for sid, v in votes.items()}
    for sid, info in rd.stats.items():
        info["better"] = better.get(sid, 1)

    memo: dict[tuple, int | None] = {}

    def zero(curves: list, sid: str) -> int | None:
        key = (sid, json.dumps(curves))
        if key not in memo:
            memo[key] = zero_point(curves, better.get(sid, 1))
        return memo[key]

    def best(curve: list, sid: str) -> int:
        key = ("best", sid, json.dumps(curve))
        if key not in memo:
            memo[key] = best_point(curve, better.get(sid, 1))
        return memo[key]

    blueprints: dict[str, dict] = {}
    kinds: dict[str, set] = {}
    for name, b in raw.items():
        item, has = b["item"], set(b["item"]["has"])
        live_by_stat: dict[str, list] = {}
        for s in b["slots"]:
            for sid, c in s["mods"]:
                if STAT_NEEDS.get(sid, WEAPON) in has and not (rises(c) and rises(c) != better.get(sid, 1)):
                    live_by_stat.setdefault(sid, []).append(c)
        shared = {sid: zero(cs, sid) for sid, cs in live_by_stat.items() if len(cs) > 1}
        slots = []
        for s in b["slots"]:
            stats, zeros, steps, line, odd_slot = [], [], False, False, False
            for sid, c in s["mods"]:
                live = STAT_NEEDS.get(sid, WEAPON) in has
                odd = bool(rises(c)) and rises(c) != better.get(sid, 1)
                own = None if odd else zero([c], sid)
                st = {"stat": sid, "curve": c, "live": live, "zero": own, "best": Q_MAX if odd else best(c, sid)}
                if odd:
                    st["odd"] = True
                stats.append(st)
                if live:
                    steps = steps or any(r[4] for r in c)
                    line = line or any(not r[4] for r in c)
                    odd_slot = odd_slot or odd
                    zeros.append(None if odd else shared.get(sid, own))
                    kinds.setdefault(item["kind"], set()).add(sid)
            effect = "steps" if steps else "line" if line else "none"
            z = None if effect == "none" else (None if any(v is None for v in zeros) else max(zeros))
            out = {k: v for k, v in s.items() if k != "mods"}
            out.update(stats=stats, effect=effect, zero=z)
            if odd_slot:
                out["odd"] = True
            slots.append(out)
        blueprints[name] = {"item": item["cls"], "name": item["name"], "type": item["type"], "kind": item["kind"],
                            "size": item["size"], "grade": item["grade"], "category": b["category"],
                            "time": b["time"], "pick": min(b["pick"], len(slots)), "slots": slots}
    return {"version": VERSION, "build": build, "made": int(time.time()), "blueprints": blueprints,
            "materials": rd.materials, "stats": rd.stats,
            "kinds": {k: sorted(v) for k, v in sorted(kinds.items())}}


# ---------------------------------------------------------------- the file
def file_for(project: Path, channel: str | None) -> Path:
    """crafting.json of a channel (cache/sc-PTU/ …), else LIVE's."""
    from ....config import per_channel

    own = Path(project) / per_channel("cache/sc", channel) / FILE
    return own if own.exists() else Path(project) / "cache" / "sc" / FILE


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


def summary(data: dict) -> str:
    bps = data["blueprints"].values()
    slots = [s for b in bps for s in b["slots"]]
    none = sum(1 for b in bps if all(s["effect"] == "none" for s in b["slots"]))
    return (f"{len(data['blueprints'])} recipes ({sum(1 for s in slots if s.get('material'))} material and "
            f"{sum(1 for s in slots if s.get('item'))} item costs, {len(data['materials'])} materials); "
            f"quality does nothing in {none} of them")
