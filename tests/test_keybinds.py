"""The keybinds window: reading actionmaps.xml, snapshots, compare, restore, copy and single changes."""
import copy
import datetime as dt
import json
import os
import threading

import pytest

import test_setup as ts
from bridge import config, keybinds as kb, setup
from bridge.bindings import ACTIONMAPS
from conftest import ROOT

PROFILE = """<ActionMaps>
 <ActionProfiles version="1" optionsVersion="2" rebindVersion="2" profileName="default">
  <options type="keyboard" instance="1" Product="Keyboard  {6F1D2B61-D5A0-11CF-BFC7-444553540000}"/>
  <options type="joystick" instance="1" Product=" T.16000M  {B10A044F-0000-0000-0000-504944564944}"/>
  <options type="joystick" instance="2" Product="Logitech Extreme 3D {C215046D-0000-0000-0000-504944564944}"/>
  <modifiers/>
  <actionmap name="seat_general">
   <action name="v_eject">
    <rebind input="kb1_ralt+y"/>
   </action>
   <action name="v_toggle_mining_mode">
    <rebind input="js1_button13" activationMode="press"/>
   </action>
  </actionmap>
  <actionmap name="spaceship_view">
   <action name="v_view_yaw">
    <rebind input="js1_ "/>
   </action>
  </actionmap>
 </ActionProfiles>
</ActionMaps>
"""

DEFAULTS = """<profile>
 <actionmap name="seat_general" UILabel="@ui_CGSeatGeneral">
  <action name="v_eject" UILabel="@ui_CIEject" keyboard="ralt+l"/>
  <action name="v_toggle_mining_mode" UILabel="@ui_CIMining" keyboard="m"/>
  <action name="v_toggle_scan_mode" UILabel="@ui_CIScan" keyboard="v"/>
  <action name="v_scan_hold" keyboard="v"/>
 </actionmap>
 <actionmap name="spaceship_view" UILabel="@ui_not_in_ini">
  <action name="v_view_yaw" UILabel="@ui_CIYaw" joystick="x"/>
 </actionmap>
</profile>
"""

INI = """ui_CGSeatGeneral=Vehicles - Seats
ui_CIEject=Eject
ui_CIMining=Toggle Mining Mode
ui_CIScan=Toggle Scanning Mode
ui_CIYaw=Look left / right
"""

CLOSED = {"game": False, "launcher": False}


@pytest.fixture
def defaults(tmp_path):
    folder = tmp_path / "sc"
    folder.mkdir()
    (folder / "defaultProfile.xml").write_text(DEFAULTS)
    (folder / "global.ini").write_text(INI, encoding="utf-8-sig")
    return kb.read_defaults(folder)


class Clock:
    def __init__(self):
        self.t = dt.datetime(2026, 12, 3, 18, 0, 0)

    def __call__(self):
        return self.t

    def tick(self, s=60):
        self.t += dt.timedelta(seconds=s)


@pytest.fixture
def store(tmp_path):
    game = tmp_path / "game" / "LIVE"
    file = game.joinpath(*ACTIONMAPS)
    file.parent.mkdir(parents=True)
    file.write_text(PROFILE)
    clock = Clock()
    s = kb.Store(tmp_path / "backups" / "LIVE", file, now=clock)
    s.clock = clock
    return s


def cells(t, action):
    return next(r for r in t["rows"] if r["action"] == action)["cells"]


# ------------------------------------------------------------------ reading
def test_read_profile_devices_own_and_cleared(tmp_path):
    p = kb.read_profile(PROFILE)
    assert p.devices == {"kb1": "Keyboard", "js1": "T.16000M", "js2": "Logitech Extreme 3D"}
    assert p.binds[("seat_general", "v_eject")][0].input == "ralt+y"
    assert p.binds[("seat_general", "v_toggle_mining_mode")][0].extra == {"activationMode": "press"}
    assert p.binds[("spaceship_view", "v_view_yaw")][0].input == ""          # cleared on purpose
    assert p.count() == 2
    assert kb.read_profile(PROFILE.encode()).count() == 2
    f = tmp_path / "a.xml"
    f.write_text(PROFILE)
    assert kb.read_profile(f).devices["js2"] == "Logitech Extreme 3D"
    with pytest.raises(kb.KeybindsError):
        kb.read_profile("<ActionMaps><oops")
    assert kb.split_input("js3_button4") == ("js3", "button4")
    assert kb.split_input("js1_ ") == ("js1", "")
    assert kb.split_input("button4") is None


