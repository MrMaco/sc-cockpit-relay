"""The plugins fleet and hangarxplor: reading a hangar export, the fleet's files, matching ships to the
game's names, the vehicles you sat in, and the count the game logs."""
import json
from types import SimpleNamespace

import pytest

from bridge import gamefiles, plugins
from bridge.plugins.processors.fleet import Fleet, store
from bridge.plugins.sources import hangarxplor

SHIPLIST = [
    {"ship_code": "ANVL_Hornet_F7C", "ship_name": "Hornet F7C", "manufacturer_code": "ANVL",
     "manufacturer_name": "Anvil Aerospace", "lti": True, "name": "F7C Hornet", "warbond": False,
     "entity_type": "ship", "pledge_id": "12345678", "pledge_name": "Standalone Ship - F7C Hornet",
     "pledge_date": "November 22, 2014", "pledge_cost": "$110.00 USD"},
    {"ship_code": "GAMA_Syulen", "ship_name": "Night\tOwl\x07", "manufacturer_code": "GAMA", "name": "Syulen",
     "entity_type": "ship", "pledge_id": "2", "pledge_name": "Package - Syulen Starter", "pledge_cost": "$40.00 USD"},
    {"unidentified": "Please report this ship", "ship_code": "XYZ_New_Ship", "manufacturer_name": "Someone",
     "lookup": "new ship", "name": "New Ship", "entity_type": "ship", "pledge_name": "Concept - New Ship",
     "pledge_id": "3"},
    {"ship_code": "X", "name": "Not a ship", "entity_type": "skin", "pledge_name": "Paint"},
]
CSV = ('Manufacturer, Ship, Lti, Warbond, ID, Pledge, Cost, Date\n'
       '"Anvil Aerospace","Hornet F7C",true,false,12345678,"Standalone Ship - F7C Hornet","$110.00 USD","November 22, 2014"\n'
       '"Gatac Manufacture","Night Owl",false,false,2,"Package - Syulen Starter","$40.00 USD","May 1, 2025"\n')
INI = ("vehicle_NameANVL_Hornet_F7C=Anvil Hornet F7C\n"
       "vehicle_NameANVL_Hornet_F7C_short=Hornet F7C\n"
       "vehicle_NameGAMA_Syulen=Gatac Syulen\n"
       "vehicle_NameGAMA_Hyun=Gatac Hyūn\n"
       "vehicle_NameDRAK_Cutter=Drake Cutter\n"
       "vehicle_NameDRAK_Cutter_Rambler=Drake Cutter\n"
       "vehicle_NameCRUS_Star_Runner=Crusader Mercury Star Runner\n"
       "vehicle_NameCRUS_Star_Runner_short=Mercury\n"
       "vehicle_NameDRAK_Dragonfly_Pink=Drake Dragonfly Star Kitten\n"
       "vehicle_NameDRAK_Dragonfly=Drake Dragonfly\n")


# ---------------------------------------------------------------- hangarxplor
def test_hangarxplor_reads_its_json_and_keeps_only_the_fleet_fields():
    ships = hangarxplor.HangarXplor.read_file("fleet.ship", "shiplist.json", "\ufeff" + json.dumps(SHIPLIST))
    assert ships == [
        {"name": "F7C Hornet", "code": "ANVL_Hornet_F7C", "kind": "pledged", "custom": "",
         "pledge": "Standalone Ship - F7C Hornet"},                              # "Hornet F7C" is its own name
        {"name": "Syulen", "code": "GAMA_Syulen", "kind": "pledged", "custom": "Night Owl",
         "pledge": "Package - Syulen Starter"},                                  # yours, cleaned
        {"name": "New Ship", "code": "", "kind": "pledged", "custom": "", "pledge": "Concept - New Ship"},
    ]                                                                            # no skin, no price, no id, no date
    assert not any(k in s for s in ships for k in ("pledge_cost", "pledge_id", "pledge_date", "lti"))


