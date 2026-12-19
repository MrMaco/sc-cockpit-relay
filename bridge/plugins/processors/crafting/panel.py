"""The panel's blueprint block: one recipe in full, and the materials of a few (GET /dash/recipe).

    GET /dash/recipe?bp=BP_CRAFT_behr_rifle_ballistic_01            one recipe in full (the block "blueprint")
    GET /dash/recipe?bp=…&share=1                                    … and every panel shows it (sc_bp_pick)
    GET /dash/recipe?bps=BP_CRAFT_a,BP_CRAFT_b                       the materials of a few (the missions search)

In full: what the item is, the craft time, per slot the material (or item), how much, the lowest quality the
game takes and the quality to look for (shop.recipe_slots: your ticks and qualities from the crafting window,
else the 0-point), the materials added up, and per stat what the quality does to it with all its slots at the
same quality: at 0, 500 and 1,000, and from which quality it is never below normal (data.zero_point).

Only from cache/sc/crafting.json and the crafting window's list (both read, nothing written).
"""
from __future__ import annotations

from . import data, shop

QUALITIES = (0, 500, 1000)
MAX_BPS = 50


def _amount(s: dict) -> tuple[float, str]:
    return (s.get("scu") or 0, "scu") if s.get("material") else (s.get("count") or 0, "pieces")


def _what(s: dict, materials: dict) -> str:
    if s.get("material"):
        return (materials.get(s["material"]) or {}).get("name") or s["material"]
    return s.get("item_name") or s.get("item") or "?"


def materials_of(b: dict, materials: dict) -> list[dict]:
    """Per material (or item) how much the recipe takes in all, in the order of its slots."""
    out: dict[tuple, dict] = {}
    for s in b.get("slots") or []:
        amount, unit = _amount(s)
        key = (s.get("material") or s.get("item") or "?", unit)
        row = out.setdefault(key, {"what": _what(s, materials), "amount": 0, "unit": unit})
        row["amount"] = round(row["amount"] + amount, 4)
    return list(out.values())


def stats_of(b: dict, stats: dict) -> list[dict]:
    """Per stat the item really has: what quality does with all its slots at the same quality."""
    by: dict[str, dict] = {}
    for s in b.get("slots") or []:
        for st in s.get("stats") or []:
            if not st.get("live"):
                continue
            row = by.setdefault(st["stat"], {"curves": [], "slots": [], "odd": False})
            row["curves"].append(st.get("curve") or [])
            row["slots"].append(s.get("name") or s.get("id") or "")
            row["odd"] = row["odd"] or bool(st.get("odd"))
    out = []
    for stat, row in by.items():
        info = stats.get(stat) or {}
        better = int(info.get("better") or 1)
        steps = any(r[4] for c in row["curves"] for r in c)
        at = []
        for q in QUALITIES:
            f, plus = 1.0, 0.0
            for c in row["curves"]:
                cf, cp = data.at(c, q)
                f *= cf
                plus += cp
            at.append(int(plus) if steps else round(f, 4))
        out.append({"stat": stat, "name": info.get("name") or stat, "better": better, "steps": steps, "at": at,
                    "zero": data.zero_point(row["curves"], better), "slots": row["slots"], "odd": row["odd"]})
    out.sort(key=lambda r: (r["odd"], -max(abs((v - (0 if r["steps"] else 1))) for v in r["at"]), r["name"]))
    return out


def recipe(game: dict, bp: str, settings: dict) -> dict:
    """One recipe in full, for the block "blueprint"."""
    b = (game.get("blueprints") or {}).get(bp)
    if b is None:
        return {"ready": True, "bp": bp, "found": False}
    materials = game.get("materials") or {}
    slots, on_list = shop.recipe_slots({**b, "bp": bp}, settings)
    rows = []
    for s in slots:
        amount, unit = _amount(s)
        rows.append({"name": s.get("name") or s.get("id") or "", "what": _what(s, materials), "amount": amount,
                     "unit": unit, "min": int(s.get("min") or 0), "effect": s.get("effect") or "none",
                     "zero": s.get("zero"), "quality": s["quality"], "why": s["why"], "important": s["important"]})
    return {"ready": True, "bp": bp, "found": True, "name": b.get("name") or bp, "kind": b.get("kind") or "",
            "size": b.get("size"), "grade": b.get("grade"), "time": b.get("time") or 0,
            "pick": b.get("pick") or len(rows), "slots": rows, "materials": materials_of(b, materials),
            "stats": stats_of(b, game.get("stats") or {}), "on_list": on_list, "build": game.get("build") or ""}


def short(game: dict, bps: list[str]) -> dict:
    """The materials of a few recipes, for the rows of the missions search."""
    blueprints = game.get("blueprints") or {}
    materials = game.get("materials") or {}
    out = {}
    for bp in bps[:MAX_BPS]:
        b = blueprints.get(bp)
        if b is not None:
            out[bp] = {"materials": materials_of(b, materials), "time": b.get("time") or 0}
    return {"ready": True, "recipes": out}
