"""Scan signatures: the DataCore reader, the extraction from it, and what a number means."""
import struct

import pytest

from bridge import signatures as sg
from bridge.datacore import (T_CLASS, T_I32, T_REF, T_STR, T_STRONG, DataCore, DataCoreError)


# ---------------------------------------------------------------- a small DataCore file
def build_dcb() -> bytes:
    """Two structs, one record, version 8 layout: a text, an int, a class array, a strong pointer,
    a reference, an inline class and an int array."""
    names = b""
    texts = b""

    def name(s: str) -> int:
        nonlocal names
        off = len(names)
        names += s.encode() + b"\0"
        return off

    def text(s: str) -> int:
        nonlocal texts
        off = len(texts)
        texts += s.encode() + b"\0"
        return off

    props = [  # name, struct index, data type, conversion
        (name("value"), 0, T_I32, 0),                                    # Child
        (name("name"), 0, T_STR, 0), (name("count"), 0, T_I32, 0),       # Root
        (name("items"), 0, T_CLASS, 3), (name("ptr"), 0, T_STRONG, 0), (name("ref"), 0, T_REF, 0),
        (name("inline"), 0, T_CLASS, 0), (name("nums"), 0, T_I32, 2),
    ]
    structs = [(name("Child"), -1, 1, 0, 0), (name("Root"), -1, 7, 1, 0)]
    guid = bytes(range(16))
    rec_name, rec_file = name("Root.example"), text("libs/root/example.xml")
    word = text("hello")
    i32_values = [1, 2, 3]
    child_block = struct.pack("<3i", 7, 8, 9)
    root = (struct.pack("<ii", word, 42) + struct.pack("<ii", 2, 0) + struct.pack("<ii", 0, 2)
            + struct.pack("<i16s", 0, guid) + struct.pack("<i", 5) + struct.pack("<ii", 3, 0))
    counts = {"bool": 0, "i8": 0, "i16": 0, "i32": len(i32_values), "i64": 0, "u8": 0, "u16": 0, "u32": 0,
              "u64": 0, "f32": 0, "f64": 0, "guid": 0, "str": 0, "loc": 0, "enum": 0, "strong": 0, "weak": 0,
              "ref": 0, "enumopt": 0}
    order = ("bool", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "f32", "f64", "guid", "str", "loc",
             "enum", "strong", "weak", "ref", "enumopt")
    head = struct.pack("<9i", 0, 8, 0, 0, len(structs), len(props), 0, 2, 1)
    head += struct.pack("<19i", *(counts[k] for k in order)) + struct.pack("<II", len(texts), len(names))
    body = b"".join(struct.pack("<iiHHI", *s) for s in structs)
    body += b"".join(struct.pack("<iHHHH", n, sidx, t, conv, 0) for n, sidx, t, conv in props)
    body += struct.pack("<Ii", 3, 0) + struct.pack("<Ii", 1, 1)                  # data mappings
    body += struct.pack("<iiii16sHH", rec_name, rec_file, -1, 1, guid, 0, len(root))
    body += struct.pack("<3i", *i32_values)                                      # the int32 values
    return head + body + texts + names + child_block + root


def test_datacore_reads_a_record():
    dc = DataCore(build_dcb())
    assert dc.version == 8 and dc.struct_index == {"Child": 0, "Root": 1}
    r = dc.record(0)
    assert r["_record"] == "Root.example" and r["_file"] == "libs/root/example.xml"
    assert r["name"] == "hello" and r["count"] == 42 and r["nums"] == [1, 2, 3]
    assert [c["value"] for c in r["items"]] == [7, 8]
    assert r["ptr"]["value"] == 9 and r["inline"]["value"] == 5
    assert dc.find(r["ref"])["_record"] == "Root.example"
    assert dc.find({"_ref": "0" * 32}) is None and dc.find_name("Root.example")["count"] == 42
    assert dc.records_of("Root") == [0] and dc.records_of("Nothing") == []


