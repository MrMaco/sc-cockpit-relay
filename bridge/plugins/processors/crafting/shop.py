"""The shopping list: what the items you want to craft need, with the quality to look for in every slot.

One quality per slot (decided 17 Dec 2026):
  no effect        the recipe's minimum, else 0 (any)
  important        your own quality: the item's own, else the one for its kind of item, else the general one
                   (1,000 until you change it), but no more than where its ticked stats are at their most
                   (data.py best: a small power plant has all its pips from 900), never below the minimum
  not important    the slot's 0-point (data.py: the lowest quality from which its stats are not below normal),
                   never below the minimum; a slot without a clear 0-point (an odd curve) takes 500, marked
A slot is important when it changes a stat you ticked: the ticks for its kind of item (TICKED, changed in the
settings), then the ticks of that item on the list. A tick only counts for a stat the item has.

Kept in cache/crafting-list.json (cache/crafting-list-PTU.json …; not in git), written by the crafting window:
  {"version": 1, "quality": 1000, "qualities": {"power_plant": 900},   your quality, and per kind
   "ticks": {"fps_weapon": {"Weapon_Recoil_Kick": true}},          what you changed per kind
   "items": [{"bp": "BP_CRAFT_…", "count": 2, "ticks": {"Weapon_FireRate": false}, "quality": 800}]}
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

VERSION = 1
DEFAULT_QUALITY = 1000
CHECK_QUALITY = 500                  # a slot without a clear 0-point, when it is not important
MAX_ITEMS = 200
MAX_COUNT = 999
TICKED = {                           # ticked from the start, per kind of item (data.py KIND_OF)
    "fps_weapon": ("Weapon_Damage", "Weapon_FireRate"),
    "ship_weapon": ("Weapon_Damage",),
    "mining_laser": ("Weapon_Damage",),
    "armour": ("Armor_DamageMitigation",),
    "undersuit": ("Armor_TemperatureMin", "Armor_TemperatureMax"),
    "power_plant": ("ItemResource_PowerGeneration",),
    "cooler": ("ItemResource_CoolantGeneration",),
    "shield": ("Shield_MaxHealth",),
    "quantum_drive": ("Quantum_Speed",),
    "radar": ("Radar_MinAimAssistDistance", "Radar_MaxAimAssistDistance"),
    "tractor": ("Weapon_Tractor_Force",),
    "salvage_modifier": ("Weapon_HullScraping_Speed", "Weapon_HullScraping_Efficiency"),
}


def store_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/crafting-list.json", channel)


def _ticks(d) -> dict[str, bool]:
    return {str(k): v for k, v in (d or {}).items() if isinstance(v, bool)} if isinstance(d, dict) else {}


def _quality(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 1000:
        raise ValueError("The quality is a whole number from 0 to 1,000.")
    return v


def _is_quality(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1000


def defaults() -> dict:
    """The list and settings before you change anything."""
    return {"version": VERSION, "quality": DEFAULT_QUALITY, "qualities": {}, "ticks": {}, "items": []}


class ListStore:
    """cache/crafting-list[-CHANNEL].json: the items you want to craft, your quality and your ticks."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        out = defaults()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return out
        if not isinstance(d, dict) or d.get("version") != VERSION:
            return out
        if _is_quality(d.get("quality")):
            out["quality"] = d["quality"]
        out["qualities"] = {str(k): v for k, v in (d.get("qualities") or {}).items() if _is_quality(v)} \
            if isinstance(d.get("qualities"), dict) else {}
        out["ticks"] = {str(k): _ticks(v) for k, v in (d.get("ticks") or {}).items() if isinstance(v, dict)}
        for it in d.get("items") or []:
            if isinstance(it, dict) and isinstance(it.get("bp"), str) and isinstance(it.get("count"), int):
                row = {"bp": it["bp"], "count": max(1, min(MAX_COUNT, it["count"])), "ticks": _ticks(it.get("ticks"))}
                if _is_quality(it.get("quality")):
                    row["quality"] = it["quality"]
                out["items"].append(row)
        return out

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.data))

    def _entry(self, bp: str) -> dict | None:
        return next((it for it in self.data["items"] if it["bp"] == bp), None)

    def add(self, bp: str, count: int = 1) -> None:
        with self.lock:
            it = self._entry(bp)
            if it is None:
                if len(self.data["items"]) >= MAX_ITEMS:
                    raise ValueError(f"The list holds at most {MAX_ITEMS} items.")
                self.data["items"].append({"bp": bp, "count": max(1, min(MAX_COUNT, count)), "ticks": {}})
            else:
                it["count"] = max(1, min(MAX_COUNT, it["count"] + count))
            self._save()

    def set_count(self, bp: str, count: int) -> None:
        with self.lock:
            it = self._entry(bp)
            if it is None:
                raise ValueError("That item is not on the list.")
            if count <= 0:
                self.data["items"].remove(it)
            else:
                it["count"] = min(MAX_COUNT, count)
            self._save()

    def clear(self) -> None:
        with self.lock:
            self.data["items"] = []
            self._save()

    def set_item_tick(self, bp: str, stat: str, value: bool | None) -> None:
        with self.lock:
            it = self._entry(bp)
            if it is None:
                raise ValueError("That item is not on the list.")
            if value is None:
                it["ticks"].pop(stat, None)
            else:
                it["ticks"][stat] = value
            self._save()

    def set_tick(self, kind: str, stat: str, value: bool | None) -> None:
        """A tick for a kind of item; None: back to how it starts (TICKED)."""
        with self.lock:
            mine = self.data["ticks"].setdefault(kind, {})
            if value is None or value == (stat in TICKED.get(kind, ())):
                mine.pop(stat, None)
            else:
                mine[stat] = value
            if not mine:
                self.data["ticks"].pop(kind, None)
            self._save()

    def set_quality(self, q: int) -> None:
        with self.lock:
            self.data["quality"] = _quality(q)
            self._save()

    def set_kind_quality(self, kind: str, q: int | None) -> None:
        """Your quality for one kind of item; None: the general one."""
        with self.lock:
            if q is None:
                self.data["qualities"].pop(kind, None)
            else:
                self.data["qualities"][kind] = _quality(q)
            self._save()

    def set_item_quality(self, bp: str, q: int | None) -> None:
        """Your quality for one item on the list; None: the one for its kind (or the general one)."""
        with self.lock:
            it = self._entry(bp)
            if it is None:
                raise ValueError("That item is not on the list.")
            if q is None:
                it.pop("quality", None)
            else:
                it["quality"] = _quality(q)
            self._save()


