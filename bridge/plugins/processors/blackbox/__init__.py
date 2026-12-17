"""Plugin "blackbox": the black box, the death recap and collisions.

- The black box (blackbox.py) keeps the last minute of telemetry and saves it to logs/blackbox/ after a
  collision, when you go down or die, or when you ask (the setup window, POST /blackbox).
- The death recap (recap.py): when you go down or die, the panel gets bridge_recap with the most likely
  cause, the last moments and what came after (revived, respawned); logs/deaths.jsonl keeps them.
- Collisions (collision.py): a bump, a collision or a crash in a vehicle goes to the log, the panel
  (bridge_collision) and the recap.

The panel's recap card and hit detection (sc_hit) stay in the core: the card shows what comes. With
--replay or --demo nothing is written to logs/, but the recap and the collisions still work. Off: none
of this happens.
"""
from __future__ import annotations

import logging
import time

from ... import Plugin

log = logging.getLogger("bridge.blackbox")


class BlackBoxPlugin(Plugin):
    name = "blackbox"
    title = "Black box and recap"
    about = ("Keeps the last minute of telemetry (saved after a collision, a death or when you ask), shows the "
             "death recap on the panel and warns of collisions.")
    wants = {"log.notification": 1, "log.respawn": 1}     # from Game.log (plugin gamelog), for the recap

    def __init__(self, host) -> None:
        super().__init__(host)
        from .... import config
        from .blackbox import BlackBox
        from .collision import CollisionDetector
        from .recap import DeathWatch

        live = not (host.replay or host.demo)
        self.box = BlackBox(config.resolve("logs/blackbox")) if live else None
        self.collisions = CollisionDetector()
        self.deaths = DeathWatch(config.resolve("logs/deaths.jsonl") if live else None)

    def frame(self, frame: dict, now: float) -> None:
        if self.box is not None:
            self.box.add(now, frame)
        self._collision(frame, now)
        recap = self.deaths.feed(now, self.host.engine.last, frame)
        if recap:
            self.host.to_panel({"bridge_recap": dict(recap)}, once=True)
            if self.box is not None:
                self.box.mark(now, "died" if recap["kind"] == "dead" else "down")

    def _collision(self, frame: dict, now: float) -> None:
        """A collision in a vehicle: to the log, the panel and the death recap; the black box keeps it."""
        from .collision import describe, message

        ev = self.collisions.feed(frame, now)
        if not ev:
            return
        if ev["kind"] == "candidate":
            log.info("Possibly a collision (kept in the black box for tuning): %s",
                     ", ".join(f"{k} {v}" for k, v in ev.items() if k != "kind"))
            if self.box is not None:
                self.box.mark(now, "maybe-collision")
            return
        text = describe(ev)
        log.warning("%s", text)
        self.deaths.note(now, message(ev), "caution" if ev["kind"] == "bump" else "warning")
        self.host.to_panel({"bridge_collision": {**ev, "text": text, "m": message(ev),
                                                 "at": int(time.time() * 1000)}}, once=True)
        if self.box is not None:
            self.box.mark(now, ev["kind"])

    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        """A HUD notification or a respawn from Game.log (plugin gamelog): the death recap."""
        now = self.host.clock()
        for r in records:
            if kind == "log.notification":
                self.notification(float(r.get("time") or 0), str(r.get("title") or ""), now)
            elif kind == "log.respawn":
                self.respawned(now, str(r.get("location") or ""))

    def notification(self, when: float, title: str, now: float) -> None:
        """A HUD notification from Game.log; only recent ones count (not the old ones read at start)."""
        if time.time() - when > 30:
            return
        with self.host.lock:
            recap = self.deaths.notice(now, title)
        if recap:
            self.host.to_panel({"bridge_recap": dict(recap)}, once=True)

    def respawned(self, now: float, location: str) -> None:
        with self.host.lock:
            recap = self.deaths.respawned(now, location)
        if recap:
            self.host.to_panel({"bridge_recap": dict(recap)}, once=True)

    def post(self, path: str, request) -> bool:
        """POST /blackbox: save the last minute now."""
        if path != "/blackbox":
            return False
        if self.box is None:
            request.reply(404, "no black box (demo or replay)")
            return True
        saved = self.box.save_now("manual")
        request.reply(200, {"saved": saved.name if saved else None})
        return True

    def stop(self) -> None:
        if self.box is not None:
            self.box.flush()

    def status(self) -> dict:
        return {"blackbox": {"recording": self.box is not None}}

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from .... import config

        folder = config.resolve("logs/blackbox")
        saved = sorted(folder.glob("*.jsonl.gz")) if folder.is_dir() else []
        report.ok(f"saves to {folder}" + (f" ({len(saved)} saved, the newest {saved[-1].name})" if saved else ""))


PLUGIN = BlackBoxPlugin
