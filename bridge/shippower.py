"""Power pips: how a ship divides its power plant's segments, from the game's own data.

Star Citizen gives a ship's power in segments ("pips"). The power plant makes a number of them
(the Hyun's Diligence 19, the Arrow's Regulus 16); the weapons, engines (the flight controller) and
shields take theirs from three pools, which you move with the Power Triangle keys (F5/F6/F7: tap
for one more, Alt+tap for one less, hold for max or min, F8 resets them); coolers, radar, life support
and the quantum drive take a fixed share. All of that is in the game database:

  per item (ItemResourceComponentParams, state Online): the segments it makes or uses, and the
      share it needs at least (minimumConsumptionFraction)
  per vehicle (SItemPortContainerComponentParams.resourceNetworkPowerPools): the size of the
      weapons pool and how many shield generators share the shields pool
  for all (ItemResourceNetworkGlobal.defaultPowerDistributionParams): where the pools start
      (5.0: a fifth of each; 4.x: half) and the coolers' least share

python -m bridge.scdata writes that per vehicle to cache/sc/power.json. The telemetry does not say
where the pips are (4.x nor 5.0: only whether a system has power), so the bridge keeps an estimate:
it starts where the game starts them, counts the pips the panel, Companion or the Razer moves, and
is right again after Reset (F8 in the game does the same). What you change another way, in the
game's power screen or with keys of your own, it does not see.
"""
from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

log = logging.getLogger("bridge.shippower")

FILE = "power.json"
VERSION = 1
FIT_FILE = "cache/power-fit.json"     # the parts you chose per ship class (the fleet page's model window)
FIT_VERSION = 1
LAST_FILE = "cache/power-last.json"   # the pips as you left each ship (by its number's hash)
LAST_VERSION = 1
LAST_KEEP = 200                       # ships kept; the oldest go first
NOTES_KEEP = 20                       # PW01, PW02: the last notes, for the panel messages of the plugin checks
POOLS = ("weapons", "engines", "shields")
OTHERS = ("coolers", "radar", "life", "quantum", "tools")
SYSTEMS = POOLS + OTHERS
CODES = {"weapons": "wpn", "engines": "eng", "shields": "shd", "coolers": "cool", "radar": "radar",
         "life": "life", "quantum": "qt", "tools": "tools"}
# item type -> what it is in the power screen
KINDS = {"PowerPlant": "plant", "Cooler": "coolers", "Shield": "shields", "FlightController": "engines",
         "WheeledController": "engines", "Radar": "radar", "LifeSupportGenerator": "life",
         "QuantumDrive": "quantum", "WeaponMining": "tools", "TractorBeam": "tools", "SalvageHead": "tools",
         "TowingBeam": "tools"}
MAX_DEPTH = 3
# the panel's, Companion's and the Razer's actions (bindings/razer.yaml) -> (pool, what it does)
ACTIONS = {f"pwr_{code}_{what}": (pool, what) for pool, code in (("weapons", "wpn"), ("engines", "eng"),
                                                                   ("shields", "shd"))
           for what in ("up", "down", "max", "min")}
ACTIONS["pwr_reset"] = ("", "reset")

DESCRIPTIONS = {
    "sc_pip_known": "0/1 · the ship's power is in power.json (python -m bridge.scdata): the pips below are filled",
    "sc_pwr_fit": "0/1 · the total and each system's least and most come from the parts you chose for this ship "
                  "on the fleet page (cache/power-fit.json), not from its factory loadout",
    "sc_pwr_total": "segments · what the power plant(s) make",
    "sc_pwr_used": "segments · estimated use of the systems that have power",
    **{f"sc_pip_{c}": f"segments · {s}: estimated, from the start and the pips the bridge moved"
       for s, c in CODES.items() if s in POOLS},
    **{f"sc_pip_{c}": f"segments · {s}: what it takes (it has no keys of its own)"
       for s, c in CODES.items() if s not in POOLS},
    **{f"sc_pip_{c}_max": f"segments · {s}: at most (0 = the ship has none)" for s, c in CODES.items()},
    **{f"sc_pip_{c}_min": f"segments · {s}: at least" for s, c in CODES.items() if s in POOLS},
}


# ---------------------------------------------------------------- from the game database
def _components(rec: dict) -> dict[str, int]:
    return {c["_ptr"]: c["_inst"] for c in rec.get("Components") or [] if isinstance(c, dict) and "_ptr" in c}


