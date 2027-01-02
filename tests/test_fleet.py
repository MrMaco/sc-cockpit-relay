"""The plugins fleet and hangarxplor: reading a hangar export, the fleet's files, matching ships to the
game's names, the vehicles you sat in, and the count the game logs."""
import json
from types import SimpleNamespace

import pytest

from bridge import gamefiles, plugins
from bridge.plugins.processors.fleet import Fleet, store
from bridge.plugins.sources import hangarxplor
from bridge.weapons import weapon_pretty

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


def test_the_fleet_exports_for_myfleet_gg_as_a_hangarxplor_file(tmp_path, monkeypatch, caplog):
    """Export for myfleet.gg: exports/fleet-myfleet.json, a HangarXPLOR shiplist (myfleet.gg reads ship_code,
    else name, and ship_name as your name). Pledged always; loaners, bought and earned only when ticked;
    rented and others never; our own HangarXPLOR import reads it back. FL04 in logs/setup.log."""
    import logging

    from bridge.plugins.processors.fleet.window import EXPORT_FILE, Window, export_rows
    from bridge.plugins.sources import loaners

    cfg = {"plugins": {"fleet": True, "loaners": True}}
    setup = SimpleNamespace(project=tmp_path, cfg=lambda: cfg, language=lambda: "en")
    st = store.FleetStore(store.fleet_path(tmp_path))
    st.replace("hangarxplor", [{"name": "Pioneer", "code": "CNOU_Pioneer", "kind": "pledged",
                                "pledge": "Standalone Ship - Pioneer"},
                               {"name": "Syulen", "code": "GAMA_Syulen", "kind": "pledged", "custom": "Night Owl",
                                "pledge": "Package - Syulen Starter"}])
    st.add("Nomad", "bought")
    st.add("Arrow", "earned")
    st.add("Cutter", "rented")
    st.add("Polaris", "others")
    w = Window(setup)
    monkeypatch.setattr(loaners, "fetch", lambda: loaners.parse(MATRIX))
    w.post("loaners", {})                                            # Pioneer gives Caterpillar and Nomad (owned)

    caplog.set_level(logging.INFO, logger="bridge.fleet")
    d = w.post("export", {})
    path = tmp_path / "exports" / EXPORT_FILE
    rows = json.loads(path.read_text(encoding="utf-8"))
    assert d["ships"] == 2 and d["file"] == str(path) and [r["name"] for r in rows] == ["Pioneer", "Syulen"]
    assert rows[1] == {"name": "Syulen", "ship_code": "GAMA_Syulen", "ship_name": "Night Owl", "entity_type": "ship",
                       "pledge_name": "Package - Syulen Starter", "manufacturer_code": "GAMA"}
    line = [r.getMessage() for r in caplog.records if r.getMessage().startswith("FL04")]
    assert line == ["FL04 OK - fleet export for myfleet.gg: 2 ships (pledged 2), in exports/fleet-myfleet.json"]

    d = w.post("export", {"loaner": True, "bought": True, "earned": True})
    rows = json.loads(path.read_text(encoding="utf-8"))
    names = [r["name"] for r in rows]
    assert d["counts"] == {"pledged": 2, "loaner": 1, "bought": 1, "earned": 1}
    assert "Caterpillar" in names and names.count("Nomad") == 1        # the loaner you own is not twice
    assert "Cutter" not in names and "Polaris" not in names            # rented, others: never
    assert all(set(r) >= {"name", "ship_code", "ship_name", "entity_type", "pledge_name"} for r in rows)
    assert next(r for r in rows if r["name"] == "Nomad")["pledge_name"] == ""     # only pledged ones have one
    assert w.post("export", {"loaner": "yes"})["ships"] == 2           # only true ticks a box

    back = hangarxplor.HangarXplor.read_file("fleet.ship", EXPORT_FILE, path.read_text(encoding="utf-8"))
    assert [(s["name"], s["custom"]) for s in back] == [("Pioneer", ""), ("Syulen", "Night Owl")]

    assert export_rows({"ships": [{"kind": "pledged", "name": "", "code": ""}]}, {})[0] == []   # nothing to name
    accents = export_rows({"ships": [{"kind": "pledged", "name": "Hyūn", "code": ""},        # myfleet.gg: Hyun
                                     {"kind": "pledged", "name": "Hyūn", "code": "", "custom": "Lüna"},
                                     {"kind": "pledged", "name": "Golem Teach's", "code": ""}]}, {})[0]
    assert [(r["name"], r["ship_name"]) for r in accents] == [("Hyun", "Hyun"), ("Hyun", "Lüna"),
                                                              ("Golem Teach's", "Golem Teach's")]
    monkeypatch.setattr(Window, "state", lambda self: (_ for _ in ()).throw(OSError("disk full")))
    caplog.clear()
    with pytest.raises(ValueError, match="could not be written"):
        w.post("export", {})
    assert [r.getMessage()[:20] for r in caplog.records if r.getMessage().startswith("FL04")] == ["FL04 FAIL - fleet ex"]


