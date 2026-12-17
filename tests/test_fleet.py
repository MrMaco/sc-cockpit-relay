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
                   "201234567 completed. Retrieved 30 entitlements out of 31 vehicules. [Team_CoreGameplay]\n",
                   encoding="utf-8")
    got = []
    gamefiles.GameLog(log, vehicles=lambda when, listed, total: got.append((when, listed, total))).poll()
    assert len(got) == 1 and got[0][1:] == (30, 31) and got[0][0] > 1.7e9         # the number, no account id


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
