"""Plugin "stock": what you hold, kept by you on the inventory page, for the crafting window (what you can make
with it, and what your shopping list still needs).

  store.py      cache/stock.json (cache/stock-PTU.json for PTU): your lots of materials and items
  contracts.py  From your contracts: what the contracts you completed (Game.log) gave and took, from the game
                data (contract.effects of the plugins missions and wikelo), counted on your lots once you say so
  history.py    History: every change to your lots and where it came from (cache/stock-history.json)
  places.py     the game's places (system -> station, planet or moon -> place) from its own files, made when the
                game files are read: cache/sc/places.json (game_data, ST07)
  window.py     the inventory page, a page of the setup window (/stock, dash/stock.*; page_api)

The game does not tell what you hold: its telemetry has no inventory, and Game.log only names a thing when you
move it, without an amount or a quality. So you fill it in, per lot: the material (or item), how much (SCU, or
pieces), its quality and where it is. The crafting window takes a craft off it when you say you made one, and
the box From your contracts what contracts gave and Wikelo took. Nothing leaves this PC.
"""
from __future__ import annotations

from ... import Plugin


class Stock(Plugin):
    name = "stock"
    title = "Inventory"
    about = ("What you hold, filled in by you per lot (material, SCU, quality, where): the crafting window shows "
             "what you can make with it and what your shopping list still needs.")
    default = True
    pages = {"stock": "Inventory"}
    page_files = ("stock.js", "stock.css")
    provides = {"stock.lot": "what you hold, as you filled it in on the inventory page"}

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)

    @classmethod
    def game_data(cls, game) -> list[str]:
        """python -m bridge.scdata (Read the game files): the game's places → places.json. ST07 in the job's
        output, which the setup window copies to logs/setup.log (docs/log-codes.md); a FAIL instead of an error."""
        from pathlib import Path

        from ....datacore import DataCoreError
        from . import places

        ch = places.channel_of(game.out_dir)
        try:
            found = places.extract(game.dc, game.labels, game.build, getattr(game, "db", None))
            if not found["systems"]:
                return [f"ST07 FAIL - places from the game files ({ch}): no star systems in the game database"]
            path = places.write(found, game.out_dir)
        except (DataCoreError, KeyError, ValueError, TypeError, IndexError, OSError) as err:
            return [f"ST07 FAIL - places from the game files ({ch}): {type(err).__name__}: {err}"]
        home = str(Path.home())
        shown = str(path).replace(home, "~", 1) if len(home) > 1 and str(path).startswith(home) else str(path)
        return [f"ST07 OK - places from the game files ({ch}): {places.summary(found)} → {shown}"]

    @classmethod
    def provide(cls, kind: str, setup, channel: str | None = None) -> list[dict] | None:
        """stock.lot for another page (the crafting window); the lots keep their id for Made one."""
        if kind != "stock.lot":
            return None
        from . import store

        ch = channel or setup.cfg().get("channel")
        return store.StockStore(store.store_path(setup.project, ch)).lots()


PLUGIN = Stock