# ---------------------------------------------------------------- a ship's model, its weapons and factory loadout
class FakeCore:
    """Just enough of bridge.datacore.DataCore: records by name or reference, two component structs."""

    struct_index = {"SAttachableComponentParams": 1, "SEntityComponentDefaultLoadoutParams": 2}

    def __init__(self):
        self.records, self.attach, self.loadouts, self.refs = {}, [], [], {}

    def item(self, cls, kind, size, grade, loc="", entries=None, ref=""):
        comps = [{"_ptr": "SAttachableComponentParams", "_inst": len(self.attach)}]
        self.attach.append({"AttachDef": {"Type": kind, "Size": size, "Grade": grade, "Localization": {"Name": loc}}})
        if entries is not None:
            comps.append({"_ptr": "SEntityComponentDefaultLoadoutParams", "_inst": len(self.loadouts)})
            self.loadouts.append({"loadout": {"entries": entries}})
        self.records[cls] = {"_record": f"EntityClassDefinition.{cls}", "Components": comps}
        if ref:
            self.refs[ref] = self.records[cls]

    def vehicle(self, cls, entries):
        self.records[cls] = {"_record": f"EntityClassDefinition.{cls}",
                             "Components": [{"_ptr": "SEntityComponentDefaultLoadoutParams", "_inst": len(self.loadouts)}]}
        self.loadouts.append({"loadout": {"entries": entries}})

    def find_name(self, name, depth=0):
        return self.records.get(name.split(".", 1)[1])

    def find(self, ref, depth=0):
        return self.refs.get(ref.get("_ref") if isinstance(ref, dict) else ref)

    def instance(self, sidx, inst, depth=0):
        return (self.attach if sidx == 1 else self.loadouts)[inst]


def test_the_factory_loadout_is_grouped_with_sizes_and_grades(tmp_path):
    """loadouts.py: a mount is not listed but named with what is on it (its own loadout when the vehicle gives
    none), the same items count up, a name comes from global.ini (else the class), and what has no slot,
    no port or no record is left out."""
    from bridge.plugins.processors.fleet import loadouts

    dc = FakeCore()
    dc.item("Gun_S3", "WeaponGun", 3, 1, "@item_NameGun", ref="g-1")
    dc.item("Gimbal_S3", "WeaponMount", 3, 1, "@item_NameGimbal")
    dc.item("Missile_S2", "Missile", 2, 1, "@item_NameMissile")
    dc.item("Rack_S5", "MissileLauncher", 5, 1, "@item_NameRack",
            entries=[{"itemPortName": "m1", "entityClassName": "Missile_S2"},
                     {"itemPortName": "m2", "entityClassName": "Missile_S2"}])
    dc.item("Power_S2", "PowerPlant", 2, 3, "@item_NamePower")
    dc.item("Head_S2", "SalvageHead", 2, 1, "@item_NameHead")
    dc.item("Arm", "ToolArm", 1, 1, "")
    dc.records["Door"] = {"_record": "EntityClassDefinition.Door", "Components": []}
    gun = {"itemPortName": "hp_gun", "entityClassName": "Gun_S3"}
    arm = {"itemPortName": "hp_arm", "entityClassName": "Arm",
           "loadout": {"entries": [{"itemPortName": "hp_head", "entityClassName": "Head_S2"}]}}
    dc.vehicle("TEST_Ship", [
        {"itemPortName": "hp_left", "entityClassName": "Gimbal_S3", "loadout": {"entries": [gun]}},
        {"itemPortName": "hp_right", "entityClassName": "Gimbal_S3", "loadout": {"entries": [gun]}},
        {"itemPortName": "hp_nose", "entityClassReference": {"_ref": "g-1"}},
        {"itemPortName": "hp_rack", "entityClassName": "Rack_S5"},
        {"itemPortName": "hp_power", "entityClassName": "Power_S2"},
        arm, {**arm, "itemPortName": "hp_arm_2"},
        {"itemPortName": "hp_empty", "entityClassName": ""},
        {"itemPortName": "", "entityClassName": "Gun_S3"},
        {"itemPortName": "hp_gone", "entityClassName": "Missing"},
        {"itemPortName": "hp_door", "entityClassName": "Door"},
    ])
    labels = {"item_namegun": "Test Repeater", "item_namegimbal": "VariPuck S3", "item_namerack": "Test Rack",
              "item_namepower": "Test Power", "item_namehead": "Test Head", "item_namemissile": "<= PLACEHOLDER =>"}
    data = loadouts.extract(dc, labels, ["TEST_Ship", "TEST_Concept"], "4.10")
    assert data["version"] == loadouts.VERSION and data["build"] == "4.10" and list(data["vehicles"]) == ["TEST_Ship"]
    gun = {"name": "Test Repeater", "class": "Gun_S3", "type": "WeaponGun", "size": 3, "grade": 1}
    assert data["vehicles"]["TEST_Ship"] == {
        "weapons": [{**gun, "count": 1}, {**gun, "count": 2, "mount": "VariPuck S3"}],
        "missiles": [{"name": "Missile_S2", "class": "Missile_S2", "type": "Missile", "size": 2, "grade": 1, "count": 2,
                      "mount": "Test Rack"}],
        "components": [{"name": "Test Power", "class": "Power_S2", "type": "PowerPlant", "size": 2, "grade": 3, "count": 1}],
        "utility": [{"name": "Test Head", "class": "Head_S2", "type": "SalvageHead", "size": 2, "grade": 1, "count": 2}]}
    assert loadouts.factory_guns(data["vehicles"]["TEST_Ship"]) == {"gun_s3": 3} and loadouts.factory_guns(None) is None
    path = loadouts.write(data, tmp_path / "sc")
    assert path.name == "loadouts.json" and loadouts.load(path) == data
    path.write_text(json.dumps({**data, "version": 0}))
    assert loadouts.load(path) is None and loadouts.load(tmp_path / "none.json") is None


