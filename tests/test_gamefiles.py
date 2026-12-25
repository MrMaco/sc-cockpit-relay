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


def test_game_log_tells_contracts_and_blueprints_only(tmp_path):
    """notes(): contracts with their whole title (colons in it too) and mission id, blueprints, a mission that
    ended, a new log; no other notification, so nothing of other players."""
    log = tmp_path / "Game.log"
    n = lambda t, text, mission="bd80c31a-8153-4f01-a670-e24bfd022165": (
        f'<2026-11-22T{t}.851Z> [Notice] <SHUDEvent_OnNotification> Added notification "{text}: " [25] to queue. '
        f"New queue size: 1, MissionId: [{mission}], ObjectiveId: [] [Team_CoreGameplayFeatures][Missions][Comms]")
    log.write_text("\n".join([
        "<2026-11-22T15:00:00.000Z> Log started",
        n("15:01:00", "Contract Accepted:  Claim #15719: Origin 890 Jump Salvage Rights"),
        n("15:02:00", "Party Invite: Some_Pilot"),
        n("15:03:00", "Incapacitated"),
        n("15:54:44", "Contract Complete: Claim #15719: Origin 890 Jump Salvage Rights"),
        n("15:54:46", "Received Blueprint: Corbel Helmet Raider Camo", "00000000-0000-0000-0000-000000000000"),
        "<2026-11-22T16:00:00.000Z> [Notice] <MissionEnded> Received MissionEnded push message for: mission_id "
        "915C6411-7A62-4AAE-9E67-93CF76C593DF - mission_state MISSION_STATE_ABANDONED [Team_GameServices][Missions]",
    ]) + "\n", encoding="utf-8")
    notes, titles = [], []
    g = gamefiles.GameLog(log, notify=lambda when, title: titles.append(title),
                          notes=lambda when, kind, text, mission: notes.append((kind, text, mission)))
    g.poll()
    assert notes == [
        ("Log Start", "", ""),
        ("Contract Accepted", "Claim #15719: Origin 890 Jump Salvage Rights", "bd80c31a-8153-4f01-a670-e24bfd022165"),
        ("Contract Complete", "Claim #15719: Origin 890 Jump Salvage Rights", "bd80c31a-8153-4f01-a670-e24bfd022165"),
        ("Received Blueprint", "Corbel Helmet Raider Camo", ""),
        ("Mission Ended", "MISSION_STATE_ABANDONED", "915c6411-7a62-4aae-9e67-93cf76c593df"),
    ]
    assert "Party Invite" in titles and "Incapacitated" in titles            # the death recap gets them all


def test_the_old_logs_and_their_notes(tmp_path):
    """gamefiles reads the history too (the missions window): the logs oldest first, and per log only the
    notifications of the kinds asked, with only their own text."""
    import os

    back = tmp_path / "logbackups"
    back.mkdir()
    old = back / "Game Build(1) 01 Nov 26.log"
    old.write_text('<2026-11-01T10:00:00.000Z> [Notice] <SHUDEvent_OnNotification> Added notification '
                   '"Contract Complete: Deliver Boxes: " [3] to queue. New queue size: 1, MissionId: [m1], '
                   'ObjectiveId: [] player SomeoneElse\n', encoding="utf-8")
    os.utime(old, (1, 1))
    (back / "notes.txt").write_text("not a log")
    game = tmp_path / "Game.log"
    game.write_text('<2026-11-02T10:00:00.123Z> [Notice] <SHUDEvent_OnNotification> Added notification '
                    '"Received Blueprint: Corbel Core: " [4] to queue.\n'
                    '<2026-11-02T10:00:01.000Z> [Notice] <SHUDEvent_OnNotification> Added notification '
                    '"Party Invite: from SomeoneElse: " [5] to queue.\n', encoding="utf-8")
    assert gamefiles.old_logs(tmp_path) == [old, game]
    assert gamefiles.notes_in(old) == [("2026-11-01T10:00:00Z", "Contract Complete", "Deliver Boxes")]
    assert gamefiles.notes_in(game) == [("2026-11-02T10:00:00Z", "Received Blueprint", "Corbel Core")]
    assert gamefiles.notes_in(game, ("Contract Complete",)) == []


