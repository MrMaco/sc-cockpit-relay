import json

from bridge import gamefiles

START_OFF = (
    '<2026-12-02T22:17:21.405Z> BackupNameAttachment=" Build(13340069) 02 Dec 26 (23 17 15)"  -- used by backup system\n'
    "<2026-12-02T22:17:21.405Z> Log started on Wed Dec  2 22:17:21 2026\n"
    "<2026-12-02T22:17:21.406Z>    [User CFG ] server.game.telemetry.enabled=true\n"
    "<2026-12-02T22:17:24.819Z> [Notice] <Server Started> No Star Engine services started. [Team_OnlineTech][gRPC]\n"
    "<2026-12-02T22:17:24.819Z> [Notice] <GRPC Server> No services configured [Team_OnlineTech][gRPC]\n"
)
START_ON = (
    '<2026-11-29T15:18:19.400Z> BackupNameAttachment=" Build(13220821) 29 Nov 26"  -- used by backup system\n'
    "<2026-11-29T15:18:19.401Z> Log started on Sun Nov 29 15:18:19 2026\n"
    "<2026-11-29T15:18:22.955Z> [Notice] <Register Service> Service 'sc.game.telemetry.v1.GameTelemetryService' "
    "registered [Team_OnlineTech][gRPC]\n"
)
SPAWN = ("<2026-11-29T15:19:22.036Z> [Notice] <Initializing Game Telemetry> Initializing game telemetry component "
         "of local player [Team_GameServices][Haptic]\n")
QUIT = ("<2026-12-02T22:21:58.893Z> [Notice] <SystemQuit> CSystem::Quit invoked with - cause=30016 [Team_Unknown][System]\n")


def manifest(d, branch, change="1"):
    d.mkdir(parents=True, exist_ok=True)
    (d / "build_manifest.id").write_text(json.dumps({"Data": {"Branch": branch, "RequestedP4ChangeNum": change}}))


def test_build_info_and_keys(tmp_path):
    manifest(tmp_path / "PTU", "sc-alpha-5.0.0", "13340069")
    manifest(tmp_path / "LIVE", "sc-alpha-4.10.0", "13220821")
    assert gamefiles.build_info(tmp_path / "PTU") == {"branch": "sc-alpha-5.0.0", "change": "13340069", "major": 5}
    assert gamefiles.build_version(tmp_path / "LIVE") == "sc-alpha-4.10.0, build 13220821"
    assert gamefiles.build_info(tmp_path / "nothing") == {}
    assert gamefiles.telemetry_keys(4) == gamefiles.BASE_KEYS
    assert gamefiles.telemetry_keys(5)[-1] == gamefiles.ACTION_KEY
    assert gamefiles.telemetry_keys(None) == gamefiles.BASE_KEYS


def test_user_cfg_state_follows_the_version(tmp_path):
    cfg = "grpc.client.server.enabled = 1\ngrpc.client.server.port = 2942\nserver.game.telemetry.enabled = 1\n"
    for ch, branch in (("LIVE", "sc-alpha-4.10.0"), ("PTU", "sc-alpha-5.0.0")):
        manifest(tmp_path / ch, branch)
        (tmp_path / ch / "user.cfg").write_text(cfg)
    assert gamefiles.user_cfg_state(tmp_path / "LIVE")["ok"]
    ptu = gamefiles.user_cfg_state(tmp_path / "PTU")
    assert not ptu["ok"] and ptu["missing"] == [gamefiles.ACTION_KEY]
    (tmp_path / "PTU" / "user.cfg").write_text(cfg + "server.game.telemetry.trigger.actions.enabled=true\n")
    assert gamefiles.user_cfg_state(tmp_path / "PTU")["ok"]


def test_game_log_says_the_build_starts_no_service(tmp_path):
    log = tmp_path / "Game.log"
    log.write_text(START_OFF)
    g = gamefiles.GameLog(log)
    st = g.poll()
    assert st == {"state": "off", "build": "13340069", "spawned": False, "closed": False}
    assert "No services configured" in gamefiles.explain(st, "PTU") and "13340069" in gamefiles.explain(st, "PTU")
    with open(log, "a") as f:
        f.write(QUIT)
    st = g.poll()
    assert st["closed"] and gamefiles.explain(st, "PTU") is None


def test_game_log_reads_on_and_starts_over_for_a_new_game(tmp_path):
    log = tmp_path / "Game.log"
    log.write_text(START_OFF + QUIT)
    g = gamefiles.GameLog(log)
    assert g.poll()["state"] == "off"
    log.write_text(START_ON)                                 # the game started again: a new file
    st = g.poll()
    assert st["state"] == "running" and st["build"] == "13220821" and not st["spawned"] and not st["closed"]
    assert "spawned" in gamefiles.explain(st, "LIVE")
    with open(log, "a") as f:
        f.write(SPAWN[:40])                                  # half a line: wait for the rest
    assert not g.poll()["spawned"]
    with open(log, "a") as f:
        f.write(SPAWN[40:])
    st = g.poll()
    assert st["spawned"] and gamefiles.explain(st, "LIVE") is None


def test_game_log_missing(tmp_path):
    assert gamefiles.GameLog(tmp_path / "Game.log").poll()["state"] == "none"