def test_read_defaults_names_and_groups(defaults):
    by = {(d.actionmap, d.action): d for d in defaults}
    eject = by[("seat_general", "v_eject")]
    assert (eject.label, eject.group, eject.defaults["keyboard"]) == ("Eject", "Vehicles - Seats", ["ralt+l"])
    assert by[("seat_general", "v_scan_hold")].label == ""                  # no name in the game
    assert by[("spaceship_view", "v_view_yaw")].group == "Spaceship view"    # unknown label: the actionmap name
    assert kb.read_defaults(ROOT / "no-such-folder") == []


# ------------------------------------------------------------------ the table
def test_table_own_default_and_cleared(defaults):
    t = kb.table(kb.read_profile(PROFILE), defaults)
    assert [d["code"] for d in t["devices"]] == ["kb1", "mo1", "js1", "js2", "gp1"]
    assert [d["name"] for d in t["devices"] if d["kind"] == "joystick"] == ["T.16000M", "Logitech Extreme 3D"]
    assert cells(t, "v_eject")["kb1"] == {"input": "ralt+y", "source": "own", "default": "ralt+l"}
    mining = cells(t, "v_toggle_mining_mode")
    assert mining["kb1"] == {"input": "m", "source": "default"}
    assert mining["js1"] == {"input": "button13", "source": "own", "extra": {"activationMode": "press"}}
    assert cells(t, "v_view_yaw")["js1"] == {"input": "", "source": "cleared", "default": "x"}
    assert "v_scan_hold" not in [r["action"] for r in t["rows"]]             # no name, no own binding
    assert "v_scan_hold" in [r["action"] for r in kb.table(kb.read_profile(PROFILE), defaults, True)["rows"]]
    assert t["own"] == 2 and t["defaults"] is True
    # without the game's defaults: only your own bindings, by their action name
    bare = kb.table(kb.read_profile(PROFILE), [])
    assert {r["label"] for r in bare["rows"]} == {"v_eject", "v_toggle_mining_mode", "v_view_yaw"}


def test_a_clash_needs_one_of_your_own(defaults):
    # the game itself puts scan (tap) and scan hold on V: not a clash
    t = kb.table(kb.read_profile(PROFILE), defaults, everything=True)
    assert "clash" not in cells(t, "v_toggle_scan_mode")["kb1"]
    # your own V on eject, in the same actionmap: all three marked
    own = kb.read_profile(PROFILE.replace("kb1_ralt+y", "kb1_v"))
    t = kb.table(own, defaults, everything=True)
    assert cells(t, "v_eject")["kb1"]["clash"] == ["Toggle Scanning Mode", "v_scan_hold"]
    assert "Eject" in cells(t, "v_toggle_scan_mode")["kb1"]["clash"]
    # the same input in another actionmap is fine
    other = kb.read_profile(PROFILE.replace("js1_ ", "js1_button13"))
    assert "clash" not in cells(kb.table(other, defaults), "v_view_yaw")["js1"]


def test_diff_before_and_after(defaults):
    old = kb.read_profile(PROFILE)
    new = kb.read_profile(PROFILE.replace("kb1_ralt+y", "kb1_ralt+u").replace('<rebind input="js1_ "/>', ""))
    out = kb.diff(old, new, defaults)
    assert out == [
        {"actionmap": "seat_general", "action": "v_eject", "label": "Eject", "device": "kb1",
         "before": "ralt+y", "after": "ralt+u", "device_name": "Keyboard"},
        {"actionmap": "spaceship_view", "action": "v_view_yaw", "label": "Look left / right", "device": "js1",
         "before": "", "after": None, "device_name": "T.16000M"},
    ]
    assert kb.diff(old, old) == []
    pressed = kb.read_profile(PROFILE.replace(' activationMode="press"', ' activationMode="hold"'))
    assert [c["action"] for c in kb.diff(old, pressed)] == ["v_toggle_mining_mode"]


