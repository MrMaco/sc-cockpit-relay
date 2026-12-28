"""Plugin "wikelo": Wikelo's collection contracts, what each asks and gives, and a tracker with a shopping list.

All of it is this plugin, and none of it runs while it is off:
  data.py     python -m bridge.scdata asks it (game_data) for cache/sc/wikelo.json: every Wikelo contract, what
              it asks (items and commodities, how many), what it gives, the rank it needs, and per item the
              contracts that give it (a Wikelo Favor: Turn Things to Favor …)
  track.py    your tracker (cache/wikelo-tracked.json): the contracts you track, and what the game's logs say
              of Wikelo's contracts (accepted, completed …)
  window.py   the Wikelo page, a page of the setup window (/wikelo, dash/wikelo.*; page_api): look a contract
              or an item up, track contracts, and the shopping list against what you hold (stock.lot, the
              inventory page, when the plugin stock is on)
  here        while you play: a line in the bridge log when Game.log says you accepted, completed or lost one of
              Wikelo's contracts (log.mission from the plugin gamelog); for the inventory page what each of his
              contracts asks and gives (contract.effects: From your contracts)

It only reads the game files and the game's logs; the page is the one that writes, and only its own tracker.
Nothing leaves this PC.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from ... import GameData, Plugin

log = logging.getLogger("bridge.wikelo")


def data_file(cfg: dict) -> Path:
    from .... import config
    from .data import file_for

    return file_for(config.PROJECT_DIR, cfg.get("channel"))


class Wikelo(Plugin):
    name = "wikelo"
    title = "Wikelo collector"
    about = ("Wikelo's collection contracts from the game files: what each asks and gives and the rank it needs, a "
             "tracker and a shopping list against what you hold (the Wikelo page).")
    pages = {"wikelo": "Wikelo"}
    page_files = ("wikelo.js", "wikelo.css")
    wants = {"log.mission": 1}                   # contracts from Game.log (plugin gamelog): a line in the log
    provides = {"contract.effects": "what each of Wikelo's contracts asks and gives, from the game data (wikelo.json)"}

    def __init__(self, host) -> None:
        super().__init__(host)
        self._titles: tuple = (None, {})          # (wikelo.json and its time, {norm(title): (title, id)})

    def titles(self) -> dict:
        """{norm(title): (title, contract id)} of wikelo.json, read again when it changed."""
        from .data import load, norm

        path = data_file(self.host.cfg)
        try:
            key = (str(path), path.stat().st_mtime_ns)
        except OSError:
            return {}
        if self._titles[0] != key:
            game = load(path) or {}
            self._titles = (key, {norm(c["title"]): (c["title"], c["id"]) for c in game.get("contracts") or []})
        return self._titles[1]

    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        """A contract from Game.log: one of Wikelo's gets a line in the bridge log (WK02), whether it is on your
        tracker or not. The page reads the logs itself and shows it the next time it opens."""
        from .... import config
        from . import track
        from .data import norm

        if kind != "log.mission":
            return
        for r in records:
            state = track.STATES.get(str(r.get("kind") or ""))
            if not state:
                continue
            hit = self.titles().get(norm(r.get("text")))
            if hit is None:
                continue
            mine = hit[1] in track.TrackStore(track.store_path(config.PROJECT_DIR, self.host.cfg.get("channel"))).tracked()
            log.info("WK02 OK - Game.log: Wikelo contract %s %s%s", hit[0], state,
                     " (on your tracker)" if mine else "")

    def status(self) -> dict:
        path = data_file(self.host.cfg)
        return {"wikelo": {"state": "ready" if path.exists() else "no game data yet: python -m bridge.scdata"}}

    # ------------------------------------------------------------ also without a running bridge
    @classmethod
    def game_data(cls, game: GameData) -> list[str]:
        """python -m bridge.scdata: every Wikelo contract with what it asks and gives → wikelo.json."""
        from . import data

        found = data.extract(game.dc, game.labels, game.build, getattr(game, "db", None))
        return [f"{data.summary(found)} → {data.write(found, game.out_dir)}"]

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)

    @classmethod
    def provide(cls, kind: str, setup, channel: str | None = None) -> list[dict] | None:
        """contract.effects for another page (the inventory page: From your contracts): what each of Wikelo's
        contracts asks and gives, from wikelo.json of the channel (data.effects)."""
        if kind != "contract.effects":
            return None
        from . import data

        game = data.load(data.file_for(setup.project, channel or setup.cfg().get("channel")))
        return data.effects(game) if game is not None else None

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        path = data_file(cfg)
        if path.exists():
            report.ok(f"game data: {path} ({time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime))})")
        else:
            report.warn("no wikelo.json yet: python -m bridge.scdata (or Read the game files in the setup window)")


PLUGIN = Wikelo
