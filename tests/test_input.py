import http.client
import json
import time

import pytest

from bridge.api import BridgeAPI
from bridge.plugins.audio import audio_command
from bridge.joystick import FakeJoystick, FaderRouter
from bridge.keyboard import ActionRunner, FakeKeyboard, KeyError_, load_actions, parse_combo

from conftest import ROOT
from bridge import config


# ---------------------------------------------------------------- faders
def test_fader_routing_and_pickup(cfg):
    joy = FakeJoystick()
    r = FaderRouter(joy, cfg)
    r.update({"sc_fader_left": 128, "sc_fader_right": 200, "sc_op_mode": "none"})
    assert joy.axes == {"x": 512}                       # right does nothing outside mining/salvage
    r.update({"sc_fader_left": 128, "sc_fader_right": 200, "sc_op_mode": "mining"})
    assert "y" not in joy.axes                          # no jump to 200 after the switch
    r.update({"sc_fader_left": 128, "sc_fader_right": 180, "sc_op_mode": "mining"})
    assert joy.axes["y"] == round(180 * 1023 / 256)
    r.update({"sc_fader_left": 128, "sc_fader_right": 180, "sc_op_mode": "salvage", "sc_salvage_sub": "tractor"})
    r.update({"sc_fader_left": 128, "sc_fader_right": 60, "sc_op_mode": "salvage", "sc_salvage_sub": "tractor"})
    assert joy.axes["z"] == round(60 * 1023 / 256) and joy.axes["y"] == round(180 * 1023 / 256)
    r.update({"sc_fader_left": 0, "sc_fader_right": 60, "sc_op_mode": "salvage", "sc_salvage_sub": "scrape"})
    r.update({"sc_fader_left": 0, "sc_fader_right": 256, "sc_op_mode": "salvage", "sc_salvage_sub": "scrape"})
    assert joy.axes["rx"] == 1023 and joy.axes["x"] == 0


def test_fader_invert(cfg):
    cfg["joystick"]["invert"] = ["x"]
    joy = FakeJoystick()
    FaderRouter(joy, cfg).update({"sc_fader_left": 0})
    assert joy.axes["x"] == 1023


# ---------------------------------------------------------------- keys
def test_parse_combo():
    assert parse_combo("lalt+rctrl+np_8") == ["lalt", "rctrl", "np_8"]
    assert parse_combo("kb1_rctrl+np_enter") == ["rctrl", "np_enter"]
    for bad in ("rctrl+lalt+f1", "lctrl+lalt+delete", "rctrl+f2", "rctrl+unknown", "a+b", ""):
        with pytest.raises(KeyError_):
            parse_combo(bad)


def test_razer_yaml_is_valid():
    data = config.load_yaml(ROOT / "bindings" / "razer.yaml")
    actions = load_actions(data)
    assert len(actions) == len(data["actions"])          # not a single action rejected
    # one key may be tapped for one action and held for another (the game's power pips: F5 tap / hold)
    keys = [(tuple(a.key), a.hold_ms > 0) for a in actions.values() if a.key]
    buttons = [a.button for a in actions.values() if a.button]
    assert len(keys) == len(set(keys)), "duplicate key combination"
    shared = {k for k, _held in keys if (k, True) in keys and (k, False) in keys}
    assert all(data["actions"][n].get("prefer") == "game_key" for n, a in actions.items()
               if a.key and tuple(a.key) in shared), "tap and hold on one key: only for the game's own key"
    assert len(buttons) == len(set(buttons)), "duplicate joystick button"
    assert {"gear", "decoy", "noise", "panic", "exit", "eject"} <= set(actions)


def make_runner():
    actions = load_actions({"actions": {
        "gear": {"key": "rctrl+np_1"},
        "exit": {"key": "rctrl+np_multiply", "hold_ms": 300},
        "decoy": {"key": "rctrl+np_6"},
        "noise": {"key": "rctrl+np_7"},
        "panic": {"sequence": [{"action": "decoy", "hold_ms": 200}, {"action": "noise"}]},
        "ping": {"button": 3},
    }})
    kb, joy = FakeKeyboard(), FakeJoystick()
    return ActionRunner(actions, kb, joy, tap_ms=20, modifier_gap_ms=0, max_hold_s=0.5), kb, joy


def test_tap_order_and_hold():
    r, kb, _ = make_runner()
    r.trigger("gear", wait=True)
    assert kb.log == [("rctrl", True), ("np_1", True), ("np_1", False), ("rctrl", False)]
    t0 = time.monotonic()
    r.trigger("exit", wait=True)
    assert time.monotonic() - t0 >= 0.29 and not kb.down


def test_panic_runs_both_at_once():
    r, kb, _ = make_runner()
    t0 = time.monotonic()
    r.trigger("panic", wait=True)
    assert time.monotonic() - t0 < 0.4
    pressed = [k for k, down in kb.log if down]
    assert "np_6" in pressed and "np_7" in pressed and not kb.down


