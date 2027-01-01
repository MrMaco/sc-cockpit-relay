"""Plugin "shipprices": where you can buy a ship in the game for aUEC, and for how much (the Buy ships page).

The game keeps its shops' stock and prices in files it encrypts (119 of 121 ShopInventories files, trial of
01-01-2027), so the prices come from UEX (uexcorp.space), where players keep them up: uex.py. Only when you press
**Get the prices** on the page it asks UEX's public API once for three lists (a plain GET: no account, no token,
nothing about you) and keeps one list per ship in cache/shipprices.json: the shops that sell it, where they are,
the price and the day it was last seen. The page (window.py) searches that list. Off by default: it is a part of
the relay that asks a website something.
"""
from __future__ import annotations

from typing import ClassVar

from ... import Plugin


class ShipPrices(Plugin):
    name = "shipprices"
    title = "Ship prices (UEX)"
    about = ("Where you can buy a ship in the game and for how much aUEC, as players keep it up on UEX "
             "(the Buy ships page). Asks UEX only when you press the button there.")
    default = False
    outbound = True
    pages: ClassVar[dict[str, str]] = {"shipprices": "Buy ships"}
    page_files = ("shipprices.js", "shipprices.css")

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        report.ok("asks UEX (uexcorp.space) only when you press Get the prices on the Buy ships page")


PLUGIN = ShipPrices
