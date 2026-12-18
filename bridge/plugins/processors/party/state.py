"""The party as Game.log tells it (data kind log.party from the plugin gamelog): in a party or not, how
many are in it, whether you lead, and what happened last. No names: the log reader turns every party
notification into a kind of event before it gets here (bridge/gamefiles.py party_note).

How many: the game logs no member list. You get a line when someone joins or leaves after you, and the
party markers: one per member the game has loaded for you, yours included, and none outside a party.
So the count is the higher of what the joins and leaves say and the markers loaded: "at least". Joining
a party means it has someone besides you, so it starts at 2.

Leaving it yourself writes no line. All the markers stream out, as they also do while you change servers
or sit in the menu after a party launch (minutes, seen up to 5). So only markers gone for LEAVE_S count as
left; when they come back, you are in a party again.
"""
from __future__ import annotations

LEAVE_S = 600.0                   # all party markers gone this long: not in a party any more
EVENT_S = 60.0                    # sc_party_event shows what happened this long
EVENTS = ("joined", "created", "left", "member_joined", "member_left", "member_online", "member_offline",
          "leader", "launch", "launch_ask", "invite", "invite_expired", "declined", "disbanded", "kicked")


class Party:
    def __init__(self) -> None:
        self.reset()
        self.event = ""
        self.event_t = 0.0

    def reset(self) -> None:
        self.inside = False
        self.members = 0
        self.here = 0                     # party markers loaded, yours included
        self.lead = False
        self.empty_since: float | None = None

    def feed(self, when: float, kind: str, value: int = 0) -> None:
        """One record of log.party."""
        if kind == "log_start":           # a new game start: what was known is not any more (markers come back)
            self.reset()
            return
        if kind == "markers":
            self.here = max(0, int(value))
            if self.here:
                self.inside = True        # already in a party when the game started: no "joined" line
                self.members = max(self.members, self.here)
                self.empty_since = None
            elif self.inside and self.empty_since is None:
                self.empty_since = when
            return
        if kind not in EVENTS:
            return
        if kind in ("joined", "created"):
            self.inside = True
            self.lead = kind == "created"
            self.members = max(self.here, 2 if kind == "joined" else 1)
            self.empty_since = None if self.here else when
        elif kind == "member_joined":
            self.inside = True
            self.members = max(self.members, 1) + 1
        elif kind == "member_left":       # the line comes before that member's marker goes
            self.members = max(1, self.members - 1)
        elif kind == "leader":
            self.inside = True
            self.lead = bool(value)
        elif kind in ("left", "disbanded", "kicked"):
            self.reset()
        self.event, self.event_t = kind, when

    def values(self, now: float) -> dict:
        """The values for the panel and Companion (party/__init__.py VARIABLES)."""
        if self.inside and self.here == 0 and self.empty_since is not None and now - self.empty_since > LEAVE_S:
            self.reset()
        inside = self.inside
        return {
            "sc_party": int(inside),
            "sc_party_members": self.members if inside else 0,
            "sc_party_here": self.here,
            "sc_party_lead": int(inside and self.lead),
            "sc_party_event": self.event if self.event and now - self.event_t < EVENT_S else "",
        }
