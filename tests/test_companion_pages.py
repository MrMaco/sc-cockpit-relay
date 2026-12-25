"""Checks of the generated Razer pages (structure, actions and variables)."""
import json
import re

from bridge.plugins.links.companion import pages as cp
from bridge import config
from bridge.engine import COMPANION_VARIABLES
from bridge.keyboard import load_actions

from conftest import ROOT

# Required fields per layer type (like CreateElementOfType in Companion 5.1.3)
REQUIRED = {
    "box": {"id", "name", "usage", "type", "enabled", "opacity", "x", "y", "width", "height", "rotation", "color",
            "cornerRadius", "borderWidth", "borderColor", "borderPosition"},
    "text": {"id", "name", "usage", "type", "enabled", "opacity", "x", "y", "width", "height", "rotation", "text",
             "color", "halign", "valign", "fontsize", "fontsizeAllowShrink", "font", "weight", "styles", "outlineColor"},
    "canvas": {"id", "name", "usage", "type", "decoration", "showStatusIcons"},
}


def all_controls(data):
    for row, cols in data["page"]["controls"].items():
        for col, ctl in cols.items():
            yield int(row), int(col), ctl


def entities(ctl):
    for step in ctl["steps"].values():
        for acts in step["action_sets"].values():
            yield from acts


import pytest


@pytest.mark.parametrize("page", list(cp.PAGES))
def test_page_structure(page):
    data = cp.build_page_export(page)
    assert data["version"] == 12 and data["type"] == "page"
    assert data["instances"][cp.CONN]["moduleId"] == "generic-http"
    cells = {(r, c) for r, c, _ in all_controls(data)}
    if page == "scm":
        assert {(r, c) for r in range(3) for c in range(2, 6)} <= cells  # all 12 LCD keys
    assert {(3, c) for c in range(8)} <= cells                          # 8 round buttons
    assert {(r, c) for r in range(3) for c in (0, 7)} <= cells          # 6 dials
    for r, c, ctl in all_controls(data):
        assert ctl["type"] == "button-layered"
        layers = ctl["style"]["layers"]
        assert layers[0]["type"] == "canvas"
        ids = [layer["id"] for layer in layers]
        assert len(ids) == len(set(ids)), (r, c)
        for layer in layers:
            missing = REQUIRED[layer["type"]] - set(layer)
            assert not missing, (r, c, layer["name"], missing)
        for e in entities(ctl):
            assert e["connectionId"] in ("internal", cp.CONN)
            assert all(set(opt) == {"value", "isExpression"} for opt in e["options"].values())
        if c in (0, 7) and r < 3:
            assert ctl["options"]["rotaryActions"] is True
            sets = ctl["steps"]["0"]["action_sets"]
            assert "rotate_left" in sets and "rotate_right" in sets
            if ctl["options"]["notes"] != "free":
                assert sets["rotate_left"] or sets["rotate_right"] or sets["down"]
        if r == 3:  # the LED follows the layer with usage 'color'
            assert any(layer.get("usage") == "color" and layer["type"] == "box" for layer in layers)


