import http.client
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

from bridge import config, setup
from conftest import ROOT

DASH = ROOT / "dash"

GAME_ROOT = "drive_c/Program Files/Roberts Space Industries/StarCitizen"


def make_game(prefix: Path, channels=("LIVE", "PTU"), usercfg=("LIVE",)) -> Path:
    root = prefix / GAME_ROOT
    for ch in channels:
        (root / ch / "Bin64").mkdir(parents=True)
        (root / ch / "Bin64" / "StarCitizen.exe").write_bytes(b"MZ")
        (root / ch / "build_manifest.id").write_text(
            json.dumps({"Data": {"Branch": f"sc-alpha-{ch.lower()}", "RequestedP4ChangeNum": "123"}}))
        if ch in usercfg:
            (root / ch / "user.cfg").write_text("grpc.client.server.enabled = 1\nserver.game.telemetry.enabled = 1\n")
    return root


@pytest.fixture
def env(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "config.example.yaml").write_text((ROOT / "config.example.yaml").read_text())
    prefix = tmp_path / "home" / "Games" / "star-citizen"
    root = make_game(prefix)
    cfg = project / "config.yaml"
    cfg.write_text((ROOT / "config.example.yaml").read_text().replace(
        "wine_prefix: ~/Games/star-citizen", f"wine_prefix: {prefix}"))
    s = setup.Setup(cfg_path=cfg, project=project, home=tmp_path / "home", proc=tmp_path / "noproc",
                    session=lambda: ({"XDG_RUNTIME_DIR": "/run/user/1000"}, None))
    s.distro = "arch"
    return {"setup": s, "project": project, "prefix": prefix, "root": root, "cfg": cfg, "tmp": tmp_path}


# ------------------------------------------------------------------ config.yaml, line by line
def test_set_lines_keeps_comments_and_other_lines():
    lines = ["# top\n", "channel: LIVE    # game channel\n", "paths:\n", "  wine_prefix: ~/x  # where\n",
             "  fields: fields.yaml\n", "telemetry:\n", "  address: 127.0.0.1:2942\n"]
    out = setup.set_lines(lines, ("channel",), "PTU")
    assert out[1] == "channel: PTU     # game channel\n"          # the comment keeps its column
    out = setup.set_lines(out, ("paths", "wine_prefix"), '"/a b/c"')
    assert out[3] == '  wine_prefix: "/a b/c"  # where\n'
    assert out[0] == lines[0] and out[4:] == lines[4:]


def test_set_lines_adds_missing_keys():
    out = setup.set_lines(["paths:\n", "    fields: f.yaml\n"], ("paths", "wine_prefix"), "~/p")
    assert out == ["paths:\n", "    wine_prefix: ~/p\n", "    fields: f.yaml\n"]
    out = setup.set_lines(["log:\n", "  level: INFO"], ("channel",), "PTU")
    assert out == ["log:\n", "  level: INFO\n", "channel: PTU\n"]
    out = setup.set_lines([], ("paths", "wine_prefix"), "~/p")
    assert out == ["paths:\n", "  wine_prefix: ~/p\n"]


def test_edit_config_makes_the_file_from_the_example(tmp_path):
    example = tmp_path / "config.example.yaml"
    example.write_text("# example\nchannel: LIVE  # c\n")
    target = tmp_path / "config.yaml"
    setup.edit_config(target, ("channel",), "PTU", example)
    assert target.read_text() == "# example\nchannel: PTU   # c\n"


def test_edit_config_quotes_text_that_reads_as_another_type(tmp_path):
    target = tmp_path / "config.yaml"
    target.write_text("shields:\n  scale: auto   # how\n")
    setup.edit_config(target, ("shields", "scale"), "100")
    assert target.read_text() == 'shields:\n  scale: "100"  # how\n'
    setup.edit_config(target, ("shields", "scale"), "01")
    assert yaml.safe_load(target.read_text())["shields"]["scale"] == "01"


def test_edit_config_handles_quoted_values(tmp_path):
    target = tmp_path / "config.yaml"
    target.write_text('paths:\n  wine_prefix: "~/a#b"  # quoted hash\n')
    setup.edit_config(target, ("paths", "wine_prefix"), "/new place")
    assert target.read_text() == 'paths:\n  wine_prefix: "/new place"  # quoted hash\n'


def test_edit_config_writes_nothing_when_it_cannot_read_back(tmp_path):
    target = tmp_path / "config.yaml"
    original = "paths: {wine_prefix: ~/x}   # inline mapping\n"
    target.write_text(original)
    with pytest.raises(setup.SetupError):
        setup.edit_config(target, ("paths", "wine_prefix"), "/new")
    assert target.read_text() == original


# ------------------------------------------------------------------ game folders
def test_channels_versions_and_user_cfg(env):
    s = env["setup"]
    st = s.status()
    chans = {c["name"]: c for c in st["game"]["channels"]}
    assert list(chans) == ["LIVE", "PTU"]
    assert chans["LIVE"]["version"] == "sc-alpha-live, build 123"
    assert chans["LIVE"]["usercfg"] == {"ok": True, "exists": True, "missing": []}
    assert chans["PTU"]["usercfg"]["exists"] is False and not chans["PTU"]["usercfg"]["ok"]
    assert chans["LIVE"]["actionmaps"] is False


def test_schema_state_per_channel(env):
    s, project, root = env["setup"], env["project"], env["root"]
    live = project / "sc.desc"
    live.write_bytes(b"...rpc TriggerGameAction...")
    old = time.time() - 3600
    os.utime(live, (old, old))
    chans = {c["name"]: c for c in s.status()["game"]["channels"]}
    assert chans["LIVE"]["schema"]["exists"] and chans["LIVE"]["schema"]["stale"]   # exe is newer
    assert chans["LIVE"]["schema"]["actions"] is True
    ptu = chans["PTU"]["schema"]
    assert ptu["file"] == "sc-PTU.desc" and not ptu["exists"] and ptu["fallback"]
    (project / "sc-PTU.desc").write_bytes(b"no actions")
    ptu = {c["name"]: c for c in s.status()["game"]["channels"]}["PTU"]["schema"]
    assert ptu["exists"] and not ptu["stale"] and not ptu["fallback"] and ptu["actions"] is False
    assert ptu["power"] == [] and ptu["changes"] is None    # not a schema: nothing to show


def test_schema_changes_and_power_per_channel(env):
    from test_schema import live_files, with_power_levels

    from bridge import schema as schema_mod
    from conftest import live_fds

    s, project = env["setup"], env["project"]
    desc = project / "sc-PTU.desc"
    desc.write_bytes(live_fds().SerializeToString())
    ptu = {c["name"]: c for c in s.status()["game"]["channels"]}["PTU"]["schema"]
    assert ptu["power"] == [] and ptu["changes"] is None    # no .previous yet
    schema_mod.save(schema_mod.build_set(with_power_levels(live_files())), desc)
    ptu = {c["name"]: c for c in s.status()["game"]["channels"]}["PTU"]["schema"]
    assert "vehicle.state.power.shield_generators.allocated" in ptu["power"]
    assert ptu["changes"]["changed"] == [["vehicle.state.power.shield_generators", "bool", "message"]]
    assert ptu["changes"]["since"]


def test_set_channel(env):
    s, cfg = env["setup"], env["cfg"]
    assert s.set_channel("ptu") == "PTU"
    assert config.load(cfg)["channel"] == "PTU"
    assert "channel: PTU" in cfg.read_text() and "# --- Most important" in cfg.read_text()
    with pytest.raises(setup.SetupError):
        s.set_channel("../etc")
    with pytest.raises(setup.SetupError):
        s.set_channel("NOPE")
    assert s.set_channel("EPTU") == "EPTU"          # known channel, even when not installed (yet)


def test_set_prefix(env, tmp_path):
    s = env["setup"]
    other = env["tmp"] / "home" / "other-prefix"
    make_game(other, channels=("LIVE",))
    assert s.set_prefix(str(other)) == "~/other-prefix"
    assert config.load(env["cfg"])["paths"]["wine_prefix"] == "~/other-prefix"
    with pytest.raises(setup.SetupError):
        s.set_prefix(str(tmp_path))                 # no Star Citizen there


def test_fix_user_cfg_with_backup_and_crlf(env):
    s, root = env["setup"], env["root"]
    ptu = root / "PTU" / "user.cfg"
    ptu.write_bytes(b"r_displayInfo = 0\r\ngrpc.client.server.enabled = 0\r\n")
    msg = s.fix_user_cfg("PTU")
    assert "PTU" in msg and "Backup" in msg
    assert ptu.read_bytes() == (b"r_displayInfo = 0\r\ngrpc.client.server.enabled = 1\r\n"
                                b"server.game.telemetry.enabled = 1\r\n")
    assert len(list(ptu.parent.glob("user.cfg.backup-*"))) == 1
    s.fix_user_cfg("PTU")
    assert ptu.read_bytes().count(b"server.game.telemetry.enabled") == 1
    assert setup.user_cfg_state(root / "PTU")["ok"]
    with pytest.raises(setup.SetupError):
        s.fix_user_cfg("EPTU")


# ------------------------------------------------------------------ search
def test_find_installs_walks_wisely(tmp_path):
    home = tmp_path / "home"
    make_game(home / "Games" / "star-citizen", channels=("LIVE", "PTU"))
    make_game(home / ".local/share/Steam/steamapps/compatdata/123/pfx", channels=("LIVE",))
    make_game(home / ".cache/old/prefix")                                 # caches are skipped
    (home / "Games" / "other" / "drive_c").mkdir(parents=True)            # a prefix without the game
    found, complete = setup.find_installs([(home, 9)], GAME_ROOT)
    assert complete
    got = {Path(f["prefix"]).relative_to(home).as_posix(): f["channels"] for f in found}
    assert got == {"Games/star-citizen": ["LIVE", "PTU"], ".local/share/Steam/steamapps/compatdata/123/pfx": ["LIVE"]}


def test_find_installs_stops_on_time(tmp_path):
    make_game(tmp_path / "a")
    ticks = iter(range(0, 1000, 10))
    found, complete = setup.find_installs([(tmp_path, 9)], GAME_ROOT, budget_s=5, clock=lambda: next(ticks))
    assert not complete


# ------------------------------------------------------------------ processes and small readers
def fake_proc(tmp_path, cmdlines: dict[int, list[str]]) -> Path:
    proc = tmp_path / "proc"
    for pid, argv in cmdlines.items():
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    (proc / "self").mkdir()
    return proc


def test_processes_bridge_and_game(tmp_path):
    proc = fake_proc(tmp_path, {
        10: ["/home/u/p/.venv/bin/python", "-m", "bridge"],
        11: ["/home/u/p/.venv/bin/python", "-m", "bridge.setup"],
        12: ["C:\\Program Files\\Roberts Space Industries\\StarCitizen\\PTU\\Bin64\\StarCitizen.exe", "-no_login_dialog"],
        13: ["C:\\Program Files\\Roberts Space Industries\\RSI Launcher\\RSI Launcher.exe"],
    })
    procs = setup.processes(proc)
    assert setup.bridge_pids(procs) == [10]
    assert setup.game_processes(procs) == {"game": True, "launcher": True, "channel": "PTU"}


