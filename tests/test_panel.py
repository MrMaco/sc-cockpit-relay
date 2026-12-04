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
    methods = [c[5] for c in calls if "/Scripting" in c]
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


# ------------------------------------------------------------------ several monitors
def test_parse_and_format_windows():
    wins = panel.parse_windows("DP-2=vehicle, HDMI-A-1=all; dp-2=combat, =x, DP-3")
    assert wins == [{"output": "DP-2", "screen": "vehicle"}, {"output": "HDMI-A-1", "screen": "all"},
                    {"output": "DP-3", "screen": None}]                 # a monitor counts once
    assert panel.format_windows(wins) == "DP-2=vehicle, HDMI-A-1=all, DP-3=all"
    assert panel.parse_windows([{"output": "DP-2", "screen": "combat"}, "junk"]) == [{"output": "DP-2", "screen": "combat"}]
    assert panel.parse_windows(None) == [] and panel.parse_windows("") == []


def test_planned_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    cfg = {"panel": {"screen": "DP-9", "windows": "DP-2=vehicle, HDMI-A-1=all"}}
    wins = panel.planned(cfg)
    assert [(w.output, w.screen, w.key, w.app_id) for w in wins] == [
        ("DP-2", "vehicle", "dp-2", "sc-panel-dp-2"), ("HDMI-A-1", "all", "hdmi-a-1", "sc-panel-hdmi-a-1")]
    assert wins[0].url(8766) == "http://127.0.0.1:8766/dash/?screen=vehicle&win=dp-2"
    assert wins[0].pid_file() == tmp_path / "cache/panel-dp-2.pid"
    assert wins[0].profile() == tmp_path / "cache/panel-browser-dp-2"
    one = panel.planned(cfg, screen="DP-1")                              # --screen: just that one, as before
    assert [(w.output, w.key, w.app_id) for w in one] == [("DP-1", "", "sc-panel")]
    assert one[0].url(8766) == "http://127.0.0.1:8766/dash/" and one[0].pid_file() == tmp_path / "cache/panel.pid"
    assert [w.output for w in panel.planned({"panel": {"screen": "DP-9"}})] == ["DP-9"]


def test_install_rules_one_per_window_and_old_ones_go(monkeypatch):
    monkeypatch.setattr(panel.shutil, "which", lambda n: "/usr/bin/" + n if n.endswith("6") else None)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        out = "abc,sc-panel,sc-panel-dp-9" if "kreadconfig6" in cmd[0] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    wins = [(panel.Win("DP-2", "vehicle", "dp-2"), {"x": 0, "y": 0, "w": 800, "h": 480}),
            (panel.Win("HDMI-A-1", "all", "hdmi-a-1"), None)]
    assert panel.install_rules(wins, run=run)
    sets = {(c[4], c[6]): c[7] for c in calls if c[0] == "kwriteconfig6" and len(c) == 8}
    assert sets[("sc-panel-dp-2", "wmclass")] == "sc-panel-dp-2" and sets[("sc-panel-dp-2", "wmclassmatch")] == "1"
    # KWin compares "name class" when wmclasscomplete is on: then an exact match never fits
    assert sets[("sc-panel-dp-2", "wmclasscomplete")] == "false"
    assert sets[("sc-panel-dp-2", "position")] == "0,0" and sets[("sc-panel-dp-2", "acceptfocus")] == "false"
    assert sets[("General", "rules")] == "abc,sc-panel-dp-2,sc-panel-hdmi-a-1"
    dropped = {c[4] for c in calls if "--delete" in c and c[4] not in ("sc-panel-hdmi-a-1",)}
    assert {"sc-panel", "sc-panel-dp-9"} <= dropped                     # the single window's and a stale one