def test_the_weapons_you_fly_with_are_noted_when_they_change(tmp_path, monkeypatch):
    """fleet-seen.json: the weapons the telemetry names in the vehicle you sit in (classes without their serial),
    counted; written when they change, else once an hour; not in a turret, not for a vehicle not seen."""
    from bridge import config

    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    engine = SimpleNamespace(last={})
    fleet = Fleet(SimpleNamespace(replay=False, demo=False, engine=engine))
    path = tmp_path / "cache" / "fleet-seen.json"
    guns = {"weapons": {"weapons": [{"name": "GATS_BallisticGatling_S3_1005236992817", "is_powered": True},
                                    {"name": "GATS_BallisticGatling_S3_1005236992818"},
                                    {"name": "KLWE_LaserRepeater_S2_1005236992819"}, {"is_powered": True}]}}
    fleet.frame(guns, 0.0)                                                  # no vehicle yet: nothing
    assert not path.exists()
    fleet.values({"sc_ship": "GAMA_Hyun"}, False)
    fleet.frame(guns, 100.0)
    fleet.frame(guns, 109.0)                                                # not yet the same for 10 s
    assert "weapons" not in json.loads(path.read_text())["seen"]["gama_hyun"]
    fleet.frame(guns, 110.0)
    entry = json.loads(path.read_text())["seen"]["gama_hyun"]
    assert entry["weapons"] == [["GATS_BallisticGatling_S3", 2], ["KLWE_LaserRepeater_S2", 1]] and entry["armed"]
    stamp = path.stat().st_mtime_ns
    fleet.frame(guns, 111.0)                                                # the same: not written again
    assert path.stat().st_mtime_ns == stamp
    engine.last["sc_in_turret"] = 1                                         # a turret's guns: not the ship's
    turret = {"weapons": {"weapons": [{"name": "Turret_Gun_S4_1005236992821"}]}}
    fleet.frame(turret, 120.0)
    fleet.frame(turret, 140.0)
    assert json.loads(path.read_text())["seen"]["gama_hyun"]["weapons"] == entry["weapons"]
    engine.last.clear()
    one = {"weapons": {"weapons": [{"name": "GATS_BallisticGatling_S3_1005236992820"}]}}
    fleet.frame(one, 150.0)                                                 # a single odd frame: not noted
    fleet.frame(guns, 150.5)
    fleet.frame(guns, 155.0)
    assert json.loads(path.read_text())["seen"]["gama_hyun"]["weapons"] == entry["weapons"]
    fleet.frame(one, 160.0)
    fleet.frame(one, 170.0)
    assert json.loads(path.read_text())["seen"]["gama_hyun"]["weapons"] == [["GATS_BallisticGatling_S3", 1]]
    seen = store.SeenStore(path)
    assert not seen.armed("DRAK_Cutter", ["X_S1"], 0.0) and not seen.armed("GAMA_Hyun", [""], 0.0)