def test_parse_show_distro_and_joysticks(tmp_path):
    assert setup.parse_show("LoadState=loaded\nActiveState=active\nbad line\n") == {
        "LoadState": "loaded", "ActiveState": "active"}
    osr = tmp_path / "os-release"
    osr.write_text('NAME="CachyOS Linux"\nID=cachyos\nID_LIKE=arch\n')
    assert setup.distro(osr) == "arch"
    osr.write_text('ID=ubuntu\nID_LIKE=debian\n')
    assert setup.distro(osr) == "debian"
    dev = tmp_path / "devices"
    dev.write_text('N: Name="Thrustmaster T.16000M"\nH: Handlers=event12 js0\n\n'
                   'N: Name="SC Bridge"\nH: Handlers=event20 js3\n\n'
                   'N: Name="Some Keyboard"\nH: Handlers=sysrq kbd event3\n')
    sticks = setup.joysticks(dev, tmp_path)
    assert [s["name"] for s in sticks] == ["Thrustmaster T.16000M"] and sticks[0]["readable"] is False


def test_software_shows_pacman_commands(env):
    s = env["setup"]
    s.which = lambda name: None
    s.distro, s.desktop, s.immutable = "arch", "kde", None
    items = {i["id"]: i for i in s.software(s.cfg(), companion_up=False)}
    assert items["kscreen"]["fix"] == "sudo pacman -S --needed kscreen"
    assert items["kconfig"]["fix"] == "sudo pacman -S --needed kconfig"
    assert items["lug"]["fix"] == "paru -S lug-helper"
    assert items["browser"]["fix"] == "sudo pacman -S --needed firefox"
    assert items["companion"]["link"].startswith("https://bitfocus.io")
    assert items["venv"]["fix"].endswith("install.sh")
    s.distro = "fedora"
    items = {i["id"]: i for i in s.software(s.cfg(), companion_up=True)}
    assert items["kscreen"]["fix"] is None and "kscreen" in items["kscreen"]["hint"]    # comes with Plasma
    assert "lug" not in items                                                          # AUR only
    assert items["browser"]["fix"] == "sudo dnf install firefox"
    assert items["companion"]["ok"]


@pytest.mark.parametrize("family,immutable,desktop,expect", [
    ("debian", None, "x11", {"browser": "sudo apt install firefox", "xdotool": "sudo apt install xdotool"}),
    ("suse", None, "kde", {"browser": "sudo zypper install MozillaFirefox"}),
    ("fedora", "ostree", "kde", {"browser": "rpm-ostree install firefox  (then restart)"}),
    ("arch", "steamos", "kde", {"browser": None, "git": None}),
])
def test_software_per_distro(env, family, immutable, desktop, expect):
    s = env["setup"]
    s.which = lambda name: None
    s.distro, s.immutable, s.desktop, s.distro_name = family, immutable, desktop, "Some Linux"
    items = {i["id"]: i for i in s.software(s.cfg(), companion_up=False)}
    for key, fix in expect.items():
        assert items[key]["fix"] == fix, key
    assert ("xdotool" in items) == (desktop == "x11") and ("kscreen" in items) == (desktop == "kde")
    assert ("immutable" in items) == bool(immutable)
    assert items["desktop"]["ok"] is True


def test_gnome_has_no_focus_back(env):
    s = env["setup"]
    s.which = lambda name: None
    s.distro, s.immutable, s.desktop = "fedora", None, "gnome"
    item = {i["id"]: i for i in s.software(s.cfg(), companion_up=False)}["desktop"]
    assert item["ok"] is False and "GNOME" in item["name"] and "Razer" in item["hint"]


@pytest.mark.parametrize("text,family,name,frozen", [
    ('NAME="CachyOS Linux"\nPRETTY_NAME="CachyOS"\nID=cachyos\nID_LIKE=arch\n', "arch", "CachyOS", None),
    ('PRETTY_NAME="Bazzite"\nID=bazzite\nID_LIKE="fedora"\nVARIANT_ID=bazzite-deck\n', "fedora", "Bazzite", "ostree"),
    ('PRETTY_NAME="SteamOS"\nID=steamos\nID_LIKE=arch\n', "arch", "SteamOS", "steamos"),
    ('PRETTY_NAME="Nobara Linux 41"\nID=nobara\nID_LIKE="rhel centos fedora"\n', "fedora", "Nobara Linux 41", None),
    ('PRETTY_NAME="Pop!_OS 24.04 LTS"\nID=pop\nID_LIKE="ubuntu debian"\n', "debian", "Pop!_OS 24.04 LTS", None),
    ('PRETTY_NAME="Linux Mint 22"\nID=linuxmint\nID_LIKE="ubuntu debian"\n', "debian", "Linux Mint 22", None),
    ('PRETTY_NAME="openSUSE Tumbleweed"\nID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', "suse",
     "openSUSE Tumbleweed", None),
])
def test_gaming_distros(tmp_path, text, family, name, frozen):
    f = tmp_path / "os-release"
    f.write_text(text)
    assert setup.distro(f) == family and setup.distro_name(f) == name
    assert setup.immutable(f, tmp_path / "no-ostree") == frozen


def test_desktops():
    from bridge import focus

    runs = []
    run = lambda cmd, **kw: runs.append(cmd) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()  # noqa: E731
    have = lambda name: f"/usr/bin/{name}"  # noqa: E731
    f = focus.for_desktop(Path("/tmp/x.js"), {"HYPRLAND_INSTANCE_SIGNATURE": "x"}, which=have, run=run)
    assert f() is True and runs[-1][:3] == ["hyprctl", "dispatch", "focuswindow"]
    f = focus.for_desktop(Path("/tmp/x.js"), {"SWAYSOCK": "/run/s"}, which=have, run=run)
    assert f() is True and runs[-1][0] == "swaymsg"
    f = focus.for_desktop(Path("/tmp/x.js"), {"XDG_CURRENT_DESKTOP": "XFCE", "DISPLAY": ":0"}, which=have, run=run)
    assert f() is True and runs[-1][:2] == ["xdotool", "search"]
    assert isinstance(focus.for_desktop(Path("/tmp/x.js"), {"XDG_CURRENT_DESKTOP": "KDE"}, which=have, run=run),
                      focus.GameFocus)
    gnome = focus.for_desktop(Path("/tmp/x.js"), {"XDG_CURRENT_DESKTOP": "GNOME", "WAYLAND_DISPLAY": "w"},
                              which=have, run=run)
    assert gnome() is False and gnome() is False
    none = focus.for_desktop(Path("/tmp/x.js"), {"XDG_CURRENT_DESKTOP": "XFCE", "DISPLAY": ":0"},
                             which=lambda n: None, run=run)
    assert none() is False                                           # no xdotool
    bad = focus.CommandFocus("Sway", [["swaymsg", "x"]],
                             run=lambda cmd, **kw: type("R", (), {"returncode": 2, "stdout": "", "stderr": "no"})())
    assert bad() is False and bad.failed and bad() is False


def test_service_status_from_systemctl(env):
    s = env["setup"]
    s.which = lambda name: "/usr/bin/" + name

    class Res:
        stdout = ("LoadState=loaded\nActiveState=active\nSubState=running\nUnitFileState=enabled\nMainPID=4242\n"
                  f"ActiveEnterTimestamp=Wed 2026-12-02 22:00:00 CET\nMemoryCurrent=83886080\n"
                  f"WorkingDirectory={env['project']}\n")

    s.run = lambda *a, **k: Res()
    svc = s.service()
    assert svc["installed"] and svc["enabled"] and svc["state"] == "active" and svc["pid"] == 4242
    assert svc["memory_mb"] == 80 and svc["this_project"]
    Res.stdout = "LoadState=not-found\nActiveState=inactive\nUnitFileState=\nMainPID=0\nMemoryCurrent=[not set]\n"
    svc = s.service()
    assert not svc["installed"] and svc["pid"] is None and svc["memory_mb"] is None