def test_datacore_refuses_what_it_does_not_know():
    data = build_dcb()
    with pytest.raises(DataCoreError, match="does not add up"):
        DataCore(data + b"\0\0\0\0")
    with pytest.raises(DataCoreError, match="version 9"):
        DataCore(data[:4] + struct.pack("<i", 9) + data[8:])


# ---------------------------------------------------------------- extraction (a stand-in for the DataCore)
class FakeCore:
    """records_of / record / find as DataCore gives them, for two places and four kinds of rock."""

    def __init__(self):
        sig = lambda rs: {"_type": "SSCSignatureSystemParams", "radarProperties": {
            "baseSignatureParams": {"signatures": [0, 0, 0, 0, rs, 0, 0, 0]}}}
        mine = lambda dep: {"_type": "MineableParams", "composition": {"_ref": "comp-" + dep}}
        self.refs = {
            "ent-iron-s": {"_record": "EntityClassDefinition.MineableRock_SurfaceCommon_Iron",
                           "Components": [sig(4270), mine("iron")]},
            "ent-iron-a": {"_record": "EntityClassDefinition.MineableRock_AsteroidCommon_Iron",
                           "Components": [sig(4270), mine("iron")]},
            "ent-quant": {"_record": "EntityClassDefinition.MineableRock_SurfaceLegendary_Quantainium",
                          "Components": [sig(3170), mine("quant")]},
            "ent-bera": {"_record": "EntityClassDefinition.MineableRock_GroundVehicle_Beradom",
                         "Components": [sig(4000), mine("bera")]},
            "ent-panel": {"_record": "EntityClassDefinition.SalvageableRepairable_ShipDebris_M_Jav_Panel_a",
                          "Components": [sig(2000)]},
            "ent-quiet": {"_record": "EntityClassDefinition.Harvestable_CompBoard", "Components": []},
            "comp-iron": {"depositName": "@items_commodities_iron_ore"},
            "comp-quant": {"depositName": "@items_commodities_quantainium_raw"},
            "comp-bera": {"depositName": "@items_commodities_beradom"},
            "cl-common": {"clusterParamsArray": [{"minSize": 4, "maxSize": 6, "relativeProbability": 1.0}]},
            "cl-rare": {"clusterParamsArray": [{"minSize": 1, "maxSize": 2, "relativeProbability": 1.0}]},
        }
        for k in list(self.refs):
            if k.startswith("ent-"):
                self.refs["preset-" + k[4:]] = {"entityClass": {"_ref": k}}
        el = lambda preset, p, cl="cl-common": {"harvestable": {"_ref": "preset-" + preset}, "relativeProbability": p,
                                                "clustering": {"_ref": cl}, "harvestableEntityClass": {"_ref": ""}}
        self.places = [
            {"_record": "HarvestableProviderPreset.HPP_Stanton2b", "harvestableGroups": [
                {"groupName": "SpaceShip_Mineables", "groupProbability": 6, "harvestables": [
                    el("iron-s", 30), el("quant", 10, "cl-rare")]},
                {"groupName": "GroundVehicle_Mineables", "groupProbability": 12.5, "harvestables": [el("bera", 1)]},
                {"groupName": "Harvestables", "groupProbability": 35, "harvestables": [el("quiet", 1)]},
                {"groupName": "SomethingElse", "groupProbability": 1, "harvestables": [el("iron-s", 1)]}]},
            {"_record": "HarvestableProviderPreset.HPP_AaronHalo", "harvestableGroups": [
                {"groupName": "SpaceShip_Mineables", "groupProbability": 30, "harvestables": [el("iron-a", 1)]},
                {"groupName": "Salvage_BrokenShips_Normal", "groupProbability": 2, "harvestables": [el("panel", 1)]}]},
        ]

    def records_of(self, name):
        return list(range(len(self.places))) if name == "HarvestableProviderPreset" else []

    def record(self, i, depth=4):
        return self.places[i]

    def find(self, ref, depth=4):
        return self.refs.get((ref or {}).get("_ref"))


