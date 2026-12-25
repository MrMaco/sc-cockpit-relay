"""Power pips: a ship's power from the game database, where the pips start, and the estimate while flying."""
import json

import pytest

from bridge import shippower
from bridge.shippower import Pips, ShipPower, start_levels
from conftest import foot_frame, run, ship_frame


# ---------------------------------------------------------------- a game database in small
def segments(n, least=0.0, made=False):
    amount = {"resource": "Power", "resourceAmountPerSecond": {"units": n}}
    delta = {"generation": amount} if made else {"consumption": amount, "minimumConsumptionFraction": least}
    return {"states": [{"name": "Online", "deltas": [delta, {"consumption": {"resource": "Coolant"}}]},
                       {"name": "Travelling", "deltas": [delta]}]}


class PowerCore:
    """A vehicle with a power plant of 16, two coolers, three shields (the pool powers two), a flight
    controller, radar, life support, a quantum drive (in standard units) and a mining laser on an arm."""
    struct_index = {"VehicleComponentParams": 1, "SEntityComponentDefaultLoadoutParams": 2,
                    "SItemPortContainerComponentParams": 3, "SAttachableComponentParams": 4,
                    "ItemResourceComponentParams": 5}

    def __init__(self):
        self.items = {
            "Plant": ("PowerPlant", segments(16, made=True), []),
            "Cool": ("Cooler", segments(3, 1 / 3), []),
            "Shield": ("Shield", segments(3, 1 / 3), []),
            "Flight": ("FlightController", segments(4, 0.25), []),
            "Radar": ("Radar", segments(5, 0.4), []),
            "Life": ("LifeSupportGenerator", segments(1, 1.0), []),
            "Qd": ("QuantumDrive", {"states": [{"name": "Online", "deltas": [{"minimumConsumptionFraction": 1.0,
                   "consumption": {"resource": "Power", "resourceAmountPerSecond": {"standardResourceUnits": 3.0}}}]}]}, []),
            "Arm": ("ToolArm", None, [self.entry("laser", "Laser")]),
            "Laser": ("WeaponMining", segments(1, 1.0), []),
            "Gun": ("WeaponGun", {"states": [{"name": "Online", "deltas": [{"consumption": {
                "resource": "Power", "resourceAmountPerSecond": {"standardResourceUnits": 1.0}}}]}]}, []),
        }
        self.loadout = [self.entry("plant", "Plant"), self.entry("cool_l", "Cool"), self.entry("cool_r", "Cool"),
                        self.entry("shd_1", "Shield"), self.entry("shd_2", "Shield"), self.entry("shd_3", "Shield"),
                        self.entry("flight", "Flight"), self.entry("radar", "Radar"), self.entry("life", "Life"),
                        self.entry("qd", "Qd"), self.entry("arm", "Arm"), self.entry("gun", "Gun"),
                        self.entry("nothing", "Unknown")]

    @staticmethod
    def entry(port, name):
        return {"itemPortName": port, "entityClassName": name, "loadout": {"entries": []}}

    def records_of(self, name):
        return {"EntityClassDefinition": [0, 1], "ItemResourceNetworkGlobal": [2]}.get(name, [])

    def record(self, i, depth=6):
        if i == 2:
            return {"defaultPowerDistributionParams": {"poolDefaultWeapons": 0.5, "poolDefaultEngines": 0.25,
                                                       "poolDefaultShields": 0.5, "powerDistCoolerMin": 0.5}}
        comps = [{"_ptr": "VehicleComponentParams", "_inst": 0}, {"_ptr": "SEntityComponentDefaultLoadoutParams",
                                                                  "_inst": "ship"},
                 {"_ptr": "SItemPortContainerComponentParams", "_inst": 0}]
        if i == 1:                                    # a vehicle without a power plant: left out
            return {"_record": "EntityClassDefinition.Empty", "Components": comps[:1] + [
                {"_ptr": "SEntityComponentDefaultLoadoutParams", "_inst": "none"}]}
        return {"_record": "EntityClassDefinition.ANVL_Arrow", "Components": comps}

    def find_name(self, name, depth=4):
        item = name.split(".", 1)[1]
        if item not in self.items:
            return None
        comps = [{"_ptr": "SAttachableComponentParams", "_inst": item}, {"_ptr": "SEntityComponentDefaultLoadoutParams",
                                                                         "_inst": item}]
        if self.items[item][1] is not None:
            comps.append({"_ptr": "ItemResourceComponentParams", "_inst": item})
        return {"_record": name, "Components": comps}

    def find(self, ref, depth=4):
        return None

    def instance(self, sidx, inst, depth=6):
        if sidx == 2:
            entries = self.loadout if inst == "ship" else [] if inst == "none" else self.items[inst][2]
            return {"loadout": {"entries": entries}}
        if sidx == 3:
            return {"resourceNetworkPowerPools": {"itemPools": [
                {"itemType": "WeaponGun", "poolSize": 4}, {"itemType": "Shield", "maxItemCount": 2},
                {"itemType": "FlightController", "maxItemCount": -1}, None]}}
        if sidx == 4:
            return {"AttachDef": {"Type": self.items[inst][0]}}
        if sidx == 5:
            return self.items[inst][1]
        return {}


