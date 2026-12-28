"""The crafting window: the setup window's side of its page (/crafting, dash/crafting.*).

The setup window (bridge/setup.py) serves the page while this plugin is on and passes /api/crafting/... to
Window, made once per window: also while the bridge is stopped. What it reads: crafting.json (data.py;
python -m bridge.scdata). What it writes: cache/crafting-list.json (cache/crafting-list-PTU.json …), your
shopping list, your qualities and your ticks (shop.py), and cache/crafting-shared.json, the lists others
gave you (share.py). Share only makes a code: the window sends nothing anywhere. Clear copies your list to
backups/crafting/ first.

Log lines in logs/setup.log (docs/log-codes.md), OK and FAIL: CR01 your shopping list, CR02 What matters, CR03
a share code made and the lists from others. Never a share code, nor the name of a list (yours or someone
else's: it can hold a handle); of a list from someone only counts and the game's names of what was found.
"""
from __future__ import annotations

import datetime as dt
import logging
import shutil
import time
from pathlib import Path

from . import data, share, shop

log = logging.getLogger("bridge.crafting")
BACKUPS = "backups/crafting"


def uses(b: dict) -> list[list]:
    """What one recipe takes, per material or item: [["m", "Copper", 0.3, 500], ["i", "salvage_part_01", 2, 0]]
    (kind, id, SCU or pieces over all its slots, the highest minimum quality), for searching on a material."""
    out: dict[tuple, list] = {}
    for s in b.get("slots") or []:
        k = ("m", s["material"]) if s.get("material") else ("i", s.get("item") or "")
        if not k[1]:
            continue
        row = out.setdefault(k, [k[0], k[1], 0.0, 0])
        row[2] = round(row[2] + (float(s.get("scu") or 0) if k[0] == "m" else float(s.get("count") or 1)), 4)
        row[3] = max(row[3], int(s.get("min") or 0))
    return list(out.values())


def _is_tick(v) -> bool:
    """true, false or null; not 1 or 0 (which equal True and False in Python)."""
    return v is True or v is False or v is None


def _tick_text(value, start: str) -> str:
    return "on" if value is True else "off" if value is False else start


def _q_text(q, empty: str) -> str:
    return empty if q is None else str(q)


def _counts(lst: dict) -> str:
    """How many items and lines to find a list has (yours worked out, or one from someone)."""
    items = sum(int(it.get("count") or 1) for it in lst.get("items") or [])
    lines = sum(len(n.get("by") or []) for n in lst.get("need") or [])
    return f"{items} item{'s' if items != 1 else ''}, {lines} line{'s' if lines != 1 else ''} to find"