def test_the_fleet_page_tells_what_is_known_of_a_ship(tmp_path, caplog):
    """window.py: /api/fleet/ship (the game's name, kind and size, last flown, weapons as last seen with their
    names from global.ini, the factory loadout by class in any case; FL02 in setup.log) and /api/fleet/model
    (only while the plugin models is on; your own model file first)."""
    import datetime as dt
    import logging

    from bridge import scgeom
    from bridge.plugins.processors.fleet import loadouts
    from bridge.plugins.processors.fleet.window import Window

    cfg = {"plugins": {"fleet": True, "models": False}}
    setup = SimpleNamespace(project=tmp_path, cfg=lambda: cfg, language=lambda: "en")
    sc = tmp_path / "cache" / "sc"
    sc.mkdir(parents=True)
    (sc / "global.ini").write_text(INI + "item_NameGATS_BallisticGatling_S3=Mantis GT-220 Gatling\n", encoding="utf-8")
    scgeom.write({"version": scgeom.VERSION, "build": "4.10", "p4k_size": 1,
                  "vehicles": {"GAMA_Hyun": {"geometry": "b", "name": "Hyun", "kind": "Spaceship", "box": [12.5, 22, 6]}},
                  "files": {"b": [["objects/b.cga", 0, 1, 1, 0]]}}, sc)
    seen = store.SeenStore(store.seen_path(tmp_path))
    seen.saw("GAMA_Hyun", 1797537600)
    seen.armed("GAMA_Hyun", ["GATS_BallisticGatling_S3", "GATS_BallisticGatling_S3", "KLWE_LaserRepeater_S2"], 1797537600)
    w = Window(setup)
    caplog.set_level(logging.INFO, logger="bridge.fleet")

    def fl02():
        got = [r.getMessage() for r in caplog.records if r.getMessage().startswith("FL02")]
        caplog.clear()
        return got

    seen_at = dt.datetime.fromtimestamp(1797537600).strftime("%Y-%m-%d %H:%M")
    d = w.get("ship", {"ship": "gama_hyun"})
    assert fl02() == [f"FL02 FAIL - model window GAMA_Hyun: no model (plugin Ship models off), no factory loadout "
                      f"(Read the game files), weapons seen {seen_at}"]
    assert d["class"] == "GAMA_Hyun" and d["name"] == "Gatac Hyūn" and d["kind"] == "Spaceship" and d["box"] == [12.5, 22, 6]
    assert d["known"] and d["last"] and d["armed"] and d["model"] is False
    assert d["weapons"] == [{"name": "Mantis GT-220 Gatling", "size": 3, "count": 2},
                            {"name": weapon_pretty("KLWE_LaserRepeater_S2"), "size": 2, "count": 1}]
    assert d["loadout"] is None and d["loadouts"] is False                 # no loadouts.json yet
    fitted = {"weapons": [{"name": "Yeng'tu Repeater", "class": "X_S3", "type": "WeaponGun", "size": 3, "grade": 1, "count": 4}]}
    loadouts.write({"version": 1, "build": "4.9", "made": 0, "vehicles": {"GAMA_Hyun": fitted}}, sc)
    assert w.get("ship", {"ship": "gama_hyun"})["loadouts"] is False         # the old format: read the game files again
    loadouts.write({"version": loadouts.VERSION, "build": "4.10", "made": 0, "vehicles": {"GAMA_Hyun": fitted}}, sc)
    assert w.get("ship", {"ship": "gama_hyun"})["loadout"] == fitted
    assert fl02()[-1] == (f"FL02 FAIL - model window GAMA_Hyun: no model (plugin Ship models off), factory loadout of "
                          f"{dt.datetime.fromtimestamp(0).strftime('%Y-%m-%d %H:%M')}, weapons seen {seen_at}")
    concept = w.get("ship", {"ship": "XYZ_New_Ship"})
    assert fl02() == ["FL02 FAIL - model window XYZ_New_Ship: no model (plugin Ship models off), the game files have "
                      "no factory loadout for it, weapons not seen yet"]
    assert not concept["known"] and concept["weapons"] == [] and concept["loadout"] is None and concept["last"] == ""
    with pytest.raises(ValueError):
        w.get("ship", {})

    with pytest.raises(LookupError):                                        # models off: no model
        w.get("model", {"ship": "GAMA_Hyun"})
    cfg["plugins"]["models"] = True
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "GAMA_Hyun.obj").write_bytes(
        b"v 0 0 0\nv 4 0 0\nv 4 2 0\nv 0 2 0\nv 0 0 1\nv 4 0 1\nv 4 2 1\nv 0 2 1\n"
        b"f 1 2 3 4\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8\n")
    m = w.get("model", {"ship": "GAMA_Hyun"})
    assert m["file"] == "GAMA_Hyun.obj" and len(m["edges"]) == 72 and w.get("ship", {"ship": "gama_hyun"})["model"]
    assert len(m["faces"]) == 12 * 9                                         # filled like on the panel
    assert fl02() == [f"FL02 OK - model window GAMA_Hyun: own model file (filled: 12 triangles for the hull, 0 for "
                      f"its parts), factory loadout of "
                      f"{dt.datetime.fromtimestamp(0).strftime('%Y-%m-%d %H:%M')}, weapons seen {seen_at}"]
    with pytest.raises(LookupError):                                        # no own file, no Data.p4k
        w.get("model", {"ship": "DRAK_Cutter"})


