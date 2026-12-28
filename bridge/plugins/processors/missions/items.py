"""Items as a reward: the missions window's tab Items (window.py: items; dash/missions.js: itRows).

Which items the missions give comes from missions.json (data.py: each contract's items), and the page lists them
from there itself. This part adds what the page cannot know: how much of each item the contracts you completed
gave (got: Game.log and logbackups/, the list owned.py keeps), and how much of it is on your lots on the inventory
page (held: stock.lot, when the plugin stock is on).

Counted as the inventory page's box From your contracts counts (plugin stock, contracts.py there):
  - a title fits contracts as everywhere in this plugin (data.Titles);
  - a title that also fits a contract without items gives them the first time only (Ship In Distress);
  - a title whose contracts give different items (2 or 3 MG Scrip) is not counted;
  - no ships (NOITEM_Vehicle) and no group of items ("one of", Wikelo's bundles: the Wikelo page has those).
"""
from __future__ import annotations

import json

from .owned import norm


def plain(contract: dict) -> list[dict]:
    """The items a contract gives on their own: [{name, kind, amount}], without ships and groups."""
    return [i for i in contract.get("items") or [] if i.get("name") and i.get("kind") != "one of"
            and not str(i.get("kind") or "").upper().startswith("NOITEM")]


def rewards(game: dict) -> tuple[dict[str, str], int]:
    """({item name: its kind} of every item a mission gives, how many contracts give one)."""
    names: dict[str, str] = {}
    n = 0
    for c in game.get("contracts") or []:
        items = plain(c)
        n += bool(items)
        for i in items:
            names.setdefault(str(i["name"]), str(i.get("kind") or ""))
    return names, n


def got(game: dict, done: list, titles) -> tuple[dict[str, dict], int]:
    """What the contracts you completed gave ([(time, title)], owned.py's done): ({item name: {"amount", "times"}},
    how many contracts gave an item). titles: data.Titles of game's contracts."""
    contracts = game.get("contracts") or []
    out: dict[str, dict] = {}
    first: set[str] = set()
    n = 0
    for _t, title in done:
        found = [contracts[i] for i in titles.find(title)]
        giving = [c for c in found if plain(c)]
        if not giving:
            continue
        sigs = {json.dumps(sorted((str(i["name"]), int(i.get("amount") or 1)) for i in plain(c))) for c in giving}
        if len(sigs) > 1:
            continue
        if len(giving) < len(found):
            key = norm(giving[0].get("raw") or giving[0].get("title"))
            if key in first:
                continue
            first.add(key)
        n += 1
        for i in plain(giving[0]):
            row = out.setdefault(str(i["name"]), {"amount": 0, "times": 0})
            row["amount"] += int(i.get("amount") or 1)
            row["times"] += 1
    return out, n


def held(names, lots: list[dict]) -> dict[str, float]:
    """How much of each item is on your lots (stock.lot): a lot counts when its name or what it is is the item's
    name ({item name: amount}, only the ones you hold)."""
    by = {norm(n): n for n in names}
    out: dict[str, float] = {}
    for r in lots or []:
        name = by.get(norm(r.get("what"))) or by.get(norm(r.get("name")))
        try:
            amount = float(r.get("amount") or 0)
        except (TypeError, ValueError):
            continue
        if name and amount > 0:
            out[name] = round(out.get(name, 0.0) + amount, 4)
    return out
