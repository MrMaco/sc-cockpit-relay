"""Plugin missions: what the contract you took can still give you in blueprints."""
import time

import pytest

from bridge.plugins.missions import owned as blueprints
from bridge.plugins.missions import Reward

DATA = {
    "contracts": [
        {"id": "c1", "title": "Claim #[Claim Number]: [Ship] Salvage Rights", "faction": "Adagio Holdings",
         "raw": "Claim #~mission(ClaimNumber): ~mission(Ship) Salvage Rights",
         "blueprints": [{"pool": "P1", "chance": 0.5}]},
        {"id": "c2", "title": "Intercept Vanduul Fleet", "raw": "Intercept Vanduul Fleet", "faction": "UEE Navy",
         "blueprints": [{"pool": "P2", "chance": 1.0}], "alt": ["Stop Vanduul Attack"]},
        {"id": "c3", "title": "Deliver Boxes", "raw": "Deliver Boxes", "faction": "Covalex", "blueprints": []},
    ],
    "pools": {"P1": [["BP_A", 1.0], ["BP_B", 1.0], ["BP_C", 2.0]], "P2": [["BP_D", 1.0]]},
    "blueprints": {"BP_A": {"name": "Corbel Helmet"}, "BP_B": {"name": "Corbel Core"}, "BP_C": {"name": "Arclight"},
                   "BP_D": {"name": "Skarnov “Raider Camo” Rifle"}, "BP_S": {"name": "Behring P4-AR"}},
    "defaults": ["BP_S"],
}


@pytest.fixture
def plugin(cfg, tmp_path):
    from pluginhost import make

    published = []
    made, _ = make(cfg, "missions", published=published)
    p = made[0]
    p._next_files = float("inf")                 # no files of the project: the test gives its own
    p.reward = Reward(DATA)
    p.store = blueprints.Store(tmp_path / "blueprints.json")
    p.store.data["got"]["Corbel Helmet"] = {"t": "2026-11-22T15:54:46Z", "from": ""}
    p.out = published
    return p


def last(p):
    out = {}
    for values, _ in p.out:
        out.update(values)
    return out


def step(p):
    p._next = 0
    p.tick(time.monotonic())
    return last(p)


def test_a_contract_you_accept_shows_what_it_can_still_give(plugin):
    v = step(plugin)
    assert v["sc_mission"] == "" and v["sc_bp_owned"] == 2 and v["sc_missions_open"] == 0   # Corbel Helmet + the start
    plugin.mission_note(1.0, "Contract Accepted", "Claim #15719: Origin 890 Jump Salvage Rights", "m1", 0.0)
    v = step(plugin)
    assert v["sc_mission"] == "Claim #15719: Origin 890 Jump Salvage Rights" and v["sc_mission_known"] == 1
    assert (v["sc_mission_giver"], v["sc_mission_bp_all"], v["sc_mission_bp_new"]) == ("Adagio Holdings", 3, 2)
    assert v["sc_mission_bp_chance"] == 38                  # 0.5 × (1 + 2) / 4: Corbel Helmet is yours
    assert v["sc_mission_bp_names"] == "Corbel Core, Arclight" and v["sc_missions_open"] == 1

    plugin.mission_note(2.0, "Contract Accepted", "Stop Vanduul Attack", "m2", 0.0)     # a step's own title
    v = step(plugin)
    assert v["sc_mission"] == "Stop Vanduul Attack" and v["sc_mission_bp_new"] == 1 and v["sc_mission_bp_chance"] == 100
    assert v["sc_missions_open"] == 2 and v["sc_missions_bp_new"] == 3

    plugin.mission_note(3.0, "Contract Complete", "Stop Vanduul Attack", "m2", 0.0)
    plugin.mission_note(3.5, "Received Blueprint", 'Skarnov "Raider Camo" Rifle', "", 0.0)
    v = step(plugin)
    assert v["sc_mission"].startswith("Claim #15719") and v["sc_bp_last"] == 'Skarnov "Raider Camo" Rifle'
    assert v["sc_bp_owned"] == 3 and v["sc_bp_session"] == 1 and v["sc_missions_bp_new"] == 2

    plugin.mission_note(4.0, "Mission Ended", "MISSION_STATE_ABANDONED", "m1", 0.0)
    v = step(plugin)
    assert v["sc_mission"] == "" and v["sc_missions_open"] == 0 and v["sc_mission_bp_all"] == 0


def test_unknown_titles_a_new_game_and_the_tracked_contract(plugin):
    plugin.mission_note(1.0, "Contract Accepted", "A Call to Arms", "m1", 0.0)
    v = step(plugin)
    assert v["sc_mission"] == "A Call to Arms" and v["sc_mission_known"] == 0 and v["sc_mission_bp_all"] == 0
    plugin.mission_note(2.0, "Log Start", "", "", 0.0)                # the game started again
    v = step(plugin)
    assert v["sc_mission"] == "" and v["sc_missions_open"] == 0
    with plugin.host.lock:
        plugin.host.engine.last["sc_contract_title"] = "Intercept Vanduul Fleet"     # 5.0: the tracked one
    v = step(plugin)
    assert v["sc_mission"] == "Intercept Vanduul Fleet" and v["sc_mission_bp_new"] == 1
    plugin.store.tick("BP_D", True)
    plugin.dirty = True
    assert step(plugin)["sc_mission_bp_new"] == 0
    assert plugin.status()["missions"]["open"] == 0


def test_only_changes_go_out(plugin):
    step(plugin)
    n = len(plugin.out)
    step(plugin)
    assert len(plugin.out) == n                                        # nothing new: nothing sent
    plugin.mission_note(1.0, "Contract Accepted", "Deliver Boxes", "m1", 0.0)
    step(plugin)
    sent = plugin.out[-1][0]
    assert sent["sc_mission"] == "Deliver Boxes" and "sc_bp_owned" not in sent
