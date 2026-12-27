"""Plugin "fleet": your ships sorted into pledged, loaner and bought or earned in the game, so you can see
what a wipe would keep.

All of it is this plugin, and none of it runs while it is off:
  store.py    its files (cache/fleet.json from the page, cache/fleet-seen.json from the bridge) and matching
              a ship to the game's own vehicle names (global.ini)
  window.py   the fleet page, a page of the setup window (/fleet, dash/fleet.*; page_api): import a hangar
              export, answer what a ship you flew is, add and correct by hand, a ship's model with what is known
  loadouts.py the factory loadout of every vehicle (python -m bridge.scdata: game_data → cache/sc/loadouts.json)
  parts.py    every vehicle's component slots and the components that fit them (game_data → cache/sc/parts.json);
              the model window saves the parts you choose in cache/power-fit.json, for the power pips
  here        while the bridge runs: the vehicles you sit in (the telemetry's class name), the weapons the
              telemetry names in them (as last seen, once the same for STEADY_S) and how many vehicles the game
              lists for you (log.vehicles from the plugin gamelog), into cache/fleet-seen.json; the log line
              FL01 when your guns are not the factory's (docs/log-codes.md)

Pledged ships come from a hangar export you import on the fleet page, read by a source plugin that is on
(Plugin.imports: hangarxplor first). A ship you fly that is neither in your hangar nor answered yet is
asked once on the page: pledged, loaner, bought, earned, rented or someone else's. Nothing here reads your RSI account.
Off by default.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from ... import Plugin

log = logging.getLogger("bridge.fleet")
STEADY_S = 10.0          # the same weapons this long before they count (a single odd frame does not: the Pitbull)


class Fleet(Plugin):
    name = "fleet"
    title = "Fleet"
    about = ("Your ships sorted into pledged, loaner and bought or earned in the game, to see what a wipe keeps "
             "(the fleet page; pledges from a hangar export).")
    default = False
    wants = {"fleet.ship": 1, "log.vehicles": 1}     # an import plugin (hangarxplor); the vehicle count (gamelog)
    pages = {"fleet": "Fleet"}
    page_files = ("fleet.js", "fleet.css", "model.js")     # model.js: the panel's drawing, for a ship's model

    def __init__(self, host) -> None:
        super().__init__(host)
        from .... import config
        from . import store

        self.seen = store.SeenStore(store.seen_path(config.PROJECT_DIR))
        self.recording = not (host.replay or host.demo)
        self._ship = ""
        self._pending: tuple | None = None          # ((ship, weapons), since): the same for STEADY_S counts
        self._compared: dict[str, tuple] = {}        # per vehicle class: the weapons last compared in this run
        self._factory: tuple | None = None           # (path, mtime_ns, loadouts.json) as read last
        self._failed: set[str] = set()               # vehicle classes FL01 FAIL was logged for in this run

    def frame(self, frame: dict, now: float) -> None:
        """The weapons the telemetry names in the vehicle you sit in, as last seen (class names, no serials),
        once they stayed the same for STEADY_S. Not from a turret: there the telemetry names the turret's guns,
        not the ship's."""
        if not self.recording or not self._ship or self.host.engine.last.get("sc_in_turret"):
            self._pending = None
            return
        weapons = (frame.get("weapons") or {}).get("weapons") if isinstance(frame.get("weapons"), dict) else None
        if not isinstance(weapons, list) or not weapons:
            return
        from ....weapons import weapon_class
        from . import store

        names = [weapon_class(w.get("name")) for w in weapons if isinstance(w, dict) and w.get("name")]
        rows = store.count_weapons(names)
        if not rows:
            return
        key = (self._ship, tuple(tuple(r) for r in rows))
        if self._pending is None or self._pending[0] != key:
            self._pending = (key, now)
            return
        if now - self._pending[1] < STEADY_S:
            return
        try:
            self.seen.armed(self._ship, names, time.time())
        except OSError:
            pass
        if self._compared.get(self._ship.lower()) != key[1]:
            self._compared[self._ship.lower()] = key[1]
            self._compare(self._ship, rows)

    def _compare(self, ship: str, rows: list) -> None:
        """FL01: your guns against the factory's (cache/sc/loadouts.json), the first time in a run and when they
        change. Nothing when they are the factory fit; FAIL once per vehicle and run when there is nothing to
        compare with. Class names only."""
        from . import loadouts

        data = self._loadouts()
        vehicles = (data or {}).get("vehicles") or {}
        vehicle = vehicles.get(ship) or next((v for k, v in vehicles.items() if k.lower() == ship.lower()), None)
        guns = loadouts.factory_guns(vehicle)
        if guns is None:
            if ship.lower() not in self._failed:
                self._failed.add(ship.lower())
                why = ("the game files have no factory loadout for it" if data is not None
                       else "no factory loadout to compare with (Read the game files)")
                log.warning("FL01 FAIL - weapons noted for %s: %s", ship, why)
            return
        off = loadouts.not_factory(rows, guns)
        if off:
            seen = sum(n for _cls, n in rows)
            log.info("FL01 OK - weapons not the factory fit: %s, %d seen, %d not from the factory", ship, seen, off)

    def _loadouts(self) -> dict | None:
        """cache/sc/loadouts.json of the channel (else LIVE's), read again when it changed."""
        from .... import config
        from . import loadouts

        cfg = getattr(self.host, "cfg", None) or {}
        own = Path(config.PROJECT_DIR) / config.per_channel("cache/sc", cfg.get("channel")) / loadouts.FILE
        path = own if own.exists() else Path(config.PROJECT_DIR) / "cache" / "sc" / loadouts.FILE
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return None
        if self._factory is None or self._factory[:2] != (path, stamp):
            self._factory = (path, stamp, loadouts.load(path))
        return self._factory[2]

    def values(self, values: dict, once: bool) -> None:
        """The vehicle you sit in (sc_ship, the game's class name): seen once, and again an hour later."""
        if not self.recording or "sc_ship" not in values:
            return
        ship = str(values.get("sc_ship") or "").strip()
        if ship and ship != self._ship:
            try:
                self.seen.saw(ship, time.time())
            except OSError:
                pass
        self._ship = ship

    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        """How many vehicles the game lists for you (gamelog). Imports go through the fleet page instead."""
        if kind == "log.vehicles" and records and self.recording:
            r = records[-1]
            try:
                self.seen.listed(int(r.get("listed") or 0), int(r.get("total") or 0), float(r.get("time") or 0))
            except (OSError, TypeError, ValueError):
                pass

    def status(self) -> dict:
        return {"fleet": {"seen": len(self.seen.data["seen"]), "listed": self.seen.data["listed"].get("listed")}}

    @classmethod
    def game_data(cls, game) -> list[str]:
        """python -m bridge.scdata: the factory loadout of every vehicle in vehicles.json → loadouts.json; its
        component slots and the components that fit them → parts.json."""
        import json

        from ....scgeom import FILE as VEHICLES
        from . import loadouts, parts

        try:
            index = json.loads((game.out_dir / VEHICLES).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ["fleet: no vehicles.json yet, so no factory loadouts"]
        classes = list(index.get("vehicles") or {})
        data = loadouts.extract(game.dc, game.labels, classes, game.build, getattr(game, "db", None))
        notes = [f"factory loadouts of {len(data['vehicles'])} vehicles → {loadouts.write(data, game.out_dir)}"]
        fit = parts.extract(game.dc, game.labels, classes, game.build, getattr(game, "db", None))
        sized = sum(1 for v in fit["vehicles"].values() if any(s["sizes"] == "game" for s in v["slots"]))
        notes.append(f"component slots of {len(fit['vehicles'])} vehicles ({sized} with the slots' sizes in the game "
                     f"files, the rest by the factory part) and {len(fit['parts'])} components → "
                     f"{parts.write(fit, game.out_dir)}")
        return notes

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)


PLUGIN = Fleet
