"""Screens arranged in the panel: screens.yaml on top of dashboard.yaml (bridge/screens.py), the layout the
panel gets from it, and saving through the bridge (this PC and the panel for the home network)."""
import http.client
import json
import logging

import pytest

from bridge import dash, screens
from bridge.api import BridgeAPI
from bridge.plugins.links.remote.server import RemoteServer, RemoteStore
from bridge.screens import ScreenError, ScreenStore, check_screen

from test_input import make_runner

DASHBOARD = """
screens:
  all: {title: All in one, columns: [[readouts, fuel], [shields]]}
  alerts: {title: Warnings and mission, columns: [[contract, facts], [lamps]]}
"""


@pytest.fixture
def files(tmp_path):
    board = tmp_path / "dashboard.yaml"
    board.write_text(DASHBOARD)
    return board, tmp_path / "screens.yaml", tmp_path / "backups"


@pytest.fixture
def store(files):
    board, own, backups = files
    seen = []
    s = ScreenStore(own, board, backups, on_change=seen.append)
    s.seen = seen
    return s


def save(store, sid, screen, **extra):
    return store.change({"op": "save", "id": sid, "screen": screen, "version": store.version(), **extra})


# ---------------------------------------------------------------- checking what a panel sends
def test_a_screen_is_checked_strictly():
    ok, problems = check_screen("mine", {"title": "  Mine  ", "columns": [["readouts", {"block": "pips", "orient": "vertical"}]],
                                         "widths": [1.234], "foot": [["gear"]]})
    assert problems == [] and ok == {"title": "Mine", "columns": [["readouts", {"block": "pips", "orient": "vertical"}]],
                                     "widths": [1.23], "foot": [["gear"]]}
    assert check_screen("x", {"title": "X", "columns": [["shields"]], "foot": []})[0]["foot"] == []
    assert check_screen("x", {"title": "X", "columns": [["gear"]], "vehicle": {"columns": []}})[0]["vehicle"] == []
    bad = [
        ("Bad Id", {"title": "X", "columns": [["readouts"]]}),
        ("x", {"title": "", "columns": [["readouts"]]}),
        ("x", {"title": "x" * 41, "columns": [["readouts"]]}),
        ("x", {"title": "X", "columns": [["nonsense"]]}),
        ("x", {"title": "X", "columns": [["readouts"], ["readouts"]]}),          # twice in one view
        ("x", {"title": "X", "columns": [[]]}),
        ("x", {"title": "X", "columns": [["readouts"]] * 7}),
        ("x", {"title": "X", "columns": [["readouts"]], "widths": [0]}),
        ("x", {"title": "X", "columns": [["readouts"]], "widths": [1, 2]}),
        ("x", {"title": "X", "columns": [["readouts"]], "widths": [True]}),
        ("x", {"title": "X", "columns": [[{"block": "pips", "orient": "sideways"}]]}),
        ("x", {"title": "X", "columns": [[{"block": "readouts", "size": "big"}]]}),
        ("x", {"title": "X", "columns": [["readouts"]], "foot": [["gear", "gear"]]}),
    ]
    for sid, screen in bad:
        assert check_screen(sid, screen)[0] is None, (sid, screen)


# ---------------------------------------------------------------- the store
def test_save_changes_a_screen_of_dashboard_yaml_and_back(store, files):
    board, own, backups = files
    assert store.version() == "none"
    reply = save(store, "all", {"title": "Mine", "columns": [["shields"], ["readouts"]], "widths": [2, 1]})
    assert reply["id"] == "all" and reply["version"] == store.version() and store.seen == [reply["version"]]
    text = own.read_text()
    assert text.startswith("# Screens you arranged") and "Mine" in text
    layout = dash.load_layout(board, {}, None, own)
    first = layout["screens"][0]
    assert first["id"] == "all" and first["origin"] == "changed" and first["columns"] == [["shields"], ["readouts"]]
    assert layout["screens"][1]["origin"] == "base" and layout["screens_version"] == store.version()
    assert layout["block_options"]["pips"] == {"orient": ["horizontal", "vertical"]}
    assert layout["block_options"]["missions"]["show"] == ["blueprints", "missions"]     # a plugin's block
    store.change({"op": "reset", "id": "all", "version": store.version()})
    assert dash.load_layout(board, {}, None, own)["screens"][0]["origin"] == "base"
    assert len(list(backups.glob("screens-*.yaml"))) == 1               # the file before the reset


def test_new_screens_get_a_free_name_and_go_last(store, files):
    board, own, _ = files
    assert save(store, "mining", {"title": "Mining", "columns": [["scan"]]}, new=True)["id"] == "mining"
    assert save(store, "mining", {"title": "Mining", "columns": [["scan"]]}, new=True)["id"] == "mining-2"
    assert save(store, "all", {"title": "Copy", "columns": [["scan"]]}, new=True)["id"] == "all-2"
    ids = [(s["id"], s["origin"]) for s in dash.load_layout(board, {}, None, own)["screens"]]
    assert ids == [("all", "base"), ("alerts", "base"), ("mining", "new"), ("mining-2", "new"), ("all-2", "new")]


