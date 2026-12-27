"""Plugin "gamelog": what Star Citizen's Game.log says, next to the telemetry.

Every two seconds it reads what the game added to Game.log (bridge/gamefiles.py, bridge/loadout.py):
- your gear: the panel's gear block (gear_* values), and the helmet on or off for everyone (the
  telemetry does not say);
- a respawn after going down, and HUD notifications: to the other plugins (the death recap);
- contracts you accept, complete or lose and blueprints you get (with the contract's title): to the other
  plugins as mission_note (plugin missions); only those notifications, so no other player's name passes;
- who you are (the login line): to the core, which keeps it in memory only (bridge/privacy.py);
- how many vehicles the game lists for you at login (log.vehicles: two numbers, no names; plugin fleet);
- the party: joined, members coming and going, the lead, invites, and how many party markers the game
  has loaded (log.party: a kind and a number, no names and no player ids; plugin party);
- the ship you get from a terminal (its class and its number, kept only as a hash): to the core's power pips,
  which start where you left that ship;
- while there is no telemetry: why (the game did not start its telemetry service, the game closed …),
  once per change in the log, and to the panel's link lamp (bridge_telemetry, bridge_build).

With --demo the gear comes from the demo; with --replay there is no Game.log. Off: none of this, and the
panel's gear block is on no screen.
"""
from __future__ import annotations

import logging
import time

from ... import Plugin

log = logging.getLogger("bridge.gamelog")

EVERY_S = 2.0
FIRST_S = 3.0


