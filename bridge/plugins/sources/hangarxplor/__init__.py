"""Plugin "hangarxplor": your pledged ships from a HangarXPLOR export, for the plugin fleet.

HangarXPLOR (https://github.com/dolkensp/HangarXPLOR, MIT, by Peter Dolkens) is a browser extension for
your hangar on the RSI site. Its Download JSON button makes shiplist.json, its Download CSV button
shiplist.csv. You import that file on the fleet page; this plugin reads it there and hands over, per ship,
only what the catalogue lists for fleet.ship (bridge/plugins/catalogue.py):
  name     the ship's name without its maker (JSON "name", CSV "Ship")
  code     HangarXPLOR's ship_code (JSON only), e.g. ANVL_Hornet_F7C; the fleet plugin matches it to the
           game's own vehicle names
  kind     pledged: the RSI hangar holds pledges only
  custom   the name you gave the ship (JSON: ship_name, when that is not HangarXPLOR's own name for it)
  pledge   the name of the pledge it came in
Prices, dates, pledge numbers, insurance and anything else in the file are left out, and the file itself is
not kept. This plugin reads nothing on its own: no page, no account, only the file you pick.
Off by default.
"""
from __future__ import annotations

import csv
import io
import json
import re

from ... import Plugin

TEXT = 80


def _text(v) -> str:
    s = "".join(" " if ch.isspace() else ch for ch in str(v if v is not None else "") if ch.isprintable() or ch.isspace())
    return " ".join(s.split())[:TEXT]


def from_json(data) -> list[dict] | None:
    """shiplist.json: a list of ships, each with ship_code, name and pledge_name (HangarXPLOR.Download.js)."""
    if not isinstance(data, list) or not data:
        return None
    ships = [s for s in data if isinstance(s, dict)]
    if not ships or not all("ship_code" in s and "pledge_name" in s for s in ships):
        return None
    out = []
    for s in ships:
        if s.get("entity_type", "ship") != "ship":
            continue
        name = _text(s.get("name") or s.get("ship_name"))
        if not name:
            continue
        code = _text(s.get("ship_code")) if not s.get("unidentified") else ""
        out.append({"name": name, "code": code, "kind": "pledged",
                    "custom": nickname(_text(s.get("ship_name")), name, code),
                    "pledge": _text(s.get("pledge_name"))})
    return out


def nickname(ship_name: str, name: str, code: str) -> str:
    """The name you gave the ship, or ''. HangarXPLOR puts it in ship_name, but without one that holds its own
    name for the ship ("F7C-M Super Hornet", code ANVL_Hornet_F7CM): a ship_name whose every word is part of
    the ship's name or code is that one, not yours."""
    if not ship_name:
        return ""
    known = re.sub(r"[^a-z0-9]", "", f"{name} {code}".lower())
    words = [re.sub(r"[^a-z0-9]", "", w) for w in ship_name.lower().split()]
    return "" if all(w in known for w in words if w) else ship_name


EMPTY = {"", "undefined", "null", "nan", "none"}      # what JavaScript writes for a name it does not have
PLEDGE_KINDS = re.compile(r"^(?:standalone ships?|package|upgrade|add-ons?|combo|bundle|gift)\s*[-:–]\s*", re.I)


def from_csv(text: str) -> list[dict] | None:
    """shiplist.csv: Manufacturer, Ship, Lti, Warbond, ID, Pledge, Cost, Date. Ship is your name for the ship
    if you gave it one, else HangarXPLOR's ("undefined" for a ship it does not know); there is no ship code,
    so the file cannot say which it is. Name is then that text as it is (a ship without one: its pledge,
    without "Standalone Ship - " and the like); the plugin fleet finds the ship in the game's names, from
    the name or else from the pledge, and keeps a name of yours as yours (fleet/store.py: resolve)."""
    rows = list(csv.reader(io.StringIO(text), skipinitialspace=True))
    if not rows or [c.strip().lower() for c in rows[0][:2]] != ["manufacturer", "ship"] or "pledge" not in \
            [c.strip().lower() for c in rows[0]]:
        return None
    head = [c.strip().lower() for c in rows[0]]
    ship, pledge = head.index("ship"), head.index("pledge")
    out = []
    for r in rows[1:]:
        if len(r) <= max(ship, pledge):
            continue
        name, bought = _text(r[ship]), _text(r[pledge])
        if name.lower() in EMPTY:
            name = _text(PLEDGE_KINDS.sub("", bought))
        if name:
            out.append({"name": name, "code": "", "kind": "pledged", "custom": "", "pledge": bought})
    return out


class HangarXplor(Plugin):
    name = "hangarxplor"
    title = "HangarXPLOR import"
    about = ("Your pledged ships from a HangarXPLOR export (shiplist.json or .csv), imported on the fleet page; "
             "it keeps nothing of the file.")
    default = False
    offers = {"fleet.ship": 1}
    imports = {"fleet.ship": "shiplist.json or shiplist.csv from the HangarXPLOR browser extension"}

    @classmethod
    def read_file(cls, kind: str, name: str, text: str) -> list[dict] | None:
        if kind != "fleet.ship" or not isinstance(text, str):
            return None
        s = text.lstrip("\ufeff").strip()
        if s.startswith("["):
            try:
                return from_json(json.loads(s))
            except ValueError:
                return None
        return from_csv(s)


PLUGIN = HangarXplor