def test_open_windows_on_kde_one_browser_per_monitor(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    monkeypatch.setattr(panel, "bridge_up", lambda url: True)
    mons = panel.outputs(run=fake_run(json.dumps(KSCREEN)))
    monkeypatch.setattr(panel, "outputs", lambda run=None: mons)
    monkeypatch.setattr(panel, "install_rules", lambda wins, run=None: True)
    monkeypatch.setattr(panel.time, "sleep", lambda s: None)
    started = []

    class Proc:
        pid, returncode = 4242, None

        def poll(self):
            return None

    def popen(cmd, **kw):
        started.append(cmd)
        return Proc()

    cfg = {"api": {"port": 8766}, "panel": {"windows": "HDMI-A-1=vehicle, DP-1=all, DP-7=combat"}}
    which = lambda n: "/usr/bin/firefox" if n == "firefox" else None     # noqa: E731
    assert panel.open_windows(cfg, which=which, desktop="kde", popen=popen) == 0
    assert [c[c.index("--class") + 1] for c in started] == ["sc-panel-hdmi-a-1", "sc-panel-dp-1"]
    assert started[0][-1] == "http://127.0.0.1:8766/dash/?screen=vehicle&win=hdmi-a-1"
    assert (tmp_path / "cache/panel-hdmi-a-1.pid").read_text() == "4242"
    out = capsys.readouterr()
    assert "Monitor DP-7 not found" in out.err and "HDMI-A-1 (vehicle), DP-1 (all)" in out.out


def test_place_on_hyprland_and_sway():
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[:2] == ["hyprctl", "clients"]:
            out = json.dumps([{"class": "sc-panel-dp-2"}])
        elif "get_tree" in cmd:
            out = json.dumps({"nodes": [{"nodes": [{"window_properties": {"class": "sc-panel-dp-2"}}]}]})
        else:
            out = ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    win = panel.Win("DP-2", "vehicle", "dp-2")
    assert panel.place("hyprland", win, {"name": "DP-2", "workspace": 4}, run, sleep=lambda s: None)
    assert ["hyprctl", "dispatch", "movetoworkspacesilent", "4,class:^(sc-panel-dp-2)$"] in calls
    calls.clear()
    assert panel.place("sway", win, {"name": "DP-2"}, run, sleep=lambda s: None)
    assert ["swaymsg", '[class="^sc-panel-dp-2$"] move container to output DP-2'] in calls
    assert not panel.place("sway", panel.Win("X", None, "x"), {"name": "X"}, run, tries=2, sleep=lambda s: None)


def test_running_and_stop_cover_every_window(monkeypatch, tmp_path):
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache/panel-dp-2.pid").write_text("999999")             # gone
    assert not panel.running()
    (tmp_path / "cache/panel-hdmi-a-1.pid").write_text(str(__import__("os").getpid()))
    assert panel.running()
    killed = []
    monkeypatch.setattr(panel.os, "killpg", lambda pid, sig: killed.append(pid))
    assert panel.stop() and killed == [__import__("os").getpid()]
    assert not list((tmp_path / "cache").glob("panel*.pid"))


def test_hiding_lets_go_of_the_focus_rule_for_a_moment(monkeypatch, tmp_path):
    """KWin does not minimise a window that may never take the focus: the rule steps aside, then back."""
    monkeypatch.setattr(panel.config, "resolve", lambda p, base=None: tmp_path / p)
    monkeypatch.setattr(panel.time, "sleep", lambda s: None)
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        out = "abc,sc-panel-dp-1" if "kreadconfig6" in cmd[0] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    which = lambda n: "/usr/bin/" + n                                     # noqa: E731
    assert panel.window("hide", run=run, which=which)
    steps = [("rule " + c[-1]) if "acceptfocusrule" in c else "start" if "org.kde.kwin.Scripting.start" in c
             else None for c in calls]
    steps = [x for x in steps if x]
    assert steps == ["rule 0", "start", "rule 2"]
    assert not any("--group" in c and "abc" in c for c in calls)        # someone else's rule stays
    calls.clear()
    assert panel.window("show", run=run, which=which)
    assert not any("acceptfocusrule" in c for c in calls)               # showing needs no focus


# ------------------------------------------------------------------ with the game
GAME = (4711, ["C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE\\Bin64\\StarCitizen.exe", "-envtag"])
LAUNCHER = (4700, ["C:\\Program Files\\Roberts Space Industries\\RSI Launcher\\RSI Launcher.exe"])


def test_game_running_means_the_game_not_the_launcher():
    assert panel.game_running([LAUNCHER, GAME])
    assert panel.game_running([(1, ["wine", "Z:\\games\\StarCitizen.exe"])])
    assert not panel.game_running([LAUNCHER, (2, ["/usr/bin/firefox", "starcitizen.exe.html"])])
    assert not panel.game_running([])


def test_panel_comes_up_with_the_game():
    procs, spawned, mode = [[LAUNCHER]], [], {"v": "show_hide"}
    w = panel.WithGame(every=3, spawn_fn=spawned.append, procs=lambda: procs[0],
                       load=lambda path: {"panel": {"with_game": mode["v"]}})
    assert w.tick(0) is None                                   # the first look only notes how it is
    procs[0] = [LAUNCHER, GAME]
    assert w.tick(1) is None                                   # looks every 3 s
    assert w.tick(3) == "show" and spawned == ["--show"]
    assert w.tick(6) is None and spawned == ["--show"]         # still running: nothing again
    procs[0] = [LAUNCHER]
    assert w.tick(9) == "hide" and spawned == ["--show", "--hide"]
    mode["v"] = "show"                                         # show only: no hiding afterwards
    procs[0] = [GAME]
    assert w.tick(12) == "show"
    procs[0] = []
    assert w.tick(15) is None and spawned == ["--show", "--hide", "--show"]
    mode["v"] = "nonsense"                                     # a wrong value counts as off
    procs[0] = [GAME]
    assert w.tick(18) is None
    w = panel.WithGame(spawn_fn=spawned.append, procs=[GAME], load=lambda path: {})
    w.tick(0)
    assert w.mode() == "off"


def test_a_bridge_that_starts_during_the_game_leaves_the_panel_alone():
    spawned = []
    w = panel.WithGame(spawn_fn=spawned.append, procs=[GAME], load=lambda path: {"panel": {"with_game": "show"}})
    assert w.tick(0) is None and w.tick(5) is None and spawned == []


def test_spawn_in_a_scope_of_its_own_with_the_desktop(monkeypatch):
    started = []
    monkeypatch.setattr(panel.system, "IS_WINDOWS", False)
    monkeypatch.setattr(panel.system, "desktop_env", lambda env=None: dict(env or {}, DISPLAY=":0"))
    panel.spawn("--show", popen=lambda cmd, **kw: started.append((cmd, kw)), which=lambda n: "/usr/bin/" + n,
                env={"INVOCATION_ID": "abc"})                  # run by systemd: in a scope of its own
    cmd, kw = started[0]
    assert cmd[:4] == ["systemd-run", "--user", "--scope", "--quiet"] and cmd[-3:] == ["-m", "bridge.panel", "--show"]
    assert kw["env"]["DISPLAY"] == ":0"
    panel.spawn("--hide", popen=lambda cmd, **kw: started.append((cmd, kw)), which=lambda n: "/usr/bin/" + n, env={})
    assert started[1][0][1:] == ["-m", "bridge.panel", "--hide"]  # started by hand: as it is


def test_desktop_env_from_the_users_systemd():
    from bridge import system

    out = "HOME=/home/m\nDISPLAY=:1\nWAYLAND_DISPLAY=wayland-0\nXAUTHORITY=/run/user/1000/xauth_x\nODD=$'a\\nb'\n"
    run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")   # noqa: E731
    env = system.desktop_env({"XDG_RUNTIME_DIR": "/run/user/1000"}, run=run)
    assert env["DISPLAY"] == ":1" and env["WAYLAND_DISPLAY"] == "wayland-0" and "ODD" not in env and "HOME" not in env
    mine = system.desktop_env({"XDG_RUNTIME_DIR": "/x", "DISPLAY": ":5"}, run=run)
    assert mine["DISPLAY"] == ":5" and "WAYLAND_DISPLAY" not in mine   # already on the desktop: as it is
