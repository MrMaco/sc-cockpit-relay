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


def test_on_foot_page_shows_rad_and_drugs_and_food_and_drink():
    """RAD and DRUGS share a key (Manuel, 25-12-2026); the key next to it shows nutrition and hydration."""
    sim = Simulation()
    sim.game("on foot")
    assert sim.comp.layer(1, 2, "RAD name") == "RAD" and sim.comp.layer(1, 2, "DRUGS name") == "DRUGS"
    assert sim.comp.layer(1, 2, "RAD number") == "0" and sim.comp.layer(1, 2, "DRUGS number") == "0%"
    sim.comp.set_from_bridge({"sc_hunger": 22, "sc_thirst": 23})
    assert sim.comp.layer(1, 3, "FOOD number") == "22%" and sim.comp.layer(1, 3, "DRINK number") == "23%"
    from bridge.plugins.links.companion.pages import BLUE, GREEN, ORANGE
    assert sim.comp.layer(1, 3, "FOOD", "color") == ORANGE and sim.comp.layer(1, 3, "DRINK", "color") == ORANGE
    sim.comp.set_from_bridge({"sc_hunger": 80, "sc_thirst": 64})
    assert sim.comp.layer(1, 3, "FOOD", "color") == GREEN and sim.comp.layer(1, 3, "DRINK", "color") == BLUE


def test_drugs_half_is_yellow_from_30():
    sim = Simulation()
    sim.game("on foot")
    bg = lambda: sim.comp.layer(1, 2, "DRUGS back", "color")
    rad = lambda: sim.comp.layer(1, 2, "RAD back", "color")
    dark, rad_dark = bg(), rad()
    sim.comp.set_from_bridge({"sc_drugs_level": 1, "sc_drugs": 35})
    from bridge.plugins.links.companion.pages import BLACK, ORANGE, YELLOW
    assert bg() == YELLOW and dark != YELLOW and rad() == rad_dark          # only the drugs half
    assert sim.comp.layer(1, 2, "DRUGS number", "color") == BLACK and sim.comp.layer(1, 2, "DRUGS number") == "35%"
    sim.comp.set_from_bridge({"sc_rad_level": 1, "sc_radiation": 3.42})
    assert rad() == ORANGE and sim.comp.layer(1, 2, "RAD number") == "3.4"