@pytest.mark.parametrize("page", list(cp.PAGES))
def test_page_uses_existing_actions_and_variables(full_engine, page):
    data = cp.build_page_export(page)
    actions = load_actions(config.load_yaml(ROOT / "bindings" / "razer.yaml"))
    used = set()
    for _, _, ctl in all_controls(data):
        for e in entities(ctl):
            if e["definitionId"] == "post":
                url = e["options"]["url"]["value"]
                assert url.startswith("http://127.0.0.1:8766/")
                m = re.match(r".*/key/([a-z0-9_]+)(/down|/up)?$", url)
                assert m, f"a button that is not a key: {url}"
                used.add(m.group(1))
    assert used - set(actions) == set(), "action missing in bindings/razer.yaml"
    known = set(full_engine.variable_names()) | set(COMPANION_VARIABLES)
    referenced = set()
    for _, expr in cp.iter_expressions(data):
        custom = set(re.findall(r"\$\(custom:(\w+)\)", expr))
        module = set(re.findall(r"\$\(scb:(\w+)\)", expr))
        assert custom <= set(COMPANION_VARIABLES), "a bridge value as a custom variable: the module has it"
        assert not module & set(COMPANION_VARIABLES), "Companion keeps this one: a custom variable"
        assert re.findall(r"\$\((\w+):", expr) == [s for s in re.findall(r"\$\((\w+):", expr)
                                                       if s in ("custom", "scb", "this")]
        referenced |= custom | module
        assert "\\n" not in expr                      # Companion does not convert \n in expressions
        assert '" +' not in expr and "' +" not in expr  # + adds, it does not join text
    assert referenced - known == set(), "unknown variable in an expression"


def test_exit_eject_timing():
    data = cp.build_page_export("scm")
    ctl = data["page"]["controls"]["1"]["5"]
    step = ctl["steps"]["0"]
    assert step["options"]["runWhileHeld"] == [1500]
    urls = {k: [e["options"]["url"]["value"] for e in v if e["definitionId"] == "post"]
            for k, v in step["action_sets"].items()}
    assert urls["up"] == ["http://127.0.0.1:8766/key/exit"]
    assert urls["1501"] == ["http://127.0.0.1:8766/key/eject"]
    assert urls["1500"] == []                        # holding only arms the warning


def test_power_is_two_step():
    ctl = cp.build_page_export("scm")["page"]["controls"]["0"]["2"]
    assert len(ctl["steps"]) == 2
    first = [e["definitionId"] for e in ctl["steps"]["0"]["action_sets"]["down"]]
    second = [e["options"].get("url", {}).get("value") for e in ctl["steps"]["1"]["action_sets"]["down"]]
    assert first == ["wait", "bank_current_step"]
    assert second == ["http://127.0.0.1:8766/key/power"]


def test_reproducible(tmp_path):
    a, b = cp.build_page_export("scm"), cp.build_page_export("scm")
    assert a == b
    cp.write(a, tmp_path / "x.companionconfig")
    assert (tmp_path / "x.companionconfig").read_bytes()[:2] == b"\x1f\x8b"


def test_full_export_with_trigger(full_engine):
    from bridge.plugins.links.companion import variables as cv

    data = cp.build_full_export("loupedeck:TEST", cv.build_export(full_engine, kept_only=True))
    assert data["type"] == "full" and set(data["pages"]) == {str(n) for _, n, _ in cp.PAGES.values()}
    assert set(data["custom_variables"]) == set(COMPANION_VARIABLES)   # the rest comes from the module
    trig = data["triggers"]["scbridge_page"]
    assert trig["events"] == [{"id": trig["events"][0]["id"], "type": "variable_changed", "enabled": True,
                               "options": {"variableId": "scb:sc_page"}}]
    act = trig["actions"][0]
    assert act["definitionId"] == "set_page" and act["options"]["surfaceId"]["value"] == "loupedeck:TEST"
    assert act["options"]["page"] == {"value": "$(scb:sc_page)", "isExpression": True}
    # page numbers equal to config.yaml, so sc_page is right
    pages = config.load()["pages"]
    assert {k: n for k, (_, n, _) in cp.PAGES.items()} == pages


def test_mode_keys_set_op_mode_and_page():
    ctl = cp.build_page_export("work")["page"]["controls"]["0"]["3"]   # MINING
    acts = ctl["steps"]["0"]["action_sets"]["down"]
    assert acts[0]["options"]["url"]["value"].endswith("/key/mining_mode")
    assert [a["definitionId"] for a in acts[1:]] == ["custom_variable_set_value", "custom_variable_set_value", "set_page"]
    assert acts[1]["options"]["value"]["value"] == "mining" and acts[3]["options"]["page"]["value"] == 6


