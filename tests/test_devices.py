"""Your setup: the devices that count, and the game's joystick numbers (bridge/devices.py)."""
import json

from test_setup import call, env, make_game, server  # noqa: F401  (fixtures)

from pathlib import Path

from bridge import config, devices, keybinds, setup

PROC = '''I: Bus=0003 Vendor=044f Product=b10a
N: Name="Thrustmaster T.16000M"
H: Handlers=event12 js0

I: Bus=0003 Vendor=046d Product=c215
N: Name="Logitech Logitech Extreme 3D"
H: Handlers=event13 js1

I: Bus=0003 Vendor=1209 Product=0001
N: Name="SC Bridge"
H: Handlers=event20 js2

N: Name="AT Translated Set 2 keyboard"
H: Handlers=sysrq kbd event3 leds
'''
ACTIONMAPS = ('<ActionMaps><ActionProfiles profileName="default">'
              '<options type="keyboard" instance="1" Product="Keyboard  {6F1D}"/>'
              '<options type="joystick" instance="1" Product="Thrustmaster T.16000M  {B10A044F}"/>'
              '<options type="joystick" instance="2" Product="Logitech Extreme 3D  {C215046D}"/>'
              '<options type="joystick" instance="3" Product="SC Bridge  {00011209}"/>'
              '</ActionProfiles></ActionMaps>')
GAME = {1: "Thrustmaster T.16000M", 2: "Logitech Extreme 3D", 3: "SC Bridge"}


def test_connected_reads_joysticks_only_and_tidies_the_names(tmp_path):
    p = tmp_path / "devices"
    p.write_text(PROC)
    assert devices.connected(p) == [
        {"name": "Thrustmaster T.16000M", "kind": "joystick", "js": "js0"},
        {"name": "Logitech Extreme 3D", "kind": "joystick", "js": "js1"},
        {"name": "SC Bridge", "kind": "joystick", "js": "js2"}]
    assert devices.connected(tmp_path / "none") is None            # Windows, or no /proc: unknown
    assert devices.kind_of("Microsoft Xbox Wireless Controller") == "gamepad"
    assert devices.kind_of("Thrustmaster TFRP Rudder") == "pedals"
    assert devices.same("Logitech Extreme 3D  {C215046D}", "Logitech Logitech Extreme 3D")


def test_nothing_is_counted_before_you_choose():
    now = [{"name": "Thrustmaster T.16000M", "kind": "joystick", "js": "js0"}]
    st = devices.state({}, now, GAME)
    assert not st["chosen"] and not st["missing"]
    assert [r["counts"] for r in st["rows"] if not r["bridge"]] == [None, None]


def test_a_missing_device_before_the_bridge_moves_its_number():
    cfg = {"devices": {"chosen": True, "count": ["Thrustmaster T.16000M", "Logitech Extreme 3D"]}}
    now = [{"name": "Thrustmaster T.16000M", "kind": "joystick", "js": "js0"},
           {"name": "SC Bridge", "kind": "joystick", "js": "js1"},
           {"name": "Microsoft Xbox Wireless Controller", "kind": "gamepad", "js": "js2"}]
    st = devices.state(cfg, now, GAME)
    assert [r["name"] for r in st["missing"]] == ["Logitech Extreme 3D"]
    assert st["shift"] == {"now": 3, "next": 2, "because": ["Logitech Extreme 3D"]}
    assert [r["name"] for r in st["new"]] == ["Microsoft Xbox Wireless Controller"]
    # a device you ignore gives no notice, also when it is missing
    st = devices.state({"devices": {"chosen": True, "count": ["Thrustmaster T.16000M"],
                                    "ignore": ["Logitech Extreme 3D", "Microsoft Xbox Wireless Controller"]}}, now, GAME)
    assert not st["missing"] and not st["new"] and st["shift"]          # the numbers still move: the window says so


def test_choose_moves_a_device_between_the_lists():
    cfg = {"devices": {"count": ["Logitech Extreme 3D"], "ignore": []}}
    assert devices.choose(cfg, "ignore", "Logitech Logitech Extreme 3D") == ([], ["Logitech Extreme 3D"])
    assert devices.choose(cfg, "forget", "Logitech Extreme 3D") == ([], [])