def _amount(delta: dict, key: str) -> float | None:
    """Power segments in a delta's consumption or generation (None: another resource)."""
    a = delta.get(key) or {}
    if not isinstance(a, dict) or a.get("resource") != "Power":
        return None
    unit = a.get("resourceAmountPerSecond") or {}
    value = unit.get("units", unit.get("standardResourceUnits", 0))
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return None


def item_power(resource: dict) -> tuple[float, float, float]:
    """(made, used, least share used) of an item in its Online state."""
    made = used = 0.0
    least = 0.0
    for state in resource.get("states") or []:
        if not isinstance(state, dict) or state.get("name") != "Online":
            continue
        for delta in state.get("deltas") or []:
            if not isinstance(delta, dict):
                continue
            g = _amount(delta, "generation")
            if g:
                made += g
            c = _amount(delta, "consumption")
            if c:
                used += c
                least = float(delta.get("minimumConsumptionFraction") or 0)
        break
    return made, used, least


class _Items:
    """Items by class name or reference: (type, (made, used, least), own loadout entries)."""

    def __init__(self, dc):
        self.dc = dc
        self.memo: dict[str, tuple | None] = {}

    def get(self, entry: dict):
        name = str(entry.get("entityClassName") or "")
        ref = entry.get("entityClassReference")
        key = name or str((ref or {}).get("_ref") if isinstance(ref, dict) else ref or "")
        if key and key not in self.memo:
            self.memo[key] = self._read(name, ref)
        return self.memo.get(key)

    def _read(self, name: str, ref):
        dc, si = self.dc, self.dc.struct_index
        rec = dc.find_name(f"EntityClassDefinition.{name}", depth=0) if name else dc.find(ref, depth=0)
        if rec is None:
            return None
        ptrs = _components(rec)
        kind = ""
        if "SAttachableComponentParams" in ptrs and "SAttachableComponentParams" in si:
            a = dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=3)
            kind = str((a.get("AttachDef") or {}).get("Type") or "")
        power = (0.0, 0.0, 0.0)
        if "ItemResourceComponentParams" in ptrs and "ItemResourceComponentParams" in si:
            power = item_power(dc.instance(si["ItemResourceComponentParams"], ptrs["ItemResourceComponentParams"],
                                           depth=7))
        own = []
        lo = si.get("SEntityComponentDefaultLoadoutParams")
        if lo is not None and "SEntityComponentDefaultLoadoutParams" in ptrs:
            d = dc.instance(lo, ptrs["SEntityComponentDefaultLoadoutParams"], depth=4 + 3 * MAX_DEPTH)
            own = list((d.get("loadout") or {}).get("entries") or [])
        return kind, power, own


def pools_of(dc, ptrs: dict[str, int], db=None) -> tuple[int, int]:
    """(weapons pool size, shield generators that share the shields pool; -1 = all) of a vehicle. db: the run's
    reader (bridge/gamedb.py), which keeps what it read for the next part."""
    from .gamedb import GameDB

    d = (db or GameDB(dc)).part(ptrs, "SItemPortContainerComponentParams", 4)
    if d is None:
        return 0, -1
    weapons, shields = 0, -1
    for pool in (d.get("resourceNetworkPowerPools") or {}).get("itemPools") or []:
        if not isinstance(pool, dict):
            continue
        if pool.get("itemType") == "WeaponGun":
            weapons = max(0, int(pool.get("poolSize", 0) or 0))
        elif pool.get("itemType") == "Shield":
            shields = int(pool.get("maxItemCount", -1) if pool.get("maxItemCount") is not None else -1)
    return weapons, shields


def segments(used: float, least: float) -> tuple[int, int]:
    """(least, most) pips of an item that uses this many segments and needs this share to start."""
    most = max(1, round(used))
    return min(most, math.ceil(least * most - 1e-6)), most


def vehicle_power(items: _Items, entries: list, weapons_pool: int, shield_count: int) -> dict | None:
    """{'total': segments made, system: [least, most] ...} of a loadout; None without a power plant."""
    total = 0.0
    got: dict[str, list[int]] = {}
    shields_seen = 0

    def walk(entries, depth):
        nonlocal total, shields_seen
        for e in entries or []:
            item = items.get(e) if isinstance(e, dict) else None
            if item is None:
                continue
            kind, (made, used, least), own = item
            what = KINDS.get(kind)
            if what == "plant":
                total += made
            elif what and used > 0:
                if what == "shields":
                    if 0 <= shield_count <= shields_seen:
                        continue                    # more generators than the pool powers
                    shields_seen += 1
                low, most = segments(used, least)
                pair = got.setdefault(what, [0, 0])
                pair[0] += low
                pair[1] += most
            if depth < MAX_DEPTH:
                nested = (e.get("loadout") or {}).get("entries") if isinstance(e.get("loadout"), dict) else None
                walk(nested or own, depth + 1)

    walk(entries, 0)
    if total <= 0:
        return None
    out: dict[str, Any] = {"total": int(round(total))}
    if weapons_pool > 0:
        out["weapons"] = [0, weapons_pool]
    for name in SYSTEMS:
        if name in got:
            out[name] = got[name]
    return out


