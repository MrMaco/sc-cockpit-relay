"""The data kinds plugins hand each other, and the bus that brings them (docs/plugins.md: offers and wants).

A plugin says which kinds it offers (Plugin.offers) and which it wants (Plugin.wants), by the names below.
A source hands records on with self.offer(kind, records); every plugin that is on and wants that kind gets
them in on_data(kind, records, source). Plugins meet by these names only: two plugins link when they use
the same name from this list, never because two names look alike. A kind that is not listed here counts as
not there: it is not passed on.

What the bus holds to:
  fields     only the fields a kind lists get through; the rest is dropped before any plugin sees it
  order      when several plugins offer a kind, data_order: in config.yaml says which counts first; the
             first one with records counts, else the next (without data_order: the order of the plugins)
  classes    game:      what the game says about the game (logs, game data)
             personal:  about you; in memory, unless the plugin that wants it keeps it in its own cache;
                        to a link only when that link's share: names the kind
             others:    about other players; in memory only, never to a link (and no plugin may store it)
  versions   a want of another version than the offer does not link (it shows as missing)

    data_order:
      org.main: [rsi, scbridge]       # your public RSI page first, an SC Bridge Sync export after
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any, Iterable

log = logging.getLogger("bridge.plugins")

CLASSES = ("game", "personal", "others")


@dataclass(frozen=True)
class Kind:
    name: str
    version: int
    fields: tuple[str, ...]
    cls: str              # game, personal or others
    about: str


KINDS: dict[str, Kind] = {k.name: k for k in (
    Kind("log.notification", 1, ("time", "title"), "game",
         "a HUD notification in Game.log (time: the log's time, epoch seconds)"),
    Kind("log.mission", 1, ("time", "kind", "text", "mission"), "game",
         "a contract or a blueprint in Game.log: kind Contract Accepted, Complete, Failed, Withdrawn, "
         "Abandoned, Received Blueprint, Mission Ended or Log Start; text its title or name; mission the "
         "game's mission id or empty"),
    Kind("log.respawn", 1, ("time", "location"), "game",
         "a new loadout in Game.log after going down"),
    Kind("log.vehicles", 1, ("time", "listed", "total"), "game",
         "how many vehicles the game lists for you (Game.log at login: \"Retrieved 30 entitlements out of 30\"); "
         "no names"),
    Kind("log.party", 1, ("time", "kind", "value"), "game",
         "the party in Game.log: kind joined, created, left, member_joined, member_left, member_online, "
         "member_offline, leader (value 1: you lead now), launch, launch_ask, invite, invite_expired, declined, "
         "disbanded, kicked, markers (value: the party markers the game has loaded, yours included) or "
         "log_start; no names, no player ids"),
    Kind("log.gear", 1, ("slot", "class"), "game",
         "the gear you wear by slot from Game.log: slot helmet (on your head), core, arms, legs, undersuit or "
         "backpack; class the item's class name, empty when the slot is empty; no names"),
    Kind("org.main", 1, ("name", "sid", "rank"), "personal",
         "your main org and your rank in it"),
    Kind("fleet.ship", 1, ("name", "code", "kind", "custom", "pledge"), "personal",
         "a ship of yours: its name, the code it has (a game class name when the source knows one), kind "
         "(pledged, loaner, bought, earned, rented), the name you gave it, the pledge it came in"),
    Kind("blueprints.owned", 1, ("blueprint", "how"), "personal",
         "a blueprint you have: its record in the game data, and how the relay knows (log, tick, start)"),
    Kind("stock.lot", 1, ("id", "what", "kind", "name", "amount", "quality", "where"), "personal",
         "a lot of something you hold, as you filled it in: its id, the material or item, material or item, its "
         "name, how much (SCU or pieces), its quality and where it is"),
    Kind("contract.effects", 1, ("titles", "gives", "asks", "random"), "game",
         "what completing a contract does to what you hold, from the game data: titles (its title as Game.log "
         "writes it, ~mission(…) where the game fills a word in; more than one when it has more), gives and asks "
         "[{name, cls, amount, unit}] (what it gives you, what you hand in; unit scu for a commodity, else "
         "pieces), random (true: the game picks one of several bundles, so nobody can say which); no ships, no "
         "blueprints"),
    Kind("fleet.loaner", 1, ("ship", "loaners", "updated", "build"), "game",
         "a row of RSI's Loaner Ship Matrix: the ship you own as RSI writes it, the ships you fly for it, and "
         "the date and game version the list says it is from"),
)}


def clean(kind: Kind, records: Any) -> list[dict]:
    """The records with only the fields the kind lists (a record that is no mapping is left out)."""
    if isinstance(records, dict):
        records = [records]
    out = []
    for r in records or ():
        if isinstance(r, dict):
            out.append({f: r[f] for f in kind.fields if f in r})
    return out


def shared(cfg: dict, plugin: str) -> set[str]:
    """The data kinds a link's share: names (plugins: {<name>: {share: [...]}} or <name>: {share: ...})."""
    for part in ((cfg.get("plugins") or {}).get(plugin), cfg.get(plugin)):
        if isinstance(part, dict) and isinstance(part.get("share"), (list, tuple)):
            return {str(s) for s in part["share"]}
    return set()