ARROW = {"total": 16, "weapons": [0, 4], "engines": [1, 4], "shields": [2, 6], "coolers": [2, 6], "radar": [2, 5],
         "life": [1, 1], "quantum": [3, 3], "tools": [1, 1]}
HALF = {"weapons": 0.5, "engines": 0.5, "shields": 0.5, "coolers": 0.5}


def test_power_from_the_game_database():
    data = shippower.extract(PowerCore(), "build 1")
    assert data["version"] == shippower.VERSION and data["build"] == "build 1"
    assert data["defaults"] == {"weapons": 0.5, "engines": 0.25, "shields": 0.5, "coolers": 0.5}
    assert data["vehicles"] == {"ANVL_Arrow": ARROW}      # two of the three shields; the laser on its arm


def test_start_positions():
    start = start_levels(ARROW, HALF)
    assert start == {"weapons": 2, "engines": 2, "shields": 3, "coolers": 3, "radar": 4, "life": 1,
                     "quantum": 3, "tools": 1}                                  # 16 without the quantum drive
    tight = start_levels({**ARROW, "total": 12}, HALF)
    assert sum(v for k, v in tight.items() if k != "quantum") == 12
    assert tight["life"] == 1 and tight["tools"] == 1                         # the most spare gives first
    floor = start_levels({**ARROW, "total": 4}, HALF)
    assert floor["shields"] == 2 and floor["engines"] == 1                    # never below the least
    own = start_levels(ARROW, HALF, {"weapons": 4, "shields": 9, "radar": "x", "warp": 2})
    assert own["weapons"] == 4 and own["shields"] == 6 and own["radar"] == 4 and "warp" not in own


@pytest.fixture
def power(tmp_path):
    (tmp_path / "power.json").write_text(json.dumps({"version": shippower.VERSION, "defaults": HALF,
                                                     "vehicles": {"ANVL_Arrow": ARROW}}))
    return ShipPower(tmp_path / "power.json", own=tmp_path / "power.yaml")


def test_ship_power_by_class_and_own_start(power, tmp_path):
    assert power.find("ANVL_Arrow_Collector")[0] == ARROW and power.find("ANVL_Arrowx") is None
    (tmp_path / "power.yaml").write_text("ANVL_Arrow: {weapons: 4}\nANVL_Arrow_Collector: {weapons: 1}\nbad: 3\n")
    assert power.own("anvl_arrow_collector_military") == {"weapons": 1} and power.own("ANVL_Arrow") == {"weapons": 4}
    (tmp_path / "power.json").write_text(json.dumps({"version": 0, "vehicles": {}}))
    assert power.find("ANVL_Arrow") is None


ALL_ON = {name: True for name in shippower.SYSTEMS} | {"quantum": False}


def test_the_estimate_follows_the_actions(power):
    pips = Pips(power)
    pips.board("ANVL_Arrow")
    v = pips.values(ALL_ON)
    assert v["sc_pip_known"] == 1 and v["sc_pwr_total"] == 16 and v["sc_pwr_used"] == 16
    assert (v["sc_pip_wpn"], v["sc_pip_wpn_max"], v["sc_pip_wpn_min"]) == (2, 4, 0)
    assert not pips.press("pwr_wpn_up", ALL_ON)                           # no segment left
    assert pips.press("pwr_eng_down", ALL_ON) and pips.press("pwr_wpn_up", ALL_ON)
    assert pips.levels["weapons"] == 3 and pips.levels["engines"] == 1
    assert not pips.press("pwr_eng_down", ALL_ON)                         # its least
    radar_off = ALL_ON | {"radar": False}                                 # 4 segments free
    assert pips.press("pwr_shd_max", radar_off) and pips.levels["shields"] == 6
    assert pips.values(radar_off)["sc_pwr_used"] == 15                     # 3 + 1 + 6 + 3 + 1 + 1
    assert pips.press("pwr_shd_min", ALL_ON) and pips.levels["shields"] == 2
    assert pips.press("pwr_reset", ALL_ON) and pips.levels == start_levels(ARROW, HALF)
    assert not pips.press("pwr_nothing", ALL_ON) and not pips.press("gear", ALL_ON)