def test_fl01_says_when_your_guns_are_not_the_factorys(tmp_path, monkeypatch, caplog):
    """FL01 in bridge.log: the guns noted against the factory's (loadouts.json), the first time in a run and when
    they change; nothing for the factory fit (fewer, as a turret's guns are not named, still is); FAIL once per
    vehicle and run when there is nothing to compare with."""
    import logging

    from bridge import config
    from bridge.plugins.processors.fleet import loadouts

    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    caplog.set_level(logging.INFO, logger="bridge.fleet")
    host = SimpleNamespace(replay=False, demo=False, engine=SimpleNamespace(last={}), cfg={"channel": "LIVE"})

    def fly(fleet, ship, guns, start):
        fleet.values({"sc_ship": ship}, False)
        frame = {"weapons": {"weapons": [{"name": f"{g}_{1005236992800 + i}"} for i, g in enumerate(guns)]}}
        fleet.frame(frame, start)
        fleet.frame(frame, start + 10)

    def lines():
        got = [r.getMessage() for r in caplog.records if r.getMessage().startswith("FL01")]
        caplog.clear()
        return got

    fleet = Fleet(host)
    fly(fleet, "GAMA_Hyun", ["TOAG_LaserRepeater_S3"] * 4, 0)
    fly(fleet, "GAMA_Hyun", ["TOAG_LaserRepeater_S3"] * 3, 20)                   # changed: no second FAIL
    assert lines() == ["FL01 FAIL - weapons noted for GAMA_Hyun: no factory loadout to compare with (Read the game files)"]

    gun = {"type": "WeaponGun", "size": 3, "grade": 1}
    loadouts.write({"version": loadouts.VERSION, "build": "4.10", "made": 0, "vehicles": {"GAMA_Hyun": {"weapons": [
        {"name": "Yeng'tu Repeater", "class": "VNCL_LaserRepeater_S3", "count": 4, **gun},
        {"name": "Turret gun", "class": "Turret_Gun_S3", "count": 2, **gun},
        {"name": "Decoy", "class": "CML_Chaff", "type": "WeaponDefensive", "size": 1, "grade": 1, "count": 1}]}}},
        tmp_path / "cache" / "sc")
    fleet = Fleet(host)                                                          # a new run
    fly(fleet, "GAMA_Hyun", ["VNCL_LaserRepeater_S3"] * 4, 0)                    # the factory fit: nothing
    fly(fleet, "GAMA_Hyun", ["VNCL_LaserRepeater_S3"] * 2, 20)                   # fewer: still the factory's
    assert lines() == []
    fly(fleet, "GAMA_Hyun", ["VNCL_LaserRepeater_S3"] * 2 + ["TOAG_LaserRepeater_S3"] * 2, 40)
    fleet.frame({"weapons": {"weapons": [{"name": "TOAG_LaserRepeater_S3_1005236992899"}]}}, 51)   # one odd frame
    assert lines() == ["FL01 OK - weapons not the factory fit: GAMA_Hyun, 4 seen, 2 not from the factory"]
    fly(fleet, "GAMA_Hyun", ["VNCL_LaserRepeater_S3"] * 5, 60)                   # one more than the factory's
    assert lines() == ["FL01 OK - weapons not the factory fit: GAMA_Hyun, 5 seen, 1 not from the factory"]
    fly(fleet, "DRAK_Cutter", ["KLWE_LaserRepeater_S2"] * 2, 80)
    fly(fleet, "DRAK_Cutter", ["KLWE_LaserRepeater_S2"], 100)
    assert lines() == ["FL01 FAIL - weapons noted for DRAK_Cutter: the game files have no factory loadout for it"]
    assert loadouts.not_factory([["A", 2], ["B", 1]], {"a": 1, "c": 4}) == 2