NAMES = {"items_commodities_iron_ore": "Iron (Ore)", "items_commodities_quantainium_raw": "Quantainium (Raw)",
         "items_commodities_beradom": "Beradom", "stanton2b": "Daymar", "aaronhalo": "Aaron Halo"}


@pytest.fixture(scope="module")
def data():
    return sg.extract(FakeCore(), NAMES, build="LIVE, build 1")


def test_extract_deposits_and_places(data):
    dep = data["deposits"]
    assert dep["MineableRock_SurfaceCommon_Iron"] == {"name": "Iron (Ore)", "kind": "ship", "rs": 4270,
                                                      "rarity": "Common", "where": "surface"}
    assert dep["MineableRock_AsteroidCommon_Iron"]["where"] == "asteroid"
    assert dep["MineableRock_GroundVehicle_Beradom"]["kind"] == "roc"
    assert dep["SalvageableRepairable_ShipDebris_M_Jav_Panel_a"] == {"name": "Ship debris", "kind": "salvage",
                                                                      "rs": 2000, "rarity": "", "where": ""}
    assert "Harvestable_CompBoard" not in dep                       # no signature: nothing to find
    daymar = data["locations"]["Stanton2b"]
    assert daymar["name"] == "Daymar" and daymar["system"] == "Stanton"
    ship = daymar["kinds"]["ship"]
    assert ship["chance"] == 6 and ship["items"]["MineableRock_SurfaceCommon_Iron"] == {"p": 75.0, "cluster": [[4, 6, 1.0]]}
    assert set(daymar["kinds"]) == {"ship", "roc"}                  # unknown groups and empty plants left out
    assert data["locations"]["AaronHalo"]["name"] == "Aaron Halo" and data["build"] == "LIVE, build 1"


def test_names_of_places_and_things():
    names = {"pyro5a_ignis": "Ignis", "pyro5a_olp_001": "Lamina OLP", "pyro5a_ignis_desc": "...", "stanton2c": "Yela"}
    assert sg.place_name("Pyro5a", names) == "Ignis"
    assert sg.place_name("Stanton2c_Belt", names) == "Yela belt"
    assert sg.place_name("Nyx_GlaciemRing", {}) == "Nyx Glaciem Ring"
    assert sg.place_name("Pyro_Warm01", {}) == "Pyro Warm 01"
    assert sg.tidy("SalvageableDebris_AresInferno") == "Wreck: Ares Inferno"
    assert sg.tidy("MineableRock_FPS_Hadanite") == "FPS Hadanite"


# ---------------------------------------------------------------- what a number is
def test_identify_counts_and_place(data):
    r = sg.identify(data, 17080)
    assert [(x["kind"], x["names"], x["count"]) for x in r] == [("ship", ["Iron (Ore)"], 4)]
    assert r[0]["cluster_fits"] and not r[0]["here"]
    r = sg.identify(data, 17080, "Stanton2b")[0]
    assert r["here"] and r["chance"] == 75.0
    r = sg.identify(data, 12680, "Stanton2b")[0]                    # 4 × 3170: quantainium comes in 1-2
    assert r["names"] == ["Quantainium (Raw)"] and r["count"] == 4 and not r["cluster_fits"]
    assert sg.identify(data, 17081) == [] and sg.identify(data, 0) == [] and sg.identify(data, "x") == []
    assert sg.identify(data, 4270 * 13) == []                       # more ship rocks in one contact: no


def test_identify_ranks_what_spawns_here_then_what_you_do(data):
    # 12000: 3 ROC gems, or 6 salvage panels
    anywhere = [x["kind"] for x in sg.identify(data, 12000)]
    assert anywhere == ["roc", "salvage"]
    assert [x["kind"] for x in sg.identify(data, 12000, prefer=("salvage",))] == ["salvage", "roc"]
    at_daymar = sg.identify(data, 12000, "Stanton2b", prefer=("salvage",))
    assert [x["kind"] for x in at_daymar] == ["roc", "salvage"]     # no salvage on Daymar: the ROC gems first
    assert at_daymar[0]["shares"] == [100.0] and at_daymar[0]["names"] == ["Beradom"]


