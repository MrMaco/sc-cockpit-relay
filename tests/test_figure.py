"""The plugin figure (body status): its block, the helmet rule shared with the gear block, FG01, FG02 and FG04."""
import logging
from types import SimpleNamespace

from bridge import dash
from bridge.plugins.processors.figure import FG02_S, Figure, helmet_state, zones_text

GEAR = {"gear_known": 1, "gear_helmet_state": "on", "gear_helmet": "", "gear_core": "Test Core", "gear_arms": "Test Arms",
        "gear_legs": "Test Legs", "gear_undersuit": "Test Undersuit", "gear_backpack": "", "gear_hands": "Test Rifle"}


def lines(caplog, code):
    got = [r.getMessage() for r in caplog.records if r.getMessage().startswith(code)]
    caplog.clear()
    return got


def test_the_block_is_the_plugins():
    assert Figure.blocks == ("figure",) and "figure" in dash.BLOCKS and Figure.default is True
    assert ["figure", "gear"] in dash.DEFAULT_SCREENS["all"]["foot"]["columns"]


def test_the_helmet_follows_the_gear_blocks_rule():
    """dash/mod-gear.js: sc_helmet says on or not; the log where it is when it is not on."""
    assert helmet_state(None, "") == "none" and helmet_state(None, "hand") == "hand"
    assert helmet_state(1, "off") == "on" and helmet_state("1", "") == "on"
    assert helmet_state(0, "hand") == "hand" and helmet_state(0, "on") == "off" and helmet_state(0, "") == "off"
    assert zones_text(GEAR, 1) == "helmet on, core, arms, legs, undersuit; empty: backpack"
    assert zones_text({**GEAR, "gear_backpack": "Pack"}, 0) == "helmet off, core, arms, legs, undersuit, backpack"


def test_fg01_when_the_lit_zones_change(caplog):
    """Once the log knows your gear; again only when a zone or the helmet changes; zone names only (never an
    item's name); nothing in the demo or a replay."""
    caplog.set_level(logging.INFO, logger="bridge.figure")
    fig = Figure(SimpleNamespace(replay=False, demo=False))
    fig.panel({**GEAR, "gear_known": 0}, False)
    assert lines(caplog, "FG01") == []                                     # the log does not know your gear yet
    fig.values({"sc_helmet": 1}, False)
    fig.panel(GEAR, False)
    assert lines(caplog, "FG01") == ["FG01 OK - body status: helmet on, core, arms, legs, undersuit; empty: backpack"]
    fig.values({"sc_helmet": 1, "sc_health": 100}, False)                   # every frame: the same, no line
    fig.panel(dict(GEAR), False)
    assert lines(caplog, "FG01") == []
    fig.panel({"gear_helmet_state": "hand"}, False)
    fig.values({"sc_helmet": 0}, False)
    got = lines(caplog, "FG01")
    assert got == ["FG01 OK - body status: helmet in hand, core, arms, legs, undersuit; empty: backpack"]
    assert not any("Test" in g for g in got)
    demo = Figure(SimpleNamespace(replay=False, demo=True))
    demo.panel(GEAR, False)
    replay = Figure(SimpleNamespace(replay=True, demo=False))
    replay.panel(GEAR, False)
    assert lines(caplog, "FG01") == []



def test_fg04_when_the_top_of_your_health_drops(caplog):
    """An injury lowers the top of your health (5.0): FG04 when it goes under 100 or changes there, and when it
    is back at 100; nothing while it stays, nothing without a top (4.x), nothing in the demo or a replay."""
    caplog.set_level(logging.INFO, logger="bridge.figure")
    fig = Figure(SimpleNamespace(replay=False, demo=False))
    fig.values({"sc_health_max": 100}, False)                              # not injured: nothing to say
    fig.values({"sc_health": 80}, False)                                   # no top in it: nothing
    assert lines(caplog, "FG04") == []
    fig.values({"sc_health_max": 95.161285}, False)                        # as on 24-12 (one minor injury?)
    fig.values({"sc_health_max": 95}, False)                               # the same when rounded: no line
    fig.values({"sc_health_max": 86.36363}, False)                         # 02-01: arm T2 and body T3
    fig.values({"sc_health_max": None}, False)                             # gone for a frame: nothing
    fig.values({"sc_health_max": 100.0}, False)
    fig.values({"sc_health_max": 100}, False)
    assert lines(caplog, "FG04") == [
        "FG04 OK - probably injured: your maximum health is 95 of 100 (-5 %)",
        "FG04 OK - probably injured: your maximum health is 86 of 100 (-14 %)",
        "FG04 OK - maximum health back to 100: no injury any more"]
    first = Figure(SimpleNamespace(replay=False, demo=False))
    first.values({"sc_health_max": "86"}, False)                           # injured when the bridge starts
    assert lines(caplog, "FG04") == ["FG04 OK - probably injured: your maximum health is 86 of 100 (-14 %)"]
    for host in (SimpleNamespace(replay=False, demo=True), SimpleNamespace(replay=True, demo=False)):
        Figure(host).values({"sc_health_max": 86}, False)
    assert lines(caplog, "FG04") == []