# ------------------------------------------------------------------ snapshots
def test_take_skips_a_copy_of_the_newest(store):
    first = store.take("auto")
    assert first.id == "20261203-180000-auto" and first.path.read_text() == PROFILE
    store.clock.tick()
    assert store.take("auto") is None                                        # nothing changed
    assert store.take("manual", "For Vulture", force=True).note == "For Vulture"
    again = store.take("before-change", force=True)                          # same second as the manual one
    other = store.take("before-change", force=True)
    assert again.id != other.id and other.id == "20261203-180101-before-change"
    with pytest.raises(kb.KeybindsError):
        store.take("nonsense")
    info = first.info()
    assert info["bindings"] == 2 and info["md5"] == kb.md5(PROFILE.encode()) and info["older"] is False


def test_only_the_newest_automatic_ones_are_kept(store):
    named = None
    for i in range(kb.AUTO_KEEP + 5):
        store.actionmaps.write_text(PROFILE.replace("ralt+y", f"ralt+{i}"))
        snap = store.take("auto")
        if i == 0:
            store.set_note(snap.id, "the very first")
            named = snap.id
        store.clock.tick()
    store.take("manual", force=True)
    snaps = store.snapshots()
    autos = [s for s in snaps if s.kind == "auto"]
    assert len([s for s in autos if not s.note]) == kb.AUTO_KEEP
    assert named in [s.id for s in autos]                                    # a named one stays
    assert [s.kind for s in snaps].count("manual") == 1
    assert snaps == sorted(snaps, key=lambda s: s.time, reverse=True)


def test_notes_delete_and_older_backups(store):
    snap = store.take("manual", force=True)
    store.set_note(snap.id, "  before   the\nVulture ")
    assert store.get(snap.id).note == "before the Vulture"
    store.set_note(snap.id, "")
    assert store.get(snap.id).note == ""
    store.set_note(snap.id, "x")
    store.delete(snap.id)
    assert snap.id not in json.loads((store.folder / "index.json").read_text())
    with pytest.raises(kb.KeybindsError):
        store.get(snap.id)
    # a backup of bindings.py next to the game file: listed, never changed from here
    old = store.actionmaps.with_name("actionmaps.xml.backup-20261127-180101")
    old.write_text(PROFILE)
    (store.actionmaps.parent / "notes.txt").write_text("not a backup")
    listed = [s for s in store.snapshots() if s.older]
    assert [(s.id, s.kind, s.time) for s in listed] == [
        ("older:actionmaps.xml.backup-20261127-180101", "bindings-tool", dt.datetime(2026, 11, 27, 18, 1, 1))]
    with pytest.raises(kb.KeybindsError):
        store.delete(listed[0].id)
    with pytest.raises(kb.KeybindsError):
        store.set_note(listed[0].id, "mine")
    assert old.exists()


def test_without_a_game_file(tmp_path):
    s = kb.Store(tmp_path / "b", tmp_path / "missing" / "actionmaps.xml")
    assert s.snapshots() == []
    with pytest.raises(kb.KeybindsError):
        s.take("manual")
    assert kb.info(s, [])["now"] == {"exists": False}


# ------------------------------------------------------------------ writing
@pytest.mark.parametrize("running", [{"game": True, "launcher": False}, {"game": False, "launcher": True}])
def test_nothing_is_written_while_the_game_or_launcher_runs(store, running):
    snap = store.take("manual", force=True)
    store.actionmaps.write_text(PROFILE.replace("ralt+y", "ralt+u"))
    before = store.actionmaps.read_text()
    with pytest.raises(kb.KeybindsError, match="close the game"):
        kb.restore(store, snap.id, running)
    with pytest.raises(kb.KeybindsError):
        kb.apply(store, [{"actionmap": "seat_general", "action": "v_eject", "device": "kb1", "mode": "clear"}], running)
    with pytest.raises(kb.KeybindsError):
        kb.copy_channel(store.actionmaps, store, running)
    assert store.actionmaps.read_text() == before
    assert len(store.snapshots()) == 1


