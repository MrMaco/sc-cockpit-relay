"""The setup window's overview: what you are doing, and the list of what needs you."""
from bridge import setup


def status(**over):
    ch = {"name": "LIVE", "passphrase": None, "usercfg": {"ok": True, "missing": []},
          "schema": {"exists": True, "stale": False}, "gamedata": {"exists": True, "stale": False},
          "gamelog": {"state": "running", "build": "1", "spawned": True, "closed": False}}
    ch.update(over.pop("channel", {}))
    st = {"config": {"channel": "LIVE"}, "game": {"channels": [ch], "game": False},
          "plugins": [{"id": "companion", "on": True}, {"id": "models", "on": True}],
          "companion": {"up": True, "address": "127.0.0.1:8000"},
          "bridge": {"up": True, "connected": True}}
    st.update(over)
    return st


def titles(items):
    return [a["title"] for a in items]


def test_nothing_to_say_when_all_is_well():
    assert setup.attention(status(), {}) == []


def test_most_urgent_first_with_what_to_do():
    st = status(channel={"schema": {"exists": True, "stale": True}, "gamedata": {"exists": True, "stale": True},
                         "passphrase": {"source": None, "option_off": False}},
                companion={"up": False, "address": "127.0.0.1:8000"})
    items = setup.attention(st, {"_moved": ["companion: moves to plugins.companion"]})
    assert [a["level"] for a in items] == ["warning", "caution", "caution", "caution", "info"]
    assert items[0]["title"] == "No telemetry passphrase found"
    schema = next(a for a in items if a["title"] == "The schema is older than the game")
    assert schema["action"] == {"label": "Make the schema", "post": "/api/schema", "body": {"channel": "LIVE"}}
    models = next(a for a in items if "ship models" in a["title"])
    assert models["action"]["post"] == "/api/gamedata" and models["where"] == "Plugins › Ship models"
    assert items[-1]["action"]["copy"] == "python -m bridge.config --migrate --write"


def test_only_about_what_is_on():
    st = status(plugins=[{"id": "companion", "on": False}, {"id": "models", "on": False}],
                companion={"up": False, "address": "x"}, channel={"gamedata": {"exists": False, "stale": False}})
    assert setup.attention(st, {}) == []                   # Companion and the ship models are off: not your problem


def test_the_game_runs_without_telemetry_and_why():
    off = status(game={"channels": status()["game"]["channels"], "game": True}, bridge={"up": True, "connected": False})
    off["game"]["channels"][0]["gamelog"] = {"state": "off", "build": "9", "spawned": False, "closed": False}
    item = setup.attention(off, {})[0]
    assert item["title"] == "The game runs, but no telemetry comes" and "No services configured" in item["text"]
    missing = status(game={"channels": [], "game": False})
    assert titles(setup.attention(missing, {})) == ["No game folder for LIVE"]
    cfg_lines = status(channel={"usercfg": {"ok": False, "missing": ["g_telemetry"]}})
    assert setup.attention(cfg_lines, {})[0]["action"]["post"] == "/api/usercfg"


def test_now_from_the_bridge_values():
    assert setup.now_from({}) == {"ship": "", "doing": "", "location": ""}
    seated = {"sc_seated": 1, "sc_ship_label": "Gatac Hyūn", "sc_master_mode": "SCM", "sc_landed": 1,
              "sc_seat_name": "pilot", "sc_location": "Area18"}
    assert setup.now_from(seated) == {"ship": "Gatac Hyūn", "doing": "SCM · landed · pilot", "location": "Area18"}
    assert setup.now_from({"sc_on_foot": 1, "sc_ship_label": "x"})["doing"] == "on foot"