def test_fg02_once_after_twenty_seconds_on_foot(caplog):
    """Which values came, once per run after FG02_S on foot without a break; FAIL without health, oxygen or
    temperature."""
    caplog.set_level(logging.INFO, logger="bridge.figure")
    fig = Figure(SimpleNamespace(replay=False, demo=False))
    fig.values({"sc_on_foot": 1, "sc_health": 100, "sc_o2": 100, "sc_suit_temp": 36.5, "sc_drugs": None}, False)
    fig.tick(1000.0)
    fig.tick(1000.0 + FG02_S - 1)
    fig.values({"sc_on_foot": 0}, False)                                    # in a seat: starts again
    fig.tick(1000.0 + FG02_S + 1)
    fig.values({"sc_on_foot": 1, "sc_radiation": 175.0}, False)
    fig.tick(2000.0)
    fig.tick(2000.0 + FG02_S - 1)
    assert lines(caplog, "FG02") == []
    fig.tick(2000.0 + FG02_S)
    fig.tick(3000.0)
    assert lines(caplog, "FG02") == ["FG02 OK - body status values after 20 s on foot: came: health, oxygen, "
                                     "temperature, radiation; not yet: intoxication"]
    bad = Figure(SimpleNamespace(replay=False, demo=False))
    bad.values({"sc_on_foot": "1", "sc_health": 90, "sc_suit_temp": ""}, False)
    bad.tick(0.0)
    bad.tick(FG02_S)
    assert lines(caplog, "FG02") == ["FG02 FAIL - body status values after 20 s on foot: came: health; not yet: "
                                     "oxygen, temperature, radiation, intoxication"]


# ---------------------------------------------------------------- the shapes from the game's models
def test_a_silhouette_is_the_outline_seen_from_the_front():
    """x right, z up in metres → an SVG path in mm with y = -z, on the CELL_MM grid; nothing: ''."""
    from bridge.plugins.processors.figure import shapes

    box = [(0, 0.3, 0.5), (0.2, 0.3, 0.5), (0.2, -0.1, 1.5), (0, -0.1, 1.5)]      # y (depth) does not matter
    assert shapes.silhouette(box, [(0, 1, 2), (0, 2, 3)]) == "M0 -500 200 -500 200 -1500 0 -1500Z"
    two = box + [(0.4, 0, 0.5), (0.5, 0, 0.5), (0.5, 0, 0.6), (0.4, 0, 0.6)]
    assert shapes.silhouette(two, [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]).count("M") == 2
    assert shapes.silhouette(box, [(0, 1, 1)]) == ""                                # no area
    tiny = [(0, 0, 1), (0.004, 0, 1), (0.004, 0, 1.004)]
    assert shapes.silhouette(tiny, [(0, 1, 2)]) == ""                                # under MIN_RING_CELLS


def test_the_loadout_names_its_classes_by_slot():
    from test_loadout import spawned

    got = spawned().classes()
    assert got["helmet"] == "rrs_specialist_heavy_helmet_04_04_01" and got["core"] == "rrs_specialist_heavy_core_04_03_01"
    assert set(got) == {"helmet", "core", "arms", "legs", "undersuit", "backpack"}


class Core:
    """Just enough of bridge.datacore.DataCore for shapes.index: entity records with a file, attach and geometry."""

    struct_index = {"SAttachableComponentParams": 1, "SGeometryResourceParams": 2, "EntityClassDefinition": 3}

    def __init__(self, items):
        self.records, self.files, self.recs, self.attach, self.geo = [], [], [], [], []
        for name, file, kind, paths in items:
            comps = [{"_ptr": "SAttachableComponentParams", "_inst": len(self.attach)},
                     {"_ptr": "SGeometryResourceParams", "_inst": len(self.geo)}]
            self.attach.append({"AttachDef": {"Type": kind}})
            self.geo.append({"Geometry": {"Geometry": {"Geometry": {"path": "Objects/crate.cgf"}}},
                             "Tags": [{"Geometry": {"path": p}} for p in paths]})
            self.records.append((0, len(self.files), 0, 3, b"", 0, 0))
            self.files.append(file)
            self.recs.append({"_record": f"EntityClassDefinition.{name}", "Components": comps})

    def records_of(self, struct):
        return list(range(len(self.records))) if struct == "EntityClassDefinition" else []

    def text(self, off):
        return self.files[off]

    def record(self, i, depth=0):
        return self.recs[i]

    def instance(self, sidx, inst, depth=0):
        return (self.attach if sidx == 1 else self.geo)[inst]


