"""python -m bridge.panel: pick a monitor, KWin rule without focus, browser in kiosk mode."""
import json
import subprocess
from pathlib import Path

from bridge import panel

KSCREEN = {"outputs": [
    {"name": "DP-1", "enabled": True, "connected": True, "priority": 1, "scale": 1.0, "rotation": 1,
     "pos": {"x": 0, "y": 0}, "currentModeId": "a",
     "modes": [{"id": "a", "size": {"width": 3440, "height": 1440}}]},
    {"name": "HDMI-A-1", "enabled": True, "connected": True, "priority": 2, "scale": 1.25, "rotation": 1,
     "pos": {"x": 3440, "y": 0}, "currentModeId": "b",
     "modes": [{"id": "b", "size": {"width": 1920, "height": 1080}}]},
    {"name": "DP-3", "enabled": False, "connected": True, "pos": {"x": 0, "y": 0}, "currentModeId": "c",
     "modes": [{"id": "c", "size": {"width": 800, "height": 480}}]},
]}


def fake_run(stdout):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")
    return run


def test_outputs_logical_size_and_primary():
    outs = panel.outputs(run=fake_run(json.dumps(KSCREEN)))
    assert [o["name"] for o in outs] == ["DP-1", "HDMI-A-1"]          # not the disabled monitor
    assert outs[1] == {"name": "HDMI-A-1", "x": 3440, "y": 0, "w": 1536, "h": 864, "primary": False}
    assert outs[0]["primary"] is True


def test_outputs_without_kscreen():
    def boom(cmd, **kw):
        raise FileNotFoundError(cmd[0])
    assert panel.outputs(run=boom) == []


def test_pick_output_prefers_second_screen():
    outs = panel.outputs(run=fake_run(json.dumps(KSCREEN)))
    assert panel.pick_output(outs, None)["name"] == "HDMI-A-1"
    assert panel.pick_output(outs, "DP-1")["name"] == "DP-1"
    assert panel.pick_output(outs, "doesnotexist") is None
    assert panel.pick_output(outs[:1], None)["name"] == "DP-1"      # only one monitor
    assert panel.pick_output([], None) is None


def test_rule_never_takes_focus():
    e = panel.rule_entries({"x": 3440, "y": 0, "w": 1536, "h": 864})
    assert e["acceptfocus"] == "false" and e["acceptfocusrule"] == "2"        # forceren
    assert e["wmclass"] == "sc-panel" and e["wmclassmatch"] == "2"
    assert e["position"] == "3440,0" and e["size"] == "1536,864"
    assert "position" not in panel.rule_entries(None)


