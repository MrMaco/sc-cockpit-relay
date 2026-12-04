"""bindings.py phase 3b step 2: routes for the Razer (js3 or keyboard) and reading them."""
import xml.etree.ElementTree as ET

import pytest

from bridge import bindings as b
from bridge import config, keyboard
from bridge.scdata import ActionInfo

from conftest import DATA, ROOT

STICKS = {"devices": {"left": "Thrustmaster T.16000M", "right": "Logitech Extreme 3D"},
          "left": {"button4": ["v_invoke_ping"], "button7": []}}   # 7: gear in the sample, becomes free


def info(am, name, kb=(), js=(), threshold=-1.0):
    return ActionInfo(am, name, name, "", "", {"keyboard": list(kb), "mouse": [], "joystick": list(js), "gamepad": []},
                      threshold)


DEFAULTS = {(i.actionmap, i.name): i for i in [
    info("spaceship_movement", "v_toggle_landing_system", kb=["n"]),
    info("spaceship_movement", "v_vtol_toggle", kb=["k"], js=["button12"]),
    info("spaceship_movement", "v_afterburner", kb=["lshift"], js=["button8"]),
    info("spaceship_movement", "v_toggle_jump_request"),
    info("spaceship_movement", "v_pitch", js=["y"]),
    info("spaceship_general", "v_toggle_all_doors"),
    info("spaceship_defensive", "v_weapon_countermeasure_decoy_launch", kb=["h"], js=["button3"]),
    info("spaceship_targeting_advanced", "v_target_cycle_hostile_fwd", kb=["5"]),
    info("spaceship_targeting_advanced", "v_target_cycle_hostile_reset", kb=["5"]),
    info("spaceship_targeting_advanced", "v_target_cycle_attacker_reset", kb=["4"]),
    info("spaceship_targeting_advanced", "v_target_cycle_attacker_fwd", kb=["4"]),
    info("spaceship_view", "v_view_cycle_fwd", kb=["rctrl+np_1"]),
    info("spaceship_mining", "v_toggle_mining_laser_fire", kb=["mouse1"], js=["button1"]),
    info("spaceship_radar", "v_invoke_ping", kb=["tab"]),
    info("player", "holster", kb=["r"], threshold=0.5),
    info("vehicle_driver", "v_brake"),
    info("vehicle_driver", "v_pitch"),
    info("default", "ui_select", js=["button1"]),
    info("spaceship_movement", "v_ifcs_speed_limiter_abs"),
    info("spaceship_mining", "v_mining_throttle", js=[]),
]}
DEFAULTS[("spaceship_mining", "v_mining_throttle")].option_group = "mining_throttle"

RAZER = {"axes": {"x": {"sc_action": "spaceship_movement/v_ifcs_speed_limiter_abs"},
                  "y": {"sc_action": "spaceship_mining/v_mining_throttle", "invert": False},
                  "z": {"sc_action": ""}},
         "actions": {
    "gear": {"key": "rctrl+np_1", "sc_action": "spaceship_movement/v_toggle_landing_system"},
    "vtol": {"key": "rctrl+np_5", "sc_action": "spaceship_movement/v_vtol_toggle"},
    "doors": {"key": "rctrl+np_3", "sc_action": "spaceship_general/v_toggle_all_doors"},
    "decoy": {"key": "rctrl+np_6", "sc_action": "spaceship_defensive/v_weapon_countermeasure_decoy_launch"},
    "hostile": {"button": 9, "sc_action": "spaceship_targeting_advanced/v_target_cycle_attacker_reset"},
    "laser": {"key": "rctrl+lalt+np_divide", "sc_action": "spaceship_mining/v_toggle_mining_laser_fire"},
    "radar_ping": {"button": 47, "sc_action": "spaceship_radar/v_invoke_ping"},
    "crew_ping": {"button": 15, "sc_action": "spaceship_radar/v_invoke_ping"},
    "holster": {"button": 1, "sc_action": "player/holster"},
    "medpen": {"key": "rctrl+lalt+end", "sc_action": ""},
    "panic": {"sequence": [{"action": "decoy"}]},
}}


def root():
    return ET.parse(DATA / "actionmaps_sample.xml").getroot()


def plan(r=None, sticks=STICKS, razer=RAZER):
    r = r if r is not None else root()
    stick_changes, _ = b.plan_sticks(r, sticks, defaults=DEFAULTS)
    b.apply_changes(r, stick_changes)
    return r, *b.plan_razer(r, razer, DEFAULTS, sticks)


