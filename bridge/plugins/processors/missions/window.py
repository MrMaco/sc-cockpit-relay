"""The missions window: the setup window's side of its page (/missions, dash/missions.*).

The setup window (bridge/setup.py) serves the page while this plugin is on and passes /api/missions/... to
Window, which it makes once per window: also while the bridge is stopped. What it reads: missions.json
(data.py; python -m bridge.scdata), Game.log and the logs in logbackups/ (owned.py), and this game
session's contracts from Game.log (session: the tab "This session"); for the tab Items what your contracts gave
(items.py) and what you hold (stock.lot, the inventory page). What it writes:
cache/blueprints.json (cache/blueprints-PTU.json …), the blueprints the logs say you got and your ticks, and
cache/reputation.json, the reputation you set per faction (rep.py). Log lines in logs/setup.log
(docs/log-codes.md): MS01 the tab Items opened.
"""
from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

from . import data, items, owned, rep

log = logging.getLogger("bridge.missions")

ENDED = {"Contract Complete": "completed", "Contract Failed": "failed", "Contract Withdrawn": "withdrawn",
         "Contract Abandoned": "abandoned"}
MISSION_STATES = {"MISSION_STATE_COMPLETED": "completed", "MISSION_STATE_FAILED": "failed",
                  "MISSION_STATE_WITHDRAWN": "withdrawn", "MISSION_STATE_ABANDONED": "abandoned"}


def _seconds(stamp: str) -> int:
    return owned._seconds(stamp[:19]) if stamp else 0


class Window:
    def __init__(self, setup) -> None:
        self.setup = setup                  # bridge/setup.py Setup: channels, config, language
        self._data: tuple | None = None
        self._stores: dict[str, owned.Store] = {}
        self._reps: dict[str, rep.RepStore] = {}
        self._titles: tuple | None = None   # (the game data it is for, data.Titles)
        self._session: dict = {}            # Game.log path -> ((size, mtime), what it said)

    # ------------------------------------------------------------ /api/missions/...
    def get(self, path: str, query: dict) -> dict:
        if path in ("", "owned"):
            return self.state(query.get("channel"), owned_only=path == "owned")
        if path == "session":
            return self.session(query.get("channel"))
        if path == "items":
            return self.items(query.get("channel"))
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

    def items(self, channel) -> dict:
        """The tab Items: per item what your completed contracts gave (got: {name: {amount, times}}) and what is on
        your lots (held: {name: amount}; None while the plugin stock is off). MS01 in setup.log."""
        from ... import provided

        ch = self.setup.kb_channel(channel)
        game = self.game_data(ch)
        if game is None:
            log.warning("MS01 FAIL - items tab (%s): no missions.json; read the game files", ch)
            return {"channel": ch, "exists": False}
        store = self.store(ch)
        store.scan(self.channel_dir(ch))
        with store.lock:
            done = [tuple(x) for x in store.data["done"]]
        names, giving = items.rewards(game)
        titles = self.titles(game)
        got, n = items.got(game, done, titles) if titles else ({}, 0)
        stock = provided("stock.lot", self.setup, ch)
        held = items.held(names, stock[1]) if stock else None
        shown = ", ".join(f"+{v['amount']} {k}" for k, v in sorted(got.items(), key=lambda kv: -kv[1]["amount"])[:8])
        log.info("MS01 OK - items tab (%s): %d items from %d contracts; your logs: %d completed, %d gave %d of these "
                 "items%s; %s", ch, len(names), giving, len(done), n, len(got), f" ({shown})" if shown else "",
                 f"on your lots: {len(held)} of them" if held is not None else "inventory page off")
        return {"channel": ch, "exists": True, "got": got, "held": held, "completed": len(done),
                "since": done[0][0] if done else ""}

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
                "off_contracts": game.get("off_contracts") or [], "off_pools": game.get("off_pools") or {},
                "blueprints": game.get("blueprints") or {}, "ticks": dict(store.data["ticks"]),
                "unknown": store.unknown(game), "reps": game.get("reps") or {},
                "reputation": self.reputation(ch, game, store)}

    def session(self, channel) -> dict:
        """This game session's contracts, from the channel's Game.log (it starts again with every game start):
        {"log": whether there is one, "started", "contracts": [{"title", "accepted", "state" (open, completed,
        failed, withdrawn, abandoned), "ended", "ids": the contracts of the game data its title fits, "got":
        blueprints right after it was completed}], "blueprints": [[time, name]]}, the latest first. Only the
        notifications' own text is read (bridge/gamefiles.py): no handle, nothing of other players."""
        from .... import gamefiles

        ch = self.setup.kb_channel(channel)
        folder = self.channel_dir(ch)
        path = Path(folder) / "Game.log" if folder else None
        try:
            st = path.stat() if path else None
        except OSError:
            st = None
        if st is None:
            return {"channel": ch, "log": False, "contracts": [], "blueprints": []}
        game = self.game_data(ch) or {}
        key = (st.st_size, st.st_mtime_ns, id(game))
        known = self._session.get(str(path))
        if known and known[0] == key:
            return known[1]
        titles = self.titles(game)
        contracts: list[dict] = []
        got: list[list[str]] = []
        open_by: dict[str, dict] = {}
        every: dict[str, dict] = {}          # mission id -> its row, open or ended
        for stamp, kind, text, mission in gamefiles.contracts_in(path):
            if kind == "Contract Accepted":
                k = mission or text.lower()
                if k in open_by:                  # the same contract again (accepted once more): one row
                    continue
                c = {"title": text, "accepted": stamp, "state": "open", "ended": "", "got": [],
                     "ids": [game["contracts"][i]["id"] for i in titles.find(text)] if titles else []}
                contracts.append(c)
                open_by[k] = c
                if mission:
                    every[mission] = c
            elif kind == "Mission Ended":           # no notification of its own: only a mission of yours
                c = every.get(mission)
                if c is not None and c["state"] == "open":
                    open_by.pop(mission, None)
                    c["state"], c["ended"] = MISSION_STATES.get(text, "ended"), stamp
            elif kind in ENDED:
                k = mission if mission in open_by else next(
                    (k for k, c in open_by.items() if c["title"].lower() == text.lower()), None)
                c = open_by.pop(k, None) if k is not None else every.get(mission)
                if c is None:                     # just ended by its MissionEnded line, by title
                    c = next((x for x in reversed(contracts) if x["title"].lower() == text.lower() and x["ended"]
                              and 0 <= _seconds(stamp) - _seconds(x["ended"]) <= 120), None)
                if c is None:                     # accepted before this game session
                    c = {"title": text, "accepted": "", "state": "open", "got": [],
                         "ids": [game["contracts"][i]["id"] for i in titles.find(text)] if titles else []}
                    contracts.append(c)
                c["state"], c["ended"] = ENDED[kind], stamp
            elif kind == "Received Blueprint" and text:
                got.append([stamp, text])
                last = next((c for c in reversed(contracts) if c["state"] == "completed"), None)
                if last and 0 <= _seconds(stamp) - _seconds(last["ended"]) <= owned.FROM_S:
                    last["got"].append(text)
        out = {"channel": ch, "log": True, "started": gamefiles.log_started(path),
               "contracts": contracts[::-1], "blueprints": got[::-1]}
        self._session[str(path)] = (key, out)
        return out

    def titles(self, game: dict):
        """The game data's titles, to find a contract by the title Game.log gives it (data.Titles)."""
        if not game.get("contracts"):
            return None
        if self._titles is None or self._titles[0] is not game:
            self._titles = (game, data.Titles(game["contracts"]))
        return self._titles[1]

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