def test_down_up_and_auto_release():
    r, kb, joy = make_runner()
    r.trigger("ping", mode="down")
    assert joy.buttons[3] is True
    r.trigger("ping", mode="up")
    assert joy.buttons[3] is False
    r.trigger("gear", mode="down")
    assert "np_1" in kb.down
    time.sleep(0.7)                                       # max_hold_s = 0,5
    assert not kb.down


# ---------------------------------------------------------------- endpoints
@pytest.fixture
def api(cfg):
    """The core's endpoints, with the volume plugin (bridge/plugins/audio/) and its commands kept here."""
    import threading

    from bridge.plugins import Host
    from bridge.plugins.audio import Audio

    cfg["api"]["port"] = 0
    runner, kb, joy = make_runner()
    calls = []
    audio = Audio(Host(cfg=cfg, engine=None, lock=threading.RLock(), publish=None, set_input=None))
    audio.run_cmd = calls.append
    a = BridgeAPI(runner, lambda: {"ok": True}, cfg, plugins=[audio])
    a.start()
    yield a, kb, calls
    a.stop()


def request(a, method, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
    conn.request(method, path, headers=headers or {})
    r = conn.getresponse()
    body = r.read().decode()
    conn.close()
    return r.status, body


def test_api_key_and_errors(api):
    a, kb, calls = api
    assert request(a, "POST", "/key/gear") == (200, "ok")
    time.sleep(0.15)
    assert ("np_1", True) in kb.log
    assert request(a, "POST", "/key/doesnotexist")[0] == 404
    assert request(a, "GET", "/key/gear")[0] == 405
    assert request(a, "POST", "/key/gear?hold_ms=x")[0] == 400
    status, body = request(a, "GET", "/status")
    assert status == 200 and json.loads(body) == {"ok": True}


def test_api_blocks_browsers(api):
    a, kb, _ = api
    assert request(a, "POST", "/key/gear", {"Origin": "https://evil.example"})[0] == 403
    assert request(a, "POST", "/key/gear", {"Host": "evil.example"})[0] == 403
    time.sleep(0.1)
    assert kb.log == []


def test_api_audio(api):
    a, _, calls = api
    assert request(a, "POST", "/audio/up")[0] == 200
    assert request(a, "POST", "/audio/mute")[0] == 200
    assert request(a, "POST", "/audio/hard")[0] == 404
    assert request(a, "GET", "/audio/up")[0] == 405
    assert calls[0][:2] == ["wpctl", "set-volume"] and calls[1][-1] == "toggle"


def test_api_refuses_public_host(cfg):
    cfg["api"]["host"] = "0.0.0.0"
    with pytest.raises(ValueError):
        BridgeAPI(None, dict, cfg)


def test_audio_command():
    assert audio_command("down", "@DEFAULT_AUDIO_SINK@", "5%", 1.5) == ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"]


def test_api_also_on_ipv6_localhost(api):
    import socket

    a, kb, _ = api
    if a.server6 is None:
        pytest.skip("no IPv6 on this machine")
    conn = http.client.HTTPConnection("::1", a.port, timeout=2)
    conn.request("POST", "/key/gear", headers={"Host": "localhost"})
    assert conn.getresponse().status == 200
    conn.close()


def test_auto_modus_follows_master_mode():
    actions = load_actions({"actions": {
        "guns_mode": {"key": "rctrl+lalt+np_0"},
        "quantum_mode": {"button": 49},
        "auto_mode": {"choose": {"by": "sc_master_mode",
                                  "map": {"SCM": "guns_mode", "STEALTH": "guns_mode", "NAV": "quantum_mode"}}},
    }})
    kb, joy = FakeKeyboard(), FakeJoystick()
    r = ActionRunner(actions, kb, joy, tap_ms=20, modifier_gap_ms=0, max_hold_s=0.5)
    state = {"sc_master_mode": "SCM"}
    r.state = lambda: state
    r.trigger("auto_mode", wait=True)
    assert ("np_0", True) in kb.log and not joy.log
    kb.log.clear()
    state["sc_master_mode"] = "NAV"
    r.trigger("auto_mode", wait=True)
    assert ("button", 49, True) in joy.log and not kb.log
    joy.log.clear()
    state["sc_master_mode"] = ""                          # on foot or in a turret: send nothing
    r.trigger("auto_mode", wait=True)
    assert not kb.log and not joy.log


def test_razer_yaml_auto_modus_targets_exist():
    actions = load_actions(config.load_yaml(ROOT / "bindings" / "razer.yaml"))
    auto = actions["auto_mode"]
    assert auto.choose_var == "sc_master_mode" and set(auto.choose.values()) <= set(actions)


def test_only_one_bridge_at_a_time(tmp_path):
    from bridge.main import single_instance_lock

    first, other = single_instance_lock(str(tmp_path))
    assert first is not None and other is None
    second, pid = single_instance_lock(str(tmp_path))
    assert second is None and pid.isdigit()               # the second bridge sees the pid of the first
    first.close()
    third, _ = single_instance_lock(str(tmp_path))         # after stopping one can start again
    assert third is not None
    third.close()
