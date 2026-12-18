"""Plugin party (bridge/plugins/processors/party/): the party from Game.log's kinds of events, no names."""
import threading
from types import SimpleNamespace

from bridge.plugins.processors.party import PartyPlugin
from bridge.plugins.processors.party.state import EVENT_S, LEAVE_S, Party


def test_joining_counts_at_least_two_and_the_markers_raise_it():
    p = Party()
    p.feed(100, "invite")
    assert p.values(101)["sc_party"] == 0 and p.values(101)["sc_party_event"] == "invite"
    p.feed(103, "joined")
    assert p.values(104) == {"sc_party": 1, "sc_party_members": 2, "sc_party_here": 0, "sc_party_lead": 0,
                             "sc_party_event": "joined"}
    for n in (1, 2, 3, 4):                         # members who were there before you, loaded one by one
        p.feed(104, "markers", n)
    p.feed(200, "member_joined")
    p.feed(200, "markers", 5)
    assert p.values(201)["sc_party_members"] == 5 and p.values(201)["sc_party_here"] == 5
    p.feed(300, "member_left")
    p.feed(300, "markers", 4)
    assert p.values(301)["sc_party_members"] == 4
    assert p.values(300 + EVENT_S + 1)["sc_party_event"] == ""      # the event shows for a minute


def test_a_server_change_keeps_the_party_and_only_a_long_silence_ends_it():
    p = Party()
    p.feed(0, "created")
    p.feed(1, "markers", 1)
    assert p.values(2)["sc_party_lead"] == 1 and p.values(2)["sc_party_members"] == 1
    p.feed(10, "member_joined")
    p.feed(11, "markers", 2)
    p.feed(20, "markers", 1)
    p.feed(21, "markers", 0)                       # a server change, or the menu after a launch
    assert p.values(21 + 300)["sc_party"] == 1 and p.values(21 + 300)["sc_party_members"] == 2
    p.feed(400, "markers", 2)                      # back
    assert p.values(401)["sc_party_here"] == 2
    p.feed(500, "markers", 0)                      # you left: no line says so
    assert p.values(500 + LEAVE_S + 1)["sc_party"] == 0
    assert p.values(500 + LEAVE_S + 2)["sc_party_members"] == 0
    p.feed(2000, "markers", 3)                     # in a party again (the game started while in one)
    assert p.values(2001)["sc_party"] == 1 and p.values(2001)["sc_party_members"] == 3


def test_the_lead_and_the_end():
    p = Party()
    p.feed(0, "joined")
    p.feed(5, "leader", 1)
    assert p.values(6)["sc_party_lead"] == 1 and p.values(6)["sc_party_event"] == "leader"
    p.feed(7, "leader", 0)
    assert p.values(8)["sc_party_lead"] == 0
    for end in ("disbanded", "kicked", "left"):
        p.feed(10, "joined")
        p.feed(11, end)
        assert p.values(12)["sc_party"] == 0 and p.values(12)["sc_party_event"] == end
    p.feed(20, "joined")
    p.feed(21, "log_start")                        # a new game start
    assert p.values(22)["sc_party"] == 0
    p.feed(23, "nonsense", 5)
    assert p.values(24)["sc_party"] == 0


def test_the_plugin_publishes_what_changed_only():
    published = []
    host = SimpleNamespace(clock=lambda: 1000.0, publish=lambda values, once=False: published.append(values),
                           lock=threading.RLock(), cfg={})
    plugin = PartyPlugin(host)
    plugin.tick(1)
    assert published[-1] == {"sc_party": 0, "sc_party_members": 0, "sc_party_here": 0, "sc_party_lead": 0,
                             "sc_party_event": ""}
    plugin.on_data("log.party", [{"time": 990.0, "kind": "joined", "value": 0},
                                 {"time": 990.5, "kind": "markers", "value": "x"}], "gamelog")
    plugin.tick(2)
    assert published[-1] == {"sc_party": 1, "sc_party_members": 2, "sc_party_event": "joined"}
    plugin.tick(2.5)                               # nothing new: nothing sent, and not before a second
    plugin.tick(4)
    assert len(published) == 2
    assert plugin.status() == {"party": {"in": True, "members": 2, "lead": False}}
    assert set(PartyPlugin.variables) == set(published[0])