def test_hangarxplor_reads_its_csv_and_not_other_files():
    read = hangarxplor.HangarXplor.read_file
    assert read("fleet.ship", "shiplist.csv", CSV) == [
        {"name": "Hornet F7C", "code": "", "kind": "pledged", "custom": "", "pledge": "Standalone Ship - F7C Hornet"},
        {"name": "Night Owl", "code": "", "kind": "pledged", "custom": "", "pledge": "Package - Syulen Starter"},
    ]
    unknown = CSV + '"Gatac Manufacture","undefined",false,false,3,"Standalone Ship - Gatac Hyūn","$1","May 2, 2025"\n'
    assert read("fleet.ship", "shiplist.csv", unknown)[-1]["name"] == "Unknown Gatac Manufacture ship"
    assert read("fleet.ship", "x.json", '[{"ship": "Hornet"}]') is None          # not its JSON
    assert read("fleet.ship", "x.json", "[not json") is None
    assert read("fleet.ship", "x.csv", "Name, Price\nHornet, 1\n") is None      # not its CSV
    assert read("org.main", "shiplist.json", json.dumps(SHIPLIST)) is None       # not its kind
    assert hangarxplor.nickname("F7C-M Super Hornet", "F7C-M Super Hornet", "ANVL_Hornet_F7CM") == ""
    assert hangarxplor.nickname("Big Bertha", "Carrack", "ANVL_Carrack") == "Big Bertha"


def test_a_file_goes_to_the_import_plugins_that_are_on(cfg):
    with pytest.raises(ValueError, match="switch one on"):
        plugins.import_file("fleet.ship", "shiplist.json", json.dumps(SHIPLIST), cfg)   # hangarxplor is off
    cfg["plugins"]["hangarxplor"] = True
    assert [c.name for c in plugins.importers("fleet.ship", cfg)] == ["hangarxplor"]
    source, records = plugins.import_file("fleet.ship", "shiplist.json", json.dumps(SHIPLIST), cfg)
    assert source == "hangarxplor" and len(records) == 3
    assert set(records[0]) == {"name", "code", "kind", "custom", "pledge"}
    with pytest.raises(ValueError, match="reads this file"):
        plugins.import_file("fleet.ship", "notes.txt", "just some text", cfg)


# ---------------------------------------------------------------- Game.log
def test_the_game_log_gives_how_many_vehicles_you_have(tmp_path):
    log = tmp_path / "Game.log"
    log.write_text("<2026-12-17T20:00:00.000Z> [Notice] <VehicleListQuery> Fetching vehicle list for player "
                   "201234567 completed. Retrieved 30 entitlements out of 31 vehicules. [Team_CoreGameplay]\n"
                   # 5.0 (LIVE 20-12-2026): the request between "completed" and the count
                   "<2026-12-20T02:00:00.258Z> [Notice] <VehicleListQuery> Fetching vehicle list for player "
                   "201234567 completed (vehicle info request [47d43691-de47-a795-0327-3b57d93007a8]). Retrieved 29 "
                   "entitlements out of 29 vehicules. [Team_GameServices][ASOP][Entitlement][Insurance]\n",
                   encoding="utf-8")
    got = []
    gamefiles.GameLog(log, vehicles=lambda when, listed, total: got.append((when, listed, total))).poll()
    assert [g[1:] for g in got] == [(30, 31), (29, 29)] and got[0][0] > 1.7e9      # the number, no account id


# ---------------------------------------------------------------- matching and the files
@pytest.fixture
def names(tmp_path):
    from bridge.ships import load_vehicle_names

    ini = tmp_path / "global.ini"
    ini.write_text(INI, encoding="utf-8")
    return store.Names(load_vehicle_names(ini))


def test_a_ship_matches_the_game_by_code_or_one_same_name(names):
    assert names.match("ANVL_Hornet_F7C", "F7C Hornet") == "anvl_hornet_f7c"        # the code
    assert names.match("", "Hornet F7C") == "anvl_hornet_f7c"                       # its short name
    assert names.match("", "Hyun") == "gama_hyun"                                   # without the accent
    assert names.match("", "Cutter") == ""                                          # two classes: not for sure
    assert names.match("", "Some Ship") == ""
    assert store.same_class("anvl_hornet_f7c_pu", "anvl_hornet_f7c") and not store.same_class("anvl_hornet", "")


