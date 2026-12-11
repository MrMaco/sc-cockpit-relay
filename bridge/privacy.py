"""Who you are in the game, kept out of every file.

Star Citizen 5.0 sends your handle in every telemetry frame (actor.state.player_name), and Game.log has
it in the login line. The bridge needs it only for links you switch on yourself (an org look-up, a status
in Discord), so it takes it out of each frame before anything else sees the frame: the black box, the
recordings of capture.py, the log and the plugins get the frame without it. What it found stays in
memory, in Identity; a plugin asks for it with host.identity().

Settings (config.yaml):
  identity:
    handle: ""      # your handle, for when neither the telemetry nor Game.log says it (4.x without Game.log)
    show: false     # true: the panel and Companion get it as sc_handle (also the panel on other screens)
"""
from __future__ import annotations

import logging
import threading

log = logging.getLogger("bridge.identity")

# where a frame carries something personal: path -> the name Identity keeps it under
PERSONAL = {("actor", "state", "player_name"): "handle"}
SOURCES = ("telemetry", "Game.log", "config.yaml")     # the first one that knows it wins


def scrub(frame: dict) -> dict[str, str]:
    """Take the personal fields out of a telemetry frame (in place); returns what was in them."""
    found: dict[str, str] = {}
    for path, key in PERSONAL.items():
        node = frame
        for part in path[:-1]:
            node = node.get(part) if isinstance(node, dict) else None
            if node is None:
                break
        if isinstance(node, dict) and path[-1] in node:
            value = node.pop(path[-1])
            if isinstance(value, str) and value.strip():
                found[key] = value.strip()
    return found


class Identity:
    """Your handle, from the telemetry, Game.log or config.yaml; only in memory."""

    def __init__(self, cfg: dict | None = None):
        ident = (cfg or {}).get("identity") or {}
        self.show = bool(ident.get("show", False))
        self._lock = threading.Lock()
        self._known: dict[str, str] = {}                 # source -> handle
        configured = str(ident.get("handle") or "").strip()
        if configured:
            self._known["config.yaml"] = configured

    def get(self) -> dict:
        """{'handle', 'source'} of the best source, or {} when nothing knows it."""
        with self._lock:
            for source in SOURCES:
                if source in self._known:
                    return {"handle": self._known[source], "source": source}
        return {}

    def tell(self, handle: str, source: str) -> dict:
        """A source says who you are. Returns the values to publish (sc_handle, only with show)."""
        handle = (handle or "").strip()
        if not handle or source not in SOURCES:
            return {}
        with self._lock:
            before = self._best()
            if self._known.get(source) == handle:
                return {}
            self._known[source] = handle
            after = self._best()
        if after != before:
            log.info("Your handle is known now (from %s)", source)      # never the handle itself
            if self.show:
                return {"sc_handle": after}
        return {}

    def take(self, frame: dict) -> dict:
        """Scrub one frame and remember what it said. Returns the values to publish."""
        found = scrub(frame)
        return self.tell(found["handle"], "telemetry") if "handle" in found else {}

    def status(self) -> dict:
        """For /status: where it comes from, and the handle only with show."""
        got = self.get()
        out = {"source": got.get("source")}
        if self.show and got:
            out["handle"] = got["handle"]
        return out

    def _best(self) -> str | None:
        for source in SOURCES:
            if source in self._known:
                return self._known[source]
        return None
