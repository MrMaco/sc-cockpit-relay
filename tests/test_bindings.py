"""bindings.py: the sticks according to bindings/sticks.yaml (phase 3b)."""
import shutil
import xml.etree.ElementTree as ET

import pytest

from bridge import bindings as b
from bridge import config

from conftest import DATA, ROOT

SPEC = {
    "devices": {"left": "Thrustmaster T.16000M", "right": "Logitech Extreme 3D"},
    "left": {"button1": ["v_afterburner"], "button4": ["v_invoke_ping"], "button7": [],
              "button2": ["vehicle_driver/v_brake"]},
    "right": {"button1": ["v_toggle_jump_request"]},
}


def root():
    return ET.parse(DATA / "actionmaps_sample.xml").getroot()


def inputs(r):
    return {(am.get("name"), a.get("name")): a.find("rebind").get("input")
            for am in r.iter("actionmap") for a in am.findall("action")}


def test_plan_moves_frees_and_takes_over_the_joystick_slot():
    r = root()
    changes, notes = b.plan_sticks(r, SPEC)
    got = {(c.action, c.old, c.new) for c in changes}
    assert ("v_afterburner", "js1_button4", "js1_button1") in got
    assert ("v_toggle_landing_system", "js1_button7", "js1_ ") in got          # button becomes free
    assert ("v_invoke_ping", "js3_button47", "js1_button4") in got             # off the virtual joystick
    assert ("v_toggle_jump_request", "js1_button1", "js2_button1") in got      # to the right trigger
    assert any("js3_button47" in n for n in notes)
    b.apply_changes(r, changes)
    now = inputs(r)
    assert now[("spaceship_movement", "v_pitch")] == "js2_y"                   # not listed: stays
    assert now[("spaceship_targeting_advanced", "v_target_cycle_attacker_reset")] == "js1_hat1_down"
    assert now[("vehicle_driver", "v_brake")] == "js1_button2"
    assert b.plan_sticks(r, SPEC)[0] == []                                     # once more: nothing to do


def test_same_action_name_in_two_actionmaps_must_be_named():
    spec = dict(SPEC, left={"button2": ["v_pitch"]})
    with pytest.raises(b.BindingsError, match="actionmap/action"):
        b.plan_sticks(root(), spec)


def test_one_action_on_two_buttons_is_refused():
    spec = dict(SPEC, left={"button1": ["v_afterburner"], "button4": ["v_afterburner"]})
    with pytest.raises(b.BindingsError, match="twice"):
        b.plan_sticks(root(), spec)


def test_unknown_stick_is_reported():
    spec = dict(SPEC, devices={"left": "Virpil Alpha"})
    with pytest.raises(b.BindingsError, match="not found"):
        b.plan_sticks(root(), spec)


def test_apply_makes_backup_and_refuses_while_game_runs(tmp_path, monkeypatch, capsys):
    path = tmp_path / "actionmaps.xml"
    shutil.copy(DATA / "actionmaps_sample.xml", path)
    sticks = tmp_path / "sticks.yaml"
    sticks.write_text(
        "devices: {left: Thrustmaster T.16000M, right: Logitech Extreme 3D}\n"
        "left: {button1: [v_afterburner], button7: []}\n", encoding="utf-8")
    before = path.read_bytes()

    assert b.main(["--file", str(path), "--sticks", str(sticks), "--defaults", str(tmp_path / "none")]) == 0       # only look
    assert path.read_bytes() == before and not list(tmp_path.glob("*.backup-*"))

    monkeypatch.setattr(b, "game_running", lambda: ["1234 StarCitizen.exe"])
    assert b.main(["--apply", "--file", str(path), "--sticks", str(sticks), "--defaults", str(tmp_path / "none")]) == 3
    assert path.read_bytes() == before and "still running" in capsys.readouterr().out

    monkeypatch.setattr(b, "game_running", lambda: [])
    assert b.main(["--apply", "--file", str(path), "--sticks", str(sticks), "--defaults", str(tmp_path / "none")]) == 0
    backups = list(tmp_path.glob("actionmaps.xml.backup-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == before
    assert inputs(ET.parse(path).getroot())[("spaceship_movement", "v_afterburner")] == "js1_button1"


def test_example_sticks_yaml_is_valid_against_the_sample_layout():
    spec = config.load_yaml(ROOT / "bindings" / "examples" / "sticks-t16000m-extreme3d.yaml")
    assert set(spec["devices"]) == {"left", "right"}
    names = [n for side in ("left", "right") for lst in spec[side].values() for n in (lst or [])]
    assert len(names) == len(set(names)), "an action is in sticks.yaml twice"


def test_a_stick_that_was_never_there_is_skipped_an_unplugged_one_stops():
    """sticks.yaml is the author's layout: someone else's actionmaps.xml never had those sticks."""
    spec = dict(SPEC, devices={"left": "Thrustmaster T.16000M", "right": "Virpil Alpha"})
    changes, notes = b.plan_sticks(root(), spec, seen=set())
    assert any("Virpil Alpha (right) has never been" in n for n in notes)
    assert all(c.side == "left" for c in changes)
    with pytest.raises(b.BindingsError, match="Unplugged"):
        b.plan_sticks(root(), spec, seen={"virpil alpha {0000}"})        # it was there before


def test_devices_seen_in_earlier_files(tmp_path):
    (tmp_path / "a.xml").write_text('<options type="joystick" instance="2" Product="Logitech Extreme 3D  {C215}"/>'
                                    '<options type="keyboard" instance="1" Product="Wine Keyboard  {6F1D}"/>')
    assert b.devices_seen([tmp_path / "a.xml", tmp_path / "gone.xml"]) == {"logitech extreme 3d {c215}"}
