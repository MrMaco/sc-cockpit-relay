"""Plugin "fleet": your ships sorted into pledged, loaner and bought or earned in the game, so you can see
what a wipe would keep.

All of it is this plugin, and none of it runs while it is off:
  store.py    its files (cache/fleet.json from the page, cache/fleet-seen.json from the bridge) and matching
              a ship to the game's own vehicle names (global.ini)
  window.py   the fleet page, a page of the setup window (/fleet, dash/fleet.*; page_api): import a hangar
              export, answer what a ship you flew is, add and correct by hand, a ship's model with what is known
  loadouts.py the factory loadout of every vehicle (python -m bridge.scdata: game_data → cache/sc/loadouts.json)
  here        while the bridge runs: the vehicles you sit in (the telemetry's class name), the weapons the
              telemetry names in them (as last seen) and how many vehicles the game lists for you (log.vehicles
              from the plugin gamelog), into cache/fleet-seen.json

Pledged ships come from a hangar export you import on the fleet page, read by a source plugin that is on
(Plugin.imports: hangarxplor first). A ship you fly that is neither in your hangar nor answered yet is
asked once on the page: pledged, loaner, bought, earned, rented or someone else's. Nothing here reads your RSI account.
Off by default.
"""
from __future__ import annotations

import time

from ... import Plugin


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

    def frame(self, frame: dict, now: float) -> None:
        """The weapons the telemetry names in the vehicle you sit in, as last seen (class names, no serials).
        Not from a turret: there the telemetry names the turret's guns, not the ship's."""
        if not self.recording or not self._ship or self.host.engine.last.get("sc_in_turret"):
            return
        weapons = (frame.get("weapons") or {}).get("weapons") if isinstance(frame.get("weapons"), dict) else None
        if not isinstance(weapons, list) or not weapons:
            return
        from ....weapons import weapon_class

        names = [weapon_class(w.get("name")) for w in weapons if isinstance(w, dict) and w.get("name")]
        if names:
            try:
                self.seen.armed(self._ship, names, time.time())
            except OSError:
                pass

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
        """python -m bridge.scdata: the factory loadout of every vehicle in vehicles.json → loadouts.json."""
        import json

        from ....scgeom import FILE as VEHICLES
        from . import loadouts

        try:
            index = json.loads((game.out_dir / VEHICLES).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ["fleet: no vehicles.json yet, so no factory loadouts"]
        data = loadouts.extract(game.dc, game.labels, list(index.get("vehicles") or {}), game.build)
        return [f"factory loadouts of {len(data['vehicles'])} vehicles → {loadouts.write(data, game.out_dir)}"]

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)


PLUGIN = Fleet
