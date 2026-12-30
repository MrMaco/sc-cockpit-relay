"""The places of the game, from its own files, for choosing where a lot is: system -> station, planet or moon ->
place. Made when the game files are read (Read the game files, python -m bridge.scdata: Stock.game_data) and
kept as cache/sc/places.json (cache/sc-PTU/ … for another channel; not in git).

The game database has a StarMapObject record for every object on the star map, with its kind (navIcon: Star,
Planet, Moon, Station, LandingZone, Outpost, Default), its name (a key in global.ini) and the object it belongs
to (parent). Checked on Manuel's game files on 30-12-2026 (the places trial): 2134 objects, 2037 with a parent.

  systems   the stars (Stanton, Pyro, Nyx)
  bodies    per system its stations, planets and moons, a moon with the planet it belongs to (of)
  places    per station, planet or moon the places that belong to it directly: cities (LandingZone), outposts
            (Outpost) and other places with a name (Default)

Left out: objects the game hides on its star map (hideInStarmap), objects without a name in global.ini, names
that start with WIP, and places whose parent is not a station, planet or moon (counted, see `summary`). The
game's own data is kept as it is, also where it looks odd (the Lagrange stations belong to their star, Levski
to Nyx, Pyro IV to Pyro V).

places.json (version 1):
  {"version": 1, "build": "4.x", "made": "2026-12-30T13:20:00Z",
   "systems": [{"id": "StantonStar", "name": "Stanton",
                "bodies": [{"id": "Stanton2b", "name": "Daymar", "kind": "moon", "of": "Crusader",
                            "places": [{"id": "…", "name": "Kudre Ore", "kind": "outpost"}, …]}, …]}, …],
   "left_out": {"hidden": 0, "no_name": 0, "wip": 0, "not_under_a_body": 0}}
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
    left = {"hidden": 0, "no_name": 0, "wip": 0, "not_under_a_body": 0}
    for i in dc.records_of(STRUCT):
        r = dc.record(i, depth=1)
        key = short(r.get("_record"))
        if not key:
            continue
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
        parent = r.get("parent")
        nodes[key] = {"name": name, "icon": str(r.get("navIcon") or ""),
                      "parent": db.name_of(parent) if isinstance(parent, dict) else ""}

    def system_of(key: str) -> str:
        seen: set[str] = set()
        while key in nodes and key not in seen:
            seen.add(key)
            if nodes[key]["icon"] == "Star":
                return key
            key = nodes[key]["parent"]
        return ""

    systems: dict[str, dict] = {k: {"id": k, "name": n["name"], "bodies": []}
                                for k, n in nodes.items() if n["icon"] == "Star"}
    bodies: dict[str, dict] = {}
    for k, n in nodes.items():
        kind = BODY_KINDS.get(n["icon"])
        sys_key = system_of(k) if kind else ""
        if not sys_key:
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
        body = bodies.get(n["parent"])
        if body is None:
            left["not_under_a_body"] += 1
            continue
        if all(p["name"].lower() != n["name"].lower() for p in body["places"]):
            body["places"].append({"id": k, "name": n["name"], "kind": kind})
    for s in systems.values():
        s["bodies"].sort(key=lambda b: (BODY_ORDER.index(b["kind"]), b.get("of", "").lower(), b["name"].lower()))
        for b in s["bodies"]:
            b["places"].sort(key=lambda p: (PLACE_ORDER.index(p["kind"]), p["name"].lower()))
    return {"version": VERSION, "build": build, "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "systems": sorted(systems.values(), key=lambda s: s["name"].lower()), "left_out": left}


def summary(data: dict) -> str:
    systems = data.get("systems") or []
    bodies = [b for s in systems for b in s.get("bodies") or []]
    places = sum(len(b.get("places") or []) for b in bodies)
    left = data.get("left_out") or {}
    return (f"{len(systems)} systems, {len(bodies)} stations, planets and moons, {places} places; left out: "
            f"{left.get('hidden', 0)} hidden, {left.get('no_name', 0)} without a name, {left.get('wip', 0)} WIP, "
            f"{left.get('not_under_a_body', 0)} places not under a station, planet or moon")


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
