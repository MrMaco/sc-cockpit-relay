"""Your handle: out of every frame, only in memory (bridge/privacy.py, the core, Game.log)."""
import copy
import logging

from bridge import config, gamefiles, main
from bridge.privacy import Identity, scrub

HANDLE = "Test_Pilot-42"


def frame():
    return {"actor": {"state": {"player_name": HANDLE, "uec_balance": "1200", "health": {"current": 90}}},
            "vehicle": {"name": "x"}}


def test_scrub_takes_the_handle_out_and_leaves_the_rest():
    f = frame()
    assert scrub(f) == {"handle": HANDLE}
    assert f == {"actor": {"state": {"uec_balance": "1200", "health": {"current": 90}}}, "vehicle": {"name": "x"}}
    assert scrub(f) == {} and scrub({}) == {} and scrub({"actor": None}) == {} and scrub({"actor": {"state": 3}}) == {}
    empty = {"actor": {"state": {"player_name": "  "}}}
    assert scrub(empty) == {} and empty == {"actor": {"state": {}}}


def test_identity_best_source_and_only_shown_on_request(caplog):
    caplog.set_level(logging.INFO, logger="bridge.identity")
    quiet = Identity({"identity": {"handle": "FromConfig"}})
    assert quiet.get() == {"handle": "FromConfig", "source": "config.yaml"}
    assert quiet.tell("FromLog", "Game.log") == {}                   # not shown: nothing to publish
    assert quiet.get()["source"] == "Game.log"
    assert quiet.take(frame()) == {} and quiet.get() == {"handle": HANDLE, "source": "telemetry"}
    assert quiet.tell("Other", "Game.log") == {} and quiet.get()["handle"] == HANDLE   # telemetry wins
    assert quiet.status() == {"source": "telemetry"}
    assert quiet.tell("x", "a forum") == {} and quiet.tell("", "telemetry") == {}

    shown = Identity({"identity": {"show": True}})
    assert shown.get() == {} and shown.status() == {"source": None}
    assert shown.tell(HANDLE, "Game.log") == {"sc_handle": HANDLE}
    assert shown.tell(HANDLE, "Game.log") == {}                       # no change: nothing again
    assert shown.take(frame()) == {}                                  # the same handle from a better source
    assert shown.status() == {"source": "telemetry", "handle": HANDLE}
    assert HANDLE not in caplog.text and "FromLog" not in caplog.text and "known now" in caplog.text


def test_game_log_login_line(tmp_path):
    log_file = tmp_path / "Game.log"
    log_file.write_text(
        "<2026-12-02T22:51:20.000Z> Log started\n"
        "<2026-12-02T22:51:24.102Z> [Notice] <AccountLoginCharacterStatus_Character> Character: createdAt 1 - "
        "updatedAt 2 - geid 3 - accountId 4 - name Someone_Else - state STATE_DELETED [Team_GameServices][Login]\n"
        "<2026-12-02T22:51:24.103Z> [Notice] <AccountLoginCharacterStatus_Character> Character: createdAt 1 - "
        f"updatedAt 2 - geid 3 - accountId 4 - name {HANDLE} - state STATE_CURRENT [Team_GameServices][Login]\n",
        encoding="utf-8")
    told = []
    gamefiles.GameLog(log_file, identity=told.append).poll()
    assert told == [HANDLE]
    gamefiles.GameLog(log_file).poll()                                # without a listener: just read on


def _app(show=False):
    cfg = copy.deepcopy(config.DEFAULTS)
    cfg["plugins"] = {n: False for n in ("companion", "gamelog", "blackbox", "models", "scan", "panelwin")}
    cfg["keybinds"] = {"backup": False}
    cfg["sticks"]["follow"] = False
    cfg["identity"]["show"] = show
    return main.App(cfg, main.parse_args(["--demo", "--no-uinput", "--no-api", "--dry-run"]))


class Recorder:
    name = "recorder"

    def __init__(self):
        self.frames = []

    def frame(self, f, now):
        self.frames.append(copy.deepcopy(f))


def test_the_core_scrubs_before_anything_sees_the_frame():
    app = _app()
    rec = Recorder()
    app._on_frame = [rec]
    published = []
    app.publish = lambda values, once=False: published.append(values)
    app.on_frame(frame(), 1.0)
    assert "player_name" not in rec.frames[0]["actor"]["state"]
    assert rec.frames[0]["actor"]["state"]["uec_balance"] == "1200"
    assert app.identity.get() == {"handle": HANDLE, "source": "telemetry"}
    assert all("sc_handle" not in v for v in published)
    assert HANDLE not in str(app.status())


def test_shown_on_request_and_told_by_a_plugin():
    app = _app(show=True)
    published = []
    app.publish = lambda values, once=False: published.append(values)
    app.tell_identity("FromLog", "Game.log")
    assert {"sc_handle": "FromLog"} in published
    app.on_frame(frame(), 1.0)
    assert {"sc_handle": HANDLE} in published
    assert app.status()["identity"] == {"source": "telemetry", "handle": HANDLE}


def test_a_plugin_asks_who_you_are():
    app = _app()
    app.plugins = []
    from bridge import plugins
    host = plugins.Host(cfg=app.cfg, engine=app.engine, lock=app.lock, publish=app.publish, set_input=app.set_input,
                        identity=app.identity.get, tell_identity=app.tell_identity)
    host.tell_identity("FromLog", "Game.log")
    assert host.identity() == {"handle": "FromLog", "source": "Game.log"}
    assert plugins.Host(cfg={}, engine=None, lock=None, publish=print, set_input=print).identity() == {}