def test_delete_hides_a_screen_of_dashboard_yaml_until_it_comes_back(store, files):
    board, own, _ = files
    save(store, "mine", {"title": "Mine", "columns": [["model"]]})
    store.change({"op": "delete", "id": "mine", "version": store.version()})
    store.change({"op": "delete", "id": "alerts", "version": store.version()})
    layout = dash.load_layout(board, {}, None, own)
    assert [s["id"] for s in layout["screens"]] == ["all"]
    assert layout["hidden_screens"] == [{"id": "alerts", "title": "Warnings and mission"}]
    with pytest.raises(ScreenError) as e:
        store.change({"op": "delete", "id": "all", "version": store.version()})
    assert "last screen" in str(e.value)
    store.change({"op": "restore", "id": "alerts", "version": store.version()})
    assert [s["id"] for s in dash.load_layout(board, {}, None, own)["screens"]] == ["all", "alerts"]


def test_changes_need_the_version_they_started_from(store):
    save(store, "all", {"title": "One", "columns": [["shields"]]})
    with pytest.raises(ScreenError) as e:
        store.change({"op": "save", "id": "all", "screen": {"title": "Two", "columns": [["fuel"]]}, "version": "none"})
    assert e.value.code == 409
    for body in ({"op": "rename", "id": "all"}, {"op": "save", "id": "../x"}, "text",
                 {"op": "reset", "id": "nothere", "version": store.version()},
                 {"op": "restore", "id": "all", "version": store.version()},
                 {"op": "save", "id": "all", "screen": {"title": "X", "columns": [["bad"]]}, "version": store.version()}):
        with pytest.raises(ScreenError):
            store.change(body)


def test_a_screen_written_wrong_by_hand_stays_in_the_file(store, files):
    board, own, _ = files
    own.write_text("screens:\n  hand: {title: By hand, columns: [[nosuchblock]]}\n")
    layout = dash.load_layout(board, {}, None, own)
    assert "hand" not in [s["id"] for s in layout["screens"]]
    assert any(p.startswith("screens.yaml: ") and "nosuchblock" in p for p in layout["problems"])
    save(store, "mine", {"title": "Mine", "columns": [["model"]]})
    assert "nosuchblock" in own.read_text()                           # untouched by the change
    own.write_text("- a list\n")
    with pytest.raises(ScreenError) as e:
        save(store, "mine", {"title": "Mine", "columns": [["model"]]})
    assert e.value.code == 409


def test_backups_are_kept_and_pruned(store, files, monkeypatch):
    _, _, backups = files
    monkeypatch.setattr(screens, "KEEP_BACKUPS", 3)
    for i in range(6):
        save(store, "all", {"title": f"T{i}", "columns": [["shields"]]})
    kept = sorted(backups.glob("screens-*.yaml"))
    assert len(kept) == 3 and "T4" in max(kept, key=lambda p: p.stat().st_mtime_ns).read_text()


def test_a_view_can_be_left_empty_on_a_screen(store, files):
    board, own, _ = files
    save(store, "air", {"title": "Air", "columns": [["shields", "readouts"]], "foot": []})
    air = [s for s in dash.load_layout(board, {}, None, own)["screens"] if s["id"] == "air"][0]
    assert air["foot"] == [] and air["columns"] == [["shields", "readouts"]]