def test_restore_keeps_the_file_as_it_was(store):
    snap = store.take("manual", force=True)
    changed = PROFILE.replace("ralt+y", "ralt+u")
    store.actionmaps.write_text(changed)
    store.clock.tick()
    out = kb.restore(store, snap.id, CLOSED)
    assert store.actionmaps.read_text() == PROFILE
    assert out["saved"].endswith("-before-restore") and store.get(out["saved"]).path.read_text() == changed
    # an older backup can be put back too
    store.actionmaps.with_name("actionmaps.xml.backup-20261127-180101").write_text(changed)
    kb.restore(store, "older:actionmaps.xml.backup-20261127-180101", CLOSED)
    assert store.actionmaps.read_text() == changed


def test_copy_to_another_channel(store, tmp_path):
    ptu_file = tmp_path / "game" / "PTU" / "user" / "client" / "0" / "Profiles" / "default" / "actionmaps.xml"
    ptu = kb.Store(tmp_path / "backups" / "PTU", ptu_file, now=store.clock)
    assert kb.copy_channel(store.actionmaps, ptu, CLOSED) == {"saved": None}   # nothing there yet
    assert ptu_file.read_text() == PROFILE
    ptu_file.write_text("<ActionMaps/>")
    out = kb.copy_channel(store.actionmaps, ptu, CLOSED)
    assert ptu.get(out["saved"]).path.read_text() == "<ActionMaps/>" and ptu_file.read_text() == PROFILE
    store.actionmaps.write_text("not xml")
    with pytest.raises(kb.KeybindsError):
        kb.copy_channel(store.actionmaps, ptu, CLOSED)
    assert ptu_file.read_text() == PROFILE


def change(action, device, mode="set", value=None, actionmap="seat_general"):
    return {"actionmap": actionmap, "action": action, "device": device, "mode": mode, "input": value}


def test_apply_sets_clears_and_resets(store):
    out = kb.apply(store, [
        change("v_eject", "kb1", value="LAlt+U"),
        change("v_toggle_scan_mode", "kb1", "clear"),
        change("v_new", "mo1", value="mouse4", actionmap="new_map"),
        change("v_nothing", "kb1", "default", actionmap="other_map"),          # nothing to remove: no change
    ], CLOSED)
    assert out["changed"] == 4 and store.get(out["saved"]).path.read_text() == PROFILE
    p = kb.read_profile(store.actionmaps)
    assert [b.input for b in p.binds[("seat_general", "v_eject")]] == ["lalt+u"]
    assert [b.input for b in p.binds[("seat_general", "v_toggle_scan_mode")]] == [""]
    assert [b.input for b in p.binds[("new_map", "v_new")]] == ["mouse4"]
    assert ("other_map", "v_nothing") not in p.binds
    assert p.devices["js1"] == "T.16000M"                                    # the rest stays as it was
    store.clock.tick()
    kb.apply(store, [change("v_eject", "kb1", "default"), change("v_new", "mo1", "default", actionmap="new_map")], CLOSED)
    text = store.actionmaps.read_text()
    assert "v_eject" not in text and "new_map" not in text                   # empty actions and maps go
    assert 'input="kb1_ "' in text and "js1_button13" in text


def test_apply_refuses_stick_changes_without_a_yes(store):
    with pytest.raises(kb.KeybindsError, match="sticks"):
        kb.apply(store, [change("v_eject", "kb1", value="u"), change("v_toggle_mining_mode", "js1", value="button2")],
                 CLOSED)
    assert store.actionmaps.read_text() == PROFILE and store.snapshots() == []
    kb.apply(store, [change("v_toggle_mining_mode", "js1", value="button2")], CLOSED, sticks_ok=True)
    assert [b.input for b in kb.read_profile(store.actionmaps).binds[("seat_general", "v_toggle_mining_mode")]] == ["button2"]