def test_user_session_found_without_its_variables(tmp_path):
    """systemctl --user from a window that was not started in the desktop session (CachyOS report)."""
    from bridge import system

    run = tmp_path / "run" / "user"
    (run / "1000").mkdir(parents=True)
    (run / "1000" / "bus").write_text("")
    env = system.session_env({"USER": "q"}, uid=1000, run_root=run)
    assert env["XDG_RUNTIME_DIR"] == str(run / "1000")
    assert env["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={run / '1000' / 'bus'}"
    mine = {"XDG_RUNTIME_DIR": str(run / "1000"), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/elsewhere"}
    assert system.session_env(mine, uid=1000, run_root=run) == mine          # what is set stays
    assert system.session_problem({"USER": "q"}, uid=1000, run_root=run) is None
    no = system.session_problem({"USER": "q"}, uid=1001, run_root=run)
    assert "No systemd user session for q" in no and "loginctl enable-linger q" in no
    root = system.session_problem({"SUDO_USER": "q"}, uid=0, run_root=run)
    assert "root (sudo, for q)" in root and "without sudo" in root


def test_service_without_a_user_session(env):
    s = env["setup"]
    s.which = lambda name: "/usr/bin/" + name
    calls = []
    s.run = lambda *a, **k: calls.append(a) or None
    s.session = lambda: ({}, "No systemd user session for q here")
    assert s.service() == {"available": False, "problem": "No systemd user session for q here"}
    assert calls == []                                       # systemctl is not even asked
    with pytest.raises(setup.SetupError, match="No systemd user session"):
        s.service_action("install")
    seen = {}
    s.session = lambda: ({"XDG_RUNTIME_DIR": "/run/user/1000"}, None)
    s.jobs.run = lambda title, argv, cwd, env=None: seen.update(title=title, env=env) or {}
    s.service_action("install")
    assert seen == {"title": "Install the bridge service", "env": {"XDG_RUNTIME_DIR": "/run/user/1000"}}


def test_report_text(env):
    text = setup.report(env["setup"].status())
    assert "Star Citizen" in text and "LIVE" in text and "Software" in text


# ------------------------------------------------------------------ jobs
def test_jobs_one_at_a_time(tmp_path):
    jobs = setup.Jobs()
    jobs.run("sleepy", ["sh", "-c", "echo hello; sleep 0.3; echo done"], tmp_path)
    with pytest.raises(setup.Busy):
        jobs.run("second", ["true"], tmp_path)
    for _ in range(50):
        if not jobs.state()["running"]:
            break
        time.sleep(0.05)
    st = jobs.state()
    assert st["rc"] == 0 and st["output"][1:] == ["hello", "done"]
    jobs.call("fn", lambda log: (log("x"), [1, 2])[1])
    for _ in range(50):
        if not jobs.state()["running"]:
            break
        time.sleep(0.05)
    assert jobs.state()["result"] == [1, 2] and jobs.state()["output"] == ["x"]


def test_window_command_prefers_an_app_window(tmp_path):
    have = {"firefox": "/usr/bin/firefox", "chromium": "/usr/bin/chromium"}
    cmd = setup.window_command("http://127.0.0.1:8767/", tmp_path, which=have.get)
    assert cmd[0] == "/usr/bin/chromium" and "--app=http://127.0.0.1:8767/" in cmd
    del have["chromium"]
    cmd = setup.window_command("http://127.0.0.1:8767/", tmp_path, which=have.get)
    assert cmd[0] == "/usr/bin/firefox" and "--profile" in cmd
    assert setup.window_command("u", tmp_path, which=lambda n: None) is None


# ------------------------------------------------------------------ the server
@pytest.fixture
def server(env):
    srv = setup.Server(env["setup"], 0, ROOT / "dash")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(srv, path, body=None, headers=None):
    port = srv.server_address[1]
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method="POST" if data else "GET")
    if data:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as err:
        return err.code, err.headers, err.read()


def test_server_page_has_token_and_strict_headers(server):
    code, headers, body = call(server, "/")
    assert code == 200 and server.token.encode() in body and b"__SETUP_TOKEN__" not in body
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert call(server, "/setup.css")[0] == 200
    assert call(server, "/index.html")[0] == 404            # only the files of the setup page
    assert call(server, "/../config.yaml")[0] == 404
    code, _, body = call(server, "/api/status")
    assert code == 200 and json.loads(body)["app"] == setup.APP


def test_server_refuses_without_token_host_or_origin(server, env):
    tok = {"X-Setup-Token": server.token}
    assert call(server, "/api/channel", {"channel": "PTU"})[0] == 403
    assert call(server, "/api/channel", {"channel": "PTU"}, {**tok, "Origin": "http://evil.example"})[0] == 403
    assert call(server, "/api/status", None, {"Host": "evil.example:8767"})[0] == 403
    assert config.load(env["cfg"])["channel"] == "LIVE"
    code, _, body = call(server, "/api/channel", {"channel": "PTU"}, tok)
    assert code == 200 and json.loads(body)["channel"] == "PTU"
    assert config.load(env["cfg"])["channel"] == "PTU"
    code, _, body = call(server, "/api/channel", {"channel": "x/y"}, tok)
    assert code == 400 and "not a channel" in json.loads(body)["error"]
    assert call(server, "/api/service/explode", {}, tok)[0] == 400


def test_the_bridge_does_not_serve_the_setup_page():
    from bridge import dash

    assert dash.static_file("setup.html") is None and dash.static_file("setup.js") is None
    assert dash.static_file("index.html") is not None


def test_fix_user_cfg_adds_the_action_line_for_5_0(env):
    s, root = env["setup"], env["root"]
    (root / "PTU" / "build_manifest.id").write_text(json.dumps({"Data": {"Branch": "sc-alpha-5.0.0"}}))
    s.fix_user_cfg("PTU")
    text = (root / "PTU" / "user.cfg").read_text()
    assert "server.game.telemetry.trigger.actions.enabled = 1" in text
    assert "server.game.telemetry.debug.displayinfo = 1" in text          # ping and server frame rate
    assert "server.game.telemetry.trigger" not in (root / "LIVE" / "user.cfg").read_text()
    assert setup.user_cfg_state(root / "PTU")["ok"]


def test_channel_reports_what_game_log_says(env):
    s, root = env["setup"], env["root"]
    (root / "PTU" / "Game.log").write_text(
        '<t> BackupNameAttachment=" Build(13340069) 02 Dec 26"\n<t> [Notice] <GRPC Server> No services configured\n')
    chans = {c["name"]: c for c in s.status()["game"]["channels"]}
    assert chans["PTU"]["gamelog"]["state"] == "off" and chans["PTU"]["gamelog"]["build"] == "13340069"
    assert chans["LIVE"]["gamelog"]["state"] == "none"
    assert "NOT started" in setup.report(s.status())


def test_status_says_when_the_code_changed_under_the_window(env, server):
    bridge_dir = env["project"] / "bridge"
    bridge_dir.mkdir()
    (bridge_dir / "x.py").write_text("")
    server.code = setup.code_id(env["project"])
    assert json.loads(call(server, "/api/status")[2])["outdated"] is False
    later = time.time() + 5
    os.utime(bridge_dir / "x.py", (later, later))
    assert json.loads(call(server, "/api/status")[2])["outdated"] is True


# ------------------------------------------------------------------ tablet and phone
IP_JSON = json.dumps([
    {"ifname": "enp5s0", "addr_info": [{"local": "192.168.1.23", "prefixlen": 24}]},
    {"ifname": "docker0", "addr_info": [{"local": "172.17.0.1", "prefixlen": 16}]},
    {"ifname": "tailscale0", "addr_info": [{"local": "100.101.2.3", "prefixlen": 32}]},
])


class FakeRun:
    def __init__(self, active=()):
        self.active = set(active)

    def __call__(self, argv, **_kw):
        class R:
            stdout = ""
        if argv[:2] == ["ip", "-j"]:
            R.stdout = IP_JSON
        elif argv[:2] == ["systemctl", "is-active"]:
            R.stdout = "active\n" if argv[2] in self.active else "inactive\n"
        return R()


def test_lan_addresses_and_firewall_command():
    addrs = setup.lan_addresses(FakeRun())
    assert addrs == [{"iface": "enp5s0", "ip": "192.168.1.23", "prefix": 24}]
    fw = setup.firewall(FakeRun({"ufw"}), 8768, addrs)
    assert fw["name"] == "ufw" and "from 192.168.1.0/24 to any port 8768 proto tcp" in fw["command"]
    assert setup.firewall(FakeRun({"firewalld"}), 8768, addrs)["command"].startswith("sudo firewall-cmd")
    assert setup.firewall(FakeRun(), 8768, addrs) == {"name": None, "command": None}


def test_remote_switch_pair_and_remove(env, server):
    s = env["setup"]
    s.run = FakeRun({"ufw"})
    tok = {"X-Setup-Token": server.token}
    st = s.remote(s.cfg(), None)
    assert st["enabled"] is False and st["firewall"]["command"] is None and st["devices"] == []
    code, _, body = call(server, "/api/remote/pair", {}, tok)
    assert code == 400 and "first" in json.loads(body)["error"]             # off: no codes
    code, _, body = call(server, "/api/remote/enable", {"on": True}, tok)
    assert code == 200 and config.load(env["cfg"])["remote"]["enabled"] is True
    text = env["cfg"].read_text()
    assert yaml.safe_load(text)["plugins"]["remote"]["enabled"] is True and "channel: LIVE" in text
    code, _, body = call(server, "/api/remote/pair", {}, tok)
    pin = json.loads(body)["pin"]
    assert code == 200 and len(pin) == 6 and pin.isdigit()
    store = s.remote_store()
    assert store.pairing()["active"]
    device, _ = store.pair(pin, "Tablet")
    st = s.remote(s.cfg(), {"remote": {"listening": True}})
    assert st["listening"] and st["addresses"][0]["url"] == "http://192.168.1.23:8768"
    assert [d["name"] for d in st["devices"]] == ["Tablet"] and "hash" not in st["devices"][0]
    assert call(server, "/api/remote/remove", {"id": "nope"}, tok)[0] == 400
    assert call(server, "/api/remote/remove", {"id": device["id"]}, tok)[0] == 200
    assert store.devices() == []
    assert call(server, "/api/remote/enable", {"on": False}, tok)[0] == 200
    assert config.load(env["cfg"])["remote"]["enabled"] is False


def test_blackbox_files_and_save_without_bridge(env, server):
    s = env["setup"]
    assert s.blackbox_files() == []
    folder = s.path("logs/blackbox")
    folder.mkdir(parents=True)
    (folder / "2026-12-03 08-31-12 collision.jsonl.gz").write_bytes(b"x" * 3000)
    assert s.blackbox_files() == [{"name": "2026-12-03 08-31-12 collision.jsonl.gz", "kb": 2}]
    code, _, body = call(server, "/api/blackbox", {}, {"X-Setup-Token": server.token})
    assert code == 400 and "not running" in json.loads(body)["error"]


def test_panel_actions(env, server, monkeypatch):
    s = env["setup"]
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[-1])
        out = {"--show": "Panel shown.", "--hide": "Panel hidden.", "--stop": "Panel closed."}[cmd[-1]]
        return subprocess.CompletedProcess(cmd, 0, stdout=out + "\n", stderr="")

    s.run = run
    assert s.panel_action("hide") == {"message": "Panel hidden."}
    assert s.panel_action("open") == {"message": "Panel shown."}
    assert s.panel_action("close") == {"message": "Panel closed."}
    assert calls == ["--hide", "--show", "--stop"]
    with pytest.raises(setup.SetupError):
        s.panel_action("explode")

    s.run = lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 1, stdout="", stderr="Could not reach KWin to hide or show the panel (KDE Plasma only).\n")
    with pytest.raises(setup.SetupError, match="KWin"):
        s.panel_action("hide")

    from bridge import panel
    monkeypatch.setattr(panel, "running", lambda: True)
    assert s.panel_state()["running"] is True
    code, _, body = call(server, "/api/panel", {"op": "nope"}, {"X-Setup-Token": server.token})
    assert code == 400
    assert call(server, "/api/panel", {"op": "hide"}, {})[0] == 403          # no token


def test_monitors_and_a_screen_per_monitor(env, monkeypatch):
    from bridge import config, panel

    s = env["setup"]
    calls = []
    s.survey = lambda: calls.append(1) or {
        "desktop": "kde", "hint": "",
        "monitors": [{"name": "DP-1", "x": 0, "y": 0, "w": 2560, "h": 1440, "primary": True, "touch": []},
                     {"name": "HDMI-A-1", "x": 2560, "y": 0, "w": 1024, "h": 600, "primary": False,
                      "touch": [{"name": "ILITEK ILITEK-TP", "kind": "touch", "sure": True}]}],
        "loose": []}
    st = s.status()["panel"]
    assert st["placement"] and st["windows"] == [] and st["monitors"][1]["touch"][0]["name"] == "ILITEK ILITEK-TP"
    assert {"id": "all", "title": "All in one"} in st["screens"] or st["screens"][0]["id"] == "all"
    s.status()
    assert len(calls) == 1                                 # asked the desktop once, not every second
    monkeypatch.setattr(panel, "running", lambda: False)
    ids = [x["id"] for x in st["screens"]]
    res = s.save_windows([{"output": "HDMI-A-1", "screen": ids[-1]}, {"output": "DP-1", "screen": ""}])
    assert "Saved" in res["message"]
    cfg = config.load(s.cfg_path)
    assert cfg["panel"]["windows"] == f"HDMI-A-1={ids[-1]}"
    assert s.status()["panel"]["windows"] == [{"output": "HDMI-A-1", "screen": ids[-1]}]
    with pytest.raises(setup.SetupError, match="no screen"):
        s.save_windows([{"output": "HDMI-A-1", "screen": "nope"}])
    with pytest.raises(setup.SetupError, match="monitor name"):
        s.save_windows([{"output": "DP-1; rm -rf", "screen": "all"}])
    s.save_windows([])
    assert config.load(s.cfg_path)["panel"]["windows"] == ""
    s.monitors(fresh=True)
    assert len(calls) == 2