def test_another_ship_starts_again_and_unknown_ships_say_so(power):
    pips = Pips(power)
    pips.board("ANVL_Arrow")
    pips.press("pwr_wpn_min", ALL_ON)
    pips.board("ANVL_Arrow")                                              # the same ship: kept
    assert pips.levels["weapons"] == 0
    pips.board("RSI_Aurora_MR")
    v = pips.values(ALL_ON)
    assert v["sc_pip_known"] == 0 and v["sc_pip_wpn"] == "" and v["sc_pwr_total"] == ""
    assert not pips.press("pwr_wpn_up", ALL_ON)
    pips.board("ANVL_Arrow")
    assert pips.levels["weapons"] == 2
    assert Pips(None).values({})["sc_pip_known"] == 0


def test_the_engine_counts_the_pips(full_engine, power):
    full_engine.pips = Pips(power)
    frame = ship_frame(class_name="ANVL_Arrow")
    frame["vehicle"]["state"]["power"].update({"coolers": True, "sensors": True, "life_support": True})
    v = full_engine.process(frame, 1.0).values
    assert v["sc_pip_known"] == 1 and v["sc_pip_shd"] == 3 and v["sc_pwr_used"] == 16
    assert full_engine.on_action("pwr_shd_down")["sc_pip_shd"] == 2
    assert full_engine.on_action("pwr_shd_down") == {}                    # its least: nothing changes
    assert full_engine.process(frame, 2.0).values["sc_pip_shd"] == 2
    frame["vehicle"]["state"]["power"]["shield_generators"] = False
    assert full_engine.process(frame, 3.0).values["sc_pwr_used"] == 13             # 15 less the shields


def test_power_variables_are_described(full_engine):
    names = full_engine.variable_names()
    assert {"sc_pwr_total", "sc_pwr_used", "sc_pip_known", "sc_pip_wpn", "sc_pip_shd_min", "sc_pip_qt_max"} <= set(names)


def test_your_parts_win_over_the_factory(power, tmp_path, caplog):
    """cache/power-fit.json (the fleet page's model window): the total and the systems it has, for exactly
    that class; the log line and sc_pwr_fit say so; a broken or old file counts as none."""
    import logging

    fit = tmp_path / "power-fit.json"
    p = ShipPower(tmp_path / "power.json", own=tmp_path / "power.yaml", fit=fit)
    assert p.find("ANVL_Arrow")[0] == ARROW and p.fit("ANVL_Arrow") == {}
    fit.write_text(json.dumps({"version": 1, "ships": {"ANVL_Arrow": {
        "total": 18, "shields": [1, 3], "radar": [0, 0], "life": "x", "coolers": [4, 2], "parts": {"a": "b"}}}}))
    ship = p.find("anvl_arrow")[0]
    assert ship["total"] == 18 and ship["shields"] == [1, 3] and ship["radar"] == [0, 0] and ship["fitted"]
    assert ship["life"] == ARROW["life"] and ship["coolers"] == ARROW["coolers"]       # not a [least, most]: kept
    assert p.find("ANVL_Arrow_Collector")[0] == ARROW                                    # only that class
    caplog.set_level(logging.INFO, logger="bridge.shippower")
    pips = Pips(p)
    pips.board("ANVL_Arrow")
    assert caplog.records[-1].getMessage().endswith("(your fit, cache/power-fit.json; base)")
    v = pips.values(ALL_ON)
    assert v["sc_pwr_fit"] == 1 and v["sc_pwr_total"] == 18 and v["sc_pip_radar_max"] == 0 and v["sc_pip_shd_max"] == 3
    (tmp_path / "power.yaml").write_text("ANVL_Arrow: {weapons: 1}\n")
    pips.board("")
    pips.board("ANVL_Arrow")
    assert caplog.records[-1].getMessage().endswith("(your fit, cache/power-fit.json; your start, power.yaml; base)")
    fit.write_text("{broken")
    assert p.fit("ANVL_Arrow") == {} and "fitted" not in p.find("ANVL_Arrow")[0]
    fit.write_text(json.dumps({"version": 0, "ships": {"ANVL_Arrow": {"total": 18}}}))
    assert p.fit("ANVL_Arrow") == {}
    assert Pips(power).values({})["sc_pwr_fit"] == 0
    assert shippower.segments(4, 0.75) == (3, 4) and shippower.segments(0.6, 0) == (0, 1)