@pytest.mark.parametrize("bad", [
    change("v_eject", "kb1", value="ralt+y; rm"),
    change("v_eject", "kb1", value=""),
    change("v_eject", "xx1", value="y"),
    change("v_eject\"/>", "kb1", value="y"),
    change("v_eject", "kb1", value="y", actionmap="../x"),
])
def test_apply_refuses_what_the_game_does_not_know(store, bad):
    with pytest.raises(kb.KeybindsError):
        kb.apply(store, [bad], CLOSED)
    with pytest.raises(kb.KeybindsError):
        kb.apply(store, [], CLOSED)
    assert store.actionmaps.read_text() == PROFILE and store.snapshots() == []


# ------------------------------------------------------------------ the bridge watches the file
def test_watcher_takes_a_backup_after_every_change(tmp_path):
    prefix = tmp_path / "prefix"
    root = ts.make_game(prefix)
    live = root.joinpath("LIVE", *ACTIONMAPS)
    live.parent.mkdir(parents=True)
    live.write_text(PROFILE)
    cfg = copy.deepcopy(config.DEFAULTS)
    cfg["paths"]["wine_prefix"] = str(prefix)
    project = tmp_path / "project"
    w = kb.Watcher(cfg, every_s=15, project=project)
    made = w.tick(100.0)
    assert len(made) == 1 and made[0].startswith("LIVE: ") and made[0].endswith("-auto")
    assert w.tick(105.0) == []                                               # not yet time
    assert w.tick(120.0) == []                                               # nothing changed
    live.write_text(PROFILE.replace("ralt+y", "ralt+u"))
    os.utime(live, (1, 1))
    assert len(w.tick(140.0)) == 1
    snaps = kb.Store(project / "backups" / "keybinds" / "LIVE", live).snapshots()
    assert [s.kind for s in snaps] == ["auto", "auto"]
    assert {s.path.read_text() for s in snaps} == {PROFILE, live.read_text()}


def test_backups_after_a_change_are_on_by_default(cfg):
    assert cfg["keybinds"]["backup"] is True


# ------------------------------------------------------------------ the window's server
@pytest.fixture
def kbserver(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "config.example.yaml").write_text((ROOT / "config.example.yaml").read_text())
    prefix = tmp_path / "home" / "Games" / "star-citizen"
    root = ts.make_game(prefix)
    live = root.joinpath("LIVE", *ACTIONMAPS)
    live.parent.mkdir(parents=True)
    live.write_text(PROFILE)
    cache = project / "cache" / "sc"
    cache.mkdir(parents=True)
    (cache / "defaultProfile.xml").write_text(DEFAULTS)
    (cache / "global.ini").write_text(INI)
    cfgfile = project / "config.yaml"
    cfgfile.write_text((ROOT / "config.example.yaml").read_text().replace(
        "wine_prefix: ~/Games/star-citizen", f"wine_prefix: {prefix}"))
    s = setup.Setup(cfg_path=cfgfile, project=project, home=tmp_path / "home", proc=tmp_path / "noproc")
    srv = setup.Server(s, 0, ROOT / "dash")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.env = {"setup": s, "project": project, "root": root, "live": live, "tmp": tmp_path}
    yield srv
    srv.shutdown()
    srv.server_close()


def get(srv, path):
    code, _, body = ts.call(srv, path)
    return code, json.loads(body)


def post(srv, op, body):
    code, _, data = ts.call(srv, f"/api/keybinds/{op}", body, {"X-Setup-Token": srv.token})
    return code, json.loads(data)


def test_the_window_page_and_its_files(kbserver):
    code, headers, body = ts.call(kbserver, "/keybinds")
    assert code == 200 and kbserver.token.encode() in body and b"keybinds.js" in body
    for f in ("/keybinds.js", "/keybinds.css", "/i18n.js", "/lang-nl.json"):
        assert ts.call(kbserver, f)[0] == 200, f