def test_panel_with_the_game(env, monkeypatch):
    from bridge import config, panel

    s = env["setup"]
    s.survey = lambda: {"desktop": "kde", "monitors": [], "loose": [], "hint": ""}
    assert s.panel_state()["with_game"] == "off"
    assert "comes up" in s.set_with_game("show_hide")["message"]
    assert config.load(s.cfg_path)["panel"]["with_game"] == "show_hide"
    assert s.panel_state()["with_game"] == "show_hide"
    with pytest.raises(setup.SetupError):
        s.set_with_game("always")
    assert panel.WithGame(s.cfg_path).mode() == "show_hide"       # the bridge reads it at the next start


def test_channel_reports_the_passphrase_for_5_0_only(env):
    s, root = env["setup"], env["root"]
    (root / "PTU" / "build_manifest.id").write_text(json.dumps({"Data": {"Branch": "sc-alpha-5.0.0"}}))
    cfg = s.cfg()
    assert s.passphrase_info(cfg, root / "LIVE") is None                     # 4.x has none
    assert s.passphrase_info(cfg, root / "PTU") == {"source": "", "option_off": False}
    prof = root / "PTU" / "user" / "client" / "0" / "Profiles" / "default"
    prof.mkdir(parents=True)
    (prof / "attributes.xml").write_text('<Attributes><Attr name="GameTelemetryEnabled" value="0"/>'
                                         '<Attr name="GameTelemetryPassphrase" value="never-shown"/></Attributes>')
    info = s.passphrase_info(cfg, root / "PTU")
    assert info["option_off"] and "profile" in info["source"] and "never-shown" not in json.dumps(info)


# ------------------------------------------------------------------ settings from the window (bridge/settings.py)
def test_the_window_changes_one_setting_and_checks_it(server, env):
    tok = {"X-Setup-Token": server.token}
    assert call(server, "/api/setting", {"path": "thresholds.landing_speed", "value": "25"})[0] == 403
    code, _, body = call(server, "/api/setting", {"path": "thresholds.landing_speed", "value": "25"}, tok)
    assert code == 200 and "Landing speed" in json.loads(body)["message"]
    assert config.load(env["cfg"])["thresholds"]["landing_speed"] == 25.0
    for path, value in (("thresholds.landing_speed", "fast"), ("thresholds.landing_speed", "-3"),
                        ("telemetry.passphrase", "x"), ("identity.handle", "me"), ("channel", "PTU"),
                        ("shields.scale", "50"), ("telemetry.address", "nope"), ("dash.layout", "a\nb")):
        code, _, body = call(server, "/api/setting", {"path": path, "value": value}, tok)
        assert code == 400, (path, value)
    assert config.load(env["cfg"])["channel"] == "LIVE"
    code, _, _ = call(server, "/api/setting", {"path": "shields.scale", "value": "100"}, tok)
    assert code == 200 and config.load(env["cfg"])["shields"]["scale"] == "100"
    code, _, _ = call(server, "/api/setting", {"path": "identity.show", "value": True}, tok)
    assert code == 200 and config.load(env["cfg"])["identity"]["show"] is True
    code, _, _ = call(server, "/api/setting", {"path": "pages.scan", "value": "16"}, tok)
    assert code == 200 and config.load(env["cfg"])["pages"]["scan"] == 16
    st = env["setup"].status()
    landing = next(it for g in st["settings"]["advanced"] for it in g["settings"] if it["path"] == "thresholds.landing_speed")
    assert landing["changed"] and landing["file"] == "advanced.warnings.landing_speed" and landing["unit"] == "m/s"


# ------------------------------------------------------------------ the missions window
def test_missions_window_reads_the_logs_and_takes_ticks(server, env):
    from bridge.plugins.processors.missions import data as missions

    code, _, body = call(server, "/missions")
    assert code == 200 and server.token.encode() in body and b"missions.js" in body
    assert call(server, "/missions.js")[0] == 200 and call(server, "/missions.css")[0] == 200
    state = json.loads(call(server, "/api/missions")[2])
    assert state["exists"] is False and state["channel"] == "LIVE" and "LIVE" in state["channels"]

    data = {"version": missions.VERSION, "build": "LIVE", "made": 1797000000, "defaults": [],
            "contracts": [{"id": "c1", "title": "Intercept Vanduul Fleet", "raw": "Intercept Vanduul Fleet",
                           "blueprints": [{"pool": "P", "chance": 1.0}], "items": [], "auec": None, "rep": []}],
            "pools": {"P": [["BP_CRAFT_helmet", 1.0], ["BP_CRAFT_core", 1.0]]},
            "blueprints": {"BP_CRAFT_helmet": {"name": "Corbel Helmet Raider Camo"},
                           "BP_CRAFT_core": {"name": "Corbel Core Raider Camo"}}}
    missions.write(data, env["project"] / "cache" / "sc")
    live = env["root"] / "LIVE"
    (live / "Game.log").write_text(
        '<2026-11-22T15:54:46.179Z> [Notice] <SHUDEvent_OnNotification> Added notification "Received Blueprint: '
        'Corbel Helmet Raider Camo: " [26] to queue.\n', encoding="utf-8")
    state = json.loads(call(server, "/api/missions")[2])
    assert state["exists"] is True and state["scan"] == {"read": 1, "new": 1}
    assert set(state["owned"]) == {"BP_CRAFT_helmet"} and state["owned"]["BP_CRAFT_helmet"]["how"] == "log"
    assert state["contracts"][0]["id"] == "c1" and state["ticks"] == {} and state["made"]
    assert state["off_contracts"] == [] and state["off_pools"] == {}     # an older missions.json has none

    tok = {"X-Setup-Token": server.token}
    assert call(server, "/api/missions/tick", {"blueprint": "BP_CRAFT_core", "have": True})[0] == 403
    code, _, body = call(server, "/api/missions/tick", {"blueprint": "BP_CRAFT_core", "have": True}, tok)
    assert code == 200 and json.loads(body)["owned"]["how"] == "tick"
    code, _, body = call(server, "/api/missions/tick", {"blueprint": "BP_nope", "have": True}, tok)
    assert code == 400 and "not in the game data" in json.loads(body)["error"]
    assert call(server, "/api/missions/tick", {"blueprint": "BP_CRAFT_core", "have": "yes"}, tok)[0] == 400
    owned = json.loads(call(server, "/api/missions/owned")[2])
    assert set(owned["owned"]) == {"BP_CRAFT_helmet", "BP_CRAFT_core"} and "contracts" not in owned
    stored = json.loads((env["project"] / "cache" / "blueprints.json").read_text())
    assert stored["ticks"] == {"BP_CRAFT_core": True} and list(stored["got"]) == ["Corbel Helmet Raider Camo"]


def test_missions_window_keeps_your_reputation(server, env):
    """POST /api/missions/rep: the standing you have with a faction; each contract says if you can take it."""
    from bridge.plugins.processors.missions import data as missions

    key = "FactionReputation_Eckhart|FactionReputationScope"
    ladder = [["Neutral", 0], ["Jr. Contractor", 800], ["Contractor", 2200], ["Sr. Contractor", 5800]]
    contract = lambda cid, least, name: {
        "id": cid, "title": f"Mission {cid}", "raw": f"Mission {cid}", "need": key, "min": {"name": name, "rep": least},
        "blueprints": [{"pool": "P", "chance": 1.0}], "items": [], "auec": None, "rep": [{"key": key, "amount": 100}]}
    data = {"version": missions.VERSION, "build": "LIVE", "made": 1797000000, "defaults": [],
            "contracts": [contract("start", 0, "Neutral"), contract("later", 2200, "Contractor")],
            "pools": {"P": [["BP_CRAFT_core", 1.0]]}, "blueprints": {"BP_CRAFT_core": {"name": "Corbel Core"}},
            "reps": {key: {"faction": "Eckhart Security", "scope": "Contractor", "ladder": ladder}}}
    missions.write(data, env["project"] / "cache" / "sc")
    (env["root"] / "LIVE" / "Game.log").write_text(
        '<2026-11-22T15:54:46.179Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Complete: '
        'Mission start: " [26] to queue.\n', encoding="utf-8")
    state = json.loads(call(server, "/api/missions")[2])
    assert state["reps"][key]["faction"] == "Eckhart Security"
    assert state["reputation"]["status"] == {"start": ["can", "Neutral", None], "later": ["unknown", "Contractor", None]}
    # nothing set: what the contracts in your logs paid, as a start
    assert state["reputation"]["logs"] == {key: {"rep": 100, "contracts": 1, "standing": "Neutral"}}
    assert state["reputation"]["since"] == "2026-11-22T15:54:46Z"

    tok = {"X-Setup-Token": server.token}
    assert call(server, "/api/missions/rep", {"key": key, "rep": 900})[0] == 403
    code, _, body = call(server, "/api/missions/rep", {"key": key, "rep": 900}, tok)
    r = json.loads(body)["reputation"]
    assert code == 200 and r["status"]["later"] == ["need", "Contractor", 1300]
    assert r["now"][key]["standing"] == "Jr. Contractor" and r["now"][key]["next"] == "Contractor"
    code, _, body = call(server, "/api/missions/rep", {"key": key, "standing": "Contractor"}, tok)
    assert json.loads(body)["reputation"]["status"]["later"][0] == "can"
    stored = json.loads((env["project"] / "cache" / "reputation.json").read_text())
    assert stored["set"][key]["rep"] == 2200
    assert json.loads(body)["reputation"]["logs"] == {}           # only for factions you set nothing for
    assert call(server, "/api/missions/rep", {"key": key, "standing": "Emperor"}, tok)[0] == 400
    assert call(server, "/api/missions/rep", {"key": key, "rep": -5}, tok)[0] == 400
    assert call(server, "/api/missions/rep", {"key": key, "rep": "lots"}, tok)[0] == 400
    assert call(server, "/api/missions/rep", {"key": "nope", "rep": 5}, tok)[0] == 400
    code, _, body = call(server, "/api/missions/rep", {"key": key, "rep": None}, tok)
    assert json.loads(body)["reputation"]["now"] == {}
    assert json.loads((env["project"] / "cache" / "reputation.json").read_text())["set"] == {}

