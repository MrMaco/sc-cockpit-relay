"""Scan signatures: what a number on your scanner probably is, from the game's own data.

After a ping, the HUD shows a resource signature (RS) per contact. Every kind of rock has a fixed
signature and a cluster of N rocks shows N times it: 17080 = 4 × 4270 = four iron rocks. The game
does not send that number in its telemetry, so you type it in (the panel's scan block) and this module
says what it is.

The values come from your own game files (python -m bridge.scdata reads Data/Game2.dcb from Data.p4k
with bridge/datacore.py), so they match your patch:
  - every rock an entity class with its signature (SSCSignatureSystemParams) and what it holds
    (MineableParams → MineableComposition: the deposit's name in global.ini);
  - every place that spawns them a HarvestableProviderPreset (HPP_Stanton2b = Daymar): groups for
    ship mining, ROC, hand mining and salvage, each rock with its relative chance and cluster sizes.

Saved as cache/sc/signatures.json; identify() works on that, without the game files.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("bridge.signatures")

FILE = "signatures.json"
RS = 4                                   # the resource signature's place in the signature list
KINDS = ("ship", "roc", "hand", "salvage", "plant")
RARITIES = ("Legendary", "Epic", "Rare", "Uncommon", "Common")
MAX_COUNT = {"ship": 12, "roc": 30, "hand": 30, "salvage": 60, "plant": 30}   # a contact of more is unlikely


def kind_of_group(group: str) -> str | None:
    g = group.lower()
    if "spaceship" in g:
        return "ship"
    if "groundvehicle" in g:
        return "roc"
    if "fps" in g:
        return "hand"
    if g.startswith("salvage"):
        return "salvage"
    if "harvest" in g or "havest" in g:
        return "plant"
    return None


def tidy(name: str) -> str:
    """MineableRock_SurfaceCommon_Iron -> Iron; Nyx_GlaciemRing -> Nyx Glaciem Ring; salvage by what it is."""
    if name.startswith("SalvageableRepairable_ShipDebris"):
        return "Ship debris"
    if name.startswith("SalvageScrap"):
        return "Scrap"
    parts = [p for p in name.split("_") if p]
    for pre in ("MineableRock", "harvestable", "base", "SalvageableDebris"):
        if parts and parts[0].lower() == pre.lower():
            parts = parts[1:]
    parts = [re.sub(r"^(Surface|Asteroid)(Common|Uncommon|Rare|Epic|Legendary)$", "", p) for p in parts]
    words = " ".join(p for p in parts if p) or name
    words = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d{2,})", " ", words)   # GlaciemRing, Warm01
    return f"Wreck: {words}" if name.startswith("SalvageableDebris") else words


def place_name(key: str, names: dict[str, str]) -> str:
    """Stanton2b -> Daymar; Pyro5a -> Ignis (global.ini has Pyro5a_Ignis); Stanton2c_Belt -> Yela belt."""
    low = key.lower()
    if low in names:
        return names[low]
    own = sorted(k for k in names if k.startswith(low + "_") and "_" not in k[len(low) + 1:]
                 and not k.endswith("_desc"))
    if own:
        return names[own[0]]
    if low.endswith("_belt"):
        base = place_name(key[:-5], names)
        if base and base != tidy(key[:-5]):
            return f"{base} belt"
    return tidy(key)


def _loc(key: str, names: dict[str, str]) -> str:
    if key.startswith("@"):
        return names.get(key[1:].lower(), "")
    return key


# ---------------------------------------------------------------- from the game files
def extract(dc, names: dict[str, str], build: str = "", db=None) -> dict:
    """signatures.json from a DataCore (bridge/datacore.py) and global.ini (keys in lower case); db: the run's
    reader of dc (bridge/gamedb.py)."""
    from .gamedb import GameDB

    db = db or GameDB(dc, names)
    deposits: dict[str, dict] = {}
    locations: dict[str, dict] = {}
    clusters: dict[str, list] = {}

    def cluster_of(ref) -> list:
        rid = ref.get("_ref") if isinstance(ref, dict) else ""
        if rid not in clusters:
            preset = db.record(ref, 3)
            sizes = []
            for c in (preset or {}).get("clusterParamsArray") or []:
                sizes.append([int(c.get("minSize") or 1), int(c.get("maxSize") or 1),
                              round(float(c.get("relativeProbability") or 0), 3)])
            clusters[rid] = sizes or [[1, 1, 1.0]]
        return clusters[rid]

    def deposit(entity_ref, kind: str) -> str | None:
        ent = db.record(entity_ref, 6)
        if ent is None:
            return None
        rid = ent["_record"].split(".", 1)[-1]
        if rid in deposits:
            return rid
        rs, name = 0.0, ""
        for comp in ent.get("Components") or []:
            if not isinstance(comp, dict):
                continue
            if comp.get("_type") == "SSCSignatureSystemParams":
                sig = ((comp.get("radarProperties") or {}).get("baseSignatureParams") or {}).get("signatures") or []
                rs = float(sig[RS]) if len(sig) > RS else 0.0
            elif comp.get("_type") == "MineableParams":
                composition = db.record(comp.get("composition"), 2)
                if composition:
                    name = _loc(str(composition.get("depositName") or ""), names)
        if rs <= 0:
            return None
        rarity = next((r for r in RARITIES if r in rid), "")
        deposits[rid] = {"name": name or tidy(rid), "kind": kind, "rs": int(round(rs)), "rarity": rarity,
                         "where": "asteroid" if "Asteroid" in rid else "surface" if "Surface" in rid else ""}
        return rid

    for _name, rec in db.records("HarvestableProviderPreset", 4):
        key = rec["_record"].split(".", 1)[-1]
        short = key[4:] if key.startswith("HPP_") else key
        here: dict[str, dict] = {}
        for group in rec.get("harvestableGroups") or []:
            kind = kind_of_group(str(group.get("groupName") or ""))
            if kind is None:
                continue
            items = here.setdefault(kind, {"chance": 0.0, "items": {}})
            items["chance"] = max(items["chance"], round(float(group.get("groupProbability") or 0), 3))
            elements = group.get("harvestables") or []
            total = sum(float(e.get("relativeProbability") or 0) for e in elements) or 1.0
            for el in elements:
                preset = db.record(el.get("harvestable"), 1)
                ent_ref = preset.get("entityClass") if preset else el.get("harvestableEntityClass")
                rid = deposit(ent_ref, kind)
                if rid is None:
                    continue
                share = 100.0 * float(el.get("relativeProbability") or 0) / total
                entry = items["items"].setdefault(rid, {"p": 0.0, "cluster": cluster_of(el.get("clustering"))})
                entry["p"] = round(entry["p"] + share, 2)
        here = {kind: k for kind, k in here.items() if k["items"]}      # a group without signatures: nothing to find
        if not here:
            continue
        system = next((s for s in ("Stanton", "Pyro", "Nyx") if s.lower() in short.lower()), "")
        locations[short] = {"name": place_name(short, names), "system": system, "kinds": here}
    return {"version": 1, "build": build, "made": time.strftime("%Y-%m-%d %H:%M"),
            "deposits": deposits, "locations": locations}


def write(data: dict, out_dir: Path) -> Path:
    path = Path(out_dir) / FILE
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return path


# ---------------------------------------------------------------- lookup
class Signatures:
    """signatures.json, read again when it changes (after python -m bridge.scdata)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._mtime = None
        self.data: dict = {}

    def load(self) -> dict:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            self.data, self._mtime = {}, None
            return self.data
        if mtime != self._mtime:
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                log.warning("%s not readable: %s", self.path, err)
                self.data = {}
            self._mtime = mtime
        return self.data

    def locations(self) -> list[dict]:
        locs = self.load().get("locations") or {}
        out = [{"key": k, "name": v.get("name") or k, "system": v.get("system") or ""} for k, v in locs.items()]
        return sorted(out, key=lambda x: (x["system"] or "~", x["name"]))

    def find_location(self, text: str) -> str | None:
        """A location key from a name the game gives (5.0: 'Stanton › Crusader › Daymar') or a key."""
        locs = self.load().get("locations") or {}
        if not text:
            return None
        if text in locs:
            return text
        parts = [p.strip().lower() for p in re.split(r"[›>/,|]", str(text)) if p.strip()]
        for part in reversed(parts):                        # the most precise name first
            for key, loc in locs.items():
                if str(loc.get("name") or "").lower() == part or key.lower() == part:
                    return key
        return None

    def identify(self, value: int, location: str | None = None, prefer: tuple[str, ...] = ()) -> list[dict]:
        return identify(self.load(), value, location, prefer)


