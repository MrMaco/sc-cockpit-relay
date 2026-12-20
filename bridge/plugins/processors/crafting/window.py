"""The crafting window: the setup window's side of its page (/crafting, dash/crafting.*).

The setup window (bridge/setup.py) serves the page while this plugin is on and passes /api/crafting/... to
Window, made once per window: also while the bridge is stopped. What it reads: crafting.json (data.py;
python -m bridge.scdata). What it writes: cache/crafting-list.json (cache/crafting-list-PTU.json …), your
shopping list, your qualities and your ticks (shop.py), and cache/crafting-shared.json, the lists others
gave you (share.py). Share only makes a code: the window sends nothing anywhere.
"""
from __future__ import annotations

import datetime as dt

from . import data, share, shop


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

    def change_list(self, body: dict) -> dict:
        """op add (bp, count), count (bp, count; 0 takes it off), tick (bp, stat, value), quality (bp, quality:
        0-1,000 or null for the one of its kind), clear."""
        ch, game = self._game(body)
        store = self.store(ch)
        op = body.get("op")
        bp = str(body.get("bp") or "")
        if op != "clear" and bp not in (game.get("blueprints") or {}):
            raise ValueError("That recipe is not in the game data: read the game files again.")
        if op in ("add", "count"):
            n = body.get("count", 1)
            if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= shop.MAX_COUNT:
                raise ValueError(f"count must be a whole number from 0 to {shop.MAX_COUNT}.")
            if op == "add":
                store.add(bp, max(1, n))
            else:
                store.set_count(bp, n)
        elif op == "tick":
            stat, value = str(body.get("stat") or ""), body.get("value")
            if stat not in (game.get("stats") or {}) or not _is_tick(value):
                raise ValueError("tick needs a stat of the game data and a value true, false or null.")
            store.set_item_tick(bp, stat, value)
        elif op == "quality":
            store.set_item_quality(bp, body.get("quality"))
        elif op == "clear":
            store.clear()
        else:
            raise ValueError("op must be add, count, tick, quality or clear.")
        return {"list": self.listed(ch, game, store.snapshot())}

    def make_share(self, body: dict) -> dict:
        """A share code (and the JSON for a file) of your list as it is now, under the name you typed."""
        ch, game = self._game(body)
        result = shop.shopping(game, self.store(ch).snapshot())
        if not result["items"]:
            raise ValueError("Your list is empty: nothing to share.")
        payload = share.make(result, str(body.get("name") or ""), game.get("build") or "")
        return {"code": share.encode(payload), "file": payload}

    def change_shared(self, body: dict) -> dict:
        """op add (text: a share code or the JSON of a file), remove (id), found (id, key, value)."""
        store, op = self.shared(), body.get("op")
        if op == "add":
            added = store.add(body.get("text"))
            return {"added": added, "shared": store.lists()}
        if op == "remove":
            store.remove(str(body.get("id") or ""))
        elif op == "found":
            if body.get("value") is not True and body.get("value") is not False:
                raise ValueError("found needs a value true or false.")
            store.mark(str(body.get("id") or ""), str(body.get("key") or ""), body["value"] is True)
        else:
            raise ValueError("op must be add, remove or found.")
        return {"shared": store.lists()}

    def change_settings(self, body: dict) -> dict:
        """The general quality (quality), the quality for a kind (kind, quality: 0-1,000 or null for the general
        one), or a tick for a kind (kind, stat, value: true, false or null for as it started)."""
        ch, game = self._game(body)
        store = self.store(ch)
        kinds = game.get("kinds") or {}
        if "stat" in body:
            kind, stat, value = str(body.get("kind") or ""), str(body.get("stat") or ""), body.get("value")
            if stat not in (kinds.get(kind) or []) or not _is_tick(value):
                raise ValueError("A tick needs a kind and one of its stats, and a value true, false or null.")
            store.set_tick(kind, stat, value)
        elif "kind" in body:
            kind = str(body.get("kind") or "")
            if kind not in kinds:
                raise ValueError("That kind of item has no stats quality changes.")
            store.set_kind_quality(kind, body.get("quality"))
        elif "quality" in body:
            store.set_quality(body["quality"])
        else:
            raise ValueError("Send quality, kind with quality, or kind with stat and value.")
        mine = store.snapshot()
        return {"settings": self.settings(game, mine), "list": self.listed(ch, game, mine)}