def test_ships_without_a_code_are_found_and_names_of_yours_kept(names):
    """The CSV holds your name for a ship where you gave one, and no code: the game's names find the ship
    by its name or a game name inside it; a name of yours takes its ship from the import before. The
    pledge's name is no help: an upgraded pledge keeps the name of the ship it was bought for."""
    def rec(name, pledge, code="", custom=""):
        return {"name": name, "code": code, "kind": "pledged", "custom": custom, "pledge": pledge}
    p72 = "Standalone Ship - Kruger P-72 Archimedes Emerald - LTI - Warbond"
    got = store.resolve([rec("Menrva Solis", p72),
                         rec("Dragonfly Star Kitten Edition", "IAE 2955 Referral Bonus - Dragonfly Star Kitten Edition"),
                         rec("Hyūn", "Package - Citizen Starter Pack"),
                         rec("Syulen", "Package - Syulen Starter", "GAMA_Syulen")], names)
    assert [(r["name"], r["code"], r["custom"]) for r in got] == [
        ("Menrva Solis", "", ""),                                     # the CSV cannot say which ship
        ("Dragonfly Star Kitten Edition", "drak_dragonfly_pink", ""),  # a game name inside it
        ("Hyūn", "gama_hyun", ""),
        ("Syulen", "GAMA_Syulen", ""),                                # a code: left alone
    ]
    before = [rec("Mercury Star Runner", p72, "CRUS_Star_Runner", "Menrva Solis"),
              rec("Hyūn", "Package - Citizen Starter Pack"),                  # HangarXPLOR does not know it
              rec("Galaxy", "Package - Starter Pack Warbond", "RSI_Galaxy"), rec("Talon", "Package - Starter Pack Warbond", "ESPR_Talon")]
    got = store.remember([rec("Menrva Solis", p72), rec("Unknown Gatac ship", "Package - Citizen Starter Pack"),
                          rec("Something", "Package - Starter Pack Warbond")], before)
    assert [(r["name"], r["code"], r["custom"]) for r in got] == [
        ("Mercury Star Runner", "CRUS_Star_Runner", "Menrva Solis"),   # your name: the ship from before
        ("Hyūn", "", ""),                                             # the only ship of that pledge
        ("Something", "", ""),                                        # two ships in that pledge: unsure
    ]
    assert names.within("Package - Mercury Star Runner Starter Pack") == "crus_star_runner"
    assert names.within("Package - Drake Dragonfly Star Kitten") == "drak_dragonfly_pink"   # the longest
    assert names.within("Package - Cutter") == "" and names.full("crus_star_runner") == "Mercury Star Runner"


def test_the_fleet_file_keeps_imports_and_your_own_apart(tmp_path):
    st = store.FleetStore(tmp_path / "cache" / "fleet.json")
    assert st.replace("hangarxplor", [{"name": "F7C Hornet", "code": "ANVL_Hornet_F7C", "kind": "pledged"},
                                      {"name": "  "}]) == 1
    mine = st.add("Cutter", "loaner")
    st.set_kind(mine["id"], "bought")
    st.answer("GAMA_Hyun", "earned")
    st.replace("hangarxplor", [{"name": "Syulen", "kind": "pledged"}])               # the new import replaces the old
    again = store.FleetStore(tmp_path / "cache" / "fleet.json").snapshot()
    assert sorted((s["name"], s["kind"], s["source"]) for s in again["ships"]) == [
        ("Cutter", "bought", "you"), ("Syulen", "pledged", "hangarxplor")]
    assert again["answers"] == {"gama_hyun": "earned"} and "hangarxplor" in again["imported"]
    imported = next(s for s in again["ships"] if s["source"] == "hangarxplor")
    with pytest.raises(ValueError, match="import again"):
        st.remove(imported["id"])
    with pytest.raises(ValueError):
        st.add("Thing", "stolen")
    st.remove(mine["id"])
    st.answer("gama_hyun", None)
    assert st.snapshot()["answers"] == {} and len(st.snapshot()["ships"]) == 1


def test_the_vehicles_you_sit_in_are_noted_once_an_hour(tmp_path, monkeypatch):
    from bridge import config

    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    fleet = Fleet(SimpleNamespace(replay=False, demo=False))
    path = tmp_path / "cache" / "fleet-seen.json"
    fleet.values({"sc_ship": "GAMA_Hyun"}, False)
    first = json.loads(path.read_text())
    assert list(first["seen"]) == ["gama_hyun"] and first["seen"]["gama_hyun"]["class"] == "GAMA_Hyun"
    fleet.values({"sc_ship": ""}, False)
    fleet.values({"sc_ship": "GAMA_Hyun"}, False)                                   # back in: within the hour
    assert json.loads(path.read_text()) == first
    fleet.on_data("log.vehicles", [{"time": 1797537600, "listed": 30, "total": 31}], "gamelog")
    assert json.loads(path.read_text())["listed"]["total"] == 31
    assert fleet.status()["fleet"] == {"seen": 1, "listed": 30}
    replay = Fleet(SimpleNamespace(replay=True, demo=False))                        # a replay notes nothing
    replay.values({"sc_ship": "DRAK_Cutter"}, False)
    assert "drak_cutter" not in json.loads(path.read_text())["seen"]


