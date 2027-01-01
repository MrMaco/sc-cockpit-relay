import time

from bridge import focus
from bridge.joystick import FakeJoystick
from bridge.keyboard import ActionRunner, FakeKeyboard, load_actions


class Run:
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def __call__(self, argv, **_kw):
        self.calls.append(argv)
        method = argv[5] if len(argv) > 5 else ""

        class Res:
            returncode = 1 if self.fail_on and self.fail_on in method else 0
            stdout, stderr = "int32 7", "no such method"
        return Res()


def test_refocus_loads_runs_and_unloads_a_kwin_script(tmp_path):
    run = Run(fail_on="nothing")
    f = focus.GameFocus(tmp_path / "focus.js", run=run, which=lambda n: "/usr/bin/" + n, settle_s=0)
    assert f() is True
    methods = [c[5] for c in run.calls]
    assert methods == ["org.kde.kwin.Scripting.unloadScript", "org.kde.kwin.Scripting.loadScript",
                       "org.kde.kwin.Scripting.start", "org.kde.kwin.Scripting.unloadScript"]
    assert run.calls[1][6] == f"string:{tmp_path / 'focus.js'}"
    assert "starcitizen" in (tmp_path / "focus.js").read_text()


def test_refocus_gives_up_once_and_stays_quiet(tmp_path):
    run = Run(fail_on="loadScript")
    f = focus.GameFocus(tmp_path / "focus.js", run=run, which=lambda n: "/usr/bin/" + n, settle_s=0)
    assert f() is False
    n = len(run.calls)
    assert f() is False and len(run.calls) == n          # no new attempts after a failure
    assert focus.GameFocus(tmp_path / "x.js", run=run, which=lambda n: None)() is False


def test_only_keys_from_the_panel_refocus():
    actions = load_actions({"actions": {"mobiglas": {"key": "f1"}, "flashlight": {"button": 23}}})
    r = ActionRunner(actions, FakeKeyboard(), FakeJoystick(), tap_ms=10, modifier_gap_ms=0, max_hold_s=0.5)
    calls = []
    r.refocus = lambda: calls.append(time.monotonic())
    r.trigger("mobiglas", wait=True, source="companion")
    r.trigger("flashlight", wait=True, source="panel")      # a joystick button reaches the game anyway
    assert calls == []
    r.trigger("mobiglas", wait=True, source="panel")
    r.trigger("mobiglas", mode="down", source="panel")
    r.trigger("mobiglas", mode="up", source="panel")
    assert len(calls) == 2


def test_every_key_from_a_panel_says_what_the_focus_did(tmp_path, caplog):
    """KY01: per key from a panel (the PC's or a screen on the home network) which key went and what asking for
    the focus did; not for Companion, not for joystick buttons, never a window title."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.keyboard")
    actions = load_actions({"actions": {"pwr_shd_up": {"key": "f7"}, "pwr_shd_down": {"key": "lalt+f7"},
                                        "flashlight": {"button": 23}}})
    r = ActionRunner(actions, FakeKeyboard(), FakeJoystick(), tap_ms=1, modifier_gap_ms=0, max_hold_s=0.5)
    which = lambda n: "/usr/bin/" + n
    r.refocus = focus.GameFocus(tmp_path / "a.js", run=Run(fail_on="nothing"), which=which, settle_s=0)
    r.trigger("pwr_shd_up", wait=True, source="companion")          # not from a panel
    r.trigger("flashlight", wait=True, source="panel")              # a joystick button
    r.refocus = None
    r.trigger("pwr_shd_up", wait=True, source="panel")
    r.refocus = focus.GameFocus(tmp_path / "b.js", run=Run(fail_on="nothing"), which=which, settle_s=0)
    r.trigger("pwr_shd_down", wait=True, source="panel")
    r.refocus = focus.GameFocus(tmp_path / "c.js", run=Run(), which=lambda n: None)
    r.trigger("pwr_shd_up", wait=True, source="panel")
    r.refocus = focus.GameFocus(tmp_path / "d.js", run=Run(fail_on="loadScript"), which=which, settle_s=0)
    r.trigger("pwr_shd_up", wait=True, source="panel")
    r.trigger("pwr_shd_up", wait=True, source="panel")
    r.refocus = focus.CommandFocus("Sway", [["swaymsg", "x"]], run=Run(), settle_s=0)
    r.trigger("pwr_shd_up", wait=True, source="panel")
    r.refocus = focus.NoFocus("GNOME")
    r.trigger("pwr_shd_up", wait=True, source="panel")
    lines = [rec.getMessage() for rec in caplog.records if rec.getMessage().startswith("KY01")]
    assert lines[0] == ("KY01 OK - key f7 (pwr_shd_up) from a panel: the focus is not asked (keys: refocus_game is "
                        "off, or no virtual keyboard); the key goes to the active window")
    assert lines[1].startswith("KY01 OK - key lalt+f7 (pwr_shd_down) from a panel: Star Citizen asked to the front "
                               "through KWin (0.")
    assert lines[2] == ("KY01 FAIL - key f7 (pwr_shd_up) from a panel: KWin not reachable: dbus-send not found; "
                        "the key goes to the active window")
    assert lines[3] == ("KY01 FAIL - key f7 (pwr_shd_up) from a panel: KWin gave an error: no such method; the key "
                        "goes to the active window")
    assert lines[4].startswith("KY01 FAIL - key f7 (pwr_shd_up) from a panel: KWin gave an error earlier")
    assert lines[5] == ("KY01 OK - key f7 (pwr_shd_up) from a panel: Star Citizen made the active window through "
                        "Sway's own tool")
    assert lines[6] == ("KY01 FAIL - key f7 (pwr_shd_up) from a panel: GNOME does not let the bridge change the "
                        "active window; the key goes to the active window")
    assert len(lines) == 7


def test_the_kwin_script_picks_the_game_not_a_window_that_mentions_it():
    """The KWin script, run in node with made-up windows: the Claude app with a chat about Star Citizen in its title
    is not the game (focus trial, 01-01-2027); the game is starcitizen.exe, or a window titled exactly Star Citizen."""
    import json
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not here")
    claude = {"resourceClass": "com.anthropic.Claude", "resourceName": "claude-desktop",
              "caption": "Companion touchscreen interface voor Star Citizen"}
    panel = {"resourceClass": "sc-panel-dp-1", "resourceName": "Navigator", "caption": "SC Cockpit Relay"}
    tab = {"resourceClass": "firefox", "resourceName": "Navigator", "caption": "Star Citizen - Roberts Space Industries"}
    game = {"resourceClass": "starcitizen.exe", "resourceName": "wine64-preloader", "caption": "Star Citizen"}
    proton = {"resourceClass": "steam_app_1234", "resourceName": "steam_app_1234", "caption": "Star Citizen"}

    def active_after(windows, active):
        code = (f"const wins = {json.dumps(windows)};\n"
                f"const workspace = {{windowList: () => wins, activeWindow: wins[{active}]}};\n"
                f"{focus.SCRIPT}\nconsole.log(workspace.activeWindow.resourceClass);")
        out = subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=20, check=False)
        assert out.returncode == 0, out.stderr
        return out.stdout.strip()

    assert active_after([claude, tab, panel, game], 2) == "starcitizen.exe"      # the trial's case
    assert active_after([claude, tab, panel], 2) == "sc-panel-dp-1"             # no game: nothing else comes forward
    assert active_after([claude, proton, panel], 2) == "steam_app_1234"         # another program name, exact title
    assert active_after([claude, game, panel], 1) == "starcitizen.exe"          # the game was active already
