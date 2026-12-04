"""The game's own vehicle models: reading #ivo files, the vehicles.json index and the panel's model."""
import json
import struct

import pytest

from bridge import models, scdata, scgeom
from bridge.api import model_reply
from test_scdata import make_p4k

IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
RIGHT_10 = (1, 0, 0, 10, 0, 1, 0, 0, 0, 0, 1, 0)
CORNERS = [(x, y, z) for x in (-32767, 32767) for y in (-32767, 32767) for z in (-32767, 32767)]
QUADS = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
CUBE = [i for a, b, c, d in QUADS for i in (a, b, c, a, c, d)]


# ---------------------------------------------------------------- building #ivo files
def ivo(chunks) -> bytes:
    table = 16
    offsets, cur = [], table + 16 * len(chunks)
    for _kind, data in chunks:
        cur = (cur + 7) // 8 * 8
        offsets.append(cur)
        cur += len(data)
    buf = bytearray(cur)
    struct.pack_into("<4sIII", buf, 0, b"#ivo", 0x900, len(chunks), table)
    for i, ((kind, data), off) in enumerate(zip(chunks, offsets)):
        struct.pack_into("<IIQ", buf, table + 16 * i, kind, 0x900, off)
        buf[off:off + len(data)] = data
    return bytes(buf)


def cga(*matrices) -> bytes:
    data = bytearray(48 + scgeom.NODE_SIZE * len(matrices))
    struct.pack_into("<I", data, 4, len(matrices))
    for i, m in enumerate(matrices):
        struct.pack_into("<12f", data, 48 + scgeom.NODE_SIZE * i + 16, *m)
    return ivo([(0x12345678, b"\0" * 24), (scgeom.CH_NODES, bytes(data))])


def cgam(parts, lo=(-1.0, -2.0, -0.5), hi=(1.0, 2.0, 0.5)) -> bytes:
    """parts: (node, vertices as int16 triples, indices as stored)."""
    verts = [v for _n, vs, _i in parts for v in vs]
    idx = [i for _n, _v, ix in parts for i in ix]
    head = bytearray(168)
    struct.pack_into("<5I", head, 0, 0, 0, len(verts), len(idx), len(parts))
    struct.pack_into("<3f", head, 48, *lo)
    struct.pack_into("<3f", head, 60, *hi)
    data = bytes(head)
    first = fv = 0
    for node, vs, ix in parts:
        data += struct.pack("<HHIIIII", 0, node, first, len(ix), fv, 0, len(vs)) + bytes(24)
        first += len(ix)
        fv += len(vs)
    for magic, size, payload in ((scgeom.S_INDICES, 2, struct.pack(f"<{len(idx)}H", *idx)),
                                 (scgeom.S_VERTS, 16, b"".join(struct.pack("<3h", *v) + bytes(10) for v in verts))):
        data += struct.pack("<II", magic, size) + payload
        data += bytes(-len(data) % 8)
    return ivo([(scgeom.CH_SKIN, data)])


# three cubes: the first and the third on node 0, the second on node 1 (10 m to the right); the second
# starts its indices over at 0 and the third goes on from there (as the game does past 65535 vertices)
THREE = cgam([(0, CORNERS, CUBE), (1, CORNERS, CUBE), (0, CORNERS, [i + 8 for i in CUBE])])


# ---------------------------------------------------------------- reading
def test_mesh_and_model():
    verts, tris, subs = scgeom.mesh(THREE)
    assert len(verts) == 24 and len(tris) == 36 and subs == [(0, 0, 8), (1, 8, 8), (0, 16, 8)]
    assert verts[0] == pytest.approx((-1.0, -2.0, -0.5)) and verts[7] == pytest.approx((1.0, 2.0, 0.5))
    assert min(min(t) for t in tris[12:24]) == 8 and max(max(t) for t in tris[12:24]) == 15
    assert min(min(t) for t in tris[24:]) == 16 and max(max(t) for t in tris[24:]) == 23
    placed, tris2 = scgeom.model(cga(IDENTITY, RIGHT_10), THREE)
    assert tris2 == tris
    assert placed[8] == pytest.approx((9.0, -2.0, -0.5)) and placed[16] == pytest.approx((-1.0, -2.0, -0.5))
    assert scgeom.triangles(THREE) == 36