def test_the_pips_as_you_left_a_ship(power, tmp_path, caplog):
    """The game keeps a ship's pips until it is claimed; so does this, by the ship's number (a hash, from the
    plugin gamelog): the same ship starts where you left it, one it does not know at the base; RESET goes to the
    base and is kept; another class with that key does not count."""
    import logging

    last = tmp_path / "power-last.json"
    p = ShipPower(tmp_path / "power.json", last=last)
    caplog.set_level(logging.INFO, logger="bridge.shippower")
    key = shippower.ship_key("2000000001748")
    assert key == shippower.ship_key("2000000001748") and "1748" not in key and len(key) == 16
    pips = Pips(p)
    assert pips.retrieved("ANVL_Arrow", key) is False                   # not known yet
    pips.board("ANVL_Arrow")
    assert caplog.records[-1].getMessage().endswith("(base: a ship the bridge does not know yet)")
    assert pips.press("pwr_eng_down", ALL_ON) and pips.press("pwr_wpn_up", ALL_ON)
    kept = json.loads(last.read_text())["ships"][key]
    assert kept["class"] == "ANVL_Arrow" and kept["levels"]["weapons"] == 3 and kept["levels"]["engines"] == 1
    assert "2000000001748" not in last.read_text()                       # the number itself is nowhere
    pips.board("")
    assert pips.retrieved("ANVL_Arrow", key) is True
    pips.board("ANVL_Arrow")
    assert pips.levels["weapons"] == 3 and pips.levels["engines"] == 1
    assert "(as you left this ship, " in caplog.records[-1].getMessage()
    assert pips.press("pwr_reset", ALL_ON) and pips.levels == pips.start               # RESET: the base
    assert json.loads(last.read_text())["ships"][key]["levels"] == pips.start
    pips.board("")
    pips.retrieved("ANVL_Arrow", shippower.ship_key("2000000002222"))              # claimed: a new number
    pips.board("ANVL_Arrow")
    assert pips.levels == pips.start and "(base: a ship the bridge" in caplog.records[-1].getMessage()
    pips.board("")
    pips.ships.clear()                                                    # no ship from a terminal seen
    pips.board("ANVL_Arrow")
    assert caplog.records[-1].getMessage().endswith("(base)") and not pips.press("pwr_nothing", ALL_ON)
    assert p.remembered(key, "RSI_Aurora") is None                        # another class with that key
    last.write_text("{broken")
    assert p.remembered(key, "ANVL_Arrow") is None
    for i in range(shippower.LAST_KEEP + 5):
        p.remember(f"k{i}", "ANVL_Arrow", {"weapons": 1})
    ships = json.loads(last.read_text())["ships"]
    assert len(ships) == shippower.LAST_KEEP and "k0" not in ships and f"k{shippower.LAST_KEEP + 4}" in ships


