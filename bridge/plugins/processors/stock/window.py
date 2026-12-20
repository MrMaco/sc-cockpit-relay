"""The inventory page (/stock, dash/stock.*): what you hold, as you fill it in.

    GET  /api/stock/state                   your lots, and the materials and items the recipes use (for the form)
    POST /api/stock/lot   {op: add|change|remove, id, kind, what, name, amount, quality, where}
    POST /api/stock/use   {used: [{id, amount}], channel}   a craft took this off (the crafting window's Made one)

Reads crafting.json for the names of the materials and items (from the plugin crafting, when it is there);
writes only cache/stock.json.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import store


class Window:
    def __init__(self, setup):
        self.setup = setup
        self._stores: dict[str, store.StockStore] = {}
        self._names = (None, None)

    def channel(self, asked=None) -> str:
        """The channel of the setup, or the one asked for when it is LIVE or PTU (the crafting window's)."""
        ch = str(asked or "").strip().upper()
        return ch if ch in ("LIVE", "PTU") else str(self.setup.cfg().get("channel") or "LIVE").upper()

    def store(self, ch: str | None = None) -> store.StockStore:
        p = store.store_path(self.setup.project, ch or self.channel())
        if str(p) not in self._stores:
            self._stores[str(p)] = store.StockStore(p)
        return self._stores[str(p)]

    def names(self, ch: str | None = None) -> dict:
        """The materials and items the recipes use, from crafting.json: {"materials": [{id, name, used}],
        "items": [{id, name, used}]} (used: in how many recipes); empty without the game data."""
        from ....config import per_channel

        own = Path(self.setup.project) / per_channel("cache/sc", ch or self.channel()) / "crafting.json"
        f = own if own.exists() else Path(self.setup.project) / "cache" / "sc" / "crafting.json"
        try:
            key = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return {"materials": [], "items": []}
        if self._names[0] != key:
            try:
                game = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                game = {}
            used: dict[str, set] = {}               # "m:Copper" / "i:salvage_part_01" -> the recipes that take it
            items: dict[str, str] = {}
            for bp, b in (game.get("blueprints") or {}).items():
                for s in b.get("slots") or []:
                    if s.get("material"):
                        used.setdefault(f"m:{s['material']}", set()).add(bp)
                    elif s.get("item"):
                        items.setdefault(s["item"], s.get("item_name") or s["item"])
                        used.setdefault(f"i:{s['item']}", set()).add(bp)
            mats = sorted(({"id": k, "name": (v or {}).get("name") or k, "used": len(used.get(f"m:{k}", ()))}
                           for k, v in (game.get("materials") or {}).items()), key=lambda r: r["name"].lower())
            self._names = (key, {"materials": mats, "items": sorted(
                ({"id": k, "name": v, "used": len(used.get(f"i:{k}", ()))} for k, v in items.items()),
                key=lambda r: r["name"].lower())})
        return self._names[1]

    def get(self, path: str, query: dict) -> dict:
        if path == "state":
            return self.state()
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        ch = self.channel(body.get("channel"))
        st = self.store(ch)
        if path == "lot":
            op = body.get("op")
            if op == "add":
                st.add(body)
            elif op == "change":
                st.change(str(body.get("id") or ""), body)
            elif op == "remove":
                st.remove(str(body.get("id") or ""))
            else:
                raise ValueError("add, change or remove")
            return self.state(ch)
        if path == "use":
            used = body.get("used")
            if not isinstance(used, list) or len(used) > 100:
                raise ValueError("What was used?")
            return {"changed": st.use(used), **self.state(ch)}
        raise LookupError(path)

    def state(self, ch: str | None = None) -> dict:
        ch = ch or self.channel()
        lots = self.store(ch).lots()
        totals: dict[tuple, dict] = {}
        for r in lots:
            t = totals.setdefault((r["kind"], r["what"]), {"kind": r["kind"], "what": r["what"], "name": r["name"],
                                                           "amount": 0.0, "best": 0, "lots": 0})
            t["amount"] = round(t["amount"] + r["amount"], 4)
            t["best"] = max(t["best"], r["quality"])
            t["lots"] += 1
        return {"language": self.setup.language(), "channel": ch, "lots": lots,
                "totals": sorted(totals.values(), key=lambda t: (t["kind"] != "material", t["name"].lower())),
                **self.names(ch)}
