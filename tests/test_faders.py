"""Calibration of the touch strips (joystick.FaderCalibration)."""
import json

from bridge import config
from bridge.joystick import FADER_MAX, FaderCalibration, FaderRouter, FakeJoystick


def cal(tmp_path, **faders):
    cfg = config.load()
    cfg["faders"].update(faders)
    return FaderCalibration(cfg, tmp_path / "faders.json")


def test_learns_the_top_and_scales(tmp_path):
    c = cal(tmp_path)
    assert c.correct("sc_fader_left", 100) == 100           # nothing learned yet: unchanged
    for v in range(100, 241, 10):                             # all the way up once: max 240
        c.correct("sc_fader_left", v)
    assert c.range("sc_fader_left") == (0.0, 240.0)
    assert c.correct("sc_fader_left", 240) == FADER_MAX
    assert c.correct("sc_fader_left", 238) == FADER_MAX       # within 'snap'
    assert c.correct("sc_fader_left", 120) == 128.0
    assert c.correct("sc_fader_right", 120) == 120            # every strip separately
    assert c.correct("sc_op_mode", "mining") == "mining"      # other variables untouched
    saved = json.loads((tmp_path / "faders.json").read_text())
    assert saved["left"]["max"] == 240


def test_remembers_after_restart_and_learns_the_bottom(tmp_path):
    c = cal(tmp_path)
    for v in (200, 236, 30, 12):
        c.correct("sc_fader_right", v)
    again = cal(tmp_path)
    assert again.range("sc_fader_right") == (12.0, 236.0)
    assert again.correct("sc_fader_right", 13) == 0.0
    assert again.correct("sc_fader_right", 124) == 128.0


def test_fixed_values_win(tmp_path):
    c = cal(tmp_path, left_max=200, learn=False)
    assert c.correct("sc_fader_left", 250) == FADER_MAX
    assert c.correct("sc_fader_left", 100) == 128.0
    assert not (tmp_path / "faders.json").exists()


def test_full_strip_gives_full_axis(tmp_path):
    c = cal(tmp_path)
    for v in (150, 200, 241):
        c.correct("sc_fader_left", v)
    joy = FakeJoystick()
    router = FaderRouter(joy, config.load())
    router.update({"sc_fader_left": c.correct("sc_fader_left", 241)})
    assert joy.axes["x"] == config.load()["joystick"]["axis_max"]


def test_engine_publishes_the_corrected_strip_for_the_razer_texts(tmp_path):
    from bridge.simulate import Simulation

    c = cal(tmp_path)
    for v in (150, 245):
        c.correct("sc_fader_left", v)
    e = Simulation().engine
    e.set_input("sc_fader_left", c.correct("sc_fader_left", 245))     # like App.on_input
    assert e.tick(1.0).values["sc_strip_left"] == FADER_MAX
    e.set_input("sc_fader_left", c.correct("sc_fader_left", 122.5))
    assert e.tick(1.1).values["sc_strip_left"] == 128