def fake_setup(env, proc_text=PROC):  # noqa: F811
    proc = env["tmp"] / "proc"
    (proc / "bus" / "input").mkdir(parents=True)
    (proc / "bus" / "input" / "devices").write_text(proc_text)
    am = env["root"] / "LIVE" / Path(*keybinds.ACTIONMAPS)
    am.parent.mkdir(parents=True)
    am.write_text(ACTIONMAPS)
    s = setup.Setup(cfg_path=env["cfg"], project=env["project"], home=env["tmp"] / "home", proc=proc,
                    session=lambda: ({"XDG_RUNTIME_DIR": "/run/user/1000"}, None))
    s.distro = "arch"
    return s


def test_the_window_asks_once_then_warns_only_about_what_counts(env):  # noqa: F811
    s = fake_setup(env)
    st = s.status()
    assert st["devices"]["known"] and st["devices"]["bridge_js"] == 3
    assert [a["title"] for a in st["attention"] if a["goto"] == "coreSetup"] == ["Choose what belongs to your setup"]
    s.set_devices({"op": "choose", "count": ["Thrustmaster T.16000M", "Logitech Extreme 3D"], "ignore": []})
    cfg = config.load(env["cfg"])
    assert cfg["devices"]["chosen"] is True and cfg["devices"]["count"] == ["Thrustmaster T.16000M", "Logitech Extreme 3D"]
    assert not [a for a in s.status()["attention"] if a["goto"] == "coreSetup"]
    # the right stick is unplugged: before the bridge's joystick, so its number would move
    (env["tmp"] / "proc" / "bus" / "input" / "devices").write_text(
        PROC.split("\n\nI: Bus=0003 Vendor=046d")[0] + "\n\nI: Bus=0003 Vendor=1209" + PROC.split("Vendor=1209")[1])
    att = [a for a in s.status()["attention"] if a["goto"] == "coreSetup"]
    assert att[0]["level"] == "warning" and "SC Bridge js2 instead of js3" in att[0]["text"]
    assert att[0]["actions"][0]["body"] == {"op": "ignore", "name": "Logitech Extreme 3D"}
    s.set_devices({"op": "ignore", "name": "Logitech Extreme 3D"})
    assert not [a for a in s.status()["attention"] if a["goto"] == "coreSetup" and a["level"] == "warning"]


def test_devices_endpoint_needs_the_token_and_a_name(server, env):  # noqa: F811
    tok = {"X-Setup-Token": server.token}
    assert call(server, "/api/devices", {"op": "count", "name": "Virpil Alpha"})[0] == 403
    assert call(server, "/api/devices", {"op": "count", "name": ""}, tok)[0] == 400
    assert call(server, "/api/devices", {"op": "eat", "name": "Virpil Alpha"}, tok)[0] == 400
    code, _, body = call(server, "/api/devices", {"op": "count", "name": "Virpil Alpha"}, tok)
    assert code == 200 and "counts" in json.loads(body)["message"]
    assert config.load(env["cfg"])["devices"]["count"] == ["Virpil Alpha"]


def test_first_setup_page_and_its_saves(server, env):  # noqa: F811
    tok = {"X-Setup-Token": server.token}
    code, _, body = call(server, "/first")
    assert code == 200 and server.token.encode() in body and b"first.js" in body
    assert call(server, "/first.js")[0] == 200
    code, _, body = call(server, "/api/plugins", {"set": {"scan": False, "remote": False}}, tok)
    assert code == 200 and "1 switched" in json.loads(body)["message"]
    assert call(server, "/api/plugins", {"set": {"nope": True}}, tok)[0] == 400
    assert call(server, "/api/first", {}, tok)[0] == 200
    assert config.load(env["cfg"])["setup"]["done"] is True
    st = json.loads(call(server, "/api/status")[2])
    assert st["config"]["first_done"] is True and any(p["outbound"] for p in st["plugins"])
