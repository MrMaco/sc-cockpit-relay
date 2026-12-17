"""Helmet on/off (sc_helmet): outside from the oxygen, inside through the HELMET key. Data from helmet.jsonl (27-11-2026)."""
from bridge.simulate import Simulation, foot_frame


def outside(o2):
    f = foot_frame()
    env = f["actor"].setdefault("environment", {})
    env.pop("breathable_atmosphere", None)               # proto3: false is not sent
    f["actor"]["vitals"]["pressure"] = 0.0
    if o2 is None:
        f["actor"]["vitals"]["oxygen"] = {"max": 1.0}     # helmet off in vacuum: current is missing
    else:
        f["actor"]["vitals"]["oxygen"] = {"current": o2, "max": 1.0}
    return f


def test_helmet_from_oxygen_outside_and_button_inside():
    sim = Simulation()
    e = sim.engine
    up = e.process(foot_frame(), 1.0)
    assert up.values["sc_helmet"] == 0                    # after spawning: off
    e.on_action("helmet")
    assert e.process(foot_frame(), 2.0).values["sc_helmet"] == 1    # inside: the key counts
    assert e.process(outside(1.0), 3.0).values["sc_helmet"] == 1    # outside with helmet: suit oxygen
    assert e.process(outside(None), 4.0).values["sc_helmet"] == 0   # outside without helmet: no oxygen
    assert e.process(foot_frame(), 5.0).values["sc_helmet"] == 0    # inside again: last state stays
    e.on_action("helmet")
    assert e.process(foot_frame(), 6.0).values["sc_helmet"] == 1


def test_helmet_key_colour():
    sim = Simulation()
    sim.game("on foot")
    bg = lambda: sim.comp.layer(0, 2, "Background", "color")
    off = bg()
    sim.press(0, 2)                                        # HELMET
    assert sim.runner.sent[-1] == "helmet"
    on = bg()
    assert on != off
    sim.press(0, 2)
    assert bg() == off


def test_radiation_and_drug_levels():
    sim = Simulation()
    e = sim.engine
    f = foot_frame()
    assert (e.process(f, 1.0).values["sc_rad_level"], e.process(f, 1.1).values["sc_drugs_level"]) == (0, 0)
    f["actor"]["environment"]["ambient_radiation_rate"] = 0.2
    f["actor"]["vitals"]["intoxication_level"] = 10
    v = e.process(f, 2.0).values
    assert (v["sc_radiation"], v["sc_rad_level"], v["sc_drugs"], v["sc_drugs_level"]) == (0.2, 1, 10, 0)
    f["actor"]["vitals"]["intoxication_level"] = 35
    assert e.process(f, 2.5).values["sc_drugs_level"] == 1             # yellow from 30%
    f["actor"]["environment"]["ambient_radiation_rate"] = 120.0
    f["actor"]["vitals"]["intoxication_level"] = 80
    v = e.process(f, 3.0).values
    assert (v["sc_rad_level"], v["sc_drugs_level"]) == (2, 2)


def test_on_foot_page_shows_rad_and_drugs():
    sim = Simulation()
    sim.game("on foot")
    assert sim.comp.layer(1, 2, "Name") == "RAD · REM/s" and sim.comp.layer(1, 3, "Name") == "DRUGS"
    assert sim.comp.layer(1, 2, "Value") == "0" and sim.comp.layer(1, 3, "Value") == "0%"


def test_drugs_key_is_yellow_from_30():
    sim = Simulation()
    sim.game("on foot")
    bg = lambda: sim.comp.layer(1, 3, "Background", "color")
    dark = bg()
    sim.comp.set_from_bridge({"sc_drugs_level": 1, "sc_drugs": 35})
    from bridge.plugins.links.companion.pages import YELLOW
    assert bg() == YELLOW and dark != YELLOW