def test_the_window_reads_compares_and_writes(kbserver):
    env = kbserver.env
    code, state = get(kbserver, "/api/keybinds")
    assert code == 200 and state["channel"] == "LIVE" and state["channels"] == ["LIVE", "PTU"]
    assert state["now"]["bindings"] == 2 and state["defaults"] is True and state["game"]["game"] is False
    code, t = get(kbserver, "/api/keybinds/table?channel=LIVE&ref=now")
    assert code == 200 and cells(t, "v_eject")["kb1"]["source"] == "own"
    # a backup with a name, without the token: refused
    assert ts.call(kbserver, "/api/keybinds/snapshot", {"channel": "LIVE"})[0] == 403
    code, out = post(kbserver, "snapshot", {"channel": "LIVE", "note": "For Vulture"})
    assert code == 200
    sid = out["id"]
    code, out = post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_eject", "kb1", value="ralt+u")]})
    assert code == 200 and out["saved"].endswith("-before-change")
    code, d = get(kbserver, f"/api/keybinds/diff?channel=LIVE&a={sid}&b=now")
    assert [(c["action"], c["before"], c["after"]) for c in d["changes"]] == [("v_eject", "ralt+y", "ralt+u")]
    # sticks without the tick: refused, nothing written
    code, out = post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_toggle_mining_mode", "js1", "clear")]})
    assert code == 400 and "sticks" in out["error"]
    # PTU has no file yet; copy LIVE there and compare
    code, out = get(kbserver, "/api/keybinds/table?channel=PTU&ref=now")
    assert code == 400 and "start the game once" in out["error"]
    code, out = post(kbserver, "copy", {"channel": "LIVE", "to": "PTU"})
    assert code == 200 and env["root"].joinpath("PTU", *ACTIONMAPS).read_text() == env["live"].read_text()
    code, d = get(kbserver, "/api/keybinds/diff?channel=PTU&a=LIVE:now&b=now")
    assert d["changes"] == []
    assert post(kbserver, "copy", {"channel": "LIVE", "to": "LIVE"})[0] == 400
    # back to the named backup
    code, out = post(kbserver, "restore", {"channel": "LIVE", "id": sid})
    assert code == 200 and env["live"].read_text() == PROFILE
    code, state = get(kbserver, "/api/keybinds?channel=LIVE")
    kinds = [s["kind"] for s in state["snapshots"]]
    assert sorted(kinds) == ["before-change", "before-restore", "manual"]
    assert next(s for s in state["snapshots"] if s["id"] == sid)["note"] == "For Vulture"
    assert post(kbserver, "delete", {"channel": "LIVE", "id": sid})[0] == 200
    assert post(kbserver, "explode", {"channel": "LIVE"})[0] == 400
    assert post(kbserver, "apply", {"channel": "LIVE", "changes": "all"})[0] == 400


def test_the_window_refuses_to_write_while_the_game_runs(kbserver):
    env = kbserver.env
    env["setup"].proc = ts.fake_proc(env["tmp"], {
        12: ["C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE\\Bin64\\StarCitizen.exe"]})
    code, state = get(kbserver, "/api/keybinds")
    assert state["game"]["game"] is True
    code, out = post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_eject", "kb1", "clear")]})
    assert code == 400 and "close the game" in out["error"]
    assert env["live"].read_text() == PROFILE
    assert post(kbserver, "snapshot", {"channel": "LIVE"})[0] == 200          # a backup is always fine


def test_the_window_has_its_texts_in_every_language():
    import re
    from bridge.i18n import LANGS, catalog
    dash = ROOT / "dash"
    js = (dash / "keybinds.js").read_text(encoding="utf-8")
    page = (dash / "keybinds.html").read_text(encoding="utf-8")
    used = set(re.findall(r'\bt\("(kb\.[a-z0-9_.]+)"', js)) | set(re.findall(r'k: "(kb\.[a-z0-9_.]+)"', js))
    used |= set(re.findall(r'btn\("(kb\.[a-z0-9_.]+)"', js))
    used |= set(re.findall(r'data-i18n(?:-[a-z]+)?="(kb\.[a-z0-9_.]+)"', page))
    used |= {f"kb.kind.{k.replace('-', '_')}" for k in (*kb.KINDS, "bindings-tool", "copy")}
    used |= {f"kb.dev.{k}" for k in (*kb.DEVICE_KINDS.values(), "left", "right")}
    used |= {f"kb.src.{k}" for k in ("own", "default", "cleared", "pending", "free")}
    assert len(used) > 60
    for code in LANGS:
        cat = catalog(code)
        assert [k for k in sorted(used) if k not in cat and f"{k}.one" not in cat] == [], code