def test_install_rule_adds_to_general_list(monkeypatch):
    monkeypatch.setattr(panel.shutil, "which", lambda n: "/usr/bin/" + n if n.endswith("6") else None)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        out = "abc,def" if "kreadconfig6" in cmd[0] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    assert panel.install_rule({"x": 0, "y": 0, "w": 10, "h": 10}, run=run)
    general = [c for c in calls if c[0] == "kwriteconfig6" and "General" in c]
    assert ["kwriteconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "rules", "abc,def,sc-panel"] in general
    assert ["kwriteconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "count", "3"] in general
    assert any(c[0] == "dbus-send" and "org.kde.KWin.reconfigure" in c for c in calls)


def test_install_rule_without_kde_tools(monkeypatch):
    monkeypatch.setattr(panel.shutil, "which", lambda n: None)
    assert panel.install_rule(None, run=fake_run("")) is False


def test_browser_command_firefox_then_chromium(tmp_path):
    url = "http://127.0.0.1:8766/dash/"
    ff = panel.browser_command(url, tmp_path, which=lambda n: "/usr/bin/firefox" if n == "firefox" else None)
    assert ff[0] == "/usr/bin/firefox" and "--kiosk" in ff and ff[-1] == url
    assert ff[ff.index("--class") + 1] == "sc-panel" and "--new-instance" in ff
    cr = panel.browser_command(url, tmp_path, which=lambda n: "/usr/bin/chromium" if n == "chromium" else None)
    assert "--class=sc-panel" in cr and f"--app={url}" in cr and "--ozone-platform=x11" in cr
    assert panel.browser_command(url, tmp_path, which=lambda n: None) is None


def test_browser_runs_as_x11_window():
    env = panel.browser_env({"PATH": "/usr/bin", "MOZ_ENABLE_WAYLAND": "1"})
    assert env["MOZ_ENABLE_WAYLAND"] == "0" and env["GDK_BACKEND"] == "x11" and env["PATH"] == "/usr/bin"


def test_install_rule_replaces_legacy_rule(monkeypatch):
    monkeypatch.setattr(panel.shutil, "which", lambda n: "/usr/bin/" + n if n.endswith("6") else None)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        out = "abc,sc-paneel" if "kreadconfig6" in cmd[0] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    assert panel.install_rule(None, run=run)
    assert ["kwriteconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "rules", "abc,sc-panel"] in calls
    assert any(c[:5] == ["kwriteconfig6", "--file", "kwinrulesrc", "--group", "sc-paneel"] and "--delete" in c
               for c in calls)


# ------------------------------------------------------------------ hide and show
def test_running_reads_the_pid_file(monkeypatch, tmp_path):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    assert not panel.running()                       # no pid file
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache/panel.pid").write_text(str(__import__("os").getpid()))
    assert panel.running()                           # our own process is alive
    (tmp_path / "cache/panel.pid").write_text("not a pid")
    assert not panel.running()


def test_window_loads_and_unloads_a_kwin_script(monkeypatch, tmp_path):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    monkeypatch.setattr(panel.time, "sleep", lambda s: None)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    assert panel.window("toggle", run=run, which=lambda n: "/usr/bin/" + n)
    methods = [c[5] for c in calls]
    assert methods == ["org.kde.kwin.Scripting.unloadScript", "org.kde.kwin.Scripting.loadScript",
                       "org.kde.kwin.Scripting.start", "org.kde.kwin.Scripting.unloadScript"]
    script = (tmp_path / "cache/panel-window.js").read_text()
    assert 'const ACTION = "toggle";' in script and panel.APP_ID in script
    assert "@" not in script                          # every placeholder filled in


def test_window_needs_dbus_and_a_known_action(monkeypatch, tmp_path):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    assert not panel.window("hide", run=fake_run(""), which=lambda n: None)
    assert not panel.window("explode", run=fake_run(""), which=lambda n: "/usr/bin/" + n)


def test_window_reports_a_failed_load(monkeypatch, tmp_path):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    monkeypatch.setattr(panel.time, "sleep", lambda s: None)

    def run(cmd, **kw):
        bad = "loadScript" in cmd[5]
        return subprocess.CompletedProcess(cmd, 1 if bad else 0, stdout="", stderr="")

    assert not panel.window("show", run=run, which=lambda n: "/usr/bin/" + n)


def test_main_hide_without_a_panel(monkeypatch, capsys):
    monkeypatch.setattr(panel, "running", lambda: False)
    monkeypatch.setattr(panel, "window", lambda a: (_ for _ in ()).throw(AssertionError("no KWin call")))
    assert panel.main(["--hide"]) == 0
    assert "No panel is running" in capsys.readouterr().out


def test_main_toggle_and_show_use_kwin_when_running(monkeypatch, capsys):
    monkeypatch.setattr(panel, "running", lambda: True)
    seen = []
    monkeypatch.setattr(panel, "window", lambda a: seen.append(a) or True)
    assert panel.main(["--toggle"]) == 0
    assert panel.main(["--show"]) == 0
    assert panel.main(["--hide"]) == 0
    assert seen == ["toggle", "show", "hide"]


def test_main_reports_when_kwin_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(panel, "running", lambda: True)
    monkeypatch.setattr(panel, "window", lambda a: False)
    assert panel.main(["--toggle"]) == 1
    assert "KWin" in capsys.readouterr().err
