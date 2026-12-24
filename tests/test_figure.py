"""The plugin figure (body status): its block, the helmet rule shared with the gear block, FG01 and FG02."""
import logging
from types import SimpleNamespace

from bridge import dash
from bridge.plugins.processors.figure import FG02_S, Figure, helmet_state, zones_text

GEAR = {"gear_known": 1, "gear_helmet_state": "on", "gear_helmet": "", "gear_core": "Test Core", "gear_arms": "Test Arms",
        "gear_legs": "Test Legs", "gear_undersuit": "Test Undersuit", "gear_backpack": "", "gear_hands": "Test Rifle"}


def lines(caplog, code):
    got = [r.getMessage() for r in caplog.records if r.getMessage().startswith(code)]
    caplog.clear()
    return got


def test_the_block_is_the_plugins():
    assert Figure.blocks == ("figure",) and "figure" in dash.BLOCKS and Figure.default is True
    assert ["figure", "gear"] in dash.DEFAULT_SCREENS["all"]["foot"]["columns"]


def test_the_helmet_follows_the_gear_blocks_rule():
    """dash/mod-gear.js: sc_helmet says on or not; the log where it is when it is not on."""
    assert helmet_state(None, "") == "none" and helmet_state(None, "hand") == "hand"
    assert helmet_state(1, "off") == "on" and helmet_state("1", "") == "on"
    assert helmet_state(0, "hand") == "hand" and helmet_state(0, "on") == "off" and helmet_state(0, "") == "off"
    assert zones_text(GEAR, 1) == "helmet on, core, arms, legs, undersuit; empty: backpack"
    assert zones_text({**GEAR, "gear_backpack": "Pack"}, 0) == "helmet off, core, arms, legs, undersuit, backpack"


def test_fg01_when_the_lit_zones_change(caplog):
    """Once the log knows your gear; again only when a zone or the helmet changes; zone names only (never an
    item's name); nothing in the demo or a replay."""
    caplog.set_level(logging.INFO, logger="bridge.figure")
    fig = Figure(SimpleNamespace(replay=False, demo=False))
    fig.panel({**GEAR, "gear_known": 0}, False)
    assert lines(caplog, "FG01") == []                                     # the log does not know your gear yet
    fig.values({"sc_helmet": 1}, False)
    fig.panel(GEAR, False)
    assert lines(caplog, "FG01") == ["FG01 OK - body status: helmet on, core, arms, legs, undersuit; empty: backpack"]
    fig.values({"sc_helmet": 1, "sc_health": 100}, False)                   # every frame: the same, no line
    fig.panel(dict(GEAR), False)
    assert lines(caplog, "FG01") == []
    fig.panel({"gear_helmet_state": "hand"}, False)
    fig.values({"sc_helmet": 0}, False)
    got = lines(caplog, "FG01")
    assert got == ["FG01 OK - body status: helmet in hand, core, arms, legs, undersuit; empty: backpack"]
    assert not any("Test" in g for g in got)
    demo = Figure(SimpleNamespace(replay=False, demo=True))
    demo.panel(GEAR, False)
    replay = Figure(SimpleNamespace(replay=True, demo=False))
    replay.panel(GEAR, False)
    assert lines(caplog, "FG01") == []


def test_fg02_once_after_twenty_seconds_on_foot(caplog):
    """Which values came, once per run after FG02_S on foot without a break; FAIL without health, oxygen or
    temperature."""
    caplog.set_level(logging.INFO, logger="bridge.figure")
    fig = Figure(SimpleNamespace(replay=False, demo=False))
    fig.values({"sc_on_foot": 1, "sc_health": 100, "sc_o2": 100, "sc_suit_temp": 36.5, "sc_drugs": None}, False)
    fig.tick(1000.0)
    fig.tick(1000.0 + FG02_S - 1)
    fig.values({"sc_on_foot": 0}, False)                                    # in a seat: starts again
    fig.tick(1000.0 + FG02_S + 1)
    fig.values({"sc_on_foot": 1, "sc_radiation": 175.0}, False)
    fig.tick(2000.0)
    fig.tick(2000.0 + FG02_S - 1)
    assert lines(caplog, "FG02") == []
    fig.tick(2000.0 + FG02_S)
    fig.tick(3000.0)
    assert lines(caplog, "FG02") == ["FG02 OK - body status values after 20 s on foot: came: health, oxygen, "
                                     "temperature, radiation; not yet: intoxication"]
    bad = Figure(SimpleNamespace(replay=False, demo=False))
    bad.values({"sc_on_foot": "1", "sc_health": 90, "sc_suit_temp": ""}, False)
    bad.tick(0.0)
    bad.tick(FG02_S)
    assert lines(caplog, "FG02") == ["FG02 FAIL - body status values after 20 s on foot: came: health; not yet: "
                                     "oxygen, temperature, radiation, intoxication"]
