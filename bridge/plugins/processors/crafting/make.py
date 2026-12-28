"""What you can make: your blueprints against what you hold (the crafting window's tab What I can make).

    plan(game, lots, owned=None)   per recipe: how many times your lots cover it, what one craft takes from
                                   which lot, the quality you get per slot, and what is missing
    have(totals, lots)             per row of the shopping list: how much you hold at the quality it asks

The rules (the game's own are not in its files):
- A slot takes its material from lots of that material whose quality is at least the slot's lowest
  quality (min); it may take from more than one lot. An item cost takes pieces of that item.
- One craft takes from the best lots (the quality you get); how many times you can make it is counted
  from the lowest lots that are good enough, so better material is not spent where worse will do.
- A slot shared by several items takes one lot's material for each.
- A recipe that asks for fewer slots than it has (two of three) is counted with the slots that make it
  most often from your lots; when none do, with the ones that miss least.

lots are stock.lot records (the plugin stock): {"id", "kind", "what", "name", "amount", "quality"}; owned is
a set of blueprint records (the plugin missions), or None for every recipe.
"""
from __future__ import annotations

import itertools
import re
import unicodedata

MAX_TIMES = 99
MAX_CHOICES = 64            # ways to pick the slots of a recipe that asks for fewer than it has


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _key(kind: str, what: str, name: str = "") -> tuple:
    """A material by its id; an item by its class or, typed in by hand, by its name."""
    return ("material", what) if kind == "material" else ("item", fold(name or what))


def _pools(lots: list[dict]) -> dict[tuple, list[dict]]:
    pools: dict[tuple, list[dict]] = {}
    for r in lots or []:
        if not isinstance(r, dict) or (r.get("amount") or 0) <= 0:
            continue
        kind = r.get("kind") or "material"
        keys = {_key(kind, r.get("what", ""), r.get("name", ""))}
        if kind == "item":
            keys.add(("item", fold(r.get("what", ""))))       # the class or the name: either finds it
        lot = {"id": r.get("id", ""), "amount": float(r["amount"]), "quality": int(r.get("quality") or 0),
               "where": r.get("where", "")}
        for k in keys:
            pools.setdefault(k, []).append(lot)
    return pools


def _slot_key(s: dict) -> tuple:
    return ("material", s["material"]) if s.get("material") else ("item", fold(s.get("item_name") or s.get("item")))


def _alt_key(s: dict) -> tuple | None:
    return None if s.get("material") else ("item", fold(s.get("item")))


def _need(s: dict) -> float:
    return float(s.get("scu") or 0) if s.get("material") else float(s.get("count") or 1)


def _take(pool: list[dict], left: dict, need: float, low: int, best_first: bool) -> list[tuple[dict, float]] | None:
    """Take need from the lots in pool with quality >= low (left: what each lot still has); None when short."""
    order = sorted((x for x in pool if x["quality"] >= low), key=lambda x: x["quality"], reverse=best_first)
    took, rest = [], need
    for x in order:
        if rest <= 1e-9:
            break
        have = left.get(id(x), x["amount"])
        if have <= 1e-9:
            continue
        n = min(have, rest)
        left[id(x)] = have - n
        took.append((x, n))
        rest -= n
    return took if rest <= 1e-6 else None


def _pool_for(pools: dict, s: dict) -> list[dict]:
    pool = pools.get(_slot_key(s))
    if pool is None and _alt_key(s):
        pool = pools.get(_alt_key(s))
    return pool or []


def choices(b: dict) -> list[list[dict]]:
    """The sets of slots one craft can use: all of them, or every pick of them when the recipe asks for
    fewer (pick) than it has."""
    slots = list(b.get("slots") or [])
    pick = b.get("pick")
    if not isinstance(pick, int) or not 0 < pick < len(slots):
        return [slots]
    return [list(c) for c in itertools.islice(itertools.combinations(slots, pick), MAX_CHOICES)]


def craft(b: dict, pools: dict, left: dict, best_first: bool) -> list[list[tuple[dict, float]]] | None:
    """One craft of a recipe from the lots (left changes); per slot what it took, or None when one is short.
    b's slots are the ones this craft uses (one of choices())."""
    out = []
    # the slots that ask most of their material first, so a lower slot does not take what a higher one needs
    for s in sorted(b.get("slots") or [], key=lambda s: -(s.get("min") or 0)):
        took = _take(_pool_for(pools, s), left, _need(s), int(s.get("min") or 0), best_first)
        if took is None:
            return None
        out.append((s, took))
    order = {id(s): i for i, s in enumerate(b.get("slots") or [])}
    return [t for _, t in sorted(out, key=lambda st: order[id(st[0])])]


def missing(b: dict, pools: dict, materials: dict) -> list[dict]:
    """What one craft lacks per material or item: how much more at the quality it asks, and how much you hold
    below that quality."""
    need: dict[tuple, dict] = {}
    for s in b.get("slots") or []:
        k = _slot_key(s)
        row = need.setdefault(k, {"what": (materials.get(s["material"]) or {}).get("name") or s["material"]
                                  if s.get("material") else s.get("item_name") or s.get("item"),
                                  "unit": "scu" if s.get("material") else "pieces", "amount": 0.0, "min": 0,
                                  "pool": _pool_for(pools, s)})
        row["amount"] += _need(s)
        row["min"] = max(row["min"], int(s.get("min") or 0))
    out = []
    for row in need.values():
        good = sum(x["amount"] for x in row["pool"] if x["quality"] >= row["min"])
        low = sum(x["amount"] for x in row["pool"] if x["quality"] < row["min"])
        short = round(row["amount"] - good, 4)
        if short > 1e-6:
            out.append({"what": row["what"], "unit": row["unit"], "amount": short, "min": row["min"],
                        "below": round(low, 4)})
    return out


