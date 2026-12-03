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
    assert "star ?citizen" in (tmp_path / "focus.js").read_text()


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