# ---------------------------------------------------------------- the parts in your own ship (parts.json, power-fit.json)
def power_of(n, least=0.0, made=False):
    amount = {"resource": "Power", "resourceAmountPerSecond": {"units": n}}
    delta = {"generation": amount} if made else {"consumption": amount, "minimumConsumptionFraction": least}
    return {"states": [{"name": "Online", "deltas": [delta]}]}


class PartsCore:
    """Records with attach, ports, power and a loadout: the Hyun-like ship has its ports' sizes in the database,
    the other ship has its components on a module and no sizes."""

    struct_index = {"SAttachableComponentParams": 1, "SEntityComponentDefaultLoadoutParams": 2,
                    "SItemPortContainerComponentParams": 3, "ItemResourceComponentParams": 4}

    def __init__(self):
        self.names, self.recs, self.data = [], [], {1: [], 2: [], 3: [], 4: []}

    def _add(self, sidx, value):
        self.data[sidx].append(value)
        return {"_ptr": next(k for k, v in self.struct_index.items() if v == sidx), "_inst": len(self.data[sidx]) - 1}

    def add(self, cls, kind=None, size=None, grade=1, loc="", power=None, ports=None, entries=None, pools=None):
        comps = []
        if kind:
            comps.append(self._add(1, {"AttachDef": {"Type": kind, "Size": size, "Grade": grade,
                                                     "Localization": {"Name": loc}}}))
        if ports is not None or pools is not None:
            comps.append(self._add(3, {"Ports": [{"Name": n, "Types": [{"Type": t}], "MinSize": a, "MaxSize": b}
                                                 for n, t, a, b in ports or []],
                                       "resourceNetworkPowerPools": {"itemPools": pools or []}}))
        if power is not None:
            comps.append(self._add(4, power))
        if entries is not None:
            comps.append(self._add(2, {"loadout": {"entries": [{"itemPortName": p, "entityClassName": c}
                                                               for p, c in entries]}}))
        self.names.append(cls)
        self.recs.append({"_record": f"EntityClassDefinition.{cls}", "Components": comps})

    def records_of(self, struct):
        return list(range(len(self.recs))) if struct == "EntityClassDefinition" else []

    def record_name(self, i):
        return self.recs[i]["_record"]

    def record(self, i, depth=0):
        return self.recs[i]

    def find_name(self, name, depth=0):
        cls = name.split(".", 1)[1]
        return self.recs[self.names.index(cls)] if cls in self.names else None

    def find(self, ref, depth=0):
        return None

    def instance(self, sidx, inst, depth=0):
        return self.data[sidx][inst]


def parts_core():
    dc = PartsCore()
    dc.add("POWR_JUST_S02_Diligence_SCItem", "PowerPlant", 2, 3, "@item_NameDiligence", power_of(19, made=True))
    dc.add("POWR_S02_IASI_NameA_SCItem", "PowerPlant", 2, 1, "@item_NameHelios", power_of(21, made=True))
    dc.add("POWR_S01_Small", "PowerPlant", 1, 1, "@item_NameSmall", power_of(12, made=True))
    dc.add("POWR_S02_Template", "PowerPlant", 2, 1, "", power_of(19, made=True))
    dc.add("SHLD_BASL_S02_Aspis_SCItem", "Shield", 2, 1, "@item_NameAspis", power_of(4, 0.75))
    dc.add("COOL_S02", "Cooler", 2, 1, "@item_NameCool", power_of(4, 0.75))
    dc.add("RADR_S02", "Radar", 2, 1, "@item_NameRadar", power_of(6, 1 / 6))
    dc.add("Gun_S3", "WeaponGun", 3, 1, "@item_NameGun", power_of(0.65))
    dc.add("GAMA_Hyun", ports=[("hardpoint_power_plant", "PowerPlant", 2, 2), ("hardpoint_shield_generator_01", "Shield", 2, 2),
                               ("hardpoint_shield_generator_02", "Shield", 2, 2), ("hardpoint_cooler_01", "Cooler", 2, 2),
                               ("hardpoint_radar", "Radar", 2, 2)],
           pools=[{"itemType": "Shield", "maxItemCount": 2}],
           entries=[("hardpoint_power_plant", "POWR_JUST_S02_Diligence_SCItem"),
                    ("hardpoint_shield_generator_01", "SHLD_BASL_S02_Aspis_SCItem"),
                    ("hardpoint_shield_generator_02", "SHLD_BASL_S02_Aspis_SCItem"),
                    ("hardpoint_cooler_01", "COOL_S02"), ("hardpoint_radar", "RADR_S02"), ("hardpoint_gun", "Gun_S3")])
    dc.add("Module_Power", "Module", 2, entries=[("hp_plant", "POWR_S01_Small")])
    dc.add("TEST_Moduled", entries=[("hp_module", "Module_Power"), ("hp_shield", "SHLD_BASL_S02_Aspis_SCItem")])
    return dc