# ------------------------------------------------------------------ the crafting window
def test_crafting_window_keeps_the_shopping_list(server, env):
    """GET /api/crafting: the recipes, the list worked out, the ticks; POST list and settings change them."""
    from bridge.plugins.processors.crafting import data as crafting
    from test_crafting import LABELS, FakeCore

    code, _, body = call(server, "/crafting")
    assert code == 200 and server.token.encode() in body and b"crafting.js" in body
    assert call(server, "/crafting.js")[0] == 200 and call(server, "/crafting.css")[0] == 200
    state = json.loads(call(server, "/api/crafting")[2])
    assert state["exists"] is False and state["channel"] == "LIVE"
    tok = {"X-Setup-Token": server.token}
    code, _, body = call(server, "/api/crafting/list", {"op": "add", "bp": "BP_CRAFT_core"}, tok)
    assert code == 400 and "read the game files" in json.loads(body)["error"]

    crafting.write(crafting.extract(FakeCore(), LABELS, "4.10"), env["project"] / "cache" / "sc")
    state = json.loads(call(server, "/api/crafting")[2])
    assert state["exists"] is True and state["made"] and len(state["recipes"]) == 5
    pack = next(r for r in state["recipes"] if r["bp"] == "BP_CRAFT_backpack")
    assert pack["kind"] == "backpack" and pack["none"] is True                    # quality does nothing there
    assert state["list"]["items"] == [] and state["settings"]["quality"] == 1000
    fps = {s["stat"]: s for s in state["settings"]["kinds"]["fps_weapon"]["stats"]}
    assert state["settings"]["kinds"]["fps_weapon"]["quality"] is None             # the general one
    assert fps["Weapon_Damage"]["on"] and fps["Weapon_Damage"]["start"] and not fps["Weapon_Recoil_Kick"]["on"]

    assert call(server, "/api/crafting/list", {"op": "add", "bp": "BP_CRAFT_volt_sniper", "count": 2})[0] == 403
    code, _, body = call(server, "/api/crafting/list", {"op": "add", "bp": "BP_CRAFT_volt_sniper", "count": 2}, tok)
    rifle = json.loads(body)["list"]["items"][0]
    assert code == 200 and rifle["count"] == 2 and [s["quality"] for s in rifle["slots"]] == [500, 1000, 1000]
    for bad in ({"op": "add", "bp": "BP_nope"}, {"op": "count", "bp": "BP_CRAFT_volt_sniper", "count": -1},
                {"op": "count", "bp": "BP_CRAFT_volt_sniper", "count": True}, {"op": "eat", "bp": "BP_CRAFT_volt_sniper"},
                {"op": "tick", "bp": "BP_CRAFT_volt_sniper", "stat": "Nope", "value": True},
                {"op": "tick", "bp": "BP_CRAFT_volt_sniper", "stat": "Weapon_Damage", "value": "yes"}):
        assert call(server, "/api/crafting/list", bad, tok)[0] == 400, bad
    code, _, body = call(server, "/api/crafting/list",
                         {"op": "tick", "bp": "BP_CRAFT_volt_sniper", "stat": "Weapon_Damage", "value": False}, tok)
    assert [s["quality"] for s in json.loads(body)["list"]["items"][0]["slots"]] == [500, 556, 556]

    assert call(server, "/api/crafting/settings", {"quality": 750}, tok)[0] == 200
    code, _, body = call(server, "/api/crafting/settings", {"kind": "fps_weapon", "stat": "Weapon_Recoil_Kick",
                                                            "value": True}, tok)
    got = json.loads(body)
    assert code == 200 and got["settings"]["quality"] == 750
    assert [s["quality"] for s in got["list"]["items"][0]["slots"]] == [750, 556, 556]
    for bad in ({"quality": 1001}, {"quality": "high"}, {"kind": "fps_weapon", "stat": "Armor_DamageMitigation", "value": True},
                {"kind": "fps_weapon", "stat": "Weapon_Damage", "value": 1}, {"kind": "boats", "quality": 900},
                {"kind": "fps_weapon", "quality": 2000}, {}):
        assert call(server, "/api/crafting/settings", bad, tok)[0] == 400, bad
    code, _, body = call(server, "/api/crafting/settings", {"kind": "fps_weapon", "quality": 900}, tok)
    got = json.loads(body)
    assert got["settings"]["kinds"]["fps_weapon"]["quality"] == 900 and got["settings"]["quality"] == 750
    assert [s["quality"] for s in got["list"]["items"][0]["slots"]] == [900, 556, 556]
    code, _, body = call(server, "/api/crafting/list", {"op": "quality", "bp": "BP_CRAFT_volt_sniper", "quality": 800}, tok)
    rifle = json.loads(body)["list"]["items"][0]
    assert (rifle["quality"], rifle["quality_from"], rifle["slots"][0]["quality"]) == (800, "item", 800)
    assert call(server, "/api/crafting/list", {"op": "quality", "bp": "BP_CRAFT_volt_sniper", "quality": -1}, tok)[0] == 400
    call(server, "/api/crafting/list", {"op": "quality", "bp": "BP_CRAFT_volt_sniper", "quality": None}, tok)
    call(server, "/api/crafting/settings", {"kind": "fps_weapon", "quality": None}, tok)
    recipe = json.loads(call(server, "/api/crafting/recipe?bp=BP_CRAFT_volt_sniper")[2])
    assert recipe["on_list"] is True and recipe["slots"][0]["important"] is True and recipe["slots"][0]["quality"] == 750
    assert call(server, "/api/crafting/recipe?bp=BP_nope")[0] == 400
    stored = json.loads((env["project"] / "cache" / "crafting-list.json").read_text())
    assert stored["quality"] == 750 and stored["ticks"] == {"fps_weapon": {"Weapon_Recoil_Kick": True}}
    assert stored["items"] == [{"bp": "BP_CRAFT_volt_sniper", "count": 2, "ticks": {"Weapon_Damage": False}}]
    # share the list as a code; what someone else gave you is kept apart, with what you found
    assert call(server, "/api/crafting/share", {"name": "Kit"})[0] == 403
    code, _, body = call(server, "/api/crafting/share", {"name": "Kit"}, tok)
    made = json.loads(body)
    assert code == 200 and made["code"].startswith("SCCR1.") and made["file"]["name"] == "Kit"
    assert made["file"]["items"] == [{"name": "Zenith Laser Sniper Rifle", "count": 2}]
    code, _, body = call(server, "/api/crafting/shared", {"op": "add", "text": made["code"]}, tok)
    added = json.loads(body)["added"]
    assert code == 200 and added["name"] == "Kit" and added["id"] == "l1"
    key = "material:Iron:750"
    assert any(b["quality"] == 750 for t in added["need"] if t["name"] == "Iron" for b in t["by"])
    code, _, body = call(server, "/api/crafting/shared", {"op": "found", "id": "l1", "key": key, "value": True}, tok)
    assert code == 200 and json.loads(body)["shared"][0]["found"] == [key]
    for bad in ({"op": "add", "text": "hello"}, {"op": "found", "id": "l1", "key": key, "value": 1},
                {"op": "found", "id": "l9", "key": key, "value": True}, {"op": "remove", "id": "l9"}, {"op": "eat"}):
        assert call(server, "/api/crafting/shared", bad, tok)[0] == 400, bad
    assert json.loads(call(server, "/api/crafting")[2])["shared"][0]["found"] == [key]
    assert (env["project"] / "cache" / "crafting-shared.json").exists()
    code, _, body = call(server, "/api/crafting/shared", {"op": "remove", "id": "l1"}, tok)
    assert code == 200 and json.loads(body)["shared"] == []
    code, _, body = call(server, "/api/crafting/list", {"op": "clear"}, tok)
    assert code == 200 and json.loads(body)["list"]["items"] == []
    assert call(server, "/api/crafting/share", {"name": "Kit"}, tok)[0] == 400          # nothing to share


def test_every_change_in_the_crafting_window_has_a_line(server, env, caplog):
    """CR01 the list, CR02 What matters, CR03 sharing, OK and FAIL in logs/setup.log; Clear backs the list up
    first; never a share code nor the name of a list."""
    import logging

    from bridge.plugins.processors.crafting import data as crafting
    from test_crafting import LABELS, FakeCore

    caplog.set_level(logging.INFO, logger="bridge.crafting")
    tok = {"X-Setup-Token": server.token}

    def post(path, body):
        return call(server, f"/api/crafting/{path}", body, tok)

    assert post("list", {"op": "add", "bp": "BP_CRAFT_core"})[0] == 400
    assert _last(caplog, "CR01") == "CR01 FAIL - list (LIVE): add: No crafting data yet: read the game files first."
    crafting.write(crafting.extract(FakeCore(), LABELS, "4.10"), env["project"] / "cache" / "sc")
    post("list", {"op": "add", "bp": "BP_CRAFT_volt_sniper", "count": 2})
    assert _last(caplog, "CR01") == "CR01 OK - list (LIVE): added Zenith Laser Sniper Rifle x2 (now 2)"
    post("list", {"op": "count", "bp": "BP_CRAFT_volt_sniper", "count": 3})
    assert _last(caplog, "CR01") == "CR01 OK - list (LIVE): Zenith Laser Sniper Rifle: 2 -> 3"
    post("list", {"op": "tick", "bp": "BP_CRAFT_volt_sniper", "stat": "Weapon_Damage", "value": False})
    assert _last(caplog, "CR01").startswith("CR01 OK - list (LIVE): Zenith Laser Sniper Rifle: ") and \
        _last(caplog, "CR01").endswith(" off")
    post("list", {"op": "quality", "bp": "BP_CRAFT_volt_sniper", "quality": 800})
    assert _last(caplog, "CR01") == "CR01 OK - list (LIVE): Zenith Laser Sniper Rifle: quality of its kind -> 800"
    assert post("list", {"op": "count", "bp": "BP_nope", "count": 1})[0] == 400
    assert _last(caplog, "CR01") == ("CR01 FAIL - list (LIVE): count: That recipe is not in the game data: read the "
                                     "game files again.")
    assert post("list", {"op": "eat", "bp": "BP_CRAFT_volt_sniper"})[0] == 400
    assert _last(caplog, "CR01").startswith("CR01 FAIL - list (LIVE): unknown change: op must be")

    post("settings", {"quality": 750})
    assert _last(caplog, "CR02") == "CR02 OK - what matters (LIVE): general quality: 1000 -> 750"
    post("settings", {"kind": "fps_weapon", "quality": 900})
    assert _last(caplog, "CR02") == "CR02 OK - what matters (LIVE): quality for fps_weapon: the general one -> 900"
    post("settings", {"kind": "fps_weapon", "stat": "Weapon_Recoil_Kick", "value": True})
    assert _last(caplog, "CR02").startswith("CR02 OK - what matters (LIVE): fps_weapon: ")
    assert post("settings", {"quality": 1001})[0] == 400
    assert _last(caplog, "CR02") == "CR02 FAIL - what matters (LIVE): The quality is a whole number from 0 to 1,000."

    code, _, body = post("share", {"name": "Manuel's kit"})
    made = json.loads(body)
    assert _last(caplog, "CR03").startswith("CR03 OK - share code made (LIVE): 3 items, ")
    assert _last(caplog, "CR03").endswith(" to find (the code and the name are not logged)")
    added = json.loads(post("shared", {"op": "add", "text": made["code"]})[2])["added"]
    assert _last(caplog, "CR03").startswith("CR03 OK - a list from someone added: 3 items, ")
    iron = next(t for t in added["need"] if t["name"] == "Iron")["by"][0]["quality"]
    post("shared", {"op": "found", "id": "l1", "key": f"material:Iron:{iron}", "value": True})
    assert _last(caplog, "CR03").startswith(f"CR03 OK - a line of a list from someone marked: Iron q{iron} found (1 of ")
    assert post("shared", {"op": "add", "text": "hello"})[0] == 400
    assert _last(caplog, "CR03") == ("CR03 FAIL - not done: a list from someone added: That is not a share code of "
                                     "SC Cockpit Relay (or it was cut off).")
    other = json.dumps({"format": "sccr-list", "v": 1, "name": "Someone", "items": [{"name": "Thing", "count": 1}],
                        "need": [{"kind": "material", "name": "Hackerium", "by": [{"quality": 900, "amount": 1.0}]}]})
    post("shared", {"op": "add", "text": other})
    post("shared", {"op": "found", "id": "l2", "key": "material:Hackerium:900", "value": True})
    assert _last(caplog, "CR03") == ("CR03 OK - a line of a list from someone marked: a line (material) q900 found "
                                     "(1 of 1 found)")                  # a name the game does not have stays out
    assert "Someone" not in caplog.text and "Hackerium" not in caplog.text
    post("shared", {"op": "remove", "id": "l1"})
    assert _last(caplog, "CR03").startswith("CR03 OK - a list from someone removed: 3 items, ")
    assert post("shared", {"op": "remove", "id": "l1"})[0] == 400
    assert _last(caplog, "CR03") == "CR03 FAIL - not done: a list from someone removed: That list is not there any more."

    before = (env["project"] / "cache" / "crafting-list.json").read_text()
    _, _, body = post("list", {"op": "clear"})
    bk = json.loads(body)["backup"]
    assert bk.startswith("backups/crafting/crafting-list-") and (env["project"] / bk).read_text() == before
    assert _last(caplog, "CR01") == f"CR01 OK - list (LIVE): cleared: 1 recipe off; backup: {bk}"
    assert json.loads(post("list", {"op": "clear"})[2])["backup"] is None
    assert _last(caplog, "CR01") == "CR01 OK - list (LIVE): cleared: it was empty"
    assert post("share", {"name": "Kit"})[0] == 400
    assert _last(caplog, "CR03") == "CR03 FAIL - share code not made (LIVE): Your list is empty: nothing to share."
    assert "Manuel" not in caplog.text and "SCCR1." not in caplog.text and "Kit" not in caplog.text


