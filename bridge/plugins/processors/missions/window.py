"""The missions window: the setup window's side of its page (/missions, dash/missions.*).

The setup window (bridge/setup.py) serves the page while this plugin is on and passes /api/missions/... to
Window, which it makes once per window: also while the bridge is stopped. What it reads: missions.json
(data.py; python -m bridge.scdata), Game.log and the logs in logbackups/ (owned.py). What it writes:
cache/blueprints.json (cache/blueprints-PTU.json …), the blueprints the logs say you got and your ticks, and
cache/reputation.json, the reputation you set per faction (rep.py).
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import data, owned, rep


class Window:
    def __init__(self, setup) -> None:
        self.setup = setup                  # bridge/setup.py Setup: channels, config, language
        self._data: tuple | None = None
        self._stores: dict[str, owned.Store] = {}
        self._reps: dict[str, rep.RepStore] = {}

    # ------------------------------------------------------------ /api/missions/...
    def get(self, path: str, query: dict) -> dict:
        if path in ("", "owned"):
            return self.state(query.get("channel"), owned_only=path == "owned")
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        if path == "tick":
            return self.tick(body)
        if path == "rep":
            return self.set_rep(body)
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

    def reps(self, ch: str) -> rep.RepStore:
        p = rep.store_path(self.setup.project, ch)
        if str(p) not in self._reps:
            self._reps[str(p)] = rep.RepStore(p)
        return self._reps[str(p)]

    def reputation(self, ch: str, game: dict, store: owned.Store) -> dict:
        """Where you stand per faction (what you set and what completed contracts added) and, per contract,
        whether you can take it: {"set", "now", "status": {contract id: [state, standing, more]}, "logs": per
        faction you set nothing for what the completed contracts in your logs paid, "since": the oldest}."""
        mine = self.reps(ch).values()
        done = store.completed()
        r = rep.Reputation(game, mine, done)
        status = {}
        for c in game.get("contracts") or []:
            st = r.status(c)
            status[c["id"]] = [st["state"], st.get("need") or "", st.get("more")]
        # what all the contracts in your logs paid, from nothing: a start for a faction you set nothing for
        # (the reputation from before your oldest log is not in it)
        logs = rep.Reputation(game, {k: {"rep": 0, "t": ""} for k in game.get("reps") or {} if k not in mine}, done)
        return {"set": mine, "now": r.now, "status": status, "since": done[0][0] if done else "",
                "logs": {k: {"rep": v["rep"], "contracts": v["contracts"], "standing": v["standing"]}
                         for k, v in logs.now.items() if v["contracts"]}}

    def channel_dir(self, ch: str) -> Path | None:
        found = next((c for c in self.setup.channels(self.setup.cfg()) if c["name"] == ch), None)
        return found["dir"] if found else None

    # ------------------------------------------------------------ what the page asks
    def state(self, channel, owned_only: bool = False) -> dict:
        """Every contract with what it pays, every blueprint, and the ones you have (Game.log and the logs
        in logbackups/ read again when they changed)."""
        from .... import keybinds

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
                "unknown": store.unknown(game), "reps": game.get("reps") or {},
                "reputation": self.reputation(ch, game, store)}

    def set_rep(self, body: dict) -> dict:
        """Your reputation with one faction: rep (a number), standing (a name of its ladder) or null (forget)."""
        ch = self.setup.kb_channel(body.get("channel"))
        game = self.game_data(ch) or {}
        key = str(body.get("key") or "")
        info = (game.get("reps") or {}).get(key)
        if info is None:
            raise ValueError("That faction is not in the game data: read the game files again.")
        value = body.get("rep")
        if body.get("standing") is not None:
            value = next((start for name, start in info.get("ladder") or [] if name == body["standing"]), None)
            if value is None:
                raise ValueError(f"{info.get('faction')} has no standing '{body['standing']}'.")
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10_000_000):
            raise ValueError("rep must be a whole number from 0.")
        self.reps(ch).set(key, value)
        return {"reputation": self.reputation(ch, game, self.store(ch))}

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