LABELS = {"item_namediligence": "Diligence", "item_namehelios": "Helios IP-20", "item_namesmall": "Small Plant",
          "item_nameaspis": "Aspis", "item_namecool": "CoolCore", "item_nameradar": "Chernykh"}


def test_a_ships_slots_and_what_fits_them(tmp_path):
    """parts.py: the slots of the factory loadout (also on a module, with the port's path), their sizes from the
    port (sizes 'game') or from the factory part ('factory'), the components that fit (templates left out), and
    the power with your choice: a power plant's segments, an empty slot, the MFD's total."""
    from bridge.plugins.processors.fleet import parts

    data = parts.extract(parts_core(), LABELS, ["GAMA_Hyun", "TEST_Moduled", "TEST_None"], "4.5")
    assert data["version"] == parts.VERSION and "POWR_S02_Template" not in data["parts"]
    assert data["parts"]["POWR_S02_IASI_NameA_SCItem"] == {"name": "Helios IP-20", "type": "PowerPlant", "size": 2,
                                                           "grade": 1, "made": 21.0, "used": 0.0, "least": 0.0}
    hyun = data["vehicles"]["GAMA_Hyun"]
    assert hyun["shield_pool"] == 2 and [s["port"] for s in hyun["slots"]] == [
        "hardpoint_power_plant", "hardpoint_shield_generator_01", "hardpoint_shield_generator_02", "hardpoint_cooler_01",
        "hardpoint_radar"]
    assert hyun["slots"][0] == {"port": "hardpoint_power_plant", "type": "PowerPlant", "min": 2, "max": 2,
                                "factory": "POWR_JUST_S02_Diligence_SCItem", "sizes": "game"}
    moduled = data["vehicles"]["TEST_Moduled"]["slots"]
    assert moduled[0] == {"port": "hp_module/hp_plant", "type": "PowerPlant", "min": 1, "max": 1,
                          "factory": "POWR_S01_Small", "sizes": "factory"} and "TEST_None" not in data["vehicles"]
    cat = data["parts"]
    assert parts.options(hyun["slots"][0], cat) == ["POWR_JUST_S02_Diligence_SCItem", "POWR_S02_IASI_NameA_SCItem"]
    assert parts.fit_numbers(hyun, cat, {}) == {"total": 19, "shields": [6, 8], "coolers": [3, 4], "radar": [1, 6]}
    mine = {"hardpoint_power_plant": "POWR_S02_IASI_NameA_SCItem", "hardpoint_shield_generator_02": ""}
    assert parts.fit_numbers(hyun, cat, mine) == {"total": 21, "shields": [3, 4], "coolers": [3, 4], "radar": [1, 6]}
    assert parts.fit_numbers(hyun, cat, {**mine, "hardpoint_radar": ""}, total=23)["radar"] == [0, 0]
    assert parts.fit_numbers(hyun, cat, {}, total=23)["total"] == 23
    one = {**hyun, "shield_pool": 1}                                     # the pool powers one generator
    assert parts.fit_numbers(one, cat, {})["shields"] == [3, 4]
    path = parts.write(data, tmp_path / "sc")
    assert path.name == "parts.json" and parts.load(path) == data
    path.write_text(json.dumps({**data, "version": 0}))
    assert parts.load(path) is None