def test_a_plugin_that_is_off_has_no_page(server, env):
    """The missions window is the plugin missions': off, its page, its files and its API are not there."""
    assert call(server, "/missions")[0] == 200
    st = env["setup"]
    st.set_plugin("missions", False)
    assert call(server, "/missions")[0] == 404 and call(server, "/missions.js")[0] == 404
    assert call(server, "/api/missions")[0] == 404
    tok = {"X-Setup-Token": server.token}
    assert call(server, "/api/missions/tick", {"blueprint": "x", "have": True}, tok)[0] == 404
    assert not (env["project"] / "cache" / "blueprints.json").exists()
    mine = next(p for p in st.plugins(st.cfg()) if p["id"] == "missions")
    assert mine["on"] is False and mine["pages"] == [{"id": "missions", "title": "Missions"}]


def test_read_the_game_files_on_every_plugin_that_reads_them(server, env):
    """Every plugin with its own part of Read the game files (Plugin.game_data) says so (its card in the setup window
    gets the key), its pages have the key at the top with gamedata.js, and a read without a channel is the setup's
    (27-12-2026)."""
    st = env["setup"]
    reads = {p["id"] for p in st.plugins(st.cfg()) if p["reads_game"]}
    assert reads == {"crafting", "figure", "fleet", "gamelog", "missions", "stock", "wikelo"}   # models: the core's own key
    assert call(server, "/gamedata.js")[0] == 200
    for page in ("crafting", "missions", "fleet", "wikelo"):
        html = (DASH / f"{page}.html").read_text(encoding="utf-8")
        assert 'id="readGameTop"' in html and '<script src="gamedata.js"></script>' in html, page
        assert html.index("gamedata.js") < html.index(f"{page}.js"), page
        assert "GameFiles.wire(" in (DASH / f"{page}.js").read_text(encoding="utf-8"), page
    seen = {}
    st.jobs.run = lambda title, argv, cwd, env=None: seen.update(title=title, argv=argv) or {}
    st.read_game_data("")
    assert seen["title"] == "Read the game files (LIVE)" and "bridge.scdata" in seen["argv"]
    with pytest.raises(setup.SetupError, match="No game folder for channel eptu"):
        st.read_game_data("eptu")


def test_the_plugins_come_by_kind_with_what_they_offer_and_want(env):
    """The setup window groups the plugins by their folder and says what a plugin that is on still needs."""
    st = env["setup"]
    got = st.plugins(st.cfg())
    kinds = [p["kind"] for p in got]
    assert kinds == sorted(kinds, key=["source", "processor", "link", "tool"].index)      # grouped, in this order
    by = {p["id"]: p for p in got}
    assert by["gamelog"]["kind"] == "source" and by["gamelog"]["offers"] == ["log.gear", "log.mission", "log.notification", "log.party", "log.respawn",
                                                                                 "log.vehicles"]
    assert by["missions"]["wants"] == ["log.mission"] and by["missions"]["missing"] == []
    st.set_plugin("gamelog", False)
    by = {p["id"]: p for p in st.plugins(st.cfg())}
    assert by["missions"]["missing"] == [{"kind": "log.mission", "could": ["The game's log"]}]
    assert {"kind": "log.respawn", "could": ["The game's log"]} in by["blackbox"]["missing"]
    assert by["party"]["missing"] == [{"kind": "log.party", "could": ["The game's log"]}]


# ------------------------------------------------------------------ the inventory page (plugin stock)
def test_inventory_page_keeps_lots_for_what_i_can_make(server, env):
    """/stock keeps your lots (on by default); the crafting window counts from them and Made one takes a
    craft off; with the plugin off the page is gone and the crafting window counts nothing."""
    from bridge.plugins.processors.crafting import data as crafting
    from test_crafting import LABELS, FakeCore

    code, _, body = call(server, "/stock")
    assert code == 200 and server.token.encode() in body and b"stock.js" in body
    assert call(server, "/stock.js")[0] == 200 and call(server, "/stock.css")[0] == 200
    state = json.loads(call(server, "/api/stock/state")[2])
    assert state["lots"] == [] and state["materials"] == [] and state["channel"] == "LIVE"
    tok = {"X-Setup-Token": server.token}
    lot = {"op": "add", "kind": "material", "what": "Copper", "name": "Copper", "amount": 0.6, "quality": 950}
    assert call(server, "/api/stock/lot", lot)[0] == 403                                  # the token, as everywhere
    for bad in ({"op": "add", "what": "Copper", "amount": -1}, {"op": "add", "what": "", "amount": 1},
                {"op": "remove", "id": "nope"}, {"op": "eat"}):
        assert call(server, "/api/stock/lot", bad, tok)[0] == 400, bad
    assert call(server, "/api/stock/lot", lot, tok)[0] == 200
    code, _, body = call(server, "/api/stock/lot", {**lot, "what": "Iron", "name": "Iron", "amount": 1.0}, tok)
    assert code == 200 and len(json.loads(body)["lots"]) == 2
    assert (env["project"] / "cache" / "stock.json").exists()

    assert call(server, "/api/crafting/make")[0] == 400                                   # no game data yet
    crafting.write(crafting.extract(FakeCore(), LABELS, "4.10"), env["project"] / "cache" / "sc")
    assert [m["id"] for m in json.loads(call(server, "/api/stock/state")[2])["materials"]][:2] == ["Aslarite", "Copper"]
    made = json.loads(call(server, "/api/crafting/make?all=1")[2])
    assert made["stock"] == "stock" and made["lots"] == 2 and made["every"] is True
    rifle = next(r for r in made["rows"] if r["bp"] == "BP_CRAFT_volt_sniper")
    assert rifle["times"] == 2 and rifle["missing"] == []
    code, _, body = call(server, "/api/stock/use", {"used": rifle["uses"], "channel": made["channel"]}, tok)
    assert code == 200 and json.loads(body)["changed"] == 2
    left = {r["what"]: r["amount"] for r in json.loads(call(server, "/api/stock/state")[2])["lots"]}
    assert left == {"Copper": pytest.approx(0.3), "Iron": pytest.approx(0.7)}
    assert call(server, "/api/stock/use", {"used": "all"}, tok)[0] == 400

    text = env["cfg"].read_text()
    env["cfg"].write_text(text.replace("  stock:\n    enabled: true", "  stock:\n    enabled: false"))
    assert call(server, "/stock")[0] == 404 and call(server, "/api/stock/state")[0] == 404
    assert json.loads(call(server, "/api/crafting/make?all=1")[2])["stock"] is None


