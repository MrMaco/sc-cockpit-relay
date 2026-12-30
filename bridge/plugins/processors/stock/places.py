"""The places of the game, from its own files, for choosing where a lot is: system -> station, planet or moon ->
place. Made when the game files are read (Read the game files, python -m bridge.scdata: Stock.game_data) and
kept as cache/sc/places.json (cache/sc-PTU/ … for another channel; not in git).

The game database has a StarMapObject record for every object on the star map, with its kind (navIcon: Star,
Planet, Moon, Station, LandingZone, Outpost, Default), its name (a key in global.ini) and the object it belongs
to (parent). Checked on Manuel's game files on 30-12-2026 (the places trial): 2134 objects, 2037 with a parent.

  systems   the stars (Stanton, Pyro, Nyx), with the places that belong to the star itself (places: 221 on
            Manuel's game files of 30-12-2026, 5 in Nyx with Levski; the others are asteroid clusters, mining
            bases, Lagrange points and transit points)
  bodies    per system its stations, planets and moons, a moon with the planet it belongs to (of)
  places    per station, planet or moon the places that belong to it directly: cities (LandingZone), outposts
            (Outpost) and other places with a name (Default)

A station, planet or moon belongs to the system its chain of parents ends in, also through objects that are
left out themselves (INS Jericho belongs to MIC L1, a Lagrange point without a place of its own here). Left out:
objects the game hides on its star map (hideInStarmap), objects without a name in global.ini, names that start
with WIP, and places that belong to another object (a comm array to a Lagrange point; counted, see `summary`).
The game's own data is kept as it is, also where it looks odd (the Lagrange stations belong to their star,
Levski to Nyx, Pyro IV to Pyro V).

places.json (version 1):
  {"version": 1, "build": "4.x", "made": "2026-12-30T13:20:00Z",
   "systems": [{"id": "StantonStar", "name": "Stanton", "places": [],
                "bodies": [{"id": "Stanton2b", "name": "Daymar", "kind": "moon", "of": "Crusader",
                            "places": [{"id": "…", "name": "Kudre Ore", "kind": "outpost"}, …]}, …]}, …],
   "left_out": {"hidden": 0, "no_name": 0, "wip": 0, "under_another_object": 0}}

Where a lot is (Finder): a station, or a place (a city, outpost or other place, on a station, planet or moon or
of the star itself). A lot keeps the place's id in places.json (place) and its name (where). A typed name finds
its place when exactly one station or place has that name (case, quotes and spaces left out, as store.fold): not
when it is there more than once (Pyro Gateway in Nyx and in Stanton), or only names a planet, moon or system
("Hurston" does not say where on Hurston). Whether the ids stay the same after a patch is not confirmed: that is
why the name is kept too, and found again by name when the id is gone.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

FILE = "places.json"
VERSION = 1
STRUCT = "StarMapObject"
BODY_KINDS = {"Planet": "planet", "Moon": "moon", "Station": "station"}
PLACE_KINDS = {"LandingZone": "city", "Outpost": "outpost", "Default": "place"}
BODY_ORDER = ("planet", "moon", "station")
PLACE_ORDER = ("city", "outpost", "place")


def channel_of(out_dir: Path) -> str:
    """cache/sc -> LIVE, cache/sc-PTU -> PTU (bridge/config.py per_channel the other way round)."""
    name = Path(out_dir).name
    return name.split("-", 1)[1] if "-" in name else "LIVE"


def extract(dc, labels: dict[str, str], build: str = "", db=None) -> dict:
    """The tree of places from the game database (dc: bridge/datacore.py DataCore, or a stand-in with
    records_of, record and find; db: the run's GameDB, None to make one)."""
    from ....gamedb import GameDB, short, text_of

    db = db or GameDB(dc, labels)
    nodes: dict[str, dict[str, Any]] = {}
    chain: dict[str, tuple[str, str]] = {}           # every object, also those left out: key -> (navIcon, parent)
    left = {"hidden": 0, "no_name": 0, "wip": 0, "under_another_object": 0}
    for i in dc.records_of(STRUCT):
        r = dc.record(i, depth=1)
        key = short(r.get("_record"))
        if not key:
            continue
        up = r.get("parent")
        chain[key] = (str(r.get("navIcon") or ""), db.name_of(up) if isinstance(up, dict) else "")
        if r.get("hideInStarmap") is True:
            left["hidden"] += 1
            continue
        name = text_of(r.get("name"), labels)
        if not name:
            left["no_name"] += 1
            continue
        if name.upper().startswith("WIP"):
            left["wip"] += 1
            continue
        nodes[key] = {"name": name, "icon": chain[key][0], "parent": chain[key][1]}

    def system_of(key: str) -> str:
        seen: set[str] = set()
        while key in chain and key not in seen:
            seen.add(key)
            if chain[key][0] == "Star":
                return key
            key = chain[key][1]
        return ""

    systems: dict[str, dict] = {k: {"id": k, "name": n["name"], "places": [], "bodies": []}
                                for k, n in nodes.items() if n["icon"] == "Star"}
    bodies: dict[str, dict] = {}
    for k, n in nodes.items():
        kind = BODY_KINDS.get(n["icon"])
        sys_key = system_of(k) if kind else ""
        if sys_key not in systems:
            continue
        body = {"id": k, "name": n["name"], "kind": kind, "places": []}
        up = nodes.get(n["parent"])
        if kind == "moon" and up and up["icon"] == "Planet":
            body["of"] = up["name"]
        bodies[k] = body
        systems[sys_key]["bodies"].append(body)
    for k, n in nodes.items():
        kind = PLACE_KINDS.get(n["icon"])
        if not kind:
            continue
        owner = bodies.get(n["parent"]) or systems.get(n["parent"])     # a station, planet or moon, or a star
        if owner is None:
            left["under_another_object"] += 1
            continue
        if all(p["name"].lower() != n["name"].lower() for p in owner["places"]):
            owner["places"].append({"id": k, "name": n["name"], "kind": kind})
    for s in systems.values():
        s["places"].sort(key=lambda p: (PLACE_ORDER.index(p["kind"]), p["name"].lower()))
        s["bodies"].sort(key=lambda b: (BODY_ORDER.index(b["kind"]), b.get("of", "").lower(), b["name"].lower()))
        for b in s["bodies"]:
            b["places"].sort(key=lambda p: (PLACE_ORDER.index(p["kind"]), p["name"].lower()))
    return {"version": VERSION, "build": build, "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "systems": sorted(systems.values(), key=lambda s: s["name"].lower()), "left_out": left}


WHY = ("none", "unknown", "twice", "area")     # no place; not in the game's places; there more than once; a planet,
                                                # moon or system only


class Finder:
    """Where a lot can be, from places.json (load): every station and place by id, with its path
    ("Nyx › Levski"), and by name."""

    def __init__(self, data: dict):
        from .store import fold

        self.fold = fold
        self.by_id: dict[str, dict] = {}
        self.by_name: dict[str, list[str]] = {}
        self.areas: set[str] = set()                   # names of planets, moons and systems: not a place alone
        for s in data.get("systems") or []:
            sname = str(s.get("name") or "")
            self.areas.add(fold(sname))
            for p in s.get("places") or []:
                self._add(p, [sname, p.get("name")])
            for b in s.get("bodies") or []:
                bname = str(b.get("name") or "")
                if b.get("kind") == "station":
                    self._add(b, [sname, bname])
                else:
                    self.areas.add(fold(bname))
                for p in b.get("places") or []:
                    self._add(p, [sname, bname, p.get("name")])

    def _add(self, node: dict, path: list) -> None:
        key, name = str(node.get("id") or ""), str(node.get("name") or "")
        if not key or not name or key in self.by_id:
            return
        self.by_id[key] = {"id": key, "name": name, "kind": str(node.get("kind") or ""),
                           "path": " \u203a ".join(str(x) for x in path)}
        self.by_name.setdefault(self.fold(name), []).append(key)

    def find(self, text) -> tuple[str, str]:
        """(the id of the one station or place with that name, ""), or ("", why: none, unknown, twice, area)."""
        key = self.fold(text)
        if not key:
            return "", "none"
        ids = self.by_name.get(key) or []
        if len(ids) == 1:
            return ids[0], ""
        if ids:
            return "", "twice"
        return "", "area" if key in self.areas else "unknown"

    def of(self, lot: dict) -> tuple[str, str]:
        """(the id of a lot's place, why it has none): its own id when places.json still has it, else by its
        name (where)."""
        key = str(lot.get("place") or "")
        if key in self.by_id:
            return key, ""
        return self.find(lot.get("where"))

    def path(self, key: str) -> str:
        return self.by_id[key]["path"] if key in self.by_id else ""


def summary(data: dict) -> str:
    systems = data.get("systems") or []
    bodies = [b for s in systems for b in s.get("bodies") or []]
    places = sum(len(b.get("places") or []) for b in bodies)
    loose = sum(len(s.get("places") or []) for s in systems)
    left = data.get("left_out") or {}
    return (f"{len(systems)} systems, {len(bodies)} stations, planets and moons, {places} places on them and "
            f"{loose} places directly under a system; left out: {left.get('hidden', 0)} hidden, "
            f"{left.get('no_name', 0)} without a name, {left.get('wip', 0)} WIP, "
            f"{left.get('under_another_object', 0)} places under another object")


def write(data: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


def load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == VERSION else None
