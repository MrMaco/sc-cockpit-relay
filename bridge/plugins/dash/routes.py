"""Answers of the panel that the home-network panel (bridge/plugins/remote/) gives the same way."""
from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("bridge.dash")


def model_reply(models, path: str) -> tuple[int, Any]:
    """GET /dash/model?ship=<class>: the model of that vehicle as edges (own file, or the game's own with
    source 'game'), or 404 (the panel draws a generic one)."""
    ship = (parse_qs(urlparse(path).query).get("ship") or [""])[0]
    if models is None or not ship:
        return 404, {"error": "no own model"}
    try:
        model = models.get(ship)
    except Exception as err:  # noqa: BLE001 - a bad file must not break the panel
        log.warning("Model for %s could not be read: %s", ship, err)
        return 404, {"error": f"model could not be read: {err}"}
    if model is None:
        return 404, {"error": "no own model"}
    reply = {"file": model["file"], "edges": model["edges"]}
    reply.update({k: model[k] for k in ("source", "name", "parts", "nozzles") if model.get(k)})
    return 200, reply


def screens_reply(store, raw: bytes, length: int, ctype: str, who: str) -> tuple[int, dict]:
    """POST /dash/screens (here and on the panel for the home network): one change to screens.yaml."""
    from ...screens import ScreenError

    if length > 16384:
        return 413, {"error": "request too large"}
    if not ctype.startswith("application/json"):
        return 415, {"error": "send JSON"}
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return 400, {"error": "invalid JSON"}
    try:
        return 200, store.change(body, who)
    except ScreenError as err:
        reply = {"error": str(err), "version": store.version()}
        if err.problems:
            reply["problems"] = err.problems
        return err.code, reply
    except OSError as err:
        log.error("Screens: cannot write %s: %s", store.path, err)
        return 500, {"error": f"cannot write {store.path.name}: {err}"}
