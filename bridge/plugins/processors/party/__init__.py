"""Plugin "party": whether you are in a party in the game, how many are in it, whether you lead it and
what just happened, from Game.log alone (data kind log.party of the plugin gamelog; state.py).

To the panel (the party block) and Companion:
  sc_party, sc_party_members, sc_party_here, sc_party_lead, sc_party_event (VARIABLES)

No names: the log reader passes a kind of event and a number, nothing of who (bridge/gamefiles.py
party_note). Nothing leaves this PC and nothing is written. Sharing the ships the others fly needs a
link between players; that is a plan for later (README.md).
"""
from __future__ import annotations

from ... import Plugin
from .state import Party

EVERY_S = 1.0
VARIABLES = {
    "sc_party": "0/1 · you are in a party in the game (Game.log)",
    "sc_party_members": "number · how many are in it, you included; at least this many (the log names no one, so "
                        "the count comes from who joins and leaves and the party markers the game loads)",
    "sc_party_here": "number · party members the game has loaded for you, you included (0 while changing servers)",
    "sc_party_lead": "0/1 · you lead the party",
    "sc_party_event": "text · what happened in the last minute: joined, created, left, member_joined, member_left, "
                      "member_online, member_offline, leader, launch, launch_ask, invite, invite_expired, declined, "
                      "disbanded, kicked; empty otherwise",
}


class PartyPlugin(Plugin):
    name = "party"
    title = "Party"
    about = ("Whether you are in a party in the game, how many are in it and whether you lead it, from Game.log "
             "(the panel's party block, Companion). No names; nothing leaves this PC.")
    variables = VARIABLES
    blocks = ("party",)
    wants = {"log.party": 1}                 # the party from Game.log (plugin gamelog)

    def __init__(self, host) -> None:
        super().__init__(host)
        self.party = Party()
        self._sent: dict = {}
        self._next = 0.0

    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        if kind != "log.party":
            return
        for r in records:
            try:
                value = int(r.get("value") or 0)
            except (TypeError, ValueError):
                value = 0
            self.party.feed(float(r.get("time") or 0), str(r.get("kind") or ""), value)
        self._next = 0.0                      # to the panel at the next tick

    def tick(self, now: float) -> None:
        if now < self._next:
            return
        self._next = now + EVERY_S
        v = self.party.values(self.host.clock())
        changed = {k: x for k, x in v.items() if self._sent.get(k, object()) != x}
        self._sent.update(v)
        if changed:
            self.host.publish(changed)

    def status(self) -> dict:
        v = self._sent
        return {"party": {"in": bool(v.get("sc_party")), "members": v.get("sc_party_members", 0),
                          "lead": bool(v.get("sc_party_lead"))}}


PLUGIN = PartyPlugin