def test_the_model_window_saves_your_parts(tmp_path, caplog):
    """window.py: the ship's slots with what fits and what is chosen; Save checks every choice, keeps the old
    file in backups/power-fit/ and writes cache/power-fit.json, which the bridge reads (shippower); FL03 in
    setup.log, also when it is not saved."""
    import logging

    from bridge import shippower
    from bridge.plugins.processors.fleet import parts
    from bridge.plugins.processors.fleet.window import Window

    cfg = {"plugins": {"fleet": True, "models": False}}
    setup = SimpleNamespace(project=tmp_path, cfg=lambda: cfg, language=lambda: "en")
    w = Window(setup)
    assert w.fit_of("GAMA_Hyun") == {"parts": None, "parts_file": False}
    parts.write(parts.extract(parts_core(), LABELS, ["GAMA_Hyun"], "4.5"), tmp_path / "cache" / "sc")
    assert w.fit_of("XYZ") == {"parts": None, "parts_file": True}
    got = w.fit_of("gama_hyun")["parts"]
    assert got["class"] == "GAMA_Hyun" and got["fit"] is None and got["factory"]["total"] == 19
    plant = got["slots"][0]
    assert plant["chosen"] == "POWR_JUST_S02_Diligence_SCItem" and [o["class"] for o in plant["options"]] == [
        "POWR_JUST_S02_Diligence_SCItem", "POWR_S02_IASI_NameA_SCItem"]
    assert plant["options"][1] == {"class": "POWR_S02_IASI_NameA_SCItem", "name": "Helios IP-20", "size": 2,
                                   "grade": 1, "made": 21.0, "used": 0.0, "least": 0.0}
    caplog.set_level(logging.INFO, logger="bridge.fleet")

    def fl03():
        out = [r.getMessage() for r in caplog.records if r.getMessage().startswith("FL03")]
        caplog.clear()
        return out

    choice = {"hardpoint_power_plant": "POWR_S02_IASI_NameA_SCItem", "hardpoint_shield_generator_02": ""}
    r = w.post("fit", {"ship": "GAMA_Hyun", "parts": choice, "total": None})
    assert fl03() == ["FL03 OK - fit saved: GAMA_Hyun total 21 (Helios IP-20), shields 3/4, coolers 3/4, radar 1/6; "
                      "2 of 5 slots not the factory part"]
    assert r["saved"]["total"] == 21 and r["parts"]["fit"]["total"] == 21
    assert [s["port"] for s in r["parts"]["slots"]] == ["hardpoint_power_plant", "hardpoint_shield_generator_01",
                                                         "hardpoint_shield_generator_02", "hardpoint_cooler_01",
                                                         "hardpoint_radar"]          # by kind: the power plant first
    assert r["parts"]["slots"][2]["chosen"] == "" and r["parts"]["slots"][0]["chosen"] == "POWR_S02_IASI_NameA_SCItem"
    assert r["parts"]["fit"]["shields"] == [3, 4] and "parts" not in r["parts"]["fit"]
    fit = shippower.read_fit(tmp_path / shippower.FIT_FILE)
    assert fit["ships"]["GAMA_Hyun"]["shields"] == [3, 4] and fit["ships"]["GAMA_Hyun"]["mfd_total"] is None
    assert not (tmp_path / "backups" / "power-fit").exists()                 # nothing to keep the first time
    w.post("fit", {"ship": "GAMA_Hyun", "parts": choice, "total": "22"})
    assert fl03()[0].startswith("FL03 OK - fit saved: GAMA_Hyun total 22 (your MFD) (Helios IP-20)")
    assert len(list((tmp_path / "backups" / "power-fit").glob("power-fit-*.json"))) == 1
    power = shippower.ShipPower(tmp_path / "none.json", fit=tmp_path / shippower.FIT_FILE)
    assert power.fit("GAMA_Hyun")["total"] == 22
    for bad, why in (({"ship": "GAMA_Hyun", "parts": {"hardpoint_power_plant": "POWR_S01_Small"}}, "does not fit"),
                     ({"ship": "GAMA_Hyun", "parts": {}, "total": "-3"}, "whole number"),
                     ({"ship": "XYZ", "parts": {}}, "Read the game files")):
        with pytest.raises(ValueError, match=why):
            w.post("fit", bad)
        assert fl03()[0].startswith(f"FL03 FAIL - fit not saved for {bad['ship']}: ")
    assert shippower.read_fit(tmp_path / shippower.FIT_FILE)["ships"]["GAMA_Hyun"]["total"] == 22   # unchanged