def test_the_page_uses_known_keys():
    """dash/fleet.*: every text key it uses is in the languages, and every kind and answer has a name."""
    import re
    from pathlib import Path

    from bridge.i18n import catalog

    dash = Path(__file__).resolve().parent.parent / "dash"
    en = catalog("en")
    src = (dash / "fleet.js").read_text(encoding="utf-8") + (dash / "fleet.html").read_text(encoding="utf-8")
    keys = set(re.findall(r'\bt\("([a-z0-9_.]+)"', src)) | set(re.findall(r'data-i18n="([^"]+)"', src))
    keys |= {k.split(":")[1] for attr in re.findall(r'data-i18n-attr="([^"]+)"', src) for k in attr.split(";")}
    assert len(keys) > 30
    assert [k for k in keys if k not in en and f"{k}.one" not in en] == []
    assert [k for k in store.KINDS if f"fl.kind.{k}" not in en] == []
    assert [k for k in store.ANSWERS if f"fl.answer.{k}" not in en] == [] and "tray.fleet" in en
    assert re.findall(r'const ANSWERS = \[([^\]]+)\]', src)[0].replace('"', "").split(", ") == list(store.ANSWERS)


# ---------------------------------------------------------------- RSI's loaner list (plugin loaners)
MATRIX = """<html><body><h1>Loaner Ship Matrix</h1>
<p><strong>Last Updated:</strong> December 16th, 2026 | 4.10.3-live.13165946</p>
<table><tbody>
<tr><td><strong>YOUR SHIP</strong></td><td><strong>OUR LOANER(S)</strong></td></tr>
<tr><td>600i Explorer and Executive</td><td>Cyclone</td></tr>
<tr><td><p>Carrack / Carrack Expedition</p></td><td>C8 Pisces, URSA&nbsp;Rover</td></tr>
<tr><td>Carrack w/ C8X / Carrack Expedition w/C8X</td><td>C8X Pisces Expedition, URSA Rover</td></tr>
<tr><td>Crucible</td><td>Constellation Andromeda</td></tr>
<tr><td>Pioneer</td><td>Caterpillar, Nomad*</td></tr>
<tr><td>X1 (+ Velocity, Force)</td><td>Mustang Alpha</td></tr>
<tr><td></td><td>nothing</td></tr>
</tbody></table></body></html>"""


def test_the_loaner_list_is_read_from_rsis_page():
    from bridge.plugins.sources import loaners

    rows = loaners.parse(MATRIX)
    assert [(r["ship"], r["loaners"]) for r in rows] == [
        ("600i Explorer and Executive", ["Cyclone"]), ("Carrack / Carrack Expedition", ["C8 Pisces", "URSA Rover"]),
        ("Carrack w/ C8X / Carrack Expedition w/C8X", ["C8X Pisces Expedition", "URSA Rover"]),
        ("Crucible", ["Constellation Andromeda"]), ("Pioneer", ["Caterpillar", "Nomad"]),
        ("X1 (+ Velocity, Force)", ["Mustang Alpha"])]
    assert {(r["updated"], r["build"]) for r in rows} == {("December 16th, 2026", "4.10.3-live.13165946")}
    assert loaners.parse("<p>no table</p>") == [] and loaners.Loaners.read_file("fleet.loaner", "x.html", "<p/>") is None
    assert loaners.Loaners.read_file("fleet.ship", "x.html", MATRIX) is None


def test_the_loaner_list_is_asked_only_through_the_help_centre(monkeypatch):
    """fetch: the help centre's API first (its body is the article), else the article's page; neither: a
    message that says to save the page."""
    import io
    import urllib.error

    from bridge.plugins.sources import loaners

    asked = []

    def opener(answers):
        def open_(req, timeout):
            asked.append((req.full_url, req.get_header("User-agent")))
            got = answers.pop(0)
            if isinstance(got, Exception):
                raise got
            return io.BytesIO(got.encode())
        return open_

    rows = loaners.fetch(opener([json.dumps({"article": {"body": MATRIX}})]))
    assert len(rows) == 6 and asked[0][0] == loaners.API and "SC-Cockpit-Relay" in asked[0][1]
    asked.clear()
    rows = loaners.fetch(opener([urllib.error.HTTPError(loaners.API, 403, "no", {}, None), MATRIX]))
    assert len(rows) == 6 and [u for u, _ in asked] == [loaners.API, loaners.PAGE]
    with pytest.raises(ValueError, match="Save the page"):
        loaners.fetch(opener([json.dumps({"article": {}}), "<html>cloudflare</html>"]))


