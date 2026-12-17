"""The missions window: the setup window's side of its page (/missions, dash/missions.*).

The setup window (bridge/setup.py) serves the page while this plugin is on and passes /api/missions/... to
Window, which it makes once per window: also while the bridge is stopped. What it reads: missions.json
(data.py; python -m bridge.scdata), Game.log and the logs in logbackups/ (owned.py). What it writes:
cache/blueprints.json (cache/blueprints-PTU.json …), the blueprints the logs say you got and your ticks.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import data, owned


class Window:
    def __init__(self, setup) -> None:
        self.setup = setup                  # bridge/setup.py Setup: channels, config, language
        self._data: tuple | None = None
        self._stores: dict[str, owned.Store] = {}

    # ------------------------------------------------------------ /api/missions/...
    def get(self, path: str, query: dict) -> dict:
        if path in ("", "owned"):
            return self.state(query.get("channel"), owned_only=path == "owned")
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        if path == "tick":
            return self.tick(body)
        raise LookupError(path)

    # ------------------------------------------------------------ the files
    def game_data(self, ch: str) -> dict | None:
        """missions.json of a channel (python -m bridge.scdata), else LIVE's; read again when it changed."""
        f = data.file_for(self.setup.project, ch)
        try:
            key = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return None
        if self._data is None or self._data[0] != key:
            self._data = (key, data.load(f))
        return self._data[1]

    def store(self, ch: str) -> owned.Store:
        p = owned.store_path(self.setup.project, ch)
        if str(p) not in self._stores:
            self._stores[str(p)] = owned.Store(p)
        return self._stores[str(p)]

    def channel_dir(self, ch: str) -> Path | None:
        found = next((c for c in self.setup.channels(self.setup.cfg()) if c["name"] == ch), None)
        return found["dir"] if found else None

    # ------------------------------------------------------------ what the page asks
    def state(self, channel, owned_only: bool = False) -> dict:
        """Every contract with what it pays, every blueprint, and the ones you have (Game.log and the logs
        in logbackups/ read again when they changed)."""
        from ... import keybinds

        ch = self.setup.kb_channel(channel)
        store = self.store(ch)
        scan = store.scan(self.channel_dir(ch))
        game = self.game_data(ch)
        out = {"channel": ch, "scan": scan, "exists": game is not None}
        if game is None:
            return {**out, "channels": list(keybinds.channels(self.setup.cfg())), "language": self.setup.language()}
        out["owned"] = store.owned(game)
        if owned_only:
            return out
        made = game.get("made")
        return {**out, "channels": list(keybinds.channels(self.setup.cfg())), "language": self.setup.language(),
                "build": game.get("build") or "",
                "made": dt.datetime.fromtimestamp(made).strftime("%Y-%m-%d %H:%M") if made else None,
                "contracts": game.get("contracts") or [], "pools": game.get("pools") or {},
                "blueprints": game.get("blueprints") or {}, "ticks": dict(store.data["ticks"]),
                "unknown": store.unknown(game)}

    def tick(self, body: dict) -> dict:
        """Tick a blueprint yourself: have true (you have it), false (you do not), null (the logs decide)."""
        ch = self.setup.kb_channel(body.get("channel"))
        game = self.game_data(ch) or {}
        bp = str(body.get("blueprint") or "")
        if bp not in (game.get("blueprints") or {}):
            raise ValueError("That blueprint is not in the game data: read the game files again.")
        have = body.get("have")
        if have not in (True, False, None):
            raise ValueError("have must be true, false or null.")
        store = self.store(ch)
        store.tick(bp, have)
        return {"blueprint": bp, "owned": store.owned(game).get(bp)}
