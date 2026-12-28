"""Plugin "missions": what missions pay, above all blueprints, and which blueprints you have.

All of it is this plugin, and none of it runs while it is off:
  data.py     python -m bridge.scdata asks it (game_data) for cache/sc/missions.json: every contract with
              what it pays, every blueprint
  owned.py    the blueprints you have: Game.log, logbackups/ and your own ticks (cache/blueprints.json)
  window.py   the missions window, a page of the setup window (/missions, dash/missions.*; page_api)
  search.py   the panel's missions block: search blueprints or missions (GET /dash/missions)
  rep.py      your reputation: what you set in the window plus what completed contracts paid
  here        while you play: what the contract you took can still give you (the panel, Companion)

When you accept a contract, Game.log says so with its title ("Contract Accepted: Claim #15719: Origin 890
Jump Salvage Rights"; the plugin gamelog passes it on as mission_note). This plugin looks the title up in
the game data (cache/sc/missions.json, data.py: the same title, or the one with its ~mission(…)
parts filled in) and works out, against the blueprints you have (cache/blueprints.json, which the
missions window keeps, plus what this game session's log says you got), how many of the blueprints that
contract can give are not yours yet, and the chance that completing it gives you one of those. With 5.0
telemetry the contract you track in the mobiGlas comes first.

To the panel (the contract block) and Companion:
  sc_mission, sc_mission_giver                the contract, and who gives it
  sc_mission_known                            0/1: the game data has its title
  sc_mission_bp_new, sc_mission_bp_all        blueprints it can give that are not yours yet / in all
  sc_mission_bp_chance                        0-100: the chance that completing it gives you a new one
  sc_mission_bp_names                         the first of those new ones (+N for the rest)
  sc_missions_open, sc_missions_bp_new        your open contracts, and the new blueprints they can give
  sc_bp_last, sc_bp_owned, sc_bp_session      the last blueprint you got, how many you have, this session

It only reads: the missions window is the one that writes cache/blueprints.json. Logs that file does not
know yet are read once, in memory, when the bridge starts.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from ... import GameData, Plugin

log = logging.getLogger("bridge.missions")
EVERY_S = 1.0                    # look for changes this often (cheap: only after a note or a changed file)
FILE_EVERY_S = 10.0              # look whether missions.json or cache/blueprints.json changed
NAMES = 2                        # sc_mission_bp_names: this many names, then "+N"
ENDS = ("Contract Complete", "Contract Failed", "Contract Withdrawn", "Contract Abandoned")
VARIABLES = {
    "sc_mission": "text · the contract: the one you track (5.0), else the last one you accepted that is still open",
    "sc_mission_giver": "text · who gives it (the game data)",
    "sc_mission_known": "0/1 · the game data has its title (0: an event, a newer patch: run scdata again)",
    "sc_mission_bp_new": "number · blueprints it can give that are not yours yet",
    "sc_mission_bp_all": "number · blueprints it can give",
    "sc_mission_bp_chance": "0-100 · the chance that completing it gives you a blueprint that is not yours yet",
    "sc_mission_bp_names": "text · the first of those new blueprints (+N for the rest)",
    "sc_missions_open": "number · contracts you accepted that are still open (this game session)",
    "sc_missions_bp_new": "number · new blueprints your open contracts together can give",
    "sc_bp_last": "text · the last blueprint you got (this game session)",
    "sc_bp_owned": "number · blueprints you have (the missions window's list and this session's log)",
    "sc_bp_session": "number · blueprints you got this game session",
}
TEXTS = ("sc_mission", "sc_mission_giver", "sc_mission_bp_names", "sc_bp_last")


def data_file(cfg: dict) -> Path:
    from .... import config
    from .data import file_for

    return file_for(config.PROJECT_DIR, cfg.get("channel"))


def mtime(p: Path | None) -> float:
    try:
        return p.stat().st_mtime if p is not None else 0.0
    except OSError:
        return 0.0


SHARED = ("q", "show", "list", "kind", "system", "can", "page")


def share_text(q: dict) -> str:
    """A search as every panel gets it (sc_missions_search): its words and switches as a query string, the
    same for the same search, so the screen that typed it knows its own when it comes back."""
    from urllib.parse import urlencode

    words = " ".join(str(q.get("q") or "").split())[:80]
    return urlencode([(k, words if k == "q" else str(q.get(k) or "")) for k in SHARED
                      if (words if k == "q" else q.get(k))])


_EFFECTS: dict = {}           # contract.effects of the last missions.json read: {key: (path, mtime), records}


class Reward:
    """The game data and the blueprints you have, and what a contract gives against them."""

    def __init__(self, data: dict):
        from .data import Titles
        from .owned import norm

        self.data = data
        self.contracts = data.get("contracts") or []
        self.pools = data.get("pools") or {}
        self.blueprints = data.get("blueprints") or {}
        self.titles = Titles(self.contracts)
        self.by_name: dict[str, list[str]] = {}
        for rec, b in self.blueprints.items():
            self.by_name.setdefault(norm(b.get("name")), []).append(rec)

    def records(self, name: str) -> list[str]:
        from .owned import norm

        return self.by_name.get(norm(name), [])

    def find(self, title: str) -> list[int]:
        return self.titles.find(title) if title else []

    def giver(self, found: list[int]) -> str:
        givers = [self.contracts[i].get("faction") or "" for i in found]
        return max(set(givers), key=givers.count) if givers else ""

    def gives(self, found: list[int], owned: set[str]) -> dict:
        """What contracts that fit one title give: every blueprint, the new ones, and the best chance (0-1)
        that completing it gives a new one (the title can fit several contracts: then the best of them)."""
        every: list[str] = []
        best = 0.0
        for i in found:
            none = 1.0
            for b in self.contracts[i].get("blueprints") or []:
                entries = self.pools.get(b.get("pool"), [])
                total = sum(w for _, w in entries) or 1.0
                missing = sum(w for rec, w in entries if rec not in owned)
                none *= 1.0 - float(b.get("chance", 1.0)) * missing / total
                every += [rec for rec, _ in entries if rec not in every]
            best = max(best, 1.0 - none)
        new = [rec for rec in every if rec not in owned]
        return {"all": every, "new": new, "chance": best}

    def names(self, recs: list[str]) -> str:
        shown = [str((self.blueprints.get(r) or {}).get("name") or r) for r in recs[:NAMES]]
        rest = len(recs) - len(shown)
        return ", ".join(shown) + (f" +{rest}" if rest > 0 else "")


# what a screen can set on the search block (dashboard.yaml or the panel's edit mode); the first is the default
OPTIONS = {
    "show": ("blueprints", "missions"),                     # what it searches
    "list": ("missing", "all", "owned"),                    # not yours yet, all, yours
    "kind": ("any", "armor", "fps", "ship_weapon", "component", "mining", "other"),
    "system": ("any", "here", "stanton", "pyro", "nyx"),    # here: where you are (5.0)
    "can": ("any", "now"),                                  # now: only missions your reputation allows
    "rows": ("5", "3", "8", "12", "20"),                    # how many results
    "detail": ("short", "full"),                            # full: more missions per blueprint, the names
    "filters": ("shown", "hidden"),                         # the switches in the block (per device)
    "keyboard": ("auto", "on", "off"),                      # the keys on the screen for typing
}


class Missions(Plugin):
    name = "missions"
    title = "Missions and blueprints"
    about = ("What missions pay and which blueprints you have (the missions window), and what the contract you "
             "took can still give you (the panel's contract block, Companion).")
    variables = VARIABLES
    pages = {"missions": "Missions"}
    page_files = ("missions.js", "missions.css")
    # the panel's search block (dash/mod-missions.js), and its halves: only the search, only what it found
    blocks = ("missions", "missions_input", "missions_result")
    wants = {"log.mission": 1}                   # contracts and blueprints from Game.log (plugin gamelog)
    provides = {"blueprints.owned": "the blueprints you have (the logs, your ticks, the ones you start with)",
                "contract.effects": "what each contract gives you, from the game data (missions.json)"}
    dash_paths = ("missions",)                   # GET /dash/missions: search.py
    block_options = {"missions": OPTIONS,
        "missions_input": {k: v for k, v in OPTIONS.items() if k in ("show", "list", "kind", "system", "can",
                                                                       "filters", "keyboard")},
        "missions_result": {k: v for k, v in OPTIONS.items() if k in ("rows", "detail")}}

    def __init__(self, host) -> None:
        super().__init__(host)
        self.reward: Reward | None = None
        self.data_path: Path | None = None
        self.data_t = 0.0
        self.store = None                    # owned.py Store, read only
        self.store_t = -1.0
        self.loading = False
        self.open: dict[str, dict] = {}      # mission id (or title) -> {"title", "t"}, in the order you took them
        self.got: list[str] = []             # blueprint names this game session's log says you got
        self.last_bp = ""
        self.dirty = True
        self._next = 0.0
        self._next_files = 0.0
        self._sent: dict = {}
        self._index: tuple = (None, None)       # (the Reward it is for, search.Index)
        self.reps = None                        # rep.py RepStore, read only (the missions window writes it)
        self.reps_t = -1.0
        self.done: list = []                    # contracts completed this game session: [(time, title)]
        self._rep: tuple = (None, None)         # (what it was worked out from, rep.Reputation)
        self.state = "waiting for the game data"

    # ------------------------------------------------------------ what the log says (plugin gamelog)
    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        """Contracts and blueprints from Game.log (plugin gamelog)."""
        if kind == "log.mission":
            now = self.host.clock()
            for r in records:
                self.mission_note(float(r.get("time") or 0), str(r.get("kind") or ""), str(r.get("text") or ""),
                                  str(r.get("mission") or ""), now)

    def mission_note(self, when: float, kind: str, text: str, mission: str, now: float) -> None:
        if kind == "Log Start":                       # a new game start: what was open is not known any more
            self.open.clear()
            self.got.clear()
            self.done.clear()
        elif kind == "Contract Accepted" and text:
            key = mission or text.lower()
            self.open.pop(key, None)
            self.open[key] = {"title": text, "t": when}
        elif kind in ENDS or kind == "Mission Ended":
            if kind == "Contract Complete" and text:
                import datetime as dt

                stamp = dt.datetime.fromtimestamp(when or time.time(), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                self.done.append((stamp, text.strip()[:120]))
            key = mission if mission in self.open else next(
                (k for k, o in self.open.items() if o["title"].lower() == (text or "").lower()), None)
            if key is not None:
                self.open.pop(key, None)
        elif kind == "Received Blueprint" and text:
            if text not in self.got:
                self.got.append(text)
            self.last_bp = text
        else:
            return
        self.dirty = True

    # ------------------------------------------------------------ the files
    def _load(self) -> None:
        """missions.json and the blueprints you have; in a thread: reading the older logs can take seconds."""
        from .... import config, gamefiles
        from . import data as mdata, owned

        try:
            path = data_file(self.host.cfg)
            data = mdata.load(path) if path.exists() else None
            reward = Reward(data) if data else None
            store = owned.Store(owned.store_path(config.PROJECT_DIR, self.host.cfg.get("channel")))
            store_t = mtime(store.path)
            from . import rep as repmod

            reps = repmod.RepStore(repmod.store_path(config.PROJECT_DIR, self.host.cfg.get("channel")))
            self.reps, self.reps_t = reps, mtime(reps.path)
            game = gamefiles.game_log(self.host.cfg)
            if not (self.host.replay or self.host.demo) and game is not None:
                found = store.scan(game.parent, save=False)
                if found["read"]:
                    log.info("Missions: %d logs read for the blueprints you have (%d not in the missions window "
                             "yet)", found["read"], found["new"])
            self.reward, self.data_path, self.data_t = reward, path, mtime(path)
            self.store, self.store_t = store, store_t
            self.state = "ready" if reward else "no game data yet: python -m bridge.scdata"
        except Exception as err:  # noqa: BLE001  (a broken file must not stop the bridge)
            self.state = f"could not read the game data ({err})"
            log.warning("Missions: %s", self.state)
        finally:
            self.loading = False
            self.dirty = True

    def _check_files(self, now: float) -> None:
        if now < self._next_files or self.loading:
            return
        self._next_files = now + FILE_EVERY_S
        from .... import config
        from .owned import store_path

        from .rep import store_path as rep_path

        path = data_file(self.host.cfg)
        store = store_path(config.PROJECT_DIR, self.host.cfg.get("channel"))
        reps = rep_path(config.PROJECT_DIR, self.host.cfg.get("channel"))
        if (self.store is None or path != self.data_path or mtime(path) != self.data_t or mtime(store) != self.store_t
                or mtime(reps) != self.reps_t):
            self.loading = True
            threading.Thread(target=self._load, name="missions", daemon=True).start()

    # ------------------------------------------------------------ what goes out
    def owned(self) -> set[str]:
        r = self.reward
        if r is None:
            return set()
        own = set(self.store.owned(r.data)) if self.store is not None else set(r.data.get("defaults") or [])
        ticked_off = {rec for rec, have in ((self.store.data.get("ticks") if self.store else None) or {}).items()
                      if have is False}
        for name in self.got:
            own |= {rec for rec in r.records(name) if rec not in ticked_off}
        return own

    def current(self) -> str:
        """The contract the values are about: the one you track (5.0 telemetry), else the last one you took."""
        with self.host.lock:
            tracked = str(self.host.engine.last.get("sc_contract_title") or "").strip()
        if tracked:
            return tracked
        return next(reversed(self.open.values()))["title"] if self.open else ""

    def compute(self) -> dict:
        r = self.reward
        out = {k: "" if k in TEXTS else 0 for k in VARIABLES}
        out["sc_missions_open"] = len(self.open)
        out["sc_bp_last"] = self.last_bp
        out["sc_bp_session"] = len(self.got)
        title = self.current()
        out["sc_mission"] = title
        if r is None:
            return out
        own = self.owned()
        out["sc_bp_owned"] = len([b for b in own if b in r.blueprints])
        if title:
            found = r.find(title)
            g = r.gives(found, own)
            out.update(sc_mission_giver=r.giver(found), sc_mission_known=int(bool(found)), sc_mission_bp_all=len(g["all"]),
                       sc_mission_bp_new=len(g["new"]), sc_mission_bp_chance=int(round(g["chance"] * 100)),
                       sc_mission_bp_names=r.names(g["new"]))
        new: set[str] = set()
        for o in self.open.values():
            new |= set(r.gives(r.find(o["title"]), own)["new"])
        out["sc_missions_bp_new"] = len(new)
        return out

    def tick(self, now: float) -> None:
        self._check_files(now)
        if now < self._next:
            return
        self._next = now + EVERY_S
        with self.host.lock:
            tracked = str(self.host.engine.last.get("sc_contract_title") or "")
        if tracked != self._sent.get("_tracked"):
            self.dirty = True
        if not self.dirty:
            return
        self.dirty = False
        v = self.compute()
        changed = {k: x for k, x in v.items() if self._sent.get(k, object()) != x}
        self._sent.update(v, _tracked=tracked)
        if changed:
            self.host.publish(changed)

    def reputation(self):
        """rep.Reputation: what you set in the missions window plus the contracts completed since."""
        r = self.reward
        if r is None:
            return None
        from .rep import Reputation

        values = self.reps.values() if self.reps is not None else {}
        done = (self.store.completed() if self.store is not None else []) + list(self.done)
        key = (id(r), id(self.reps), self.reps_t, len(done), self.store_t)
        if self._rep[0] != key:
            self._rep = (key, Reputation(r.data, values, sorted(set(done)), r.titles))
        return self._rep[1]

    # ------------------------------------------------------------ the panel's search block
    def dash_get(self, name: str, query: str):
        """GET /dash/missions: search blueprints or missions (search.py), here and on the home-network panel."""
        from urllib.parse import parse_qs

        from . import search

        r = self.reward
        if r is None:
            return 200, {"ready": False, "state": self.state}
        if self._index[0] is not r:
            self._index = (r, search.Index(r))
        q = {k: v[-1] for k, v in parse_qs(query).items()}
        if q.get("bp"):                     # one blueprint: the crafting plugin's block "blueprint"
            return 200, search.blueprint(self._index[1], self.owned(), str(q["bp"])[:120], self.reputation())
        system = q.get("system", "any")
        if system == "here":
            with self.host.lock:
                where = str(self.host.engine.last.get("sc_location") or "").lower()
            system = next((s_ for s_ in search.SYSTEMS if s_ in where), "any")
        try:
            rows = int(q.get("rows") or 5)
        except ValueError:
            rows = 5
        try:
            page = max(0, int(q.get("page") or 0))
        except ValueError:
            page = 0
        shared = share_text(q) if q.get("share") == "1" else None
        if shared is not None:              # what you search goes to every panel (not to Companion)
            self.host.to_panel({"sc_missions_search": shared})
        out = search.search(self._index[1], self.owned(), q.get("q", "")[:80],
                            q.get("show") if q.get("show") in search.SHOWS else "blueprints",
                            q.get("list") if q.get("list") in search.LISTS else "missing",
                            q.get("kind", "any"), system, rows, self.reputation(), q.get("can", "any"), page)
        out["system"] = system
        if shared is not None:
            out["shared"] = shared
        return 200, out

    def status(self) -> dict:
        return {"missions": {"state": self.state, "open": len(self.open), "session": len(self.got),
                             "owned": self._sent.get("sc_bp_owned", 0)}}

    # ------------------------------------------------------------ also without a running bridge
    @classmethod
    def game_data(cls, game: GameData) -> list[str]:
        """python -m bridge.scdata: every contract with what it pays and every blueprint → missions.json."""
        from . import data

        found = data.extract(game.dc, game.labels, game.build, getattr(game, "db", None))
        return [f"{data.summary(found)} → {data.write(found, game.out_dir)}"]

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)

    @classmethod
    def provide(cls, kind: str, setup, channel: str | None = None) -> list[dict] | None:
        """blueprints.owned for another page (the crafting window: what you can make): from cache/blueprints.json
        as the bridge and the missions window keep it, against missions.json of the channel. contract.effects
        (the inventory page: From your contracts): what each contract gives, from missions.json (data.effects)."""
        if kind not in ("blueprints.owned", "contract.effects"):
            return None
        from . import data, owned

        ch = channel or setup.cfg().get("channel")
        f = data.file_for(setup.project, ch)
        if not f.exists():
            return None
        if kind == "contract.effects":
            try:
                key = (str(f), f.stat().st_mtime_ns)
            except OSError:
                return None
            if _EFFECTS.get("key") != key:
                game = data.load(f)
                if game is None:
                    return None
                _EFFECTS.update(key=key, records=data.effects(game))
            return [dict(r) for r in _EFFECTS["records"]]
        game = data.load(f)
        if game is None:
            return None
        mine = owned.Store(owned.store_path(setup.project, ch)).owned(game)
        return [{"blueprint": rec, "how": v.get("how", "")} for rec, v in sorted(mine.items())]

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        path = data_file(cfg)
        if path.exists():
            report.ok(f"game data: {path} ({time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime))})")
        else:
            report.warn("no missions.json yet: python -m bridge.scdata (or Read the game files in the setup window)")


PLUGIN = Missions