def _slot_detail(s: dict, took: list[tuple[dict, float]], pools: dict, materials: dict) -> dict:
    """One slot of a craft for the Made one window: what it needs, what the bridge takes (took, the best lots) and
    every lot that could give all of it alone (options, the best first), each with its quality, place and amount."""
    need, low = _need(s), int(s.get("min") or 0)
    seen, options = set(), []
    for x in sorted(_pool_for(pools, s), key=lambda x: -x["quality"]):
        if x["id"] and x["id"] not in seen and x["quality"] >= low and x["amount"] >= need - 1e-6:
            seen.add(x["id"])
            options.append({"id": x["id"], "quality": x["quality"], "where": x["where"], "have": x["amount"]})
    return {"slot": s.get("name") or s.get("id") or "",
            "name": ((materials.get(s["material"]) or {}).get("name") or s["material"]) if s.get("material")
            else s.get("item_name") or s.get("item") or "",
            "unit": "scu" if s.get("material") else "pieces", "need": need, "min": low,
            "took": [{"id": x["id"], "amount": round(n, 4), "quality": x["quality"], "where": x["where"],
                      "have": x["amount"]} for x, n in took],
            "options": options}


def plan(game: dict, lots: list[dict], owned: set[str] | None = None) -> list[dict]:
    """Every recipe you can (or nearly) make: {"bp", "name", "kind", "size", "time", "owned", "times", "uses":
    [{"id", "amount"}] for one craft, "quality": per slot the lowest quality one craft gets, "slots": per slot
    what it needs, takes and could take (_slot_detail), "item": the class it makes, "missing"}."""
    pools = _pools(lots)
    materials = game.get("materials") or {}
    out = []
    for bp, full in (game.get("blueprints") or {}).items():
        if owned is not None and bp not in owned:
            continue
        b, best, times, short = full, None, 0, None
        for slots in choices(full):
            one = {**full, "slots": slots}
            got = craft(one, pools, {}, best_first=True)
            if got is None:
                lack = missing(one, pools, materials)
                key = (len(lack), sum(m["amount"] for m in lack))
                if best is None and (short is None or key < short[0]):
                    b, short = one, (key, lack)
                continue
            n, left = 0, {}
            while n < MAX_TIMES and craft(one, pools, left, best_first=False) is not None:
                n += 1
            if best is None or n > times:
                b, best, times = one, got, n
        row = {"bp": bp, "name": full.get("name") or bp, "kind": full.get("kind") or "", "size": full.get("size"),
               "time": full.get("time") or 0, "owned": owned is not None, "times": times}
        if best is not None:
            uses: dict[str, float] = {}
            for took in best:
                for x, n in took:
                    uses[x["id"]] = round(uses.get(x["id"], 0) + n, 4)
            row["uses"] = [{"id": k, "amount": v} for k, v in uses.items() if k]
            row["quality"] = [{"slot": s.get("name") or s.get("id") or "",
                               "quality": min((x["quality"] for x, _ in took), default=0)}
                              for s, took in zip(b.get("slots") or [], best) if took]
            row["slots"] = [_slot_detail(s, took, pools, materials) for s, took in zip(b.get("slots") or [], best)]
            row["item"] = full.get("item") or ""
            row["missing"] = []
        else:
            row["missing"] = short[1] if short else []
        out.append(row)
    out.sort(key=lambda r: (-r["times"], len(r["missing"]), sum(m["amount"] for m in r["missing"]), r["name"].lower()))
    return out


def have(totals: list[dict], lots: list[dict]) -> list[dict]:
    """The shopping list's rows (shop.shopping totals) with what you hold: per quality it asks how much of what
    it needs your lots cover ("have", at most the amount), the highest quality first so one lot is not counted
    twice, and how much you hold of it in all ("have_all")."""
    pools = _pools(lots)
    out = []
    for r in totals:
        pool = pools.get(("material", r["id"]) if r["kind"] == "material" else ("item", fold(r.get("name") or r["id"])))
        if pool is None and r["kind"] == "item":
            pool = pools.get(("item", fold(r["id"])))
        pool = pool or []
        left: dict = {}
        got = {}
        for i in sorted(range(len(r["by"])), key=lambda i: -(r["by"][i].get("quality") or 0)):
            b = r["by"][i]
            order = sorted((x for x in pool if x["quality"] >= (b.get("quality") or 0)), key=lambda x: x["quality"])
            rest = float(b.get("amount") or 0)
            for x in order:
                n = min(left.get(id(x), x["amount"]), rest)
                left[id(x)] = left.get(id(x), x["amount"]) - n
                rest -= n
            got[i] = round(float(b.get("amount") or 0) - max(rest, 0.0), 4)
        by = [{**b, "have": got[i]} for i, b in enumerate(r["by"])]
        out.append({**r, "by": by, "have_all": round(sum(x["amount"] for x in pool), 4)})
    return out
