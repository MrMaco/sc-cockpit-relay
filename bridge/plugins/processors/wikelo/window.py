"""The Wikelo page: the setup window's side of it (/wikelo, dash/wikelo.*).

    GET  /api/wikelo/state?channel=&opened=1   every Wikelo contract, your tracker, how much you hold of what
                                               they ask, the shopping list, and what the game's logs say
    POST /api/wikelo/track  {op: add|remove|clear, id, channel}

The setup window (bridge/setup.py) serves the page while this plugin is on and makes Window once per window,
also while the bridge is stopped. What it reads: wikelo.json (data.py; python -m bridge.scdata), Game.log and
the logs in logbackups/ (track.py: Wikelo's contracts only), and what you hold from the plugin that keeps it
(stock.lot: the inventory page) when that is on. What it writes: cache/wikelo-tracked.json, nothing else.
Log lines in logs/setup.log (docs/log-codes.md): WK01 the page opened, WK02 the tracker changed.
"""
from __future__ import annotations

import datetime as dt
import logging
import math
from pathlib import Path

from . import data, track
from .data import norm

log = logging.getLogger("bridge.wikelo")


def holding(items: dict, lots: list[dict]) -> dict[str, float]:
    """How much you hold of each thing Wikelo's contracts ask or give: {class: amount}. A lot counts for an item
    when its name or what it is (the inventory page's) is the item's name or class; a commodity by its name
    (res:Copper is Copper, in SCU)."""
    by: dict[str, str] = {}
    for cls, info in items.items():
        for k in (cls, (info or {}).get("name"), cls[4:] if cls.startswith("res:") else ""):
            if k and norm(k) not in by:
                by[norm(k)] = cls
    out: dict[str, float] = {}
    for r in lots or []:
        cls = by.get(norm(r.get("what"))) or by.get(norm(r.get("name")))
        if cls is None:
            continue
        try:
            amount = float(r.get("amount") or 0)
        except (TypeError, ValueError):
            continue
        if amount > 0:
            out[cls] = round(out.get(cls, 0.0) + amount, 4)
    return out


def per_run(contract: dict, cls: str) -> int:
    """How many of an item one run of a contract gives (its own results, not one of a group)."""
    return sum(int(g.get("amount") or 0) for g in contract.get("gives") or [] if g.get("cls") == cls)


def ways(game: dict, cls: str, short: float) -> list[dict]:
    """The ways to get an item from Wikelo's own contracts (a Wikelo Favor: Turn Things to Favor …): [{id, title,
    per: how many one run gives, runs: how many runs for what you still need (short), cost: [{name, unit, each,
    total}]}]; [] when none of his contracts gives it."""
    by_id = {c["id"]: c for c in game.get("contracts") or []}
    out = []
    for cid in ((game.get("items") or {}).get(cls) or {}).get("from") or []:
        src = by_id.get(cid)
        per = per_run(src, cls) if src else 0
        if per <= 0:
            continue
        runs = math.ceil(short / per) if short > 0 else 0
        out.append({"id": cid, "title": src["title"], "per": per, "runs": runs,
                    "cost": [{"name": a["name"], "unit": a.get("unit") or "", "each": a["min"],
                              "total": round(a["min"] * runs, 4)} for a in src.get("asks") or []]})
    return out


def own_sources(game: dict) -> list[str]:
    """The names of the items his contracts ask that another of his contracts gives (Polaris Bit, Wikelo Favor)."""
    asked = {a["cls"] for c in game.get("contracts") or [] for a in c.get("asks") or []}
    items = game.get("items") or {}
    return sorted((items[cls]["name"] for cls in asked if cls in items and ways(game, cls, 0)), key=norm)


def shopping(game: dict, tracked: list[str], have: dict[str, float]) -> list[dict]:
    """What the contracts you track ask together, against what you hold: [{cls, name, unit, need, have, short,
    for: [their titles], from: [titles of Wikelo contracts that give it], ways: what those cost for what you
    still need (ways())}], the ones still short first."""
    by_id = {c["id"]: c for c in game.get("contracts") or []}
    items = game.get("items") or {}
    rows: dict[str, dict] = {}
    for cid in tracked:
        c = by_id.get(cid)
        if c is None:
            continue
        for a in c.get("asks") or []:
            row = rows.setdefault(a["cls"], {"cls": a["cls"], "name": a["name"], "unit": a.get("unit") or "",
                                             "need": 0, "for": []})
            row["need"] = round(row["need"] + a["min"], 4)
            if c["title"] not in row["for"]:
                row["for"].append(c["title"])
    for cls, row in rows.items():
        row["have"] = have.get(cls, 0)
        row["short"] = round(max(0.0, row["need"] - row["have"]), 4)
        row["from"] = [by_id[i]["title"] for i in (items.get(cls) or {}).get("from") or [] if i in by_id]
        row["ways"] = ways(game, cls, row["short"])
    return sorted(rows.values(), key=lambda r: (r["short"] <= 0, norm(r["name"])))