def test_broken_files_are_refused():
    with pytest.raises(scgeom.GeometryError, match="not an #ivo"):
        scgeom.mesh(b"CrCh" + bytes(40))
    with pytest.raises(scgeom.GeometryError, match="no chunk"):
        scgeom.mesh(cga(IDENTITY))
    with pytest.raises(scgeom.GeometryError, match="not a transform"):
        scgeom.node_matrices(cga((0,) * 12))
    with pytest.raises(scgeom.GeometryError, match="node 1"):
        scgeom.model(cga(IDENTITY), THREE)                        # a part on a node that is not there


def test_mesh_names_lightest_first():
    names = scgeom.mesh_names("Objects/Ships/ANVL_Arrow.cga")
    assert names[0] == "Objects/Ships/ANVL_Arrow_lod9.cgam" and names[-2:] == [
        "Objects/Ships/ANVL_Arrow_lod1.cgam", "Objects/Ships/ANVL_Arrow.cgam"]
    assert scgeom.mesh_names("x/y.cgf")[-1] == "x/y.cgfm"


# ---------------------------------------------------------------- the game database
class FakeCore:
    struct_index = {"VehicleComponentParams": 1, "SGeometryResourceParams": 2}

    def __init__(self):
        geo = lambda path: {"Geometry": {"Geometry": {"Geometry": {"path": path}}}}
        self.recs = [
            {"_record": "EntityClassDefinition.ANVL_Arrow", "Components": [
                {"_ptr": "VehicleComponentParams", "_inst": 0}, {"_ptr": "SGeometryResourceParams", "_inst": 0}]},
            {"_record": "EntityClassDefinition.Gun", "Components": [{"_ptr": "SGeometryResourceParams", "_inst": 1}]},
            {"_record": "EntityClassDefinition.Odd", "Components": [
                {"_ptr": "VehicleComponentParams", "_inst": 1}, {"_ptr": "SGeometryResourceParams", "_inst": 2}]},
        ]
        self.inst = {(1, 0): {"vehicleName": "@vehicle_NameANVL_Arrow", "movementClass": "Spaceship",
                              "maxBoundingBoxSize": {"x": 12.25, "y": 17.25, "z": 4.5}},
                     (1, 1): {"vehicleName": "@nothing"},
                     (2, 0): geo("Objects\\Ships\\ANVL_Arrow.cga"), (2, 1): geo("Objects/gun.cgf"),
                     (2, 2): geo("Objects/odd.skin")}

    def records_of(self, name):
        return [0, 1, 2] if name == "EntityClassDefinition" else []

    def record(self, i, depth=6):
        return self.recs[i]

    def instance(self, sidx, inst, depth=6):
        return self.inst[(sidx, inst)]


def test_vehicles_from_the_database():
    found = scgeom.vehicles(FakeCore(), {"vehicle_nameanvl_arrow": "Anvil Arrow\\n"})
    assert found == {"ANVL_Arrow": {"geometry": "Objects/Ships/ANVL_Arrow.cga", "name": "Anvil Arrow",
                                    "box": [12.25, 17.25, 4.5], "kind": "Spaceship"}}


# ---------------------------------------------------------------- vehicles.json and the panel
ONE = cgam([(0, CORNERS, CUBE)])
TWO = cgam([(0, CORNERS, CUBE), (1, CORNERS, CUBE)])


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """A Data.p4k with the Arrow's model in three versions, its vehicles.json and a model cache."""
    monkeypatch.setattr(scgeom, "MIN_TRIANGLES", 20)              # the lightest with 20 or more: lod1
    p4k = tmp_path / "Data.p4k"
    make_p4k(p4k, {
        "Data\\Objects\\Ships\\ANVL_Arrow.cga": (cga(IDENTITY, RIGHT_10), 0),
        "Data\\Objects\\Ships\\ANVL_Arrow_lod2.cgam": (ONE, 0),
        "Data\\Objects\\Ships\\ANVL_Arrow_lod1.cgam": (TWO, 0),
        "Data\\Objects\\Ships\\ANVL_Arrow.cgam": (THREE, 0),
        "Data/Objects/other.cga": (b"x", 0),
    })
    arrow = {"geometry": "Objects/Ships/ANVL_Arrow.cga", "name": "Anvil Arrow", "box": [1, 2, 3], "kind": "Spaceship"}
    found = {"ANVL_Arrow": arrow, "ANVL_Arrow_Collector": {**arrow, "name": "Anvil Arrow Collector"},
             "MISC_Nothing": {**arrow, "geometry": "Objects/missing.cga"}}
    with scdata.P4K(p4k) as pak:
        index = scgeom.index(pak.entries, found, p4k.stat().st_size, "build 1")
    out = tmp_path / "sc"
    out.mkdir()
    scgeom.write(index, out)
    game = scgeom.GameModels(out / scgeom.FILE, lambda: p4k)
    (tmp_path / "models").mkdir()
    return tmp_path, p4k, index, game, models.ModelCache(tmp_path / "models", tmp_path / "cache", game=game)


