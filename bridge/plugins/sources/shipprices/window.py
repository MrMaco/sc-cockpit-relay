"""The Buy ships page (/shipprices, dash/shipprices.*): where you can buy a ship in the game, and for how much.

    GET  /api/shipprices/state[?opened=1]   the prices kept (cache/shipprices.json) or none yet; opened: SH02
    POST /api/shipprices/fetch              ask UEX for the prices now (uex.py; SH01) and keep them

It asks UEX only when you press Get the prices; nothing else here reaches outside this PC.
"""
from __future__ import annotations

import logging

from . import uex

log = logging.getLogger("bridge.shipprices")


class Window:
    def __init__(self, setup):
        self.setup = setup

    def path(self):
        return uex.store_path(self.setup.project)

    def get(self, path: str, query: dict) -> dict:
        if path == "state":
            return self.state(str(query.get("opened") or "") == "1")
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        if path == "fetch":
            return self.fetch()
        raise LookupError(path)

    def state(self, opened: bool = False) -> dict:
        data = uex.load(self.path())
        if opened:
            if data is None:
                log.info("SH02 OK - ship prices page opened: no prices yet (press Get the prices)")
            else:
                log.info("SH02 OK - ship prices page opened: %s, fetched %s", uex.summary(data), data.get("fetched"))
        return {"language": self.setup.language(), "fetched": (data or {}).get("fetched", ""),
                "ships": (data or {}).get("ships", [])}

    def fetch(self) -> dict:
        try:
            data = uex.fetch()
        except uex.UexError as err:
            log.warning("SH01 FAIL - ship prices from UEX: %s; the prices kept stay as they were", err)
            raise ValueError(f"UEX did not answer: {err}") from err
        if not data["ships"]:
            log.warning("SH01 FAIL - ship prices from UEX: the lists came but hold no price; the prices kept stay")
            raise ValueError("UEX gave no prices.")
        uex.write(data, self.path())
        log.info("SH01 OK - ship prices fetched from UEX: %s", uex.summary(data))
        return {"done": uex.summary(data), **self.state()}