def test_routes_follow_the_rules():
    _, changes, routes, notes = plan()
    k = {n: (r.kind, r.value) for n, r in routes.items()}
    assert k["gear"] == ("button", 1)                         # has a default key: js3, n stays
    assert k["doors"] == ("key", "rctrl+np_2")               # no key: own combination (np_1 is the game's)
    assert k["decoy"] == ("key_game", "h")                    # on a stick (js1 default): the game's key
    assert k["vtol"] == ("key_game", "k")                     # a default button on js1 also counts as 'on a stick'
    assert k["hostile"][0] == "key"                           # on the hat, and '5' is not unique
    assert k["laser"][0] == "key"                             # on a stick, mouse1 cannot go through the keyboard
    assert k["radar_ping"] == k["crew_ping"] == ("key_game", "tab")   # ping is on left 4
    assert routes["holster"].hold_ms == 650                   # delayed_press_medium: 0,5 s + marge
    assert k["medpen"] == ("off", None)
    assert "panic" not in routes                               # sequences use the routes of their steps
    assert any("mouse" in n and "mining_laser_fire" in n for n in notes)
    assert any("the key 4 is dropped" in n for n in notes)
    news = {(c.action, c.new) for c in changes}
    assert ("v_toggle_landing_system", "js3_button1") in news
    assert ("v_toggle_all_doors", "kb1_rctrl+np_2") in news
    assert not any(c.action == "v_weapon_countermeasure_decoy_launch" for c in changes)


def test_razer_never_takes_a_stick_slot():
    r, changes, routes, _ = plan()
    for c in changes:
        assert c.device in ("kb", "opt") or (c.new or "").startswith("js3_") or c.new is None, c


def test_strips_get_their_axes():
    r, changes, _, _ = plan()
    news = {(c.action, c.new) for c in changes}
    assert ("v_ifcs_speed_limiter_abs", "js3_x") in news
    assert ("v_mining_throttle", "js3_y") in news
    assert ("mining_throttle", "0") in news                     # the game inverts the mining axis by default
    b.apply_changes(r, changes)
    opt = b.js_options(r, 3)
    assert opt.find("mining_throttle").get("invert") == "0"
    assert b.plan_razer(r, RAZER, DEFAULTS, STICKS)[0] == []


def test_combos_avoid_keys_in_use():
    r = root()
    am = next(a for a in r.iter("actionmap") if a.get("name") == "spaceship_movement")
    ET.SubElement(ET.SubElement(am, "action", {"name": "v_toggle_jump_request"}), "rebind", {"input": "kb1_rctrl+np_2"})
    _, _, routes, _ = plan(r)
    # rctrl+np_1 is a default key of the game; an own binding on a POOL combination counts as 'the bridge's'
    assert routes["doors"].value == "rctrl+np_2"
    assert all(rt.value != "rctrl+np_1" for rt in routes.values())


def test_apply_then_nothing_left_and_stale_bindings_go():
    r, changes, routes, _ = plan()
    b.apply_changes(r, changes)
    again = b.plan_razer(r, RAZER, DEFAULTS, STICKS)
    assert again[0] == []
    # action no longer in razer.yaml: its js3 button goes, the default applies again
    smaller = {"actions": {k: v for k, v in RAZER["actions"].items() if k != "gear"}}
    changes2, _, _ = b.plan_razer(r, smaller, DEFAULTS, STICKS)
    gone = [c for c in changes2 if c.action == "v_toggle_landing_system"]
    assert gone and gone[0].new is None
    b.apply_changes(r, changes2)
    act = b.find_action(b.action_index(r), "spaceship_movement", "v_toggle_landing_system")
    assert b.js_rebind(act) is None


def test_default_js1_bindings_on_listed_buttons_are_freed():
    sticks = {"devices": STICKS["devices"], "left": {"button1": ["v_afterburner"]}}
    changes, _ = b.plan_sticks(root(), sticks, defaults=DEFAULTS)
    freed = {(c.action, c.new) for c in changes}
    assert ("v_toggle_mining_laser_fire", "js1_ ") in freed     # default js1_button1, not wanted
    assert not any(c.action == "ui_select" for c in changes)     # menu actions stay


def test_errors():
    with pytest.raises(b.BindingsError, match="default profile"):
        b.plan_razer(root(), RAZER, None, STICKS)
    with pytest.raises(b.BindingsError, match="default profile"):
        b.plan_razer(root(), {"actions": {"x": {"button": 1, "sc_action": "player/does_not_exist"}}}, DEFAULTS, STICKS)