SQUARE = [(-0.1, 0, 1.0), (0.1, 0, 1.0), (0.1, 0, 1.4), (-0.1, 0, 1.4)]
WIDE = [(-0.3, 0, 1.0), (0.3, 0, 1.0), (0.3, 0, 1.5), (-0.3, 0, 1.5)]


def game_files(tmp_path, monkeypatch):
    """A Data.p4k with a man's body (five parts) and one core's models; figure.json from it (as scdata makes it)."""
    from bridge import config, scdata
    from bridge.plugins.processors.figure import shapes
    from test_scdata import make_p4k
    from test_scgeom import skinm

    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    live = tmp_path / "game" / "LIVE"
    live.mkdir(parents=True)
    idx = [0, 1, 2, 0, 2, 3]
    files = {}
    for part in shapes.PARTS:
        files[f"Data\\Objects\\Characters\\Human\\male_v7\\body\\anatomy\\m_body_{part}.skinm"] = (skinm(SQUARE, idx), 0)
    files["Data\\Objects\\Characters\\Human\\male_v7\\armor\\rrs\\m_core_04_lod1.skinm"] = (skinm(WIDE, idx), 0)
    files["Data\\Objects\\Characters\\Human\\male_v7\\armor\\rrs\\m_core_04.skinm"] = (skinm(WIDE, idx), 0)
    files["Data\\Objects\\Characters\\Human\\female_v2\\armor\\rrs\\f_core_04.skinm"] = (b"not a mesh", 0)
    make_p4k(live / "Data.p4k", files)
    core = Core([
        ("rrs_core_04_01", "libs/foundry/records/entities/scitem/characters/human/armor/pu_armor/core/x.xml",
         "Char_Armor_Torso", ["Objects/Characters/Human/female_v2/armor/rrs/f_core_04.skin",
                              "Objects/Characters/Human/male_v7/armor/rrs/m_core_04.skin"]),
        ("rrs_helmet_04_01", "libs/foundry/records/entities/scitem/characters/human/starwear/helmet/x.xml",
         "Char_Armor_Helmet", ["Objects/Characters/Human/male_v7/armor/rrs/m_missing_helmet.skin"]),
        ("some_gun", "libs/foundry/records/entities/scitem/weapons/x.xml", "WeaponPersonal", []),
        ("food", "libs/foundry/records/entities/scitem/characters/human/food.xml", "Food", []),
    ])
    with scdata.P4K(live / "Data.p4k") as pak:
        by = {e.name.lower().replace("\\", "/"): e for e in pak.entries}
        data = shapes.index(core, lambda p: None, lambda p: by.get("data/" + p.lower()), (live / "Data.p4k").stat().st_size, "4.10")
    sc = tmp_path / "cache" / "sc"
    shapes.write(data, sc)
    cfg = {"channel": "LIVE", "paths": {"wine_prefix": "", "game_root": str(tmp_path / "game")}}
    return data, cfg, live


def test_figure_json_says_where_the_body_and_the_armour_are(tmp_path, monkeypatch):
    data, _cfg, _live = game_files(tmp_path, monkeypatch)
    assert sorted(data["body"]["male"]) == ["arml", "armr", "legl", "legr", "torso"] and data["body"]["female"] == {}
    assert data["armour"] == {"rrs_core_04_01": {"slot": "core", "male": "objects/characters/human/male_v7/armor/rrs/m_core_04.skin",
                                                 "female": "objects/characters/human/female_v2/armor/rrs/f_core_04.skin"}}
    assert [p[0].rsplit("\\", 1)[-1] for p in data["meshes"]["objects/characters/human/male_v7/armor/rrs/m_core_04.skin"]] == \
        ["m_core_04_lod1.skinm", "m_core_04.skinm"]                                  # lightest first