class Window:
    def __init__(self, setup) -> None:
        self.setup = setup                  # bridge/setup.py Setup: channels, config, language
        self._data: tuple | None = None
        self._stores: dict[str, shop.ListStore] = {}
        self._shared: share.SharedStore | None = None

    # ------------------------------------------------------------ /api/crafting/...
    def get(self, path: str, query: dict) -> dict:
        if path == "":
            return self.state(query.get("channel"))
        if path == "recipe":
            return self.recipe(query.get("channel"), str(query.get("bp") or ""))
        if path == "make":
            return self.make(query.get("channel"), str(query.get("all") or "") == "1")
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        if path == "list":
            return self.change_list(body)
        if path == "settings":
            return self.change_settings(body)
        if path == "share":
            return self.make_share(body)
        if path == "shared":
            return self.change_shared(body)
        raise LookupError(path)

    # ------------------------------------------------------------ the files
    def game_data(self, ch: str) -> dict | None:
        """crafting.json of a channel (python -m bridge.scdata), else LIVE's; read again when it changed."""
        f = data.file_for(self.setup.project, ch)
        try:
            key = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return None
        if self._data is None or self._data[0] != key:
            self._data = (key, data.load(f))
        return self._data[1]

    def store(self, ch: str) -> shop.ListStore:
        p = shop.store_path(self.setup.project, ch)
        if str(p) not in self._stores:
            self._stores[str(p)] = shop.ListStore(p)
        return self._stores[str(p)]

    def shared(self) -> share.SharedStore:
        if self._shared is None:
            self._shared = share.SharedStore(share.store_path(self.setup.project))
        return self._shared

    # ------------------------------------------------------------ what the page asks
    def settings(self, game: dict, mine: dict) -> dict:
        """Your general quality and per kind of item its own quality (None: the general one) and its stats, with
        whether each is ticked (and how it started)."""
        stats = game.get("stats") or {}
        kinds, own = {}, mine.get("qualities") or {}
        for kind, ids in (game.get("kinds") or {}).items():
            on = shop.ticked(kind, mine)
            start = set(shop.TICKED.get(kind, ()))
            kinds[kind] = {"quality": own.get(kind),
                           "stats": [{"stat": s, "name": (stats.get(s) or {}).get("name") or s, "on": s in on,
                                      "start": s in start} for s in ids]}
        return {"quality": mine.get("quality", shop.DEFAULT_QUALITY), "kinds": kinds}

    def state(self, channel) -> dict:
        """Every recipe (name, kind, size), your shopping list worked out, and your settings."""
        from .... import keybinds

        ch = self.setup.kb_channel(channel)
        game = self.game_data(ch)
        out = {"channel": ch, "channels": list(keybinds.channels(self.setup.cfg())),
               "language": self.setup.language(), "exists": game is not None, "shared": self.shared().lists()}
        if game is None:
            return out
        made = game.get("made")
        mine = self.store(ch).snapshot()
        got = self.owned(ch)
        owned = got[1] if got else None
        recipes = [{"bp": k, "name": b["name"], "kind": b["kind"], "size": b.get("size"), "grade": b.get("grade"),
                    "category": b.get("category") or "", "none": all(s["effect"] == "none" for s in b["slots"]),
                    "uses": uses(b), "mine": owned is not None and k in owned}
                   for k, b in (game.get("blueprints") or {}).items()]
        items = {s["item"]: s.get("item_name") or s["item"] for b in (game.get("blueprints") or {}).values()
                 for s in b["slots"] if s.get("item") and not s.get("material")}
        return {**out, "build": game.get("build") or "",
                "made": dt.datetime.fromtimestamp(made).strftime("%Y-%m-%d %H:%M") if made else None,
                "recipes": recipes, "stats": game.get("stats") or {}, "materials": game.get("materials") or {},
                "items": items, "owned": owned is not None,
                "settings": self.settings(game, mine), "list": self.listed(ch, game, mine)}

    def owned(self, ch: str) -> tuple[str, set[str]] | None:
        """The blueprints you have and the plugin that knows them (missions), or None when that is off or has
        no data."""
        from .... import plugins

        got = plugins.provided("blueprints.owned", self.setup, ch)
        return (got[0], {r["blueprint"] for r in got[1]}) if got else None

    # ------------------------------------------------------------ what you hold (plugin stock)
    def lots(self, ch: str) -> tuple[str | None, list[dict]]:
        """What you hold, from the plugin that keeps it (stock), or (None, []) when that is off."""
        from .... import plugins

        got = plugins.provided("stock.lot", self.setup, ch)
        return (got[0], got[1]) if got else (None, [])

    def listed(self, ch: str, game: dict, mine: dict) -> dict:
        """The shopping list worked out, with what you hold of each row (not in a shared list)."""
        out = shop.shopping(game, mine)
        source, lots = self.lots(ch)
        if source:
            from . import make

            out["totals"] = make.have(out["totals"], lots)
            out["stock"] = source
        return out

    def make(self, channel, every: bool = False) -> dict:
        """What I can make: your blueprints (plugin missions; every recipe with every=True or without it)
        against what you hold (plugin stock)."""
        from . import make

        ch = self.setup.kb_channel(channel)
        game = self.game_data(ch)
        if game is None:
            raise ValueError("No crafting data yet: read the game files first.")
        source, lots = self.lots(ch)
        owned = None if every else self.owned(ch)
        rows = make.plan(game, lots, owned[1] if owned else None)
        return {"channel": ch, "stock": source, "lots": len(lots), "owned": owned[0] if owned else None,
                "every": owned is None, "rows": rows}

    def recipe(self, channel, bp: str) -> dict:
        """One recipe in full: its slots, what each costs and what quality does there."""
        ch = self.setup.kb_channel(channel)
        game = self.game_data(ch) or {}
        b = (game.get("blueprints") or {}).get(bp)
        if b is None:
            raise ValueError("That recipe is not in the game data: read the game files again.")
        slots, on_list = shop.recipe_slots({**b, "bp": bp}, self.store(ch).snapshot())
        return {"bp": bp, **{k: v for k, v in b.items() if k != "slots"}, "slots": slots, "on_list": on_list}

    def _game(self, body: dict) -> tuple[str, dict]:
        ch = self.setup.kb_channel(body.get("channel"))
        game = self.game_data(ch)
        if game is None:
            raise ValueError("No crafting data yet: read the game files first.")
        return ch, game

    def _channel(self, body: dict) -> str:
        """The channel for a log line, also when the request is refused."""
        try:
            return self.setup.kb_channel(body.get("channel"))
        except Exception:  # noqa: BLE001 - only for the log line; the request itself says what is wrong
            return "?"

    def change_list(self, body: dict) -> dict:
        """A change to your shopping list; CR01 in logs/setup.log, also when it is refused."""
        op = body.get("op")
        what = op if op in ("add", "count", "tick", "quality", "clear") else "unknown change"
        try:
            out, said = self._change_list(body)
        except (ValueError, OSError) as err:
            log.warning("CR01 FAIL - list (%s): %s: %s", self._channel(body), what, err)
            raise
        log.info("CR01 OK - list (%s): %s", out.pop("_ch"), said)
        return out

    def _backup(self, store: shop.ListStore) -> str:
        """Your list as it is, to backups/crafting/<file>-<date-time>.json ("" when there is no file)."""
        if not store.path.exists():
            return ""
        project = Path(self.setup.project)
        out = project / BACKUPS / f"{store.path.stem}-{time.strftime('%Y%m%d-%H%M%S')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(store.path, out)
        return out.relative_to(project).as_posix()

    def _change_list(self, body: dict) -> tuple[dict, str]:
        """op add (bp, count), count (bp, count; 0 takes it off), tick (bp, stat, value), quality (bp, quality:
        0-1,000 or null for the one of its kind), clear. Returns the answer and what the log line says."""
        ch, game = self._game(body)
        store = self.store(ch)
        op = body.get("op")
        bp = str(body.get("bp") or "")
        if op != "clear" and bp not in (game.get("blueprints") or {}):
            raise ValueError("That recipe is not in the game data: read the game files again.")
        name = (game.get("blueprints") or {}).get(bp, {}).get("name") or bp
        was = next((it for it in store.snapshot()["items"] if it["bp"] == bp), None)
        said, bk = "", ""
        if op in ("add", "count"):
            n = body.get("count", 1)
            if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= shop.MAX_COUNT:
                raise ValueError(f"count must be a whole number from 0 to {shop.MAX_COUNT}.")
            if op == "add":
                store.add(bp, max(1, n))
                now = next(it["count"] for it in store.snapshot()["items"] if it["bp"] == bp)
                said = f"added {name} x{max(1, n)} (now {now})"
            else:
                store.set_count(bp, n)
                said = (f"removed {name} (was {was['count'] if was else 0})" if n <= 0 else
                        f"{name}: {was['count'] if was else 0} -> {n}")
        elif op == "tick":
            stat, value = str(body.get("stat") or ""), body.get("value")
            if stat not in (game.get("stats") or {}) or not _is_tick(value):
                raise ValueError("tick needs a stat of the game data and a value true, false or null.")
            store.set_item_tick(bp, stat, value)
            said = f"{name}: {(game['stats'][stat] or {}).get('name') or stat} {_tick_text(value, 'as for its kind')}"
        elif op == "quality":
            store.set_item_quality(bp, body.get("quality"))
            said = (f"{name}: quality {_q_text(was.get('quality') if was else None, 'of its kind')} -> "
                    f"{_q_text(body.get('quality'), 'of its kind')}")
        elif op == "clear":
            items = store.snapshot()["items"]
            bk = self._backup(store) if items else ""
            store.clear()
            said = (f"cleared: {len(items)} recipe{'s' if len(items) != 1 else ''} off; backup: {bk or 'none'}"
                    if items else "cleared: it was empty")
        else:
            raise ValueError("op must be add, count, tick, quality or clear.")
        out = {"list": self.listed(ch, game, store.snapshot()), "_ch": ch}
        if op == "clear":
            out["backup"] = bk or None
        return out, said

    def make_share(self, body: dict) -> dict:
        """A share code (and the JSON for a file) of your list as it is now, under the name you typed. CR03:
        how much it holds; never the code nor the name."""
        try:
            ch, game = self._game(body)
            result = shop.shopping(game, self.store(ch).snapshot())
            if not result["items"]:
                raise ValueError("Your list is empty: nothing to share.")
            payload = share.make(result, str(body.get("name") or ""), game.get("build") or "")
            code = share.encode(payload)
        except (ValueError, OSError) as err:
            log.warning("CR03 FAIL - share code not made (%s): %s", self._channel(body), err)
            raise
        log.info("CR03 OK - share code made (%s): %s (the code and the name are not logged)", ch, _counts(payload))
        return {"code": code, "file": payload}

    def change_shared(self, body: dict) -> dict:
        """A list from someone added, removed or a line of it marked; CR03 in logs/setup.log, also when it is
        refused. Of what someone else made only counts, and a found line by the game's name only."""
        op = body.get("op")
        what = {"add": "a list from someone added", "remove": "a list from someone removed",
                "found": "a line of a list from someone marked"}.get(op, "lists from others: unknown change")
        try:
            out, said = self._change_shared(body)
        except (ValueError, OSError) as err:
            log.warning("CR03 FAIL - not done: %s: %s", what, err)
            raise
        log.info("CR03 OK - %s: %s", what, said)
        return out

    def _known_name(self, kind: str, name: str) -> str:
        """A material or item by the name the game data has for it; else "a line" (the name came from
        someone else)."""
        try:
            game = self.game_data(self.setup.kb_channel(None)) or {}
        except Exception:  # noqa: BLE001 - only for the log line
            game = {}
        mats = game.get("materials") if isinstance(game.get("materials"), dict) else {}
        names = set(mats) | {m.get("name") for m in mats.values() if isinstance(m, dict)}
        for b in (game.get("blueprints") or {}).values():
            names |= {sl.get("item_name") for sl in b.get("slots") or [] if sl.get("item_name")}
        return name if name in names else f"a line ({kind})"

    def _change_shared(self, body: dict) -> tuple[dict, str]:
        """op add (text: a share code or the JSON of a file), remove (id), found (id, key, value)."""
        store, op = self.shared(), body.get("op")
        if op == "add":
            added = store.add(body.get("text"))
            return ({"added": added, "shared": store.lists()},
                    f"{_counts(added)}; {len(store.lists())} kept (its name is not logged)")
        if op == "remove":
            lid = str(body.get("id") or "")
            gone = next((li for li in store.lists() if li["id"] == lid), None)
            store.remove(lid)
            said = f"{_counts(gone or {})}; {len(store.lists())} kept"
        elif op == "found":
            if body.get("value") is not True and body.get("value") is not False:
                raise ValueError("found needs a value true or false.")
            key = str(body.get("key") or "")
            store.mark(str(body.get("id") or ""), key, body["value"] is True)
            kind, _, rest = key.partition(":")
            name, _, q = rest.rpartition(":")
            li = next(x for x in store.lists() if x["id"] == str(body.get("id") or ""))
            lines = sum(len(n.get("by") or []) for n in li.get("need") or [])
            said = (f"{self._known_name(kind, name)} q{q} {'found' if body['value'] is True else 'not found'} "
                    f"({len(li['found'])} of {lines} found)")
        else:
            raise ValueError("op must be add, remove or found.")
        return {"shared": store.lists()}, said

    def change_settings(self, body: dict) -> dict:
        """A change to What matters; CR02 in logs/setup.log, also when it is refused."""
        try:
            out, said = self._change_settings(body)
        except (ValueError, OSError) as err:
            log.warning("CR02 FAIL - what matters (%s): %s", self._channel(body), err)
            raise
        log.info("CR02 OK - what matters (%s): %s", out.pop("_ch"), said)
        return out

    def _change_settings(self, body: dict) -> tuple[dict, str]:
        """The general quality (quality), the quality for a kind (kind, quality: 0-1,000 or null for the general
        one), or a tick for a kind (kind, stat, value: true, false or null for as it started)."""
        ch, game = self._game(body)
        store = self.store(ch)
        kinds = game.get("kinds") or {}
        before = store.snapshot()
        if "stat" in body:
            kind, stat, value = str(body.get("kind") or ""), str(body.get("stat") or ""), body.get("value")
            if stat not in (kinds.get(kind) or []) or not _is_tick(value):
                raise ValueError("A tick needs a kind and one of its stats, and a value true, false or null.")
            store.set_tick(kind, stat, value)
            said = (f"{kind}: {((game.get('stats') or {}).get(stat) or {}).get('name') or stat} "
                    f"{_tick_text(value, 'as it started')}")
        elif "kind" in body:
            kind = str(body.get("kind") or "")
            if kind not in kinds:
                raise ValueError("That kind of item has no stats quality changes.")
            store.set_kind_quality(kind, body.get("quality"))
            said = (f"quality for {kind}: {_q_text(before['qualities'].get(kind), 'the general one')} -> "
                    f"{_q_text(body.get('quality'), 'the general one')}")
        elif "quality" in body:
            store.set_quality(body["quality"])
            said = f"general quality: {before['quality']} -> {body['quality']}"
        else:
            raise ValueError("Send quality, kind with quality, or kind with stat and value.")
        mine = store.snapshot()
        return {"settings": self.settings(game, mine), "list": self.listed(ch, game, mine), "_ch": ch}, said
