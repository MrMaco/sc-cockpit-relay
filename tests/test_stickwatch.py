"""Following the mode buttons on the sticks (bridge/stickwatch.py) and Engine.stick_toggle."""
import xml.etree.ElementTree as ET

import pytest

from bridge import bindings as b
from bridge import config, stickwatch
from bridge.simulate import Simulation

from conftest import DATA, ROOT, needs_schema

BTN = list(range(0x120, 0x12C))   # Extreme 3D Pro: 12 buttons, BTN_TRIGGER to BTN_BASE6


def test_watch_map_from_the_example_sticks_yaml():
    spec = config.load_yaml(ROOT / "bindings" / "examples" / "sticks-t16000m-extreme3d.yaml")
    watch = stickwatch.watch_map(spec)
    assert watch[("right", "button6")] == "missile"
    assert all(op in stickwatch.FOLLOW.values() for op in watch.values())


def test_button_order_like_the_game():
    assert stickwatch.button_order(reversed(BTN)) == BTN
    assert stickwatch.button_order(BTN + [0x100]) == BTN + [0x100]    # lower codes at the end (like SDL)


def test_device_names():
    assert stickwatch.matches("Logitech Logitech Extreme 3D", "Logitech Extreme 3D")
    assert stickwatch.matches("Thrustmaster T.16000M", "Thrustmaster  T.16000M")
    assert not stickwatch.matches("SC Bridge", "Logitech Extreme 3D")
    assert not stickwatch.matches("Logitech Extreme 3D", "")


class FakeDev:
    def __init__(self, name):
        self.name = name


def test_watcher_reports_button_numbers_and_modes(caplog):
    pressed = []
    finder = lambda missing: {"right": (FakeDev("Logitech Logitech Extreme 3D"), BTN)} if "right" in missing else {}
    w = stickwatch.StickWatcher({"left": "Thrustmaster T.16000M", "right": "Logitech Extreme 3D"},
                                {("right", "button6"): "missile"}, lambda *a: pressed.append(a), finder=finder)
    w._scan()
    assert set(w.devices) == {"right"}
    assert "left" in caplog.text and "not found" in caplog.text
    w.handle("right", BTN[5], 1)      # button6 pressed
    w.handle("right", BTN[5], 0)      # release does not count
    w.handle("right", BTN[0], 1)      # trigger: not a mode button
    w.handle("right", 0x2FF, 1)       # unknown code
    assert pressed == [("right", "button6", "missile"), ("right", "button1", None)]


def test_watcher_survives_missing_evdev(caplog):
    def finder(missing):
        raise ImportError("No module named 'evdev'")

    w = stickwatch.StickWatcher({"right": "Logitech Extreme 3D"}, {}, lambda *a: None, finder=finder)
    w._scan()
    assert not w.devices and "Cannot read the sticks" in caplog.text


def test_create_follows_config(tmp_path):
    """bindings/sticks.yaml is your own (not in git): the test uses the example that is."""
    cfg = config.load()
    cfg["paths"]["sticks"] = "bindings/examples/sticks-t16000m-extreme3d.yaml"
    assert stickwatch.create(cfg, lambda *a: None) is None        # off by default: 5.0 reports the mode itself
    cfg["sticks"]["follow"] = True
    assert stickwatch.create(cfg, lambda *a: None).watch == {("right", "button6"): "missile"}
    cfg["sticks"]["follow"] = False
    assert stickwatch.create(cfg, lambda *a: None) is None
    cfg["sticks"]["follow"] = True
    cfg["paths"]["sticks"] = str(tmp_path / "none.yaml")         # no file: nothing to watch
    assert stickwatch.create(cfg, lambda *a: None) is None


@pytest.fixture(scope="module")
def sim():
    return Simulation()


@needs_schema    # the test run sends LIVE frames
def test_stick_toggle_in_scm_and_nav(sim):
    e = sim.engine
    sim.game("SCM")
    assert e.stick_toggle("missile") == "missile"
    assert e.stick_toggle("missile") == "none"            # second press: back to GUNS
    assert e.stick_toggle("mining") == "mining"
    assert e.stick_toggle("missile") == "missile"           # straight from mining to missiles
    e.set_input("sc_op_mode", "none")
    sim.game("NAV")
    assert e.stick_toggle("missile") is None              # missiles do not exist in NAV
    assert e.stick_toggle("scan") == "scan"
    e.set_input("sc_op_mode", "none")
    sim.game("on foot")
    assert e.stick_toggle("scan") is None


# ---------------------------------------------------------------- bindings.py: action not in the file yet
SPEC = {"devices": {"left": "Thrustmaster T.16000M", "right": "Logitech Extreme 3D"},
        "right": {"button6": ["seat_general/v_toggle_missile_mode"]}}


def test_new_action_is_added_to_actionmaps():
    root = ET.parse(DATA / "actionmaps_sample.xml").getroot()
    changes, notes = b.plan_sticks(root, SPEC)
    assert [(c.actionmap, c.action, c.old, c.new) for c in changes] == [
        ("seat_general", "v_toggle_missile_mode", None, "js2_button6")]
    assert any("not checked" in n for n in notes)
    b.apply_changes(root, changes)
    am = next(a for a in root.iter("actionmap") if a.get("name") == "seat_general")
    assert am in list(root.find("ActionProfiles"))
    assert am.find("action[@name='v_toggle_missile_mode']/rebind").get("input") == "js2_button6"
    assert b.plan_sticks(root, SPEC) == ([], [])         # nothing left to do afterwards


def test_known_actions_check_names():
    root = ET.parse(DATA / "actionmaps_sample.xml").getroot()
    known = {"v_toggle_missile_mode": {"seat_general"}}
    changes, notes = b.plan_sticks(root, SPEC, known)
    assert len(changes) == 1 and notes == []
    plain = {"devices": SPEC["devices"], "right": {"button6": ["v_toggle_missile_mode"]}}
    assert b.plan_sticks(root, plain, known)[0][0].actionmap == "seat_general"
    with pytest.raises(b.BindingsError, match="default profile"):
        b.plan_sticks(root, {"devices": SPEC["devices"], "right": {"button6": ["seat_general/v_does_not_exist"]}}, known)
    with pytest.raises(b.BindingsError, match="default profile"):
        b.plan_sticks(root, {"devices": SPEC["devices"], "right": {"button6": ["v_does_not_exist"]}}, known)


class PipeDev:
    """Fake stick on a pipe: not hashable, just like evdev.InputDevice."""
    __hash__ = None

    def __init__(self, events):
        import os
        self.r, self.w = os.pipe()
        self.events = list(events)
        self.name = "Logitech Logitech Extreme 3D"
        os.write(self.w, b"x")

    def fileno(self):
        return self.r

    def read(self):
        import os
        os.read(self.r, 1)
        out, self.events = self.events, []
        return out

    def close(self):
        import os
        os.close(self.r)
        os.close(self.w)


def test_run_loop_reads_unhashable_devices():
    import threading
    from types import SimpleNamespace as NS

    dev = PipeDev([NS(type=1, code=BTN[5], value=1), NS(type=1, code=BTN[5], value=0)])
    seen = threading.Event()
    pressed = []

    def on_press(*a):
        pressed.append(a)
        seen.set()

    w = stickwatch.StickWatcher({"right": "Logitech Extreme 3D"}, {("right", "button6"): "missile"}, on_press,
                                rescan_s=0.05, finder=lambda missing: {"right": (dev, BTN)})
    w.start()
    assert seen.wait(2.0)
    w.stop()
    w.join(2.0)
    assert pressed == [("right", "button6", "missile")]