def defaults(dc) -> dict:
    """Where the game starts the pools, from ItemResourceNetworkGlobal."""
    out = {"weapons": 0.5, "engines": 0.5, "shields": 0.5, "coolers": 0.5}
    for i in dc.records_of("ItemResourceNetworkGlobal"):
        d = dc.record(i, depth=3).get("defaultPowerDistributionParams") or {}
        for key, name in (("poolDefaultWeapons", "weapons"), ("poolDefaultEngines", "engines"),
                          ("poolDefaultShields", "shields"), ("powerDistCoolerMin", "coolers")):
            if isinstance(d.get(key), (int, float)):
                out[name] = round(float(d[key]), 3)
        break
    return out


def extract(dc, build: str = "") -> dict:
    """power.json: per vehicle its power plant's segments and per system [least, most]."""
    vc = dc.struct_index.get("VehicleComponentParams")
    found: dict[str, dict] = {}
    if vc is None:
        return {"version": VERSION, "build": build, "defaults": defaults(dc), "vehicles": found}
    items = _Items(dc)
    lo = dc.struct_index.get("SEntityComponentDefaultLoadoutParams")
    for i in dc.records_of("EntityClassDefinition"):
        rec = dc.record(i, depth=0)
        ptrs = _components(rec)
        if "VehicleComponentParams" not in ptrs or lo is None or "SEntityComponentDefaultLoadoutParams" not in ptrs:
            continue
        d = dc.instance(lo, ptrs["SEntityComponentDefaultLoadoutParams"], depth=4 + 3 * MAX_DEPTH)
        entries = list((d.get("loadout") or {}).get("entries") or [])
        weapons, shields = pools_of(dc, ptrs)
        power = vehicle_power(items, entries, weapons, shields)
        if power:
            found[rec["_record"].split(".", 1)[-1]] = power
    return {"version": VERSION, "build": build, "defaults": defaults(dc), "vehicles": dict(sorted(found.items()))}


def write(data: dict, out_dir: Path) -> Path:
    path = Path(out_dir) / FILE
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return path


# ---------------------------------------------------------------- while the bridge runs
def ship_key(entity: str) -> str:
    """A ship's number (its vehicle entity id in Game.log) as kept here: a hash, from which the number does not
    come back; the same ship gives the same key."""
    import hashlib

    return hashlib.sha256(f"sc-ship:{entity}".encode()).hexdigest()[:16]