def test_routes_file_overlays_razer_yaml(tmp_path):
    _, _, routes, _ = plan()
    text = b.routes_yaml(routes)
    path = tmp_path / "razer_routes.yaml"
    path.write_text(text, encoding="utf-8")
    acts = keyboard.load_actions(RAZER, 56, config.load_yaml(path))
    assert acts["gear"].button == 1 and acts["gear"].key is None
    assert acts["decoy"].key == ["h"] and acts["decoy"].button is None
    assert acts["holster"].hold_ms == 650
    assert acts["medpen"].off and not acts["medpen"].key
    assert acts["panic"].sequence
    assert b.routes_body(text) == b.routes_body(b.routes_yaml(routes))   # the date does not count


def test_off_action_sends_nothing():
    from bridge.keyboard import ActionRunner, FakeKeyboard
    from bridge.joystick import FakeJoystick

    acts = keyboard.load_actions({"actions": {"medpen": {"unbound": True}}})
    kb, joy = FakeKeyboard(), FakeJoystick()
    runner = ActionRunner(acts, kb, joy, tap_ms=1)
    runner.trigger("medpen", wait=True)
    assert not getattr(kb, "events", None) and not getattr(joy, "events", None)


def test_real_razer_yaml_names_are_complete():
    razer = config.load_yaml(ROOT / "bindings" / "razer.yaml")
    for name, entry in razer["actions"].items():
        sc = (entry or {}).get("sc_action")
        if sc:
            assert "/" in sc, f"{name}: write sc_action as actionmap/action"


def test_existing_assignments_stay_put():
    r, changes, routes, _ = plan()
    b.apply_changes(r, changes)
    more = {"axes": RAZER["axes"], "actions": {"new": {"button": 2, "sc_action": "player/holster"}, **RAZER["actions"]}}
    more["actions"]["extra"] = {"sc_action": "spaceship_movement/v_toggle_jump_request"}
    changes2, routes2, _ = b.plan_razer(r, more, DEFAULTS, STICKS)
    for name, rt in routes.items():
        assert routes2[name].value == rt.value, name               # nothing shifts
    assert routes2["new"].value == routes["holster"].value         # same SC action: same button
    assert routes2["extra"].kind == "key" and routes2["extra"].value not in {rt.value for rt in routes.values()}
    assert [c.action for c in changes2] == ["v_toggle_jump_request"]


def test_prefer_game_key():
    razer = {"actions": {"gear": {"sc_action": "spaceship_movement/v_toggle_landing_system", "prefer": "game_key"}}}
    r, changes, routes, _ = plan(razer=razer)
    assert (routes["gear"].kind, routes["gear"].value) == ("key_game", "n")
    assert not [c for c in changes if c.action == "v_toggle_landing_system"]


def test_pool_avoids_the_digit_row_and_moves_old_digit_combos():
    assert not any(c.split("+")[-1].isdigit() and not c.endswith("+8") for c in b.POOL)
    assert not any(c.endswith("+grave") for c in b.POOL)          # the game's console key
    r = root()
    am = ET.SubElement(r.find("ActionProfiles"), "actionmap", {"name": "spaceship_general"})
    ET.SubElement(ET.SubElement(am, "action", {"name": "v_toggle_all_doors"}), "rebind", {"input": "kb1_rctrl+1"})
    _, changes, routes, _ = plan(r)
    assert routes["doors"].kind == "key" and not routes["doors"].value.endswith("+1")
    assert any(c.action == "v_toggle_all_doors" and c.old == "kb1_rctrl+1" for c in changes)


def test_too_few_buttons_use_the_games_own_key():
    """Someone whose sticks carry few actions needs more js3 buttons than there are: an action
    whose own key can be sent as it is uses that key instead of failing."""
    r = root()
    b.apply_changes(r, b.plan_sticks(r, STICKS, defaults=DEFAULTS)[0])
    _, routes, _ = b.plan_razer(r, RAZER, DEFAULTS, STICKS, button_count=1)
    assert (routes["gear"].kind, routes["gear"].value) == ("button", 1)
    assert (routes["holster"].kind, routes["holster"].value) == ("key_game", "r")  # the last one: its own key
    assert routes["holster"].hold_ms > 500                                         # still held long enough


def test_every_real_joystick_counts_as_a_stick():
    """An action on someone else's stick (not in sticks.yaml) stays there: the Razer uses the keyboard."""
    r = root()
    for opt in r.iter("options"):
        if opt.get("Product", "").startswith("Logitech"):
            opt.set("Product", "VKB-Sim Gladiator NXT EVO  {0000}")
    assert b.physical_joysticks(r) == {1, 2}
    mine = {"devices": {"left": "Thrustmaster T.16000M"}, "left": STICKS["left"]}
    b.apply_changes(r, b.plan_sticks(r, mine, defaults=DEFAULTS)[0])
    _, routes, _ = b.plan_razer(r, RAZER, DEFAULTS, mine)
    assert routes["decoy"].kind == "key_game"         # decoy is on a stick button (js?_button3 default)