# ------------------------------------------------------------------ the fleet page
def test_fleet_page_imports_and_asks_about_ships_you_flew(server, env):
    """/fleet only while the plugin is on; an import goes through hangarxplor; a vehicle you sat in that is
    not in your fleet is asked; your own ships can be changed and taken out."""
    from test_fleet import INI, SHIPLIST

    assert call(server, "/fleet")[0] == 404 and call(server, "/api/fleet")[0] == 404           # off by default
    text = env["cfg"].read_text()
    env["cfg"].write_text(text.replace("  fleet:\n    enabled: false", "  fleet:\n    enabled: true"))
    code, _, body = call(server, "/fleet")
    assert code == 200 and server.token.encode() in body and b"fleet.js" in body
    assert call(server, "/fleet.js")[0] == 200 and call(server, "/fleet.css")[0] == 200
    state = json.loads(call(server, "/api/fleet")[2])
    assert state["ships"] == [] and state["sources"] == [] and state["names"] is False
    assert [s["id"] for s in state["sources_off"]] == ["hangarxplor"]
    tok = {"X-Setup-Token": server.token}
    big = {"name": "shiplist.json", "text": json.dumps(SHIPLIST) + " " * 100_000}          # over 64 KB is fine
    code, _, body = call(server, "/api/fleet/import", big, tok)
    assert code == 400 and "switch one on" in json.loads(body)["error"]

    env["cfg"].write_text(env["cfg"].read_text().replace("  hangarxplor:\n    enabled: false",
                                                         "  hangarxplor:\n    enabled: true"))
    sc = env["project"] / "cache" / "sc"
    sc.mkdir(parents=True)
    (sc / "global.ini").write_text(INI, encoding="utf-8")
    (env["project"] / "cache" / "fleet-seen.json").write_text(json.dumps({"version": 1, "seen": {
        "anvl_hornet_f7c": {"class": "ANVL_Hornet_F7C", "first": "2026-12-01T10:00:00Z", "last": "2026-12-01T10:00:00Z"},
        "gama_hyun": {"class": "GAMA_Hyun", "first": "2026-12-02T10:00:00Z", "last": "2026-12-03T10:00:00Z"}},
        "listed": {"listed": 30, "total": 30, "time": "2026-12-03T10:00:00Z"}}))
    assert call(server, "/api/fleet/import", big)[0] == 403                                    # the token
    code, _, body = call(server, "/api/fleet/import", big, tok)
    got = json.loads(body)
    assert code == 200 and got["source"] == "hangarxplor" and got["added"] == 3 and got["names"] is True
    hornet = next(s for s in got["ships"] if s["name"] == "F7C Hornet")
    assert hornet["game"] == "anvl_hornet_f7c" and hornet["flown"] and hornet["kind"] == "pledged"
    assert [a["key"] for a in got["ask"]] == ["gama_hyun"] and got["ask"][0]["name"] == "Gatac Hyūn"
    assert got["listed"]["total"] == 30 and got["counted"] == 3
    assert "pledge_cost" not in json.dumps(got) and "$110" not in (env["project"] / "cache" / "fleet.json").read_text()

    code, _, body = call(server, "/api/fleet/answer", {"key": "gama_hyun", "kind": "bought"}, tok)
    got = json.loads(body)
    hyun = next(s for s in got["ships"] if s["source"] == "game")
    assert got["ask"] == [] and (hyun["kind"], hyun["flown"], hyun["id"]) == ("bought", True, "g:gama_hyun")
    code, _, body = call(server, "/api/fleet/ship", {"op": "add", "name": "Cutter", "kind": "loaner"}, tok)
    mine = next(s for s in json.loads(body)["ships"] if s["source"] == "you")
    assert code == 200 and mine["kind"] == "loaner" and mine["game"] == ""                    # two Cutters: unsure
    assert call(server, "/api/fleet/ship", {"op": "kind", "id": "g:gama_hyun", "kind": "earned"}, tok)[0] == 200
    for bad in ({"op": "add", "name": "", "kind": "loaner"}, {"op": "add", "name": "X", "kind": "stolen"},
                {"op": "kind", "id": "nope", "kind": "loaner"}, {"op": "remove", "id": hornet["id"]}, {"op": "fly"}):
        assert call(server, "/api/fleet/ship", bad, tok)[0] == 400, bad
    assert call(server, "/api/fleet/answer", {"key": "gama_hyun", "kind": "stolen"}, tok)[0] == 400
    code, _, body = call(server, "/api/fleet/ship", {"op": "remove", "id": mine["id"]}, tok)
    assert code == 200 and not any(s["source"] == "you" for s in json.loads(body)["ships"])
    code, _, body = call(server, "/api/fleet/ship", {"op": "remove", "id": "g:gama_hyun"}, tok)
    assert [a["key"] for a in json.loads(body)["ask"]] == ["gama_hyun"]                        # asked again
    for path, size in (("/api/fleet/import", 5 << 20), ("/api/fleet/ship", 100_000)):          # 4 MB, 64 KB
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        conn.putrequest("POST", path)
        for k, v in (("Content-Type", "application/json"), ("Content-Length", str(size)), *tok.items()):
            conn.putheader(k, v)
        conn.endheaders()
        assert conn.getresponse().status == 413, path
        conn.close()
    code, _, body = call(server, "/api/fleet/import", {"name": "a.txt", "text": "hello"}, tok)
    assert code == 400 and "reads this file" in json.loads(body)["error"]
    # an answer for a ship an import brings later gives way to the import
    assert call(server, "/api/fleet/answer", {"key": "anvl_hornet_f7c", "kind": "pledged"}, tok)[0] == 200
    got = json.loads(call(server, "/api/fleet")[2])
    assert [s["name"] for s in got["ships"] if s["game"] == "anvl_hornet_f7c"] == ["F7C Hornet"]


def test_fleet_page_knows_a_ship_by_the_code_the_game_sends(server, env):
    """HangarXPLOR's code is often the class the telemetry sends even where global.ini has another one
    (ANVL_C8R_Pisces; the game's names know only ANVL_C8R_Pisces_Rescue): that ship counts as flown and is
    not asked. A CSV ship of yours finds its ship in the pledge."""
    from test_fleet import INI

    text = env["cfg"].read_text().replace("  fleet:\n    enabled: false", "  fleet:\n    enabled: true")
    env["cfg"].write_text(text.replace("  hangarxplor:\n    enabled: false", "  hangarxplor:\n    enabled: true"))
    sc = env["project"] / "cache" / "sc"
    sc.mkdir(parents=True)
    (sc / "global.ini").write_text(INI + "vehicle_NameANVL_C8R_Pisces_Rescue=Anvil C8R Pisces Rescue\n", encoding="utf-8")
    (env["project"] / "cache" / "fleet-seen.json").write_text(json.dumps({"version": 1, "seen": {
        "anvl_c8r_pisces": {"class": "ANVL_C8R_Pisces", "first": "2026-12-01T10:00:00Z", "last": "2026-12-01T10:00:00Z"},
        "crus_star_runner": {"class": "CRUS_Star_Runner", "first": "2026-12-01T10:00:00Z", "last": "2026-12-01T10:00:00Z"}},
        "listed": {}}))
    tok = {"X-Setup-Token": server.token}
    ships = [{"ship_code": "ANVL_C8R_Pisces", "name": "C8R Pisces", "ship_name": "C8R Pisces", "entity_type": "ship",
              "pledge_name": "Package - C8R Pisces"}]
    got = json.loads(call(server, "/api/fleet/import", {"name": "shiplist.json", "text": json.dumps(ships)}, tok)[2])
    pisces, = got["ships"]
    assert pisces["flown"] and [a["key"] for a in got["ask"]] == ["crus_star_runner"]
    ships.append({"ship_code": "CRUS_Star_Runner", "name": "Mercury Star Runner", "ship_name": "Menrva Solis",
                  "entity_type": "ship", "pledge_name": "Standalone Ship - Kruger P-72 Archimedes"})
    got = json.loads(call(server, "/api/fleet/import", {"name": "shiplist.json", "text": json.dumps(ships)}, tok)[2])
    assert got["ask"] == [] and got["unknown"] == 0
    csv = ('Manufacturer, Ship, Lti, Warbond, ID, Pledge, Cost, Date\n'
           '"Crusader Industries","Menrva Solis",true,false,1,"Standalone Ship - Kruger P-72 Archimedes","$1","May 1, 2025"\n'
           '"Anvil Aerospace","C8R Pisces",false,false,2,"Package - C8R Pisces","$1","May 1, 2025"\n'
           '"Drake Interplanetary","Big Bertha",false,false,3,"Standalone Ship - Cutter","$1","May 1, 2025"\n')
    got = json.loads(call(server, "/api/fleet/import", {"name": "shiplist.csv", "text": csv}, tok)[2])
    msr = next(s for s in got["ships"] if s["custom"] == "Menrva Solis")             # from the JSON import before
    assert msr["name"] == "Mercury Star Runner" and msr["flown"] and got["ask"] == []  # the Pisces by its name
    assert got["unknown"] == 1                                                        # Big Bertha: which ship?


def test_fleet_page_marks_ships_that_are_not_in_the_game(server, env):
    """A ship whose class is not in your game files (vehicles.json) is a concept or still being built: the
    page says so, and the vehicles the game lists for you do not count it. Without vehicles.json: no word."""
    from bridge import scgeom
    from test_fleet import INI, SHIPLIST

    text = env["cfg"].read_text().replace("  fleet:\n    enabled: false", "  fleet:\n    enabled: true")
    env["cfg"].write_text(text.replace("  hangarxplor:\n    enabled: false", "  hangarxplor:\n    enabled: true"))
    sc = env["project"] / "cache" / "sc"
    sc.mkdir(parents=True)
    (sc / "global.ini").write_text(INI, encoding="utf-8")
    tok = {"X-Setup-Token": server.token}
    got = json.loads(call(server, "/api/fleet/import", {"name": "shiplist.json", "text": json.dumps(SHIPLIST)}, tok)[2])
    assert {s["name"]: s["in_game"] for s in got["ships"]} == {"F7C Hornet": None, "Syulen": None, "New Ship": None}
    assert got["vehicles"] is False and got["concepts"] == 0

    scgeom.write({"version": scgeom.VERSION, "build": "4.10", "p4k_size": 1,
                  "vehicles": {"ANVL_Hornet_F7C_Mk2": {"geometry": "a"}, "GAMA_Hyun": {"geometry": "b"}}, "files": {}}, sc)
    got = json.loads(call(server, "/api/fleet")[2])
    assert {s["name"]: s["in_game"] for s in got["ships"]} == {"F7C Hornet": True, "Syulen": False, "New Ship": None}
    assert got["concepts"] == 1 and got["counted"] == 2           # the Syulen is not a vehicle of the game yet