def identify(data: dict, value: int, location: str | None = None, prefer: tuple[str, ...] = ()) -> list[dict]:
    """What a signature value can be: one entry per kind of rock (and count), the likeliest first.

    location: a key from data["locations"] (rocks that spawn there go first, with their share of
    that kind there); prefer: kinds that fit what you are doing (in a ROC: roc), next."""
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError):
        return []
    if value <= 0:
        return []
    deposits = data.get("deposits") or {}
    here = ((data.get("locations") or {}).get(location) or {}).get("kinds") or {} if location else {}

    # rocks with the same kind and signature are one answer (surface and asteroid iron; all ROC gems)
    groups: dict[tuple[str, int], list[str]] = {}
    for rid, d in deposits.items():
        groups.setdefault((d["kind"], int(d["rs"])), []).append(rid)

    seen_sizes: dict[str, list] = {}
    for loc in (data.get("locations") or {}).values():
        for kind, k in (loc.get("kinds") or {}).items():
            for rid, item in (k.get("items") or {}).items():
                seen_sizes.setdefault(rid, []).extend(item.get("cluster") or [])

    out = []
    for (kind, rs), rids in groups.items():
        if rs <= 0 or value % rs:
            continue
        count = value // rs
        if not 1 <= count <= MAX_COUNT.get(kind, 30):
            continue
        names = sorted({deposits[r]["name"] for r in rids})
        at = here.get(kind, {}).get("items", {}) if here else {}
        present = [r for r in rids if r in at]
        chance = round(sum(at[r]["p"] for r in present), 2) if present else 0.0
        sizes = [s for r in (present or rids) for s in (at.get(r, {}).get("cluster") or seen_sizes.get(r, []))]
        # ship rocks come in clusters of a known size; how a ROC or hand contact adds up is not known
        fits = any(lo <= count <= hi for lo, hi, _p in sizes) if sizes and kind == "ship" else True
        shares: dict[str, float] = {}
        if present:                                       # at this place: only what spawns here, by its share
            for r in present:
                shares[deposits[r]["name"]] = round(shares.get(deposits[r]["name"], 0.0) + at[r]["p"], 1)
            names = sorted(shares, key=lambda n: -shares[n])
        rarity = next((deposits[r]["rarity"] for r in rids if deposits[r]["rarity"]), "")
        out.append({"kind": kind, "signature": rs, "count": count, "names": names, "rarity": rarity,
                    "here": bool(present), "chance": chance, "shares": [shares[n] for n in names] if shares else [],
                    "cluster_fits": fits})

    def rank(r: dict):     # what spawns at your place first, then what fits what you are doing
        return (0 if r["here"] or not here else 1, 0 if r["kind"] in prefer else 1,
                0 if r["cluster_fits"] else 1, -r["chance"], r["count"])

    return sorted(out, key=rank)


