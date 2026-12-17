"""Plugin "crafting": recipes from the game files, and a shopping list with the quality to look for.

All of it is this plugin, and none of it runs while it is off:
  data.py     python -m bridge.scdata asks it (game_data) for cache/sc/crafting.json: every recipe, its slots
              and costs, and what the quality of each material does to the item (none, a line, steps; the
              0-point: from which quality nothing is below normal)
  shop.py     the shopping list: per slot the quality to look for (your own for stats you ticked, the 0-point
              for the rest), and per material how much at which quality (cache/crafting-list.json)
  share.py    sharing your list: a code or a file you hand someone (the relay sends nothing), and the lists
              others gave you (cache/crafting-shared.json)
  window.py   the crafting window, a page of the setup window (/crafting, dash/crafting.*; page_api)

It only reads the game files and writes nothing while you play: the window is the one that keeps your list.
Later (docs: the fleet and account plan): what you can craft with your blueprints (blueprints.owned from the
plugin missions), what you hold (a plugin stock of its own) and a block on the panel.
"""
from __future__ import annotations

import time
from pathlib import Path

from ... import GameData, Plugin


def data_file(cfg: dict) -> Path:
    from .... import config
    from .data import file_for

    return file_for(config.PROJECT_DIR, cfg.get("channel"))


class Crafting(Plugin):
    name = "crafting"
    title = "Crafting helper"
    about = ("Every recipe from the game files and a shopping list: how much of each material, and the quality to "
             "look for in every slot (the crafting window).")
    pages = {"crafting": "Crafting"}
    page_files = ("crafting.js", "crafting.css")

    def status(self) -> dict:
        path = data_file(self.host.cfg)
        return {"crafting": {"state": "ready" if path.exists() else "no game data yet: python -m bridge.scdata"}}

    # ------------------------------------------------------------ also without a running bridge
    @classmethod
    def game_data(cls, game: GameData) -> list[str]:
        """python -m bridge.scdata: every recipe with its slots and what quality does → crafting.json."""
        from . import data

        found = data.extract(game.dc, game.labels, game.build)
        return [f"{data.summary(found)} → {data.write(found, game.out_dir)}"]

    @classmethod
    def page_api(cls, setup):
        from .window import Window

        return Window(setup)

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        path = data_file(cfg)
        if path.exists():
            report.ok(f"game data: {path} ({time.strftime('%Y-%m-%d', time.localtime(path.stat().st_mtime))})")
        else:
            report.warn("no crafting.json yet: python -m bridge.scdata (or Read the game files in the setup window)")


PLUGIN = Crafting