class Window:
    def __init__(self, setup) -> None:
        self.setup = setup                    # bridge/setup.py Setup: channels, config, language
        self._data: tuple | None = None
        self._stores: dict[str, track.TrackStore] = {}

    # ------------------------------------------------------------ /api/wikelo/...
    def get(self, path: str, query: dict) -> dict:
        if path == "state":
            return self.state(query.get("channel"), opened=str(query.get("opened") or "") == "1")
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        if path == "track":
            return self.change(body)
        raise LookupError(path)

    # ------------------------------------------------------------ the files
    def channel(self, asked=None) -> str:
        """The channel asked for when the game has it, else the setup's."""
        cfg = self.setup.cfg()
        ch = str(asked or "").strip().upper()
        names = [c["name"] for c in self.setup.channels(cfg)]
        return ch if ch and ch in names else str(cfg.get("channel") or "LIVE").upper()

    def channel_dir(self, ch: str) -> Path | None:
        found = next((c for c in self.setup.channels(self.setup.cfg()) if c["name"] == ch), None)
        return found["dir"] if found else None

    def game_data(self, ch: str) -> dict | None:
        """wikelo.json of a channel, else LIVE's; read again when it changed."""
        f = data.file_for(self.setup.project, ch)
        try:
            key = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return None
        if self._data is None or self._data[0] != key:
            self._data = (key, data.load(f))
        return self._data[1]

    def store(self, ch: str) -> track.TrackStore:
        p = track.store_path(self.setup.project, ch)
        if str(p) not in self._stores:
            self._stores[str(p)] = track.TrackStore(p)
        return self._stores[str(p)]

    def lots(self, ch: str) -> tuple[str | None, list[dict]]:
        """What you hold, from the plugin that keeps it (stock), or (None, []) when that is off or missing."""
        from .... import plugins

        got = plugins.provided("stock.lot", self.setup, ch)
        return got if got else (None, [])

    # ------------------------------------------------------------ what the page asks
    def state(self, channel=None, opened: bool = False) -> dict:
        ch = self.channel(channel)
        game = self.game_data(ch)
        out = {"channel": ch, "language": self.setup.language(), "exists": game is not None}
        if game is None:
            if opened:
                log.warning("WK01 FAIL - Wikelo page opened (%s): no wikelo.json yet; read the game files in the "
                            "setup window", ch)
            return out
        contracts = game.get("contracts") or []
        store = self.store(ch)
        scan = store.scan(self.channel_dir(ch), {norm(c["title"]) for c in contracts}, game.get("made"))
        seen = store.seen()
        source, lots = self.lots(ch)
        have = holding(game.get("items") or {}, lots)
        ids = {c["id"] for c in contracts}
        tracked = [i for i in store.tracked() if i in ids]
        logs = {}
        for c in contracts:
            st = track.status(seen, c["title"])
            if st["state"]:
                logs[c["id"]] = st
        shop = shopping(game, tracked, have)
        made = game.get("made")
        out.update({
            "build": game.get("build") or "",
            "made": dt.datetime.fromtimestamp(made).strftime("%Y-%m-%d %H:%M") if made else None,
            "contracts": contracts, "items": game.get("items") or {}, "tracked": tracked,
            "gone": len(store.tracked()) - len(tracked), "have": have, "stock": source, "lots": len(lots),
            "list": shop, "logs": logs, "scan": scan, "max_tracked": track.MAX_TRACKED,
        })
        if opened:
            own = own_sources(game)
            log.info("WK01 OK - Wikelo page opened (%s): %d contracts, %d tracked, %d things still to get; Game.log: "
                     "%d of %d logs read now, %d Wikelo notes kept (%d new); inventory: %s; %d items his own "
                     "contracts give: %s", ch, len(contracts), len(tracked), sum(1 for r in shop if r["short"] > 0),
                     scan["read"], scan["logs"], len(seen), scan["new"], f"{len(lots)} lots" if source else "off",
                     len(own), ", ".join(own) or "none")
        return out

    def change(self, body: dict) -> dict:
        """Your tracker: add or remove a contract, or clear it; WK02 in logs/setup.log either way."""
        ch = self.channel(body.get("channel"))
        op = str(body.get("op") or "")
        if op not in ("add", "remove", "clear"):
            raise ValueError("add, remove or clear")
        store = self.store(ch)
        if op == "clear":
            n = store.clear()
            log.info("WK02 OK - tracker (%s): cleared, %d contracts off", ch, n)
            return {"changed": n > 0, **self.state(ch)}
        game = self.game_data(ch)
        cid = str(body.get("id") or "")[:64]
        c = next((x for x in (game or {}).get("contracts") or [] if x["id"] == cid), None)
        if c is None and op == "add":
            log.warning("WK02 FAIL - tracker (%s): no Wikelo contract %s in wikelo.json", ch, cid[:12] or "?")
            raise ValueError("That contract is not in the game data: read the game files again.")
        title = c["title"] if c else cid[:12]
        if op == "add" and cid not in store.tracked() and len(store.tracked()) >= track.MAX_TRACKED:
            log.warning("WK02 FAIL - tracker (%s): full (%d), %s not added", ch, track.MAX_TRACKED, title)
            raise ValueError(f"The tracker is full ({track.MAX_TRACKED}): remove one first.")
        changed = store.track(cid, op == "add")
        log.info("WK02 OK - tracker (%s): %s %s%s; %d tracked", ch, "added" if op == "add" else "removed", title,
                 "" if changed else " (it was already so)", len(store.tracked()))
        return {"changed": changed, **self.state(ch)}