def party_log(tmp_path, me_marker="9001"):
    """A Game.log with a party: an invite, joining, members, the lead, markers; names and ids made up."""
    def note(t, title, text, n=7):
        return (f'<2026-12-17T{t}.100Z> [Notice] <SHUDEvent_OnNotification> Added notification "{title}\n'
                f'<2026-12-17T{t}.100Z> {text}: " [{n}] to queue. New queue size: 1, MissionId: '
                f'[00000000-0000-0000-0000-000000000000], ObjectiveId: [] [Team_CoreGameplayFeatures][Missions][Comms]\n')

    def marker(t, way, mid, tracked):
        verb = "RWES> Streamed in" if way == "in" else "UFES> Streaming out"
        return (f"<2026-12-17T{t}.200Z> [Notice] <CPartyMarkerComponent {verb} party marker id {mid}. "
                f"TrackedEntityId: {tracked} [Team_GameServices][EntitySubscription]\n")

    log = tmp_path / "Game.log"
    log.write_text(
        "<2026-12-17T20:00:00.000Z> Log started\n"
        + note("20:06:20", "Some_Pilot", "Party Invite Received: Accept Invitation?", 21)
        + note("20:06:23", "You have joined", "party")
        + marker("20:06:23", "in", "201", "555000111")
        + marker("20:06:24", "in", "202", me_marker)
        + note("20:10:00", "New Member Joined", "Other_Pilot has joined the party.")
        + marker("20:10:00", "in", "203", "555000222")
        + note("20:11:00", "Party", "Other_Pilot disconnected.")
        + note("20:12:00", "New Party Leader", "Manuel_W is now party leader.")
        + note("20:13:00", "Member Left", "Other_Pilot has left the party.")
        + marker("20:13:00", "out", "203", "555000222")
        + note("20:14:00", "Member Left", "Some_Pilot left the channel 'Anvil Asgard : Some_Pilot'.")
        + '<2026-12-17T20:15:00.000Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Accepted: '
          'Deliver Boxes: " [9] to queue. New queue size: 1, MissionId: [bd80c31a-8153-4f01-a670-e24bfd022165], ObjectiveId: []\n'
        + note("20:16:00", "You have been kicked from the party.", "")
        + marker("20:16:00", "out", "201", "555000111"), encoding="utf-8")
    return log


def test_the_party_from_two_line_notifications_and_markers(tmp_path):
    """party(): every party notification as a kind and a number, the markers as how many are loaded; no name
    and no player id ever passes. The two-line notifications do not reach notify (the death recap)."""
    log = party_log(tmp_path)
    got, titles, notes = [], [], []
    g = gamefiles.GameLog(log, notify=lambda when, title: titles.append(title),
                          notes=lambda when, kind, text, mission: notes.append(kind),
                          party=lambda when, kind, value: got.append((kind, value)), me=lambda: "manuel_w")
    g.poll()
    assert got == [("log_start", 0), ("invite", 0), ("joined", 0), ("markers", 1), ("markers", 2),
                   ("member_joined", 0), ("markers", 3), ("member_offline", 0), ("leader", 1),
                   ("member_left", 0), ("markers", 2), ("kicked", 0), ("markers", 1)]
    assert "Some_Pilot" not in repr(got) and "555000111" not in repr(got)
    assert titles == ["Contract Accepted"]                         # the two-line ones are the party's only
    assert notes == ["Log Start", "Contract Accepted"]


def test_party_notes_one_by_one():
    note = gamefiles.party_note
    assert note("You have created", "party") == ("created", 0)
    assert note("Party", "Some_Pilot connected.") == ("member_online", 0)
    assert note("New Party Leader", "Some_Pilot is now party leader.", "manuel_w") == ("leader", 0)
    assert note("New Party Leader", "Some_Pilot is now group 'X' leader.") is None      # a group, not the party
    assert note("Member Left", "Manuel_W has left the party.", "Manuel_W") == ("left", 0)
    assert note("Initiated by Some_Pilot", "Party Launching: Join Party In PU?") == ("launch_ask", 0)
    assert note("Party Launch", "Initiated by party leader Some_Pilot.") == ("launch", 0)
    assert note("Invite Expired", "Some_Pilot") == ("invite_expired", 0)
    assert note("Party Disbanded", "The Some_Pilot has been disbanded.") == ("disbanded", 0)
    assert note("Medical Bed", "Some text") is None


def test_a_ship_from_a_terminal_by_its_number(tmp_path):
    """SetVehicleSpawningInformations gives the vehicle's entity id; a later line names it <Class>_<id>: then
    ships(epoch, class, id) once. An id nobody names for ten minutes is let go; other lines with the id are not
    a class (the format of LIVE 5.0, ids and names made up)."""
    log = tmp_path / "Game.log"
    log.write_text(
        "<2026-12-24T14:16:19.446Z> [Notice] <CEntityComponentShipListProvider::SetVehicleSpawningInformations> "
        "SetVehicleSpawningInformations - VehicleEntityId: [2000000001748], LandingArea: Someone's Large Hangar "
        "[Team_GameServices][ASOP]\n"
        "<2026-12-24T14:16:20.000Z> [Notice] <Something> entity 2000000001748 waiting\n"
        "<2026-12-24T14:16:25.000Z> [Notice] <Vehicle Control Flow> GAMA_Hyun_2000000001748[2000000001748] ready\n"
        "<2026-12-24T14:16:26.000Z> [Notice] <Vehicle Control Flow> GAMA_Hyun_2000000001748[2000000001748] again\n"
        "<2026-12-24T14:20:00.000Z> [Notice] <X> SetVehicleSpawningInformations - VehicleEntityId: [2000000009999], "
        "LandingArea: pad\n"
        "<2026-12-24T14:40:00.000Z> [Notice] <X> SetVehicleSpawningInformations - VehicleEntityId: [2000000005555], "
        "LandingArea: pad\n"
        "<2026-12-24T14:41:00.000Z> [Notice] <X> DRAK_Cutlass_Red_2000000005555 and RSI_Galaxy_2000000009999\n",
        encoding="utf-8")
    got = []
    gamefiles.GameLog(log, ships=lambda when, cls, ent: got.append((cls, ent))).poll()
    assert got == [("GAMA_Hyun", "2000000001748"), ("DRAK_Cutlass_Red", "2000000005555")]   # 9999: let go
    assert gamefiles.GameLog(log).poll()["state"] == "starting"                              # without ships: fine