def ticked(kind: str, settings: dict, item_ticks: dict | None = None) -> set[str]:
    """The stats that count as important for one item: TICKED for its kind, your ticks, the item's own."""
    on = set(TICKED.get(kind, ()))
    for layer in ((settings.get("ticks") or {}).get(kind) or {}, item_ticks or {}):
        for stat, v in layer.items():
            (on.add if v else on.discard)(stat)
    return on


def quality_for(kind: str, settings: dict, item: dict | None = None) -> tuple[int, str]:
    """(your quality for an item's important slots, where it comes from): item, kind or general."""
    if item and _is_quality(item.get("quality")):
        return item["quality"], "item"
    q = (settings.get("qualities") or {}).get(kind)
    if _is_quality(q):
        return q, "kind"
    return int(settings.get("quality", DEFAULT_QUALITY)), "general"


def best_of(slot: dict, on: set[str]) -> int:
    """The quality from which the ticked stats of a slot are all at their most (1,000 when one is a line)."""
    tops = [int(st.get("best", 1000)) for st in slot.get("stats") or [] if st.get("live") and st["stat"] in on]
    return max(tops) if tops else 1000


def target(slot: dict, important: bool, quality: int, best: int = 1000) -> tuple[int, str]:
    """(the quality to look for, why): none, min, important, best (your quality, lowered to where the stats
    are at their most), zero or check."""
    minq = int(slot.get("min") or 0)
    if slot.get("effect") == "none":
        return minq, "min" if minq else "none"
    if important:
        q, why = (best, "best") if best < quality else (quality, "important")
        return max(minq, q), why if q >= minq else "min"
    z = slot.get("zero")
    if z is None:
        return max(minq, CHECK_QUALITY), "check"
    return max(minq, z), "zero" if z >= minq else "min"