class Bus:
    """Brings the records a plugin offers to the plugins that want them (made before the plugins, so a
    plugin may offer from its __init__; attach() gives it the plugins once they are made)."""

    def __init__(self, cfg: dict, kinds: dict[str, Kind] | None = None) -> None:
        self.cfg = cfg
        self.kinds = KINDS if kinds is None else kinds
        self.plugins: list = []
        self.by_name: dict[str, Any] = {}
        self.latest: dict[str, dict[str, list[dict]]] = {}      # kind -> plugin -> its last records
        self.chosen: dict[str, str] = {}                        # kind -> the plugin whose records count now
        self._lock = threading.Lock()
        self._said: set = set()

    def attach(self, plugins: Iterable) -> None:
        self.plugins = list(plugins)
        self.by_name = {p.name: p for p in self.plugins}
        for kind in list(self.latest):                  # what was offered while the plugins were made
            with self._lock:
                source, got = self._pick(kind)
                if source:
                    self.chosen[kind] = source
            if source and kind in self.kinds:
                self._deliver(self.kinds[kind], got, source)

    # ------------------------------------------------------------ who offers, who wants
    def order(self, kind: str) -> list[str]:
        """The plugins that are on and offer this kind, in the order that counts."""
        mine = [p.name for p in self.plugins if self._offers(p, kind)]
        wanted = (self.cfg.get("data_order") or {}).get(kind) or []
        first = [n for n in wanted if n in mine]
        return first + [n for n in mine if n not in first]

    def _offers(self, plugin, kind: str) -> bool:
        k = self.kinds.get(kind)
        return k is not None and (getattr(plugin, "offers", None) or {}).get(kind) == k.version

    def _may_get(self, plugin, kind: Kind) -> bool:
        if (getattr(plugin, "wants", None) or {}).get(kind.name) != kind.version:
            return False
        if getattr(plugin, "kind", "") == "link":
            return kind.cls != "others" and kind.name in shared(self.cfg, plugin.name)
        return True

    # ------------------------------------------------------------ the records
    def offer(self, source: str, kind: str, records: Any) -> None:
        k = self.kinds.get(kind)
        plugin = self.by_name.get(source)
        if k is None or (plugin is not None and not self._offers(plugin, kind)):
            if (source, kind) not in self._said:
                self._said.add((source, kind))
                log.warning("Plugin %s offers %s, which %s; it goes nowhere", source, kind,
                            "is not in the catalogue" if k is None else "it does not declare (offers)")
            return
        rows = clean(k, records)
        with self._lock:
            self.latest.setdefault(kind, {})[source] = rows
            before = self.chosen.get(kind)
            now, got = self._pick(kind)
            if now:
                self.chosen[kind] = now
            else:
                self.chosen.pop(kind, None)
        if now == source or before == source:    # what counts changed: the new records, or the next source's
            self._deliver(k, got, now or source)

    def _pick(self, kind: str) -> tuple[str, list[dict]]:
        have = self.latest.get(kind) or {}
        for name in self.order(kind) or list(have):
            if have.get(name):
                return name, have[name]
        return "", []

    def _deliver(self, kind: Kind, records: list[dict], source: str) -> None:
        from . import call

        takers = [p for p in self.plugins if p.name != source and self._may_get(p, kind)]
        call(takers, "on_data", kind.name, [dict(r) for r in records], source)

    def ask(self, kind: str) -> list[dict]:
        """The records of a kind that count now (the first source in the order that has any)."""
        with self._lock:
            return [dict(r) for r in self._pick(kind)[1]]

    def source_of(self, kind: str) -> str:
        with self._lock:
            return self.chosen.get(kind, "")

    def sources(self) -> dict[str, str]:
        """Per data kind that has records: the plugin whose records count now (GET /status: data)."""
        with self._lock:
            return dict(sorted(self.chosen.items()))


def links(classes: dict[str, type], cfg: dict, on) -> dict[str, dict]:
    """Per data kind: who offers it, who wants it, and which wants nobody that is on can answer (for the
    setup window and --check). classes: every plugin by name; on(cfg, cls): is it on."""
    out: dict[str, dict] = {}
    for name, cls in classes.items():
        for kind, version in (getattr(cls, "offers", None) or {}).items():
            out.setdefault(kind, {"offered": [], "wanted": []})["offered"].append(
                {"plugin": name, "on": on(cfg, cls), "version": version})
        for kind, version in (getattr(cls, "wants", None) or {}).items():
            out.setdefault(kind, {"offered": [], "wanted": []})["wanted"].append(
                {"plugin": name, "on": on(cfg, cls), "version": version})
    for kind, row in out.items():
        k = KINDS.get(kind)
        row["listed"] = k is not None
        row["class"] = k.cls if k else ""
        row["version"] = k.version if k else 0
    return out


def missing(classes: dict[str, type], cfg: dict, on) -> list[dict]:
    """The wants of plugins that are on that no plugin that is on offers: {plugin, kind, could}, where
    could are the plugins that offer it but are off (switch one on) or [] (nothing offers it)."""
    out = []
    for kind, row in sorted(links(classes, cfg, on).items()):
        k = KINDS.get(kind)
        good = [o for o in row["offered"] if k and o["version"] == k.version]
        if any(o["on"] for o in good):
            continue
        for w in row["wanted"]:
            if w["on"]:
                out.append({"plugin": w["plugin"], "kind": kind, "could": [o["plugin"] for o in good]})
    return out