class GameLogPlugin(Plugin):
    name = "gamelog"
    title = "The game's log"
    about = ("Reads Star Citizen's Game.log: your gear and helmet for the panel, respawns and HUD notifications "
             "for the death recap, and why the telemetry does not come.")
    blocks = ("gear",)                   # the panel's gear block: only Game.log fills it
    offers = {"log.notification": 1, "log.mission": 1, "log.respawn": 1, "log.vehicles": 1,   # catalogue.py
              "log.party": 1, "log.gear": 1}

    def __init__(self, host) -> None:
        super().__init__(host)
        from .... import gamefiles
        from ....loadout import Loadout, load_names
        from ....main import game_texts

        from pathlib import Path

        from .... import config
        from .gear import FILE, Items, Ports, _File

        ini = game_texts(host.cfg)
        gear = Path(config.PROJECT_DIR) / config.per_channel("cache/sc", host.cfg.get("channel")) / FILE
        data = _File(gear)
        self.loadout = Loadout(names=lambda: load_names(ini), ports_of=Ports(gear, data), item_of=Items(gear, data))
        self.reader = None
        if not (host.replay or host.demo):
            path = gamefiles.game_log(host.cfg)
            if path is not None:
                self.reader = gamefiles.GameLog(path, self.loadout, self.on_notification,
                                                identity=lambda handle: host.tell_identity(handle, "Game.log"),
                                                notes=self.on_note, vehicles=self.on_vehicles,
                                                party=self.on_party, ships=self.on_ship,
                                                me=lambda: (host.identity() or {}).get("handle"))
        self._next = time.monotonic() + FIRST_S
        self._seen: tuple | None = None
        self._spawn_seen = 0.0
        self._gear_last: dict | None = None
        self._classes_last: dict | None = None
        self._helmet_seen: str | None = None
        self._demo_t: float | None = None

    def tick(self, now: float) -> None:
        if now < self._next:
            return
        self._next = now + EVERY_S
        try:
            if self.host.demo:
                self.check_gear()
            else:
                self.check_game_log()
        except Exception:  # never let a log file stop the bridge
            log.debug("Game.log could not be read", exc_info=True)

    def on_notification(self, when: float, title: str) -> None:
        """A HUD notification from Game.log: to the plugins that want it (the death recap)."""
        self.offer("log.notification", [{"time": when, "title": title}])

    def on_note(self, when: float, kind: str, text: str, mission: str) -> None:
        """A contract accepted, completed, failed or ended, or a blueprint received: to the plugins that want
        it (missions)."""
        self.offer("log.mission", [{"time": when, "kind": kind, "text": text, "mission": mission}])

    def on_vehicles(self, when: float, listed: int, total: int) -> None:
        """How many vehicles the game lists for you: to the plugins that want it (fleet)."""
        self.offer("log.vehicles", [{"time": when, "listed": listed, "total": total}])

    def on_ship(self, when: float, cls: str, entity: str) -> None:
        """A ship you got from a terminal: the power pips start where you left this ship (bridge/shippower.py).
        Its number only as a hash (ship_key), never in a log."""
        from ....shippower import ship_key

        with self.host.lock:
            known = self.host.engine.pips.retrieved(cls, ship_key(entity))
        log.info("Ship retrieved (Game.log): %s, %s", cls,
                 "the power pips as you left it" if known else "not known to the bridge yet: the power pips at the base")

    def on_party(self, when: float, kind: str, value: int) -> None:
        """The party (gamefiles.party_note's kinds, the markers, a new log): to the plugins that want it
        (party). A kind and a number only."""
        self.offer("log.party", [{"time": when, "kind": kind, "value": value}])

    def check_respawn(self) -> None:
        """A new loadout in Game.log after going down: you respawned."""
        t = self.loadout.spawn_t
        if not t or t == self._spawn_seen:
            return
        self._spawn_seen = t
        if time.time() - t > 120 and not self.host.demo:
            return
        with self.host.lock:
            where = str(self.host.engine.last.get("sc_location") or "")
        self.offer("log.respawn", [{"time": t, "location": where}])

    def check_gear(self) -> None:
        """The gear to the panel; a helmet that went on or off counts at once."""
        if self.host.demo:
            from ....demo import gear_lines

            source = self.host.source()
            if not hasattr(source, "loop_time"):
                return
            now = source.loop_time()
            for line in gear_lines(self._demo_t if self._demo_t is not None else -1.0, now):
                self.loadout.feed(line)
            self._demo_t = now
        self.check_respawn()
        dropped, self.loadout.dropped_note = self.loadout.dropped_note, None
        if dropped and not (self.host.replay or self.host.demo):
            what, parts = dropped
            if what == "core taken off":
                log.info("GL02 OK - gear: core taken off: %s with it (no line in Game.log)", ", ".join(parts))
            elif parts:
                said = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]
                log.info("GL02 OK - gear: %s: %s taken off (no line in Game.log)", what, said)
            else:
                log.info("GL02 OK - gear: %s: nothing else was on", what)
        note, self.loadout.pockets_note = self.loadout.pockets_note, None
        if note and not (self.host.replay or self.host.demo):
            port, why, dropped = note
            piece = {"Armor_Torso": "core", "Armor_Legs": "legs"}.get(port, port)
            log.info("GL01 OK - gear: %s %s: its pockets counted again from what the log names (%d dropped)",
                     piece, "taken off" if why == "off" else "put on", dropped)
        classes = self.loadout.classes() if self.loadout.items else {}
        if classes != self._classes_last:          # by class, for the plugins that want it (figure)
            self._classes_last = classes
            self.offer("log.gear", [{"slot": k, "class": c} for k, c in classes.items()])
        v = self.loadout.values()
        if v == self._gear_last:
            return
        self._gear_last = v
        state = v["gear_helmet_state"]
        if state != self._helmet_seen and state in ("on", "hand", "off"):
            if self._helmet_seen is not None or state == "on":
                log.info("Helmet: %s (Game.log)", {"on": "on your head", "hand": "in your hand", "off": "off"}[state])
            with self.host.lock:
                values = self.host.engine.helmet_from_log(state == "on")
            self.host.publish(values)
        self._helmet_seen = state
        self.host.to_panel(v)

    def check_game_log(self) -> None:
        """Gear from Game.log, and while there is no telemetry: does Game.log say why? Logged once per change."""
        from .... import gamefiles

        if self.reader is None:
            return
        st = self.reader.poll()
        self.check_gear()
        if self.host.engine.link_up:
            return
        seen = (st["state"], st["closed"], st["spawned"], st["build"])
        if seen == self._seen:
            return
        self._seen = seen
        msg = gamefiles.explain(st, self.host.cfg["channel"])
        if msg:
            (log.warning if st["state"] == "off" else log.info)(msg)
        self.host.to_panel({"bridge_telemetry": "closed" if st["closed"] else st["state"],
                            "bridge_build": st["build"] or ""})

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from .... import gamefiles

        path = gamefiles.game_log(cfg)
        if path is not None and path.exists():
            report.ok(f"reads {path}")
        else:
            report.warn("no Game.log of this channel yet (it comes with the first start of the game)")

    @classmethod
    def game_data(cls, game) -> list[str]:
        """python -m bridge.scdata: which cores carry a backpack, and what every pocket item is → gear.json
        (gear.py)."""
        from . import gear

        data = gear.index(game.dc, game.build, getattr(game, "db", None))
        packs = sum(1 for ports in data["ports"].values() if "backpack" in ports)
        return [f"{len(data['ports'])} cores ({packs} with a backpack) and {len(data['items'])} pocket items "
                f"→ {gear.write(data, game.out_dir)}"]


PLUGIN = GameLogPlugin
