"""The game's places for the inventory page (plugin stock, places.py): system -> station, planet or moon -> place,
from the StarMapObject records of the game database, made when the game files are read (ST07)."""
from __future__ import annotations

import json
from pathlib import Path

from bridge import plugins
from bridge.plugins import GameData
from bridge.plugins.processors.stock import Stock, places

NO = "00000000000000000000000000000000"


def obj(name, icon, parent=None, label=None, hidden=False):
    return {"_type": "StarMapObject", "_record": f"StarMapObject.{name}", "name": f"@{label or name}",
            "navIcon": icon, "parent": {"_ref": parent or NO}, "hideInStarmap": hidden}


class FakeDC:
    """Stands in for bridge/datacore.py DataCore: StarMapObject records, found by id (here: their own name)."""

    def __init__(self, records):
        self.recs = {r["_record"].split(".", 1)[1]: r for r in records}
        self.order = list(self.recs)

    def records_of(self, struct):
        return list(range(len(self.order))) if struct == "StarMapObject" else []

    def record(self, i, depth=1):
        return dict(self.recs[self.order[i]])

    def find(self, ref, depth=4):
        rid = ref.get("_ref") if isinstance(ref, dict) else ref
        return dict(self.recs[rid]) if rid in self.recs else None


LABELS = {"stantonstar": "Stanton", "stanton2": "Crusader", "stanton2b": "Daymar", "nyxstar": "Nyx",
          "delamar": "Delamar", "nyx_levski": "Levski", "rr_cru_leo": "Seraphim Station", "rr_cru_l1":
          "CRU-L1 Ambitious Dream Station", "stanton2b_kudre": "Kudre Ore", "stanton2_orison": "Orison",
          "stanton2b_garden": "The Garden", "copy": "Seraphim Station", "refinery": "WIP Refinery_0001",
          "brio": "Brio's Breaker Yard", "comm": "Comm Array ST2-47", "lpoint": "CRU L1", "jericho": "INS Jericho"}

RECORDS = [
    obj("StantonStar", "Star"), obj("NyxStar", "Star"),
    obj("Stanton2", "Planet", "StantonStar"), obj("Stanton2b", "Moon", "Stanton2"),
    obj("Delamar", "Moon", "NyxStar"),
    obj("RR_CRU_LEO", "Station", "Stanton2"), obj("RR_CRU_L1", "Station", "StantonStar"),
    obj("Copy", "Station", "Stanton2", hidden=True),                    # hidden on the star map
    obj("Refinery", "Station", "StantonStar"),                          # WIP
    obj("Nameless", "Outpost", "Stanton2b", label="NoSuchKey"),          # no name in global.ini
    obj("Stanton2_Orison", "LandingZone", "Stanton2"),
    obj("Stanton2b_Kudre", "Outpost", "Stanton2b"), obj("Stanton2b_Garden", "Outpost", "Stanton2b"),
    obj("Brio", "Default", "Stanton2b"),
    obj("Nyx_Levski", "LandingZone", "NyxStar"),                         # its parent is a star: left out
    obj("LPoint", "Default", "StantonStar"), obj("Comm", "Default", "LPoint"),   # the comm array: another object's
    obj("Hidden_L1", "Default", "StantonStar", hidden=True),
    obj("S4_Jericho", "Station", "Hidden_L1", label="jericho"),          # its parent is left out: still Stanton's
]


def test_the_tree_of_places_from_the_star_map():
    data = places.extract(FakeDC(RECORDS), LABELS, "4.5")
    assert data["version"] == 1 and data["build"] == "4.5"
    assert [s["name"] for s in data["systems"]] == ["Nyx", "Stanton"]
    stanton = data["systems"][1]
    assert [(b["name"], b["kind"], b.get("of")) for b in stanton["bodies"]] == [
        ("Crusader", "planet", None), ("Daymar", "moon", "Crusader"),
        ("CRU-L1 Ambitious Dream Station", "station", None), ("INS Jericho", "station", None),
        ("Seraphim Station", "station", None)]
    assert [(p["name"], p["kind"]) for p in stanton["places"]] == [("CRU L1", "place")]   # directly under the star
    daymar = stanton["bodies"][1]
    assert [(p["name"], p["kind"]) for p in daymar["places"]] == [
        ("Kudre Ore", "outpost"), ("The Garden", "outpost"), ("Brio's Breaker Yard", "place")]
    assert [(p["name"], p["kind"]) for p in stanton["bodies"][0]["places"]] == [("Orison", "city")]
    nyx = data["systems"][0]
    assert [(b["name"], b.get("of"), b["places"]) for b in nyx["bodies"]] == [("Delamar", None, [])]
    assert [(p["name"], p["kind"]) for p in nyx["places"]] == [("Levski", "city")]          # its parent is Nyx
    assert data["left_out"] == {"hidden": 2, "no_name": 1, "wip": 1, "under_another_object": 1}   # the comm array
    assert places.summary(data) == ("2 systems, 6 stations, planets and moons, 4 places on them and 2 places "
                                    "directly under a system; left out: 2 hidden, 1 without a name, 1 WIP, 1 places "
                                    "under another object")