def test_short_text_digits_and_context():
    assert sg.short_text({"kind": "ship", "count": 4, "names": ["Iron (Ore)"]}) == "IRON ×4"
    assert sg.short_text({"kind": "roc", "count": 3, "names": ["Beradom"]}) == "ROC ×3"
    assert sg.short_text({}) == ""
    assert sg.digits("17.080") == 17080 and sg.digits("17 080") == 17080 and sg.digits("") is None
    assert sg.digits("1234567890") is None
    assert sg.context({"sc_on_foot": 1}) == ("hand", "plant")
    assert sg.context({"sc_seated": 1, "sc_ground": 1}) == ("roc", "hand")
    assert sg.context({"sc_seated": 1}) == ("ship", "salvage")
    assert sg.context({"sc_seated": 1, "sc_op_mode": "salvage"}) == ("salvage", "ship")
    assert sg.context({"sc_seated": 1, "sc_can_salvage": 1, "sc_can_mining": 0}) == ("salvage", "ship")
    assert sg.context({}) == ()


def test_reply_for_the_panel(tmp_path, data):
    sigs = sg.Signatures(tmp_path / "signatures.json")
    assert sg.reply(sigs, {"value": ["17080"]}, {}) == ({"ready": False}, {})
    sg.write(data, tmp_path)
    answer, values = sg.reply(sigs, {"value": ["17080"], "loc": ["Stanton2b"], "locations": ["1"]}, {})
    assert answer["ready"] and answer["location"] == "Stanton2b" and answer["location_name"] == "Daymar"
    assert not answer["location_from_game"] and answer["results"][0]["count"] == 4 and values == {}
    assert {p["key"] for p in answer["locations"]} == {"Stanton2b", "AaronHalo"}
    answer, values = sg.reply(sigs, {"value": ["12000"], "set": ["1"]}, {"sc_location": "Stanton › Crusader › Daymar"})
    assert answer["location"] == "Stanton2b" and answer["location_from_game"]     # 5.0: the game says where
    assert values == {"sc_scan_value": 12000, "sc_scan_text": "ROC ×3", "sc_scan_count": 3, "sc_scan_kind": "roc"}
    _a, values = sg.reply(sigs, {"value": ["17081"], "set": ["1"]}, {})
    assert values["sc_scan_text"] == "?" and values["sc_scan_count"] == 0
    assert sigs.find_location("nowhere") is None and sigs.find_location("AaronHalo") == "AaronHalo"


def test_what_you_type_goes_to_every_panel(tmp_path, data):
    """share=1: the number as typed, the place chosen and whether it was OK'd go to every panel (not to
    Companion), so a scan typed on the phone shows on another screen; set=1 also to Companion."""
    from types import SimpleNamespace

    from bridge.plugins.processors.scan import Scan

    sg.write(data, tmp_path)
    panel, everyone = [], []
    host = SimpleNamespace(cfg={"channel": "LIVE"}, lock=__import__("threading").Lock(),
                           engine=SimpleNamespace(last={}, inputs={}), publish=everyone.append, to_panel=panel.append)
    plugin = Scan.__new__(Scan)
    plugin.host, plugin.signatures = host, sg.Signatures(tmp_path / "signatures.json")
    plugin.dash_get("scan", "value=170&loc=Stanton2b&share=1")
    assert panel == [{"sc_scan_typing": "170", "sc_scan_place": "Stanton2b", "sc_scan_done": 0}] and everyone == []
    plugin.dash_get("scan", "value=17080&loc=Stanton2b&share=1&set=1")
    assert panel[-1] == {"sc_scan_typing": "17080", "sc_scan_place": "Stanton2b", "sc_scan_done": 1}
    assert everyone[-1]["sc_scan_value"] == 17080
    plugin.dash_get("scan", "share=1")                                        # cleared
    assert panel[-1]["sc_scan_typing"] == "" and len(panel) == 3
    plugin.dash_get("scan", "value=12")                                       # a screen that follows: no share
    assert len(panel) == 3