def read_fit(path: Path) -> dict:
    """cache/power-fit.json: {"version": 1, "ships": {class: {"total": 21, "shields": [3, 4], …, "parts": {port:
    class}, "mfd_total": 21 or null, "saved": "…"}}}; an empty one when it is missing or of another version."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": FIT_VERSION, "ships": {}}
    if not isinstance(data, dict) or data.get("version") != FIT_VERSION or not isinstance(data.get("ships"), dict):
        return {"version": FIT_VERSION, "ships": {}}
    return data


def apply_fit(ship: dict, fit: dict) -> dict:
    """The ship's power (power.json) with your parts' numbers instead of the factory's: the total and the
    systems the fit has ([least, most]; [0, 0] = none fitted)."""
    out = dict(ship)
    total = fit.get("total")
    if isinstance(total, int) and not isinstance(total, bool) and total > 0:
        out["total"] = total
    for name in SYSTEMS:
        pair = fit.get(name)
        if (isinstance(pair, list) and len(pair) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in pair)
                and 0 <= pair[0] <= pair[1]):
            out[name] = [pair[0], pair[1]]
    out["fitted"] = True
    return out


class ShipPower:
    """power.json, read again when it changes; own start positions from power.yaml (own: that file); the parts
    you chose on the fleet page from cache/power-fit.json (fit: that file), which win over the factory's.

    power.yaml, per ship class (or the start of one, for all its variants), the pips as the game's
    power screen shows them right after you board:

        GAMA_Hyun: {weapons: 2, engines: 2, shields: 6}
    """

    def __init__(self, path: Path, own: Path | None = None, fit: Path | None = None, last: Path | None = None):
        self.path = Path(path)
        self.own_path = Path(own) if own else None
        self.fit_path = Path(fit) if fit else None
        self.last_path = Path(last) if last else None       # cache/power-last.json: the pips as you left a ship
        self._stamp = None
        self._data: dict | None = None
        self._lower: dict[str, str] = {}
        self._own_stamp = None
        self._own: dict[str, dict] = {}
        self._fit_stamp = None
        self._fit: dict[str, dict] = {}

    def _last(self) -> dict:
        try:
            data = json.loads(self.last_path.read_text(encoding="utf-8")) if self.last_path else {}
        except (OSError, ValueError):
            data = {}
        ok = isinstance(data, dict) and data.get("version") == LAST_VERSION and isinstance(data.get("ships"), dict)
        return data if ok else {"version": LAST_VERSION, "ships": {}}

    def remembered(self, key: str, ship_class: str) -> dict | None:
        """The pips as you left the ship with this key ({"levels": {…}, "saved": "…"}), when it is of this class."""
        got = self._last()["ships"].get(key) if key else None
        if not isinstance(got, dict) or str(got.get("class") or "").lower() != ship_class.lower() \
                or not isinstance(got.get("levels"), dict):
            return None
        return got

    def remember(self, key: str, ship_class: str, levels: dict[str, int]) -> None:
        """Keep the pips of the ship with this key (the newest LAST_KEEP ships)."""
        if not key or self.last_path is None:
            return
        import datetime as dt

        data = self._last()
        data["ships"].pop(key, None)
        data["ships"][key] = {"class": ship_class, "levels": dict(levels),
                              "saved": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
        while len(data["ships"]) > LAST_KEEP:
            data["ships"].pop(next(iter(data["ships"])))
        try:
            self.last_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.last_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(self.last_path)
        except OSError as err:
            log.info("%s: %s", self.last_path.name, err)

    def fit(self, ship_class: str) -> dict:
        """The parts you chose for exactly this class (cache/power-fit.json), or {}; read again when it changed."""
        if self.fit_path is None:
            return {}
        try:
            st = self.fit_path.stat()
            stamp = (st.st_size, st.st_mtime_ns)
        except OSError:
            self._fit_stamp, self._fit = None, {}
            return {}
        if stamp != self._fit_stamp:
            self._fit_stamp = stamp
            ships = read_fit(self.fit_path)["ships"]
            self._fit = {str(k).lower(): v for k, v in ships.items() if isinstance(v, dict)}
        return self._fit.get(ship_class.lower(), {})

    def own(self, ship_class: str) -> dict:
        """Your own start positions for this class (power.yaml), or {}."""
        if self.own_path is None:
            return {}
        try:
            st = self.own_path.stat()
            stamp = (st.st_size, st.st_mtime_ns)
        except OSError:
            self._own_stamp, self._own = None, {}
            return {}
        if stamp != self._own_stamp:
            self._own_stamp = stamp
            from . import config

            try:
                data = config.load_yaml(self.own_path) or {}
            except Exception as err:  # noqa: BLE001 - a broken file must not stop the bridge
                log.warning("%s: %s", self.own_path.name, err)
                data = {}
            self._own = {str(k).lower(): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
        cls = ship_class.lower()
        names = [k for k in self._own if cls == k or cls.startswith(k + "_")]
        return self._own[max(names, key=len)] if names else {}

    def _load(self) -> dict | None:
        try:
            st = self.path.stat()
        except OSError:
            self._stamp, self._data = None, None
            return None
        stamp = (st.st_size, st.st_mtime_ns)
        if stamp != self._stamp:
            self._stamp, self._data, self._lower = stamp, None, {}
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                log.info("%s: %s", self.path.name, err)
                return None
            if isinstance(data, dict) and data.get("version") == VERSION and isinstance(data.get("vehicles"), dict):
                self._data = data
                self._lower = {k.lower(): k for k in data["vehicles"]}
            else:
                log.info("%s: made by another version; run python -m bridge.scdata again", self.path.name)
        return self._data

    def find(self, ship_class: str) -> tuple[dict, dict] | None:
        """(the ship's power, the start defaults) for the class or the longest class it starts with."""
        data = self._load()
        if not data or not ship_class:
            return None
        cls = ship_class.lower()
        key = self._lower.get(cls)
        if key is None:
            starts = [k for k in self._lower if cls.startswith(k + "_")]
            key = self._lower[max(starts, key=len)] if starts else None
        if key is None:
            return None
        ship = data["vehicles"][key]
        fit = self.fit(ship_class)
        return (apply_fit(ship, fit) if fit else ship), data.get("defaults") or {}


ON_DEMAND = ("quantum",)              # only takes power in NAV; tools take theirs in every SCM mode
FIXED = ("life", "tools")             # never give a segment back to make the rest fit


def start_levels(ship: dict, start: dict, own: dict | None = None) -> dict[str, int]:
    """Where the game puts the pips when you board: the pools at their default share, the coolers at
    least at theirs, the rest full. Is that more than the power plant makes (in SCM: the quantum drive
    not counted), the system furthest above its least gives one back, until it fits.
    own: start positions you wrote down yourself (power.yaml), these win."""
    levels: dict[str, int] = {}
    for name in SYSTEMS:
        if name not in ship:
            continue
        least, most = ship[name]
        if name in POOLS:
            want = round(float(start.get(name, 0.5)) * most)
        elif name == "coolers":
            want = math.ceil(float(start.get("coolers", 0.5)) * most - 1e-6)
        else:
            want = most
        levels[name] = max(least, min(most, want))
    over = sum(v for k, v in levels.items() if k not in ON_DEMAND) - int(ship.get("total", 0))
    while over > 0:
        names = [k for k in levels if k not in ON_DEMAND and k not in FIXED]
        spare = [(levels[k] - ship[k][0]) / ship[k][1] for k in names]
        if not names or max(spare) <= 0:
            break
        levels[names[spare.index(max(spare))]] -= 1
        over -= 1
    for name, value in (own or {}).items():
        if name in levels and isinstance(value, int) and not isinstance(value, bool):
            levels[name] = max(0, min(ship[name][1], value))
    return levels


class Pips:
    """The estimate: per system its pips, from the start and the actions the bridge sent.

    The game keeps a ship's pips until it is claimed: so does this, by the ship's number from Game.log (the
    plugin gamelog: retrieved); a ship it does not know (claimed, new, after a wipe) starts at the base, where the
    game starts them. RESET goes to the base, as F8 does in the game."""

    def __init__(self, power: ShipPower | None):
        self.power = power
        self.ship_class = ""
        self.ship: dict | None = None
        self.start: dict[str, int] = {}          # the base (RESET)
        self.levels: dict[str, int] = {}
        self.ships: dict[str, str] = {}          # class (lower case) -> key of the ship last got from a terminal
        self.ship_key = ""                       # the key of the ship you sit in, '' when not known
        self.noted = 0                           # PW01, PW02: how many notes so far
        self.notes: tuple[dict, ...] = ()        # the last ones, for the plugin checks (its panel messages)

    def retrieved(self, ship_class: str, key: str) -> bool:
        """A ship got from a terminal (Game.log): the ship of that class from now on. True when it is known."""
        self.ships[ship_class.lower()] = key
        return bool(self.power and self.power.remembered(key, ship_class))

    def board(self, ship_class: str) -> None:
        """Another ship (or none): its start positions."""
        if ship_class == self.ship_class:
            return
        self.ship_class = ship_class
        found = self.power.find(ship_class) if self.power and ship_class else None
        self.ship = found[0] if found else None
        own = self.power.own(ship_class) if found else {}
        self.start = start_levels(found[0], found[1], own) if found else {}
        self.levels = dict(self.start)
        self.ship_key = self.ships.get(ship_class.lower(), "") if found else ""
        last = self.power.remembered(self.ship_key, ship_class) if self.ship_key else None
        if last:
            for name, value in last["levels"].items():
                if name in self.levels and isinstance(value, int) and not isinstance(value, bool):
                    # not raised to the least of the game files: the game itself can go below it (tools)
                    self.levels[name] = max(0, min(self.ship[name][1], value))
        if found:
            import datetime as dt

            try:
                when = dt.datetime.fromisoformat(str(last["saved"])).astimezone().strftime("%d-%m %H:%M") if last else ""
            except ValueError:
                when = "?"
            origin = (f"as you left this ship, {when}" if last
                      else "base: a ship the bridge does not know yet" if self.ship_key else "base")
            how = [w for w, on in (("your fit, cache/power-fit.json", self.ship.get("fitted")),
                                   ("your start, power.yaml", bool(own))) if on]
            log.info("PW02 OK - Power %s: %d segments, start %s (%s)", ship_class, self.ship.get("total", 0),
                     ", ".join(f"{k} {v}/{self.ship[k][1]}" for k, v in self.levels.items()),
                     "; ".join(how + [origin]))
            self._note("PW02", True, "left" if last else "new" if self.ship_key else "base",
                       name=ship_class, total=int(self.ship.get("total", 0)))

    def _note(self, code: str, ok: bool, what: str, **values: Any) -> None:
        """What the log just said, kept for the plugin checks. A new tuple each time: another thread may read it."""
        self.noted += 1
        self.notes = (*self.notes, {"n": self.noted, "code": code, "ok": ok, "what": what, **values})[-NOTES_KEEP:]

    def _log_press(self, action: str, before: dict[str, int], used: int, on: dict[str, bool | None]) -> None:
        """PW01: a pip key and what it did to the estimate (not what the game did: that is not sent)."""
        pool, what = ACTIONS[action]
        doing = f"{pool} {what}".strip()
        key = f"{CODES[pool].upper()} {what.upper()}" if pool else "RESET"
        if self.ship is None:
            log.warning("PW01 FAIL - power pips: %s: no ship with known power, no estimate", doing)
            self._note("PW01", False, "no_ship", pip=key)
            return
        total, now = int(self.ship.get("total", 0)), self.used(on)
        moved = ", ".join(f"{k} {v} -> {self.levels[k]}" for k, v in before.items() if self.levels[k] != v)
        use = {"used": now, "total": total}
        if moved or what == "reset":
            log.info("PW01 OK - power pips %s: %s (estimate): %s; in use %d -> %d of %d", self.ship_class, doing,
                     moved or "already at the base", used, now, total)
            if what == "reset":
                self._note("PW01", True, "reset", pip=key, **use)
            else:
                self._note("PW01", True, "moved", pip=key, before=before[pool], after=self.levels[pool], **use)
            return
        level = before.get(pool)
        if level is None:
            why, reason = "no_system", f"this ship has no {pool}"
        elif what in ("down", "min"):
            why, reason = "least", "already at its least"
        elif level >= self.ship[pool][1]:
            why, reason = "most", "already at its most"
        else:
            why, reason = "full", "no segment free"
        at = f"; {pool} {level} of {self.ship[pool][1]}" if level is not None else ""
        log.warning("PW01 FAIL - power pips %s: %s (estimate): nothing changed, %s%s, in use %d of %d", self.ship_class,
                    doing, reason, at, now, total)
        self._note("PW01", False, why, pip=key, **use)

    def used(self, on: dict[str, bool | None]) -> int:
        """Segments in use by the systems that have power (unknown counts as on)."""
        return sum(v for k, v in self.levels.items() if on.get(k) is not False)

    def press(self, action: str, on: dict[str, bool | None]) -> bool:
        """One of ACTIONS was sent; True when the estimate changed."""
        if action not in ACTIONS:
            return False
        if self.ship is None:
            self._log_press(action, {}, 0, on)
            return False
        pool, what = ACTIONS[action]
        before, used = dict(self.levels), self.used(on)
        if what == "reset":
            self.levels = dict(self.start)
        elif pool in self.levels:
            least, most = self.ship[pool]
            free = max(0, int(self.ship.get("total", 0)) - self.used(on))
            level = self.levels[pool]
            if what == "up" and level < most and free > 0:
                level += 1
            elif what == "down" and level > least:
                level -= 1
            elif what == "max":
                level = min(most, level + free)
            elif what == "min":
                level = least
            self.levels[pool] = level
        changed = self.levels != before
        if (changed or what == "reset") and self.ship_key and self.power:
            self.power.remember(self.ship_key, self.ship_class, self.levels)    # the game keeps it too
        self._log_press(action, before, used, on)
        return changed

    def values(self, on: dict[str, bool | None]) -> dict[str, Any]:
        """The sc_pip_* and sc_pwr_* variables."""
        v: dict[str, Any] = {"sc_pip_known": int(self.ship is not None)}
        ship = self.ship or {}
        v["sc_pwr_fit"] = 1 if ship.get("fitted") else 0
        v["sc_pwr_total"] = int(ship.get("total", 0)) if ship else ""
        v["sc_pwr_used"] = self.used(on) if ship else ""
        for name, code in CODES.items():
            have = name in ship
            v[f"sc_pip_{code}"] = self.levels.get(name, 0) if have else ("" if not ship else 0)
            v[f"sc_pip_{code}_max"] = ship[name][1] if have else 0
            if name in POOLS:
                v[f"sc_pip_{code}_min"] = ship[name][0] if have else 0
        return v