def test_every_change_to_config_yaml_has_a_backup_and_a_line(tmp_path, caplog, monkeypatch):
    """CF01 in logs/setup.log for each change the window makes, also when it fails; a backup in backups/config/
    first, the newest KEEP_CONFIG_BACKUPS of them kept; no value of a personal or secret setting in the log."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.setup.config")
    cfg = tmp_path / "config.yaml"
    setup.edit_config(cfg, ("channel",), "PTU", ROOT / "config.example.yaml")      # a new file: nothing to back up
    assert caplog.records[-1].getMessage() == "CF01 OK - config.yaml: channel: LIVE -> PTU; backup: none (a new file)"
    assert not (tmp_path / "backups" / "config").exists()
    before = cfg.read_text()
    setup.edit_config(cfg, ("plugins", "org"), True)
    msg = caplog.records[-1].getMessage()
    assert msg.startswith("CF01 OK - config.yaml: plugins.org.enabled: false -> true; backup: backups/config/config-")
    backups = list((tmp_path / "backups" / "config").glob("config-*-setup.yaml"))
    assert len(backups) == 1 and backups[0].read_text() == before
    setup.edit_config(cfg, ("org", "sid"), "ABC")
    assert caplog.records[-1].getMessage().startswith("CF01 OK - config.yaml: plugins.org.sid: (value not logged) -> "
                                                      "(value not logged); backup: ")
    assert "ABC" not in caplog.text
    setup.edit_config(cfg, ("paths", "game_root"), str(Path.home() / "Games" / "sc"))
    assert "-> ~/Games/sc;" in caplog.records[-1].getMessage()
    # only the newest KEEP_CONFIG_BACKUPS of the window's own; another backup there stays
    (tmp_path / "backups" / "config" / "config-20250101-000000.yaml").write_text("old layout")
    monkeypatch.setattr(setup, "KEEP_CONFIG_BACKUPS", 2)
    for port in (8001, 8002, 8003):
        setup.edit_config(cfg, ("api", "port"), port)
    kept = sorted(f.name for f in (tmp_path / "backups" / "config").iterdir())
    assert len([k for k in kept if k.endswith("-setup.yaml")]) == 2 and "config-20250101-000000.yaml" in kept
    # a value that does not read back: nothing written, a FAIL
    text = cfg.read_text()
    monkeypatch.setattr(setup, "set_lines", lambda lines, keys, lit: lines)
    with pytest.raises(setup.SetupError):
        setup.edit_config(cfg, ("api", "port"), 9999)
    assert cfg.read_text() == text
    assert caplog.records[-1].getMessage().startswith("CF01 FAIL - config.yaml: api.port: config.yaml could not be "
                                                      "changed safely")


def test_a_config_backup_has_its_own_time_and_the_newest_stay(tmp_path, monkeypatch):
    """A backup of a config.yaml that was last changed long ago gets the time it was made (not the file's), so
    the backups kept are the newest ones (seen on Manuel's PC 28-12: a backup of that day dated 24 December)."""
    import os
    import time

    cfg = tmp_path / "config.yaml"
    cfg.write_text("channel: LIVE\n")
    long_ago = time.time() - 30 * 24 * 3600
    os.utime(cfg, (long_ago, long_ago))
    folder = tmp_path / "backups" / "config"
    folder.mkdir(parents=True)
    for n in (1, 2):                                       # two older backups of the window, made an hour ago
        old = folder / f"config-20261228-1000{n}0-setup.yaml"
        old.write_text("older")
        os.utime(old, (time.time() - 3600 + n, time.time() - 3600 + n))
    monkeypatch.setattr(setup, "KEEP_CONFIG_BACKUPS", 2)
    made = tmp_path / setup.backup_config(cfg)
    assert abs(made.stat().st_mtime - time.time()) < 60       # its own time, not config.yaml's of a month ago
    kept = sorted(f.name for f in folder.glob("config-*-setup.yaml"))
    assert made.name in kept and "config-20261228-100010-setup.yaml" not in kept and len(kept) == 2


def _last(caplog, code):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(code + " ")][-1]


def test_the_other_actions_of_the_window_have_a_line(env, server, caplog, monkeypatch):
    """UC01 user.cfg, PN01 the panel, BB01 the black box, TR01 a plugin's button, RM01 pairing: OK and FAIL in
    logs/setup.log; no pairing code, no screen's name or address, no text of a plugin, your home as ~."""
    import io
    import logging

    caplog.set_level(logging.INFO, logger="bridge.setup")
    s, root = env["setup"], env["root"]
    (root / "PTU" / "user.cfg").write_text("grpc.client.server.enabled = 0\nr_secret_thing = 42\n")
    s.fix_user_cfg("ptu")
    msg = _last(caplog, "UC01")
    assert msg.startswith("UC01 OK - user.cfg (PTU): telemetry on: grpc.client.server.enabled (set to 1), "
                          "server.game.telemetry.enabled (added); backup: user.cfg.backup-")
    assert "r_secret_thing" not in caplog.text
    with pytest.raises(setup.SetupError):
        s.fix_user_cfg("EPTU")
    assert _last(caplog, "UC01") == "UC01 FAIL - user.cfg (EPTU): No game folder for channel EPTU."
    with pytest.raises(setup.SetupError):
        s.fix_user_cfg("../../x")
    assert _last(caplog, "UC01") == "UC01 FAIL - user.cfg (?): No game folder for channel ?."

    s.run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout="Panel hidden.\n", stderr="")
    s.panel_action("hide")
    assert _last(caplog, "PN01") == "PN01 OK - panel hide: Panel hidden."
    s.run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr=f"no {s.home}/.config/x\n")
    with pytest.raises(setup.SetupError):
        s.panel_action("open")
    assert _last(caplog, "PN01") == "PN01 FAIL - panel open: no ~/.config/x"
    with pytest.raises(setup.SetupError):
        s.panel_action("explode")
    assert _last(caplog, "PN01") == "PN01 FAIL - panel (unknown action): Unknown panel action."

    with pytest.raises(setup.SetupError):
        s.blackbox_save()                                        # no bridge
    assert _last(caplog, "BB01").startswith("BB01 FAIL - black box not saved: The bridge is not running")
    with monkeypatch.context() as m:
        m.setattr(setup.urllib.request, "urlopen",
                  lambda req, timeout: io.BytesIO(b'{"saved": "2026-12-28 10-30-00 manual.jsonl.gz"}'))
        assert s.blackbox_save() == {"message": "Saved: logs/blackbox/2026-12-28 10-30-00 manual.jsonl.gz"}
    assert _last(caplog, "BB01") == "BB01 OK - black box saved: logs/blackbox/2026-12-28 10-30-00 manual.jsonl.gz"

    from bridge import plugins

    class Mine:
        name, title, try_label = "mine", "Mine", "Send a test"
        answer = "Sent to https://hooks.example/abc."

        @classmethod
        def try_it(cls, cfg):
            if cls.answer is None:
                raise ValueError("https://hooks.example/abc refused it")
            return cls.answer

    monkeypatch.setattr(plugins, "known", lambda: {"mine": Mine})
    assert s.try_plugin("mine") == {"message": "Sent to https://hooks.example/abc."}
    assert _last(caplog, "TR01") == "TR01 OK - the button of plugin mine: done"
    Mine.answer = None
    with pytest.raises(setup.SetupError):
        s.try_plugin("mine")
    assert _last(caplog, "TR01") == "TR01 FAIL - the button of plugin mine: it reported an error (shown on screen)"
    with pytest.raises(setup.SetupError):
        s.try_plugin("https://x")
    assert _last(caplog, "TR01") == "TR01 FAIL - a plugin's button: there is no such button"
    assert "hooks.example" not in caplog.text and "https://x" not in caplog.text

    with pytest.raises(setup.SetupError):
        s.remote_pair()                                          # the home network is off
    assert _last(caplog, "RM01") == "RM01 FAIL - pairing code not made: Switch the home network on first."
    setup.edit_config(env["cfg"], ("remote", "enabled"), True)
    tok = {"X-Setup-Token": server.token}
    pin = json.loads(call(server, "/api/remote/pair", {}, tok)[2])["pin"]
    assert _last(caplog, "RM01") == "RM01 OK - pairing code made, valid for 300 s (the code is not logged)"
    assert call(server, "/api/remote/cancel", {}, tok)[0] == 200
    assert _last(caplog, "RM01") == "RM01 OK - pairing code cancelled"
    ask, asked = s.remote_store().ask("Samsung TV", "tv", "192.168.1.40")
    code, _, body = call(server, "/api/remote/answer", {"id": ask["id"], "allow": True, "buttons": False}, tok)
    assert code == 200 and json.loads(body)["message"].startswith("Allowed, view only.")
    assert _last(caplog, "RM01") == "RM01 OK - a screen that asked: allowed, view only"
    assert call(server, "/api/remote/answer", {"id": ask["id"], "allow": False}, tok)[0] == 400      # answered
    assert _last(caplog, "RM01") == ("RM01 FAIL - a screen that asked, not refused: That screen is no longer "
                                     "waiting: let it ask again.")
    s.remote_store().ask_state(asked)                            # the screen picks up its answer: paired
    dev = s.remote_store().devices()[0]
    assert call(server, "/api/remote/buttons", {"id": dev["id"], "on": True}, tok)[0] == 200
    assert _last(caplog, "RM01") == "RM01 OK - a paired screen: buttons allowed"
    assert call(server, "/api/remote/buttons", {"id": "nobody", "on": False}, tok)[0] == 400
    assert _last(caplog, "RM01") == "RM01 FAIL - a paired screen, not view only: That device is not paired."
    assert call(server, "/api/remote/remove", {"id": dev["id"]}, tok)[0] == 200
    assert _last(caplog, "RM01") == "RM01 OK - a paired screen removed (it needs a new pairing code to come back)"
    assert s.remote_store().devices() == []
    assert call(server, "/api/remote/remove", {"id": dev["id"]}, tok)[0] == 400
    assert _last(caplog, "RM01") == "RM01 FAIL - a paired screen not removed: That device is not paired."
    for secret in (pin, "Samsung", "192.168", ask["id"], ask["code"], dev["id"]):
        assert secret not in caplog.text


def test_every_task_ends_with_jb01(tmp_path, caplog):
    """JB01 when a task of the window ends: OK with how long, FAIL with its code and last line (home as ~)."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.setup.jobs")
    jobs = setup.Jobs()

    def wait():
        for _ in range(100):
            if not jobs.state()["running"]:
                return
            time.sleep(0.05)

    jobs.run("Restart the bridge", ["sh", "-c", "echo fine"], tmp_path)
    wait()
    assert _last(caplog, "JB01").startswith("JB01 OK - Restart the bridge: done in ")
    jobs.run("Install the bridge service", ["sh", "-c", f"echo {Path.home()}/x Player[Someone] gone; echo; exit 3"],
             tmp_path)
    wait()
    msg = _last(caplog, "JB01")
    assert msg.startswith("JB01 FAIL - Install the bridge service: stopped with code 3 after ")
    assert msg.endswith("; last line: ~/x Player[...] gone") and "Someone" not in caplog.text
    jobs.call("Search this PC for Star Citizen", lambda log: 1 / 0)
    wait()
    assert _last(caplog, "JB01").endswith("; last line: Failed: division by zero")
    jobs.run("Nothing", ["/no/such/program"], tmp_path)
    wait()
    assert _last(caplog, "JB01").startswith("JB01 FAIL - Nothing: stopped with code 127 after ")


def test_a_task_that_does_not_start_has_jb01_too(env, tmp_path, caplog):
    """JB01 FAIL "not started": busy with another task, no systemd user session, an unknown service action, no game
    folder, not a channel name. Never what was typed in."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.setup.jobs")
    s = env["setup"]
    s.jobs.run("Full check", ["sh", "-c", "sleep 0.4"], tmp_path)
    with pytest.raises(setup.Busy):
        s.service_action("restart")
    assert _last(caplog, "JB01") == "JB01 FAIL - Restart the bridge: not started: still busy with: Full check"
    assert len([r for r in caplog.records if "Restart the bridge" in r.getMessage()]) == 1     # one line, not two
    for _ in range(100):
        if not s.jobs.state()["running"]:
            break
        time.sleep(0.05)
    with pytest.raises(setup.SetupError):
        s.service_action("explode<script>")
    assert _last(caplog, "JB01") == "JB01 FAIL - The bridge service: not started: unknown action"
    s.session = lambda: ({}, "No user session of systemd: log in on the desktop first.")
    with pytest.raises(setup.SetupError):
        s.service_action("stop")
    assert _last(caplog, "JB01") == ("JB01 FAIL - Stop the bridge: not started: No user session of systemd: log in on "
                                     "the desktop first.")
    with pytest.raises(setup.SetupError):
        s.read_game_data("EPTU")
    assert _last(caplog, "JB01") == "JB01 FAIL - Read the game files (EPTU): not started: No game folder for channel EPTU."
    with pytest.raises(setup.SetupError):
        s.read_game_data("../x")
    assert _last(caplog, "JB01") == "JB01 FAIL - Read the game files (?): not started: No game folder for channel ?."
    with pytest.raises(setup.SetupError):
        s.extract_schema("not one")
    assert _last(caplog, "JB01") == "JB01 FAIL - Extract the telemetry schema (?): not started: not a channel name"
    assert "<script>" not in caplog.text and "not one" not in caplog.text and "../x" not in caplog.text