def recipe_slots(b: dict, settings: dict) -> tuple[list[dict], bool]:
    """One recipe's slots with the quality to look for in each (your ticks and qualities, else the 0-point),
    and whether it is on your list: for the crafting window and the panel's blueprint block."""
    entry = next((it for it in settings.get("items") or [] if it["bp"] == b.get("bp")), None)
    on = ticked(b["kind"], settings, entry["ticks"] if entry else None)
    quality, _ = quality_for(b["kind"], settings, entry)
    slots = []
    for s in b["slots"]:
        live = [st["stat"] for st in s.get("stats") or [] if st.get("live")]
        important = s.get("effect") != "none" and any(x in on for x in live)
        q, why = target(s, important, quality, best_of(s, on))
        slots.append({**s, "important": important, "quality": q, "why": why})
    return slots, entry is not None


def shopping(game: dict, settings: dict) -> dict:
    """The list as the page shows it: per item its slots with the quality to look for, and per material (and
    item) how much at which quality."""
    bps = game.get("blueprints") or {}
    materials = game.get("materials") or {}
    general = int(settings.get("quality", DEFAULT_QUALITY))
    rows, missing = [], []
    need: dict[tuple, dict] = {}
    for it in settings.get("items") or []:
        b = bps.get(it["bp"])
        if b is None:
            missing.append(it["bp"])
            continue
        on = ticked(b["kind"], settings, it.get("ticks"))
        quality, source = quality_for(b["kind"], settings, it)
        inherited, _ = quality_for(b["kind"], settings)
        slots = []
        for s in b["slots"]:
            live = [st["stat"] for st in s.get("stats") or [] if st.get("live")]
            important = s.get("effect") != "none" and any(st in on for st in live)
            q, why = target(s, important, quality, best_of(s, on))
            amount = (s["scu"] if s.get("material") else s["count"]) * it["count"]
            slots.append({"name": s["name"], "material": s.get("material"), "item": s.get("item"),
                          "what": materials.get(s.get("material"), {}).get("name") if s.get("material")
                          else s.get("item_name") or s.get("item"),
                          "amount": round(amount, 4), "min": s.get("min") or 0, "effect": s.get("effect"),
                          "zero": s.get("zero"), "stats": live, "important": important, "quality": q, "why": why})
            key = ("material", s["material"]) if s.get("material") else ("item", s.get("item"))
            row = need.setdefault(key, {"kind": key[0], "id": key[1], "by": {}})
            if key[0] == "item":
                row["name"] = s.get("item_name") or s.get("item")
            else:
                row["name"] = materials.get(key[1], {}).get("name") or key[1]
            row["by"].setdefault(q, {"amount": 0.0, "for": []})
            row["by"][q]["amount"] += amount
            if b["name"] not in row["by"][q]["for"]:
                row["by"][q]["for"].append(b["name"])
        rows.append({"bp": it["bp"], "name": b["name"], "kind": b["kind"], "size": b.get("size"),
                     "count": it["count"], "pick": b.get("pick", len(b["slots"])), "of": len(b["slots"]),
                     "time": b.get("time", 0) * it["count"], "ticks": dict(it.get("ticks") or {}),
                     "quality": quality, "quality_from": source, "own_quality": it.get("quality"),
                     "inherited_quality": inherited,
                     "important": sorted(on), "slots": slots})
    totals = []
    for row in need.values():
        by = [{"quality": q, "amount": round(v["amount"], 4), "for": v["for"]}
              for q, v in sorted(row["by"].items(), key=lambda kv: -kv[0])]
        totals.append({"kind": row["kind"], "id": row["id"], "name": row["name"],
                       "amount": round(sum(x["amount"] for x in by), 4), "by": by})
    totals.sort(key=lambda r: (r["kind"] != "material", r["name"].lower()))
    return {"quality": general, "items": rows, "totals": totals, "missing": missing,
            "time": sum(r["time"] for r in rows)}
