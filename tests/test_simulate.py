"""Test run of all automatic states and work modes (bridge/simulate.py)."""
import pytest

from bridge import config
from bridge.simulate import Expr, Simulation, report
from conftest import needs_schema


def ev(src, **vars_):
    return Expr(lambda ref: vars_.get(ref.split(":", 1)[1])).eval(src)


@pytest.mark.parametrize("src,vars_,want", [
    ("$(custom:a) == 1 ? 'yes' : 'no'", {"a": 1}, "yes"),
    ("$(custom:a) == 1 ? 'yes' : 'no'", {"a": "1"}, "yes"),           # loose comparison as in JavaScript
    ("$(custom:a) === ''", {"a": 0}, False),
    ("$(custom:a) == ''", {"a": 0}, True),
    ("$(custom:a) != 'none' && $(custom:a) != '' ? 0xf1c40f : 0x404040", {"a": "missile"}, 0xF1C40F),
    ("`LIM ${round($(custom:f) * 100 / 256)}%`", {"f": 192}, "LIM 75%"),
    ("$(custom:a) == 1 ? 1 : ($(custom:b) == 1 ? 4 : ($(custom:m) == 'NAV' ? 3 : 2))", {"a": 0, "b": 0, "m": "NAV"}, 3),
    ("blink(300) ? 1 : 2", {}, 2),
])
def test_expression_subset(src, vars_, want):
    assert ev(src, **vars_) == want


@needs_schema    # the test run sends LIVE frames
def test_all_auto_modes_switch_and_data_is_processed():
    results = Simulation(config.load()).run()
    assert all(r.ok for r in results), "\n" + report(results)
    steps = {r.step for r in results}
    assert {"On foot", "Switch to NAV in the game", "In a turret", "MISSILES: AUTO",
            "Game to NAV, automatic off", "MINING: AUTO on foot (sends nothing)"} <= steps


def test_simulation_catches_a_trigger_that_ignores_manual_mode():
    """Check on the check: without the trigger's condition the test run must fail."""
    sim = Simulation(config.load())
    sim.comp.trigger["condition"][0]["options"]["expression"]["value"] = "1 == 1"
    failed = {r.step for r in sim.run() if not r.ok}
    assert "Game to NAV, automatic off" in failed


def test_simulation_catches_wrong_auto_choice():
    sim = Simulation(config.load())
    sim.runner.actions["auto_mode"].choose["NAV"] = "guns_mode"
    failed = {r.step for r in sim.run() if not r.ok}
    assert "SCAN: AUTO in NAV" in failed