def test_pw01_says_what_each_pip_key_did(power, caplog):
    """PW01: before and after, the segments in use and the total; FAIL with the reason when nothing changed.
    PW02: the line when you board. Each also as a note for the plugin checks."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.shippower")
    pips = Pips(power)
    assert not pips.press("pwr_wpn_up", ALL_ON)                           # on foot: no ship
    pips.board("ANVL_Arrow")
    assert caplog.records[-1].getMessage().startswith("PW02 OK - Power ANVL_Arrow: 16 segments, start weapons 2/4")
    for action in ("pwr_wpn_up", "pwr_eng_down", "pwr_wpn_up", "pwr_eng_down", "pwr_reset", "pwr_reset"):
        pips.press(action, ALL_ON)
    pips.press("gear", ALL_ON)                                          # not a pip key: no line
    lines = [(r.levelno, r.getMessage()) for r in caplog.records if r.getMessage().startswith("PW01")]
    ok, fail = logging.INFO, logging.WARNING
    assert lines == [
        (fail, "PW01 FAIL - power pips: weapons up: no ship with known power, no estimate"),
        (fail, "PW01 FAIL - power pips ANVL_Arrow: weapons up (estimate): nothing changed, no segment free; "
               "weapons 2 of 4, in use 16 of 16"),
        (ok, "PW01 OK - power pips ANVL_Arrow: engines down (estimate): engines 2 -> 1; in use 16 -> 15 of 16"),
        (ok, "PW01 OK - power pips ANVL_Arrow: weapons up (estimate): weapons 2 -> 3; in use 15 -> 16 of 16"),
        (fail, "PW01 FAIL - power pips ANVL_Arrow: engines down (estimate): nothing changed, already at its least; "
               "engines 1 of 4, in use 16 of 16"),
        (ok, "PW01 OK - power pips ANVL_Arrow: reset (estimate): weapons 3 -> 2, engines 1 -> 2; in use 16 -> 16 of 16"),
        (ok, "PW01 OK - power pips ANVL_Arrow: reset (estimate): already at the base; in use 16 -> 16 of 16")]
    assert [(n["code"], n["ok"], n["what"]) for n in pips.notes] == [
        ("PW01", False, "no_ship"), ("PW02", True, "base"), ("PW01", False, "full"), ("PW01", True, "moved"),
        ("PW01", True, "moved"), ("PW01", False, "least"), ("PW01", True, "reset"), ("PW01", True, "reset")]
    for _ in range(shippower.NOTES_KEEP + 5):
        pips.press("pwr_reset", ALL_ON)
    assert len(pips.notes) == shippower.NOTES_KEEP and pips.notes[-1]["n"] == pips.noted


def _salvage(op):
    frame = ship_frame(class_name="ANVL_Arrow")
    frame["vehicle"]["state"]["power"].update({"coolers": True, "sensors": True, "life_support": True})
    frame["actor"]["state"]["operator_mode"] = "ACTOR_OPERATOR_MODE_" + op
    return frame


@pytest.mark.parametrize("op", ["COMBAT", "SALVAGE", "MINING", "MISSILE", "SCANNING"])
def test_tools_take_their_share_in_every_scm_mode(full_engine, power, op):
    full_engine.pips = Pips(power)
    out, _, _ = run(full_engine, [_salvage(op)] * 3)
    assert full_engine._power_on["tools"] is True and out["sc_pwr_used"] == 16


def test_no_tools_in_nav(full_engine):
    on = full_engine._powered({"sc_pwr_main": 1}, True, "NAV")
    assert on["tools"] is False and on["quantum"] is True


def test_the_games_mode_is_taken_over_when_you_board_again(full_engine):
    """Out in salvage and aboard again in salvage: no change in the game's mode, but the bridge had gone to none."""
    e = full_engine
    _, _, t = run(e, [_salvage("SALVAGE")] * 5)
    out, _, t = run(e, [foot_frame()] * 30, start=t)
    assert e.inputs["sc_op_mode"] == "none" and out["sc_page"] == 1
    out, once, t = run(e, [_salvage("SALVAGE")] * 30, start=t)
    assert e.inputs["sc_op_mode"] == "salvage" and out["sc_page"] == 5 and once["sc_op_mode"] == "salvage"


def test_remembered_pips_are_not_raised_to_the_least(tmp_path):
    """Tools on 2 on the game's screen, 3 the least in the game files: 2 stays 2 when you board again."""
    ship = {**ARROW, "tools": [3, 3]}
    (tmp_path / "power.json").write_text(json.dumps({"version": shippower.VERSION, "defaults": HALF, "vehicles": {"ANVL_Arrow": ship}}))
    (tmp_path / "power.yaml").write_text("ANVL_Arrow: {tools: 2}\n")

    def aboard():
        pips = Pips(ShipPower(tmp_path / "power.json", own=tmp_path / "power.yaml", last=tmp_path / "last.json"))
        pips.retrieved("ANVL_Arrow", "key1")
        pips.board("ANVL_Arrow")
        return pips

    first = aboard()
    first.press("pwr_reset", ALL_ON)
    assert first.levels["tools"] == 2 and aboard().levels["tools"] == 2