def test_scm_has_landing_and_kiezer_has_no_raket():
    scm = cp.build_page_export("scm")["page"]["controls"]
    urls = [e["options"]["url"]["value"] for e in entities(scm["0"]["5"]) if e["definitionId"] == "post"]
    assert urls == ["http://127.0.0.1:8766/key/landing_atc"]
    nav = cp.build_page_export("nav")
    assert not any("landing_atc" in str(ctl) for _, _, ctl in all_controls(nav))
    work = cp.build_page_export("work")
    assert not any("missile_mode" in str(ctl) for _, _, ctl in all_controls(work))
    assert work["page"]["name"] == "WORK"


def test_turret_prev_next_on_same_row_outside():
    ctl = cp.build_page_export("turret")["page"]["controls"]
    url = lambda r, col: [e["options"]["url"]["value"] for e in entities(ctl[str(r)][str(col)])][0]
    assert url(1, 2).endswith("/key/turret_prev") and url(1, 5).endswith("/key/turret_next")


@pytest.mark.parametrize("page,cell", [("salvage", (0, 5)), ("mining", (0, 5)), ("missile", (0, 5)),
                                       ("refuel", (0, 5)), ("work", (0, 5)), ("scan", (0, 5))])
def test_auto_key_replaces_guns(page, cell):
    ctl = cp.build_page_export(page)["page"]["controls"][str(cell[0])][str(cell[1])]
    acts = list(entities(ctl))
    assert acts[0]["options"]["url"]["value"].endswith("/key/auto_mode")
    sets = {a["options"]["name"]["value"]: a["options"]["value"] for a in acts
            if a["definitionId"] == "custom_variable_set_value"}
    assert sets["sc_auto_page"] == {"value": "1", "isExpression": True}
    assert sets["sc_op_mode"]["value"] == "none"
    assert acts[-1]["definitionId"] == "set_page" and acts[-1]["options"]["page"]["isExpression"]


def test_modus_button_turns_auto_off_and_trigger_respects_it():
    ctl = cp.build_page_export("scm")["page"]["controls"]["3"]["0"]
    acts = list(entities(ctl))
    assert acts[0]["definitionId"] == "custom_variable_set_value"
    assert acts[0]["options"]["name"]["value"] == "sc_auto_page" and acts[0]["options"]["value"]["value"] == "0"
    assert acts[1]["definitionId"] == "set_page" and acts[1]["options"]["page"]["value"] == 9
    cond = cp.page_trigger("x")["condition"]
    assert cond[0]["definitionId"] == "check_expression"
    assert cond[0]["options"]["expression"]["value"] == "$(custom:sc_auto_page) == 1"
    # no page has a GUNS key anymore
    for page in cp.PAGES:
        data = cp.build_page_export(page)
        assert not any("'GUNS'" in str(ctl) for _, _, ctl in all_controls(data))


def _down(ctl):
    return ctl["steps"]["0"]["action_sets"]["down"]


@pytest.mark.parametrize("page,cell", [("work", (1, 5)), ("salvage", (1, 5)), ("mining", (1, 5)), ("scan", (0, 2)),
                                       ("nav", (1, 5))])
def test_scan_is_a_mode_with_its_own_page(page, cell):
    acts = _down(cp.build_page_export(page)["page"]["controls"][str(cell[0])][str(cell[1])])
    assert acts[0]["options"]["url"]["value"].endswith("/key/scan_mode")
    assert acts[1]["options"]["value"]["value"] == "scan"
    assert acts[-1]["definitionId"] == "set_page" and acts[-1]["options"]["page"]["value"] == 10


def test_scan_hold_key_presses_and_releases():
    ctl = cp.build_page_export("scan")["page"]["controls"]["0"]["4"]
    sets = ctl["steps"]["0"]["action_sets"]
    assert [a["options"]["url"]["value"] for a in sets["down"]] == ["http://127.0.0.1:8766/key/scan_target/down"]
    assert [a["options"]["url"]["value"] for a in sets["up"]] == ["http://127.0.0.1:8766/key/scan_target/up"]


