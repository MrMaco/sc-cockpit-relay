"""Plugin "org": your org and rank as you fill them in yourself, for the panel, Companion and the other links.

Settings (config.yaml, or the card Your org in the setup window):
  plugins:
    org:
      enabled: false
      sid: ""          # the short name of your org (its SID), as RSI shows it
      org_name: ""     # its name
      rank: ""         # your rank in it

To the panel and Companion: sc_org, sc_org_name and sc_org_rank (VARIABLES), and the data kind org.main
(name, sid, rank) for a plugin of your own. Nothing asks a website: what you fill in is what goes out, from
config.yaml (not in git). The log says which fields are filled in (OR01), never what is in them.
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.org")
FIELDS = (("sid", "sc_org", "SID"), ("org_name", "sc_org_name", "name"), ("rank", "sc_org_rank", "rank"))
VARIABLES = {
    "sc_org": "text · the short name of your org (its SID), as you filled it in (plugin org)",
    "sc_org_name": "text · the name of your org, as you filled it in",
    "sc_org_rank": "text · your rank in it, as you filled it in",
}


def settings_of(cfg: dict) -> dict:
    """The three fields, trimmed: {"sid", "org_name", "rank"} ("" for an empty one)."""
    own = cfg.get("org") if isinstance(cfg.get("org"), dict) else {}
    return {key: str(own.get(key) or "").strip()[:80] for key, _value, _word in FIELDS}


class Org(Plugin):
    name = "org"
    title = "Your org"
    about = "Your org and your rank in it, as you fill them in, for the panel, Companion and the other links."
    default = False
    variables = VARIABLES
    offers = {"org.main": 1}                     # catalogue.py: personal (from config.yaml, nothing else)

    def __init__(self, host) -> None:
        super().__init__(host)
        self.org = settings_of(host.cfg)
        self._sent = False

    def start(self) -> None:
        filled = [word for key, _v, word in FIELDS if self.org[key]]
        empty = [word for key, _v, word in FIELDS if not self.org[key]]
        if not empty:
            log.info("OR01 OK - your org: SID, name and rank filled in, given to the panel and Companion")
        elif filled:
            log.warning("OR01 FAIL - your org: %s filled in, %s empty (setup window, Your org)", " and ".join(filled),
                        " and ".join(empty))
        else:
            log.warning("OR01 FAIL - your org: nothing filled in (setup window, Your org: SID, name and rank)")

    def tick(self, now: float) -> None:
        if self._sent:
            return
        self._sent = True
        self.host.publish({value: self.org[key] for key, value, _w in FIELDS})
        record = {"sid": self.org["sid"], "name": self.org["org_name"], "rank": self.org["rank"]}
        self.offer("org.main", [record] if any(record.values()) else [])

    def status(self) -> dict:
        return {"org": {"filled": [w for k, _v, w in FIELDS if self.org[k]],
                        "empty": [w for k, _v, w in FIELDS if not self.org[k]]}}


PLUGIN = Org