def test_index(setup):
    _tmp, _p4k, index, _game, _cache = setup
    assert sorted(index["vehicles"]) == ["ANVL_Arrow", "ANVL_Arrow_Collector"]      # no files: left out
    files = index["files"]["objects/ships/anvl_arrow.cga"]
    assert files["cga"][0] == "Data\\Objects\\Ships\\ANVL_Arrow.cga"
    assert [m[0].rsplit("\\", 1)[-1] for m in files["meshes"]] == [
        "ANVL_Arrow_lod2.cgam", "ANVL_Arrow_lod1.cgam", "ANVL_Arrow.cgam"]
    assert index["version"] == scgeom.VERSION and index["build"] == "build 1"


def test_find_by_class_and_variant(setup):
    _tmp, _p4k, _index, game, _cache = setup
    assert game.find("anvl_arrow")[0] == "ANVL_Arrow"
    assert game.find("ANVL_Arrow_Collector_Military")[0] == "ANVL_Arrow_Collector"
    assert game.find("ANVL_Arrowx") is None and game.find("MISC_Nothing") is None and game.find("") is None


def test_panel_gets_the_game_model(setup):
    tmp, _p4k, _index, game, cache = setup
    m = game.load("ANVL_Arrow")
    assert m["file"] == "ANVL_Arrow_lod1.cgam" and len(m["tris"]) == 24 and m["name"] == "Anvil Arrow"
    code, body = model_reply(cache, "/dash/model?ship=ANVL_Arrow_Collector")
    assert code == 200 and body["source"] == "game" and body["name"] == "Anvil Arrow Collector"
    assert len(body["edges"]) == 24 * 6                           # two boxes of twelve edges
    assert list((tmp / "cache").glob("*.json"))
    (tmp / "models" / "ANVL_Arrow.stl").write_bytes(b"junk")
    assert model_reply(cache, "/dash/model?ship=ANVL_Arrow")[0] == 404           # an own file comes first
    assert model_reply(cache, "/dash/model?ship=AEGS_Gladius")[0] == 404         # not in the game's list


def test_after_a_patch_the_panel_draws_generic(setup):
    _tmp, p4k, _index, game, cache = setup
    p4k.write_bytes(p4k.read_bytes() + b"\0")                     # another size: the places are not right
    assert game.key("ANVL_Arrow") is None and cache.get("ANVL_Arrow") is None
    with pytest.raises(scgeom.GeometryError):
        game.load("ANVL_Arrow")


def test_read_entries_checks_the_place(setup):
    _tmp, p4k, index, _game, _cache = setup
    name, offset, csize, usize, method = index["files"]["objects/ships/anvl_arrow.cga"]["cga"]
    right = scdata.Entry(name, method, csize, usize, offset, 0, ())
    assert scgeom.node_matrices(scdata.read_entries(p4k, [right])[0])[1][3] == 10
    with pytest.raises(scdata.ScDataError, match="has changed"):
        scdata.read_entries(p4k, [scdata.Entry("Data/other.cga", method, csize, usize, offset, 0, ())])


def test_old_or_broken_index_is_ignored(setup):
    tmp, _p4k, index, game, _cache = setup
    (tmp / "sc" / scgeom.FILE).write_text(json.dumps({**index, "version": 0}), encoding="utf-8")
    assert game.find("ANVL_Arrow") is None
    (tmp / "sc" / scgeom.FILE).write_text("{", encoding="utf-8")
    assert game.find("ANVL_Arrow") is None
    assert scgeom.GameModels(tmp / "nowhere.json", lambda: None).key("ANVL_Arrow") is None