def test_every_action_of_the_window_leaves_a_line_with_a_code(kbserver, caplog):
    """KB01 the backups, KB02 what writes actionmaps.xml: in logs/setup.log, also when refused; never a note's
    text (docs/log-codes.md)."""
    import logging

    env = kbserver.env
    caplog.set_level(logging.INFO, logger="bridge.setup.keybinds")
    lines = lambda: [r.getMessage() for r in caplog.records if r.name == "bridge.setup.keybinds"]   # noqa: E731
    sid = post(kbserver, "snapshot", {"channel": "LIVE", "note": "For Vulture"})[1]["id"]
    assert lines()[-1] == f"KB01 OK - backup made (LIVE): {sid} with a note"
    post(kbserver, "note", {"channel": "LIVE", "id": sid, "note": "My secret plan"})
    assert lines()[-1] == f"KB01 OK - note saved (LIVE): {sid}"
    assert "Vulture" not in caplog.text and "secret" not in caplog.text
    post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_eject", "kb1", value="ralt+u")]})
    assert lines()[-1].startswith("KB02 OK - bindings changed (LIVE): 1 (keyboard 1): v_eject; first a backup: ")
    post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_toggle_mining_mode", "js1", "clear")]})
    assert lines()[-1] == ("KB02 FAIL - bindings changed (LIVE): these changes touch your sticks: confirm that in the "
                           "window first")
    post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_toggle_mining_mode", "js1", "clear")],
                             "sticks_ok": True})
    assert lines()[-1].startswith("KB02 OK - bindings changed (LIVE): 1 (sticks 1); sticks confirmed: v_toggle_mining_mode")
    post(kbserver, "copy", {"channel": "LIVE", "to": "PTU"})
    assert lines()[-1] == "KB02 OK - bindings copied (LIVE): to PTU; first a backup of PTU's file: none (it had none)"
    post(kbserver, "restore", {"channel": "LIVE", "id": sid})
    assert lines()[-1].startswith(f"KB02 OK - backup put back (LIVE): {sid} is actionmaps.xml now; first a backup of the "
                                  "file as it was: ")
    post(kbserver, "delete", {"channel": "LIVE", "id": sid})
    assert lines()[-1] == f"KB01 OK - backup deleted (LIVE): {sid}"
    post(kbserver, "delete", {"channel": "LIVE", "id": "gone"})
    assert lines()[-1].startswith("KB01 FAIL - backup deleted (LIVE): ")
    env["setup"].proc = ts.fake_proc(env["tmp"], {12: ["C:\\Games\\RSI Launcher\\RSI Launcher.exe"]})
    post(kbserver, "apply", {"channel": "LIVE", "changes": [change("v_eject", "kb1", "clear")]})
    assert lines()[-1].startswith("KB02 FAIL - bindings changed (LIVE): the RSI Launcher is running")


def test_a_change_the_game_made_is_kept_with_a_code(tmp_path, monkeypatch, caplog):
    import logging

    from bridge.plugins.tools.keybinds import KeybindBackups

    class W:
        def tick(self, now):
            return ["LIVE: 20261228-101500-auto (2 older automatic backups removed)"]

    caplog.set_level(logging.INFO, logger="bridge.keybinds")
    p = KeybindBackups.__new__(KeybindBackups)
    p.watch = W()
    p.tick(1.0)
    assert caplog.records[-1].getMessage() == ("KB03 OK - key bindings changed (game or by hand): backup LIVE: "
                                               "20261228-101500-auto (2 older automatic backups removed)")
