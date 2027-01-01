"""Plugin "models": the ship's own shape on the panel.

When you take a seat, the panel asks GET /dash/model?ship=<class> (dash/model.js), here and on the panel
for the home network, and draws the answer: a model of your own in models/ (bridge/models.py: an STL or
OBJ named after the ship's class), else the game's own model, read from your Data.p4k
(bridge/scgeom.py, through cache/sc/vehicles.json, which python -m bridge.scdata writes). The lines are
kept in cache/models/. The panel's block "model" (the wireframe) comes with this plugin; the shields
block puts the ship seen from above between its faces when this plugin gives one, else an outline.

Reading a model from Data.p4k is the heaviest thing the panel does (zstd, the game's geometry); with this
plugin off the bridge never opens Data.p4k for the panel. Off (plugins: {models: false}): no wireframe
block on any screen, the shields block keeps its outline, /dash/model says the plugin is off.
"""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import parse_qs

from ... import Plugin

log = logging.getLogger("bridge.models")


def model_reply(models, query: str) -> tuple[int, Any]:
    """GET /dash/model?ship=<class>: the model of that vehicle as edges (own file, or the game's own with
    source 'game'), or 404 (the panel draws a generic one)."""
    ship = (parse_qs(query).get("ship") or [""])[0]
    if models is None or not ship:
        return 404, {"error": "no own model"}
    try:
        model = models.get(ship)
    except Exception as err:  # noqa: BLE001 - a bad file must not break the panel
        log.warning("MD01 FAIL - model for %s could not be made: %s; the panel draws a generic shape", ship, err)
        return 404, {"error": f"model could not be read: {err}"}
    if model is None:
        return 404, {"error": "no own model"}
    reply = {"file": model["file"], "edges": model["edges"]}
    reply.update({k: model[k] for k in ("source", "name", "faces", "parts", "part_faces", "nozzles", "poses") if model.get(k)})
    return 200, reply


def own_folder(cfg: dict):
    from .... import config

    return config.resolve((cfg.get("dash") or {}).get("models") or "models")


def index_file(cfg: dict):
    from .... import config
    from ....scgeom import FILE

    return config.resolve(config.per_channel("cache/sc", cfg["channel"])) / FILE


class Models(Plugin):
    name = "models"
    title = "Ship models"
    about = ("The ship's own shape on the panel: the wireframe block and the ship between the shield faces, "
             "from your game files or a model of your own in models/.")
    blocks = ("model",)
    dash_paths = ("model",)

    def __init__(self, host) -> None:
        super().__init__(host)
        from .... import config
        from ....models import ModelCache
        from ....scgeom import GameModels

        cfg = host.cfg

        def data_p4k():
            gdir = config.game_dir(cfg)
            return config.find_ci(gdir, "Data.p4k") if gdir else None

        game = GameModels(index_file(cfg), data_p4k)
        self.models = ModelCache(own_folder(cfg), config.resolve("cache/models"), game=game)

    def dash_get(self, name: str, query: str) -> tuple[int, Any]:
        return model_reply(self.models, query)

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        import json

        folder = own_folder(cfg)
        own = [p for p in folder.glob("*") if p.suffix.lower() in (".stl", ".obj")] if folder.is_dir() else []
        if own:
            report.ok(f"{len(own)} model(s) of your own in {folder.name}/")
        index = index_file(cfg)
        try:
            n = len(json.loads(index.read_text(encoding="utf-8")).get("vehicles") or {})
        except (OSError, ValueError, AttributeError):
            n = 0
        if n:
            report.ok(f"the game's models of {n} vehicles ({index.name}), read from Data.p4k when you take a seat")
        else:
            report.warn(f"no {index.name} yet: run python -m bridge.scdata once after every patch "
                        "(until then the panel draws a generic shape)")
        from importlib.util import find_spec

        def has(module: str) -> bool:
            try:
                return find_spec(module) is not None
            except ModuleNotFoundError:
                return False

        if not (has("compression.zstd") or has("zstandard")):     # Python 3.14, or the package
            report.warn("no zstd: the game's models cannot be read (Python 3.14, or pip install zstandard)")


PLUGIN = Models