def short_text(result: dict) -> str:
    """For a Razer key: IRON ×4, ROC ×3, PANELS ×6."""
    if not result:
        return ""
    kind, count = result["kind"], result["count"]
    if kind == "ship" and result["names"]:
        word = re.sub(r"\s*\((ore|raw)\)\s*$", "", result["names"][0], flags=re.I)
    else:
        word = {"roc": "ROC", "hand": "HAND", "salvage": "SALVAGE", "plant": "PLANT"}.get(kind, kind)
    return f"{word.upper()} ×{count}"


# ---------------------------------------------------------------- for the panel
def context(last: dict) -> tuple[str, ...]:
    """Which kinds fit what you are doing now (they go first): on foot hand mining, in a ground
    vehicle the ROC, in a ship ship mining or salvage (salvage first in the salvage mode)."""
    if str(last.get("sc_on_foot")) == "1":
        return ("hand", "plant")
    if str(last.get("sc_ground")) == "1":
        return ("roc", "hand")
    if str(last.get("sc_seated")) == "1":
        if last.get("sc_op_mode") == "salvage" or (str(last.get("sc_can_salvage")) == "1"
                                                    and str(last.get("sc_can_mining")) != "1"):
            return ("salvage", "ship")
        return ("ship", "salvage")
    return ()


def digits(text: str) -> int | None:
    """17.080, 17 080 and 17080 are all 17080 (the HUD groups the thousands)."""
    only = re.sub(r"\D", "", str(text or ""))
    return int(only) if only and len(only) <= 9 else None


def reply(sigs: Signatures, query: dict, last: dict) -> tuple[dict, dict]:
    """The panel's GET /dash/scan: (answer, values for Companion or {}).

    query: value (the number), loc (the place you chose), locations=1 (also the list of places),
    set=1 (this is your answer: it goes to Companion as sc_scan_*)."""
    data = sigs.load()
    if not data:
        return {"ready": False}, {}
    game_loc = sigs.find_location(str(last.get("sc_location") or ""))   # 5.0: the game says where you are
    loc = game_loc or sigs.find_location((query.get("loc") or [""])[0])
    prefer = context(last)
    out: dict[str, Any] = {"ready": True, "build": data.get("build") or "", "made": data.get("made") or "",
                           "location": loc, "location_name": (data["locations"].get(loc) or {}).get("name", "")
                           if loc else "", "location_from_game": bool(game_loc), "prefer": list(prefer)}
    if (query.get("locations") or [""])[0] == "1":
        out["locations"] = sigs.locations()
    value = digits((query.get("value") or [""])[0])
    values: dict[str, Any] = {}
    if value is not None:
        results = identify(data, value, loc, prefer)
        out["value"] = value
        out["results"] = results[:8]
        if (query.get("set") or [""])[0] == "1":
            best = results[0] if results else None
            values = {"sc_scan_value": value, "sc_scan_text": short_text(best) if best else "?",
                      "sc_scan_count": best["count"] if best else 0, "sc_scan_kind": best["kind"] if best else ""}
    return out, values