# ---------------------------------------------------------------- over HTTP
def request(port, method, path, headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
    r = conn.getresponse()
    data = r.read()
    conn.close()
    return r.status, data


def test_this_pc_saves_screens(cfg, store):
    from pluginhost import plugin_api

    a, made = plugin_api(cfg)
    made.dashboard.screens = store                            # the panel's store, on this test's files
    try:
        own = {"Origin": f"http://127.0.0.1:{a.port}", "Content-Type": "application/json"}
        body = json.dumps({"op": "save", "id": "mine", "version": "none",
                           "screen": {"title": "Mine", "columns": [["model"]]}})
        assert request(a.port, "POST", "/dash/screens", {**own, "Origin": "http://evil.example"}, body)[0] == 403
        assert request(a.port, "POST", "/dash/screens", {**own, "Content-Type": "text/plain"}, body)[0] == 415
        st, data = request(a.port, "POST", "/dash/screens", own, body)
        assert st == 200 and json.loads(data)["id"] == "mine"
        st, data = request(a.port, "POST", "/dash/screens", own, body)                     # old version
        assert st == 409 and json.loads(data)["version"] == store.version()
        bad = json.dumps({"op": "save", "id": "x", "version": store.version(), "screen": {"title": "X", "columns": [["no"]]}})
        st, data = request(a.port, "POST", "/dash/screens", own, bad)
        assert st == 400 and "no" in json.loads(data)["problems"][0]
    finally:
        a.stop()


def test_the_home_network_panel_saves_only_with_buttons(cfg, store, tmp_path):
    cfg["remote"].update({"enabled": True, "host": "127.0.0.1", "port": 0})
    runner, _, _ = make_runner()
    hub = dash.DashHub()
    devices = RemoteStore(tmp_path / "remote.json")
    s = RemoteServer(cfg, hub, lambda: {"views": [], "screens": [], "problems": []}, runner, devices, screens=store)
    s.start()
    try:
        pin = devices.start_pairing()
        page = {"Origin": f"http://127.0.0.1:{s.port}", "Content-Type": "application/json"}
        conn = http.client.HTTPConnection("127.0.0.1", s.port, timeout=3)
        conn.request("POST", "/dash/pair", body=json.dumps({"pin": pin, "name": "Tablet"}),
                     headers={"Host": f"127.0.0.1:{s.port}", **page})
        r = conn.getresponse()
        r.read()
        cookie = r.getheader("Set-Cookie").split(";", 1)[0]
        conn.close()
        body = json.dumps({"op": "save", "id": "mine", "version": store.version(),
                           "screen": {"title": "Mine", "columns": [["model"]]}})
        assert request(s.port, "POST", "/dash/screens", page, body)[0] == 401                  # not paired
        assert request(s.port, "POST", "/dash/screens", {**page, "Cookie": cookie, "Origin": "http://x"}, body)[0] == 403
        device = devices.devices()[0]
        devices.set_buttons(device["id"], False)
        st, data = request(s.port, "POST", "/dash/screens", {**page, "Cookie": cookie}, body)
        assert st == 403 and "buttons" in json.loads(data)["error"]
        devices.set_buttons(device["id"], True)
        st, data = request(s.port, "POST", "/dash/screens", {**page, "Cookie": cookie}, body)
        assert st == 200 and json.loads(data)["id"] == "mine"
        big = json.dumps({"op": "save", "id": "mine", "version": store.version(), "pad": "x" * 20000})
        assert request(s.port, "POST", "/dash/screens", {**page, "Cookie": cookie}, big)[0] == 413
    finally:
        hub.close()
        s.stop()


# ---------------------------------------------------------------- SC01 in logs/bridge.log (docs/log-codes.md)
def test_sc01_lines_say_what_changed_from_where_and_the_backup(store, files, caplog):
    """Saved new, saved changed, hidden, refused (old version, a bad screen, not JSON): an SC01 line each, from
    this PC or a screen on the home network, never a screen's name; the backup made before the change."""
    caplog.set_level(logging.INFO)

    def send(who, **body):
        raw = json.dumps(body).encode()
        return dash.screens_reply(store, raw, len(raw), "application/json", who)

    mine = {"title": "Mine", "columns": [["readouts"]]}
    first = store.version()
    assert send("this PC", op="save", id="mine", version=first, screen=mine)[0] == 200
    assert send("this PC", op="save", id="mine", version=store.version(), screen={**mine, "title": "Mine 2"})[0] == 200
    assert send("this PC", op="save", id="mine", version=first, screen=mine)[0] == 409
    assert send("a screen on the home network", op="delete", id="alerts", version=store.version())[0] == 200
    assert send("this PC", op="save", id="x", version=store.version(), screen={"title": "X", "columns": [["no"]]})[0] == 400
    assert dash.screens_reply(store, b"{", 1, "application/json", "this PC")[0] == 400
    assert dash.screens_reply(store, b"{}", 2, "text/plain", "this PC")[0] == 415
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("SC01")]
    assert lines[0] == ("SC01 OK - screen mine saved (new), from this PC; no backup needed: screens.yaml did not "
                        "exist yet")
    assert lines[1].startswith("SC01 OK - screen mine saved (changed), from this PC; backup: ") and "screens-" in lines[1]
    assert lines[2] == ("SC01 FAIL - screen mine not saved, from this PC: the screens were changed meanwhile; "
                        "the panel loads them again")
    assert lines[3].startswith("SC01 OK - screen alerts hidden (a screen of dashboard.yaml), from a screen on the "
                               "home network; backup: ")
    assert lines[4].startswith("SC01 FAIL - screen x not saved, from this PC: this screen cannot be saved (1 problem, "
                               "the first: ")
    assert lines[5:] == ["SC01 FAIL - screen not changed, from this PC: invalid JSON",
                         "SC01 FAIL - screen not changed, from this PC: not sent as JSON"]
    backups = sorted(files[2].glob("screens-*.yaml"))
    assert len(backups) == 2                                     # before the second save and before the delete