def test_read_the_game_files_writes_places_json_and_an_st07_line(tmp_path, monkeypatch):
    """Stock.game_data (python -m bridge.scdata, Read the game files): places.json in the channel's folder, a line
    with ST07 (the setup window copies lines with a code to setup.log), your home folder as ~; a FAIL line, never
    an error."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    out = tmp_path / "cache" / "sc-PTU"
    game = GameData(dc=FakeDC(RECORDS), labels=LABELS, read=lambda p: None, out_dir=out, build="4.5")
    (line,) = Stock.game_data(game)
    assert line.startswith("ST07 OK - places from the game files (PTU): 2 systems, 6 stations, planets and moons, "
                           "4 places on them and 2 places directly under a system; left out: ")
    assert line.endswith("→ ~/cache/sc-PTU/places.json") and str(tmp_path) not in line
    data = places.load(out / "places.json")
    assert data and [s["name"] for s in data["systems"]] == ["Nyx", "Stanton"]
    assert json.loads((out / "places.json").read_text())["version"] == places.VERSION
    empty = GameData(dc=FakeDC([obj("Stanton2", "Planet")]), labels=LABELS, read=lambda p: None,
                     out_dir=tmp_path / "cache" / "sc", build="")
    assert Stock.game_data(empty) == [("ST07 FAIL - places from the game files (LIVE): no star systems in the "
                                       "game database")]

    class Broken(FakeDC):
        def record(self, i, depth=1):
            raise ValueError("a broken record")

    broken = GameData(dc=Broken(RECORDS), labels=LABELS, read=lambda p: None, out_dir=tmp_path / "x", build="")
    assert Stock.game_data(broken) == ["ST07 FAIL - places from the game files (LIVE): ValueError: a broken record"]
    assert not (tmp_path / "x" / "places.json").exists()


def test_stock_reads_the_game_files_when_it_is_on():
    from bridge.scdata import plugin_parts

    on = plugin_parts({"plugins": {}})
    assert Stock in on or any(getattr(c, "name", "") == "stock" for c in on)
    assert plugins.known()["stock"].game_data.__func__ is not plugins.Plugin.game_data.__func__


def test_the_channel_of_a_cache_folder():
    assert places.channel_of(Path("cache/sc")) == "LIVE"
    assert places.channel_of(Path("/x/cache/sc-PTU")) == "PTU"


def test_a_typed_place_is_found_when_one_station_or_place_has_that_name():
    f = places.Finder(places.extract(FakeDC(RECORDS), LABELS))
    assert f.find("levski") == ("Nyx_Levski", "") and f.path("Nyx_Levski") == "Nyx \u203a Levski"   # of the star
    assert f.find("  Seraphim   station ") == ("RR_CRU_LEO", "")                     # a station, typed loosely
    assert f.path("RR_CRU_LEO") == "Stanton \u203a Seraphim Station"
    assert f.find("Kudre Ore")[0] == "Stanton2b_Kudre" and f.path("Stanton2b_Kudre") == "Stanton \u203a Daymar \u203a Kudre Ore"
    assert f.find("INS Jericho") == ("S4_Jericho", "")
    for area in ("Daymar", "crusader", "Stanton", "Nyx", "Delamar"):              # a planet, moon or system only
        assert f.find(area) == ("", "area"), area
    assert f.find("home") == ("", "unknown") and f.find("Comm Array ST2-47") == ("", "unknown")   # left out
    assert f.find("") == ("", "none") and f.find(None) == ("", "none")
    assert f.by_id["Nyx_Levski"]["name"] == "Levski" and f.by_id["Stanton2_Orison"]["kind"] == "city"


def test_a_name_that_is_there_twice_is_not_a_place_but_its_id_is():
    two = {"systems": [{"id": "NyxStar", "name": "Nyx", "places": [], "bodies": [
               {"id": "PG_Nyx", "name": "Pyro Gateway", "kind": "station", "places": []}]},
           {"id": "StantonStar", "name": "Stanton", "places": [], "bodies": [
               {"id": "PG_Stanton", "name": "Pyro Gateway", "kind": "station", "places": [
                   {"id": "PG_Shop", "name": "Platinum Bay", "kind": "place"}]}]}]}
    f = places.Finder(two)
    assert f.find("Pyro Gateway") == ("", "twice")
    assert f.of({"place": "PG_Stanton", "where": "Pyro Gateway"}) == ("PG_Stanton", "")   # its own id decides
    assert f.of({"place": "gone", "where": "Pyro Gateway"}) == ("", "twice")             # an id no longer there
    assert f.of({"place": "gone", "where": "platinum bay"}) == ("PG_Shop", "")           # found again by name
    assert f.path("PG_Shop") == "Stanton \u203a Pyro Gateway \u203a Platinum Bay" and f.path("gone") == ""
    assert places.Finder({}).find("Levski") == ("", "unknown")