def test_the_block_gets_the_shapes_of_what_you_wear(tmp_path, monkeypatch, caplog):
    """log.gear → the silhouettes in a thread, kept in cache/figure; GET /dash/figure; FG03 says what came."""
    from bridge.plugins.processors.figure import shapes

    _data, cfg, live = game_files(tmp_path, monkeypatch)
    caplog.set_level(logging.INFO, logger="bridge.figure")
    panel = []
    fig = Figure(SimpleNamespace(replay=False, demo=False, cfg=cfg, to_panel=lambda v, once=False: panel.append(v)))
    assert fig.dash_get("figure", "body=male")[0] == 404                            # nothing made yet

    def wear(classes):
        fig.on_data("log.gear", [{"slot": k, "class": v} for k, v in classes.items()], "gamelog")
        fig._thread.join(10)

    wear({"core": "RRS_Core_04_01", "arms": "", "legs": "", "helmet": "rrs_helmet_04_01"})
    code, d = fig.dash_get("figure", "body=male")
    assert code == 200 and d["view"] == list(shapes.VIEW) and sorted(d["body"]) == ["arml", "armr", "legl", "legr", "torso"]
    assert d["body"]["torso"] == "M-100 -1000 100 -1000 100 -1400 -100 -1400Z" and list(d["armour"]) == ["core"]
    assert d["armour"]["core"] == "M-300 -1000 300 -1000 300 -1500 -300 -1500Z" and panel[-1] == {"figure_rev": d["rev"]}
    assert fig.dash_get("figure", "body=female")[0] == 404                          # no woman's body in these files
    got = lines(caplog, "FG03")
    assert len(got) == 1 and got[0].startswith("FG03 FAIL - body status shapes: body 5 of 5 parts; armour from the "
                                               "game files: core; drawn: helmet (no model known) (")
    assert len(list((tmp_path / "cache" / "figure").glob("*.json"))) == 7             # 5 body parts, the core for both (the woman's: kept empty)

    caplog.clear()
    wear({"core": "", "arms": "", "legs": "", "helmet": ""})
    got = lines(caplog, "FG03")
    assert len(got) == 1 and got[0].startswith("FG03 OK - body status shapes: body 5 of 5 parts; armour from the game files: none (")
    assert fig.dash_get("figure", "")[1]["armour"] == {}

    (live / "Data.p4k").write_bytes(b"patched")                                     # a patch: read the game files again
    wear({"core": "x"})
    assert lines(caplog, "FG03") == ["FG03 FAIL - body status shapes: Data.p4k changed since the game files were read "
                                     "(a patch?): Read the game files"]
    assert fig.dash_get("figure", "body=male")[0] == 404


def test_the_worn_model_is_taken_and_one_out_of_place_is_not_used():
    """A _prop (the item lying loose: the odyssey helmet's lies at the feet) comes after the worn model; a
    silhouette that does not lie where its slot belongs is not used (FG03: not in place)."""
    from bridge.plugins.processors.figure import shapes

    core = Core([("odyssey_helmet", "libs/foundry/records/entities/scitem/characters/human/starwear/helmet/x.xml",
                  "Char_Armor_Helmet", ["Objects/Characters/Human/male_v7/armor/rsi/m_helmet_01_prop.skin",
                                        "Objects/Characters/Human/male_v7/armor/rsi/m_helmet_01.skin"])])
    entry = lambda p: SimpleNamespace(name=p, offset=0, csize=1, usize=1, method=0) if p.endswith(".skinm") else None
    data = shapes.index(core, lambda p: None, entry, 1, "")
    assert data["armour"]["odyssey_helmet"]["male"] == "objects/characters/human/male_v7/armor/rsi/m_helmet_01.skin"
    feet = "M-115 10 115 10 115 -295 -115 -295Z"
    head = "M-110 -1540 110 -1540 110 -1830 -110 -1830Z"
    assert not shapes.placed("helmet", feet) and shapes.placed("helmet", head) and not shapes.placed("legs", head)
    assert shapes.placed("arms", "M-720 -1155 720 -1155 720 -1635 -720 -1635Z") and not shapes.placed("core", "")


def test_a_new_recipe_makes_the_cached_shapes_again(tmp_path, monkeypatch):
    """A silhouette kept with another recipe (an empty one from before a reader fix) is made again."""
    from bridge.plugins.processors.figure import shapes

    calls = []
    monkeypatch.setattr(shapes, "mesh_of", lambda p4k, places: calls.append(1) or ([(0, 0, 1.0), (0.2, 0, 1.0), (0.2, 0, 1.4)], [(0, 1, 2)]))
    s = shapes.Shapes(tmp_path)
    assert s.get(tmp_path / "Data.p4k", "m.skin", [["a", 0, 1, 1, 0]]) and calls == [1]
    assert shapes.Shapes(tmp_path).get(tmp_path / "Data.p4k", "m.skin", [["a", 0, 1, 1, 0]]) and calls == [1]   # from the cache
    monkeypatch.setattr(shapes, "RECIPE", "silhouette-test")
    assert shapes.Shapes(tmp_path).get(tmp_path / "Data.p4k", "m.skin", [["a", 0, 1, 1, 0]]) and calls == [1, 1]