def test_scan_page_switches_to_mining_and_salvage():
    ctl = cp.build_page_export("scan")["page"]["controls"]
    assert _down(ctl["1"]["2"])[0]["options"]["url"]["value"].endswith("/key/mining_mode")
    assert _down(ctl["1"]["3"])[0]["options"]["url"]["value"].endswith("/key/salvage_mode")


def test_nav_has_ping_and_caution_instead_of_landed():
    ctl = cp.build_page_export("nav")["page"]["controls"]
    assert _down(ctl["0"]["3"])[0]["options"]["url"]["value"].endswith("/key/radar_ping")
    assert "sc_caution_text" in str(ctl["2"]["5"])
    assert "LANDED" not in str(ctl)


# Recognise recurring keys by something only that key has.
FINGERPRINTS = {
    "SHLD | HULL": "Hull frame", "SPD · G": "G-safe border", "H2 | QT": "H2 left, quantum fuel right",
    "CAUTION": "sc_caution_text", "MISL": "Missile warning", "ALTITUDE": "Altitude: radar altitude",
    "CM · PANIC": "/key/panic", "ENGINES": "/key/engines", "AUTO": "/key/auto_mode", "PING": "/key/radar_ping",
    "SCAN → 10": "/key/scan_mode", "STOP": "/key/speed_zero", "JETTISON": "/key/jettison_cargo",
}


def test_recurring_keys_have_one_fixed_place():
    places: dict[str, set] = {}
    for page in cp.PAGES:
        if page == "scan":          # on its own page SCAN sits top left as the mode key
            skip = {"SCAN → 10"}
        else:
            skip = set()
        for r, col, ctl in all_controls(cp.build_page_export(page)):
            if r == 3 or col in (0, 1, 6, 7):
                continue
            s = str(ctl)
            for name, mark in FINGERPRINTS.items():
                if name not in skip and mark in s:
                    places.setdefault(name, set()).add((r, col))
    wrong = {k: v for k, v in places.items() if len(v) != 1}
    assert wrong == {}, wrong
    assert places["SHLD | HULL"] == {(2, 2)} and places["CAUTION"] == {(2, 5)} and places["AUTO"] == {(0, 5)}
    assert places["H2 | QT"] == places["MISL"] == {(2, 4)}


@pytest.mark.parametrize("page", ["scm", "nav", "missile", "refuel", "work", "scan"])
def test_info_row_is_the_same(page):
    row = cp.build_page_export(page)["page"]["controls"]["2"]
    assert "Hull frame" in str(row["2"]) and "G-safe border" in str(row["3"]) and "sc_caution_text" in str(row["5"])


def test_strip_values_are_shown_on_keys():
    """In slider mode the Razer draws no text on the strips; the values are on keys."""
    scm = cp.build_page_export("scm")["page"]["controls"]
    assert "`LIM ${round($(scb:sc_strip_left)" in str(scm["2"]["3"])
    mining = cp.build_page_export("mining")["page"]["controls"]
    assert "`PWR ${round($(scb:sc_strip_right)" in str(mining["0"]["4"])
    assert any(a["options"]["url"]["value"].endswith("/key/laser") for a in _down(mining["0"]["4"]))
    salvage = cp.build_page_export("salvage")["page"]["controls"]
    assert "`RANGE ${round($(scb:sc_strip_right)" in str(salvage["0"]["3"])


@pytest.mark.parametrize("page,cell", [("scm", (0, 0)), ("turret", (1, 7))])
def test_target_knob_press_is_nearest_hostile(page, cell):
    ctl = cp.build_page_export(page)["page"]["controls"][str(cell[0])][str(cell[1])]
    assert [a["options"]["url"]["value"] for a in _down(ctl)] == ["http://127.0.0.1:8766/key/closest_hostile"]