def test_a_pledge_finds_its_row_by_any_of_its_names():
    rows = [{"ship": r} for r in ("600i Explorer and Executive", "Carrack / Carrack Expedition",
                                  "Carrack w/ C8X / Carrack Expedition w/C8X", "Dragonfly", "X1 (+ Velocity, Force)",
                                  "Constellation Phoenix", "Constellation Phoenix Emerald")]
    row = lambda *names: (store.loaner_row(rows, list(names)) or {}).get("ship")       # noqa: E731
    assert row("600i Executive") == "600i Explorer and Executive"
    assert row("Carrack Expedition") == "Carrack / Carrack Expedition"
    assert row("Carrack Expedition w/C8X") == "Carrack w/ C8X / Carrack Expedition w/C8X"
    assert row("Dragonfly Star Kitten Edition") == "Dragonfly"                 # the longest it starts with
    assert row("X1 Force") == "X1 (+ Velocity, Force)"
    assert row("Constellation Phoenix Emerald") == "Constellation Phoenix Emerald"   # the same name first
    assert row("My ship", "Constellation Phoenix") == "Constellation Phoenix"        # any of its names
    assert row("Hornet", "") is None


def test_the_fleet_page_shows_the_loaners_of_your_pledges(tmp_path, monkeypatch):
    """The page's button: a source that is on fetches the list (kept in cache/fleet-loaners.json); every pledge
    on it shows its loaners, the loaners they give show once in the group Loaner (not one you own as well),
    count with what the game lists, and a ship you flew that is one of them is asked with a hint."""
    from bridge.plugins.processors.fleet.window import Window
    from bridge.plugins.sources import loaners

    cfg = {"plugins": {"fleet": True, "loaners": True}}
    setup = SimpleNamespace(project=tmp_path, cfg=lambda: cfg, language=lambda: "en")
    st = store.FleetStore(store.fleet_path(tmp_path))
    st.replace("hangarxplor", [{"name": "Pioneer", "code": "CNOU_Pioneer", "kind": "pledged"},
                               {"name": "Crucible", "code": "ANVL_Crucible", "kind": "pledged"},
                               {"name": "Carrack Expedition", "code": "", "kind": "pledged"},
                               {"name": "Carrack w/ C8X", "code": "", "kind": "pledged"}])
    st.add("Nomad", "bought")
    store.SeenStore(store.seen_path(tmp_path)).saw("DRAK_Caterpillar", 1797537600)    # flown, not in your fleet
    w = Window(setup)
    before = w.state()
    assert before["loaners"]["can"] and before["loaners"]["rows"] == 0
    assert not any(s.get("loaners") for s in before["ships"])

    monkeypatch.setattr(loaners, "fetch", lambda: loaners.parse(MATRIX))
    d = w.post("loaners", {})
    assert d["loaned"] == 6 and d["loaners"]["updated"] == "December 16th, 2026"
    lent = {s["name"]: s.get("loaners") for s in d["ships"]}
    assert lent["Pioneer"] == ["Caterpillar", "Nomad"] and lent["Crucible"] == ["Constellation Andromeda"]
    assert lent["Carrack Expedition"] == ["C8 Pisces", "URSA Rover"] and lent["Nomad"] is None   # bought
    given = {r["name"]: r for r in d["loaners"]["ships"]}
    assert given["Nomad"]["owned"] and given["Caterpillar"]["from"] == ["Pioneer"]
    assert given["URSA Rover"]["from"] == ["Carrack Expedition", "Carrack w/ C8X"]   # two pledges, one loaner
    assert d["counted"] == before["counted"] + 5        # Caterpillar, Andromeda, C8, C8X, URSA once; not Nomad
    assert json.loads(store.loaners_path(tmp_path).read_text())["source"] == "loaners"
    assert [(a["name"], a["hint"]) for a in d["ask"]] == [("Caterpillar", "loaner")]

    page = w.post("import", {"kind": "fleet.loaner", "name": "matrix.html", "text": MATRIX.replace("Nomad*", "Cutter")})
    assert next(s for s in page["ships"] if s["name"] == "Pioneer")["loaners"] == ["Caterpillar", "Cutter"]
    with pytest.raises(ValueError, match="empty"):
        w.post("import", {"kind": "fleet.loaner", "name": "x.html", "text": " "})

    cfg["plugins"]["loaners"] = False                               # off: no button, the list stays
    off = w.state()
    assert not off["loaners"]["can"] and off["loaners"]["off"][0]["id"] == "loaners" and off["loaners"]["rows"] == 6
    with pytest.raises(ValueError, match="Plugins"):
        w.post("loaners", {})
