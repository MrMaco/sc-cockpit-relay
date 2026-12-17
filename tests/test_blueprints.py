"""bridge/plugins/processors/missions/owned.py: the blueprints you have, from Game.log and your own ticks."""
import json
import os

from bridge.plugins.processors.missions import owned as blueprints

HANDLE = "Some_Pilot"


def note(t, text, n=1):
    return (f'<2026-11-22T{t}.851Z> [Notice] <SHUDEvent_OnNotification> Added notification "{text}: " [{n}] to '
            f"queue. New queue size: 1, MissionId: [bd80c31a], ObjectiveId: [] [Team_CoreGameplayFeatures][Missions]")


LOG = "\n".join([
    f"<2026-11-22T15:00:00.000Z> [Notice] <Legacy login response> User Login Success - Handle[{HANDLE}]",
    note("15:54:44", "Contract Complete: Intercept Vanduul Fleet"),
    f'<2026-11-22T15:54:44.851Z>    "Contract Complete: Intercept Vanduul Fleet: " [25]',
    note("15:54:46", "Received Blueprint: Corbel Helmet Raider Camo"),
    f'<2026-11-22T15:54:46.179Z>    "Received Blueprint: Corbel Helmet Raider Camo: " [26]',
    '<2026-11-22T15:54:46.200Z> [Notice] <UpdateNotificationItem> Notification "Received Blueprint: Corbel Helmet '
    'Raider Camo: " [26], Action: Next [Team_CoreGameplayFeatures][Missions][Comms]',
    note("15:55:10", 'Received Blueprint: Skarnov "Raider Camo" Rifle'),
    note("16:30:00", "Received Blueprint: DeltaMax"),            # long after the contract: from nothing known
]) + "\n"


def test_read_log_only_the_notifications_with_their_contract(tmp_path):
    p = tmp_path / "Game.log"
    p.write_text(LOG, encoding="utf-8")
    assert blueprints.read_log(p) == [
        ("2026-11-22T15:54:46Z", "Corbel Helmet Raider Camo", "Intercept Vanduul Fleet"),
        ("2026-11-22T15:55:10Z", 'Skarnov "Raider Camo" Rifle', "Intercept Vanduul Fleet"),
        ("2026-11-22T16:30:00Z", "DeltaMax", ""),
    ]


def channel(tmp_path):
    d = tmp_path / "LIVE"
    (d / "logbackups").mkdir(parents=True)
    old = d / "logbackups" / "Game Build(1) 20 Nov 26.log"
    old.write_text(note("10:00:00", "Received Blueprint: DeltaMax") + "\n", encoding="utf-8")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    (d / "Game.log").write_text(LOG, encoding="utf-8")
    return d


DATA = {"blueprints": {
    "BP_CRAFT_helmet": {"name": "Corbel Helmet Raider Camo"},
    "BP_CRAFT_rifle": {"name": "Skarnov “Raider Camo” Rifle"},       # curly quotes in the game data
    "BP_CRAFT_delta": {"name": "DeltaMax"},
    "BP_CRAFT_pistol": {"name": "Arclight Pistol"},
    "BP_CRAFT_start": {"name": "Behring P4-AR"},
}, "defaults": ["BP_CRAFT_start"]}


def test_scan_owned_and_ticks(tmp_path):
    d = channel(tmp_path)
    store = blueprints.Store(tmp_path / "cache" / "blueprints.json")
    assert store.scan(d) == {"read": 2, "new": 3}
    assert store.scan(d) == {"read": 0, "new": 0}               # nothing changed: nothing read again
    got = store.data["got"]
    assert got["DeltaMax"] == {"t": "2026-11-22T10:00:00Z", "from": ""}   # the first time you got it
    own = store.owned(DATA)
    assert own["BP_CRAFT_helmet"] == {"how": "log", "t": "2026-11-22T15:54:46Z", "from": "Intercept Vanduul Fleet"}
    assert own["BP_CRAFT_rifle"]["how"] == "log" and own["BP_CRAFT_start"] == {"how": "start"}
    assert "BP_CRAFT_pistol" not in own
    store.tick("BP_CRAFT_pistol", True)
    store.tick("BP_CRAFT_delta", False)
    own = store.owned(DATA)
    assert own["BP_CRAFT_pistol"]["how"] == "tick" and "BP_CRAFT_delta" not in own
    store.tick("BP_CRAFT_delta", None)
    assert blueprints.Store(store.path).owned(DATA)["BP_CRAFT_delta"]["how"] == "log"     # kept in the file
    assert store.unknown({"blueprints": {}}) == ["Corbel Helmet Raider Camo", "DeltaMax", 'Skarnov "Raider Camo" Rifle']
    text = store.path.read_text(encoding="utf-8")
    assert HANDLE not in text and "MissionId" not in text      # only names, times and contracts
    assert set(json.loads(text)) == {"version", "got", "ticks", "done", "files"}
    assert store.completed() == [("2026-11-22T15:54:44Z", "Intercept Vanduul Fleet")]          # for the reputation
    assert store.completed(since="2026-11-23") == []


def test_a_file_of_version_1_keeps_its_ticks_and_reads_the_logs_again(tmp_path):
    d = channel(tmp_path)
    path = tmp_path / "blueprints.json"
    path.write_text(json.dumps({"version": 1, "got": {"DeltaMax": {"t": "2026-11-20T10:00:00Z", "from": ""}},
                                "ticks": {"BP_CRAFT_pistol": True}, "files": {"Game.log": [1, 1]}}))
    store = blueprints.Store(path)
    assert store.data["ticks"] == {"BP_CRAFT_pistol": True} and store.data["files"] == {}
    assert store.scan(d)["read"] == 2 and store.completed()[0][1] == "Intercept Vanduul Fleet"


def test_a_growing_game_log_is_read_again(tmp_path):
    d = channel(tmp_path)
    store = blueprints.Store(tmp_path / "blueprints.json")
    store.scan(d)
    with open(d / "Game.log", "a", encoding="utf-8") as fh:
        fh.write(note("17:00:00", "Received Blueprint: Arclight Pistol") + "\n")
    assert store.scan(d) == {"read": 1, "new": 1}
    assert "BP_CRAFT_pistol" in store.owned(DATA)


def test_no_folder_and_store_paths(tmp_path):
    assert blueprints.Store(tmp_path / "x.json").scan(None) == {"read": 0, "new": 0}
    assert blueprints.store_path(tmp_path, "LIVE") == tmp_path / "cache" / "blueprints.json"
    assert blueprints.store_path(tmp_path, "PTU") == tmp_path / "cache" / "blueprints-PTU.json"
    assert blueprints.norm(' Skarnov “Raider  Camo” Rifle ') == "skarnov raider camo rifle"