def test_emote_pages_hold_every_emote_once():
    razer = config.load_yaml(ROOT / "bindings" / "razer.yaml")["actions"]
    emotes = {n for n, e in razer.items() if str((e or {}).get("sc_action", "")).startswith("player_emotes/")}
    placed = []
    for n in range(1, 5):
        ctl = cp.build_page_export(f"emotes{n}")["page"]["controls"]
        for r in range(3):
            for col in range(2, 6):
                for a in _down(ctl[str(r)][str(col)]):
                    m = re.match(r".*/key/(emote_[a-z_]+)$", a["options"].get("url", {}).get("value", ""))
                    if m:
                        placed.append(m.group(1))
        nxt = _down(ctl["2"]["4"])[-1]
        assert nxt["definitionId"] == "set_page" and nxt["options"]["page"]["value"] == cp.EMOTE_PAGES[n % 4]
        back = _down(ctl["2"]["5"])
        assert back[0]["options"]["name"]["value"] == "sc_auto_page" and back[-1]["definitionId"] == "set_page"
    assert sorted(placed) == sorted(emotes) and len(placed) == 40


@pytest.mark.parametrize("page,cell", [("on_foot", (2, 5)), ("work", (1, 3))])
def test_emotes_key_opens_the_first_emote_page(page, cell):
    acts = _down(cp.build_page_export(page)["page"]["controls"][str(cell[0])][str(cell[1])])
    assert acts[-1]["definitionId"] == "set_page" and acts[-1]["options"]["page"]["value"] == 11


@pytest.mark.parametrize("state,page", [
    ({}, 1),                                                          # game off / nothing known: ON FOOT
    ({"sc_on_foot": 1}, 1),
    ({"sc_master_mode": "SCM"}, 2), ({"sc_master_mode": "STEALTH"}, 2), ({"sc_vehicle_type": "ground"}, 2),
    ({"sc_master_mode": "NAV"}, 3),
    ({"sc_in_turret": 1, "sc_master_mode": "SCM"}, 4),
])
def test_auto_and_back_fall_back_to_on_foot(state, page):
    from bridge.simulate import Expr

    values = {"sc_on_foot": 0, "sc_in_turret": 0, "sc_master_mode": "", "sc_vehicle_type": "", **state}
    expr = Expr(lambda ref: values.get(ref.partition(":")[2]))
    assert expr.eval(str(cp.base_page())) == page
    work_back = _down(cp.build_page_export("work")["page"]["controls"]["1"]["4"])[-1]
    assert work_back["options"]["page"]["value"] == str(cp.base_page())


def test_on_foot_has_radiation_and_drugs_on_one_key_and_food_and_drink():
    """ON FOOT (Manuel, 25-12-2026): RAD and DRUGS share a key, each half its own colour; the freed key shows
    nutrition and hydration as the game's HUD does; HELMET and OXYGEN stay."""
    data = cp.build_page_export("on_foot")
    cells = {(r, c): ctl for r, c, ctl in all_controls(data)}
    names = lambda cell: [layer["name"] for layer in cells[cell]["style"]["layers"]]
    text = lambda cell: json.dumps(cells[cell])
    assert {"RAD back", "DRUGS back", "RAD number", "DRUGS number"} <= set(names((1, 2)))
    assert "sc_rad_level" in text((1, 2)) and "sc_drugs_level" in text((1, 2)) and "sc_radiation" in text((1, 2))
    assert {"FOOD", "DRINK", "FOOD number", "DRINK number"} <= set(names((1, 3)))
    assert "sc_hunger" in text((1, 3)) and "sc_thirst" in text((1, 3)) and "< 30" in text((1, 3)) and "< 15" in text((1, 3))
    assert "HELMET" in text((0, 2)) and "OXYGEN" in text((2, 3)) and "sc_o2" in text((2, 3))
