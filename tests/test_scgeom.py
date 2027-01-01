"""The game's own vehicle models: reading #ivo files, the vehicles.json index and the panel's model."""
import json
import struct

import pytest

from bridge import models, scdata, scgeom
from bridge.plugins.processors.models import model_reply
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


def cga(*matrices, names=None, tables=(0, 0)) -> bytes:
    """A node file; names: one per node, after two tables of 16-bit numbers of these lengths."""
    data = bytearray(48 + scgeom.NODE_SIZE * len(matrices))
    struct.pack_into("<I", data, 4, len(matrices))
    for i, m in enumerate(matrices):
        struct.pack_into("<12f", data, 48 + scgeom.NODE_SIZE * i + 16, *m)
    if names is not None:
        blob = b"".join(n.encode() + b"\0" for n in names)
        struct.pack_into("<3I", data, 12, tables[0], tables[1], len(blob))
        data += struct.pack("<f12x", -1.0) + bytes(2 * sum(tables)) + blob + bytes(8)
    return ivo([(0x12345678, b"\0" * 24), (scgeom.CH_NODES, bytes(data))])


def skinm(verts, idx) -> bytes:
    """A skinned mesh (.skinm): positions as floats in a 20-byte stream, one submesh on bone 3."""
    head = bytearray(168)
    struct.pack_into("<5I", head, 0, 0, 0, len(verts), len(idx), 1)
    data = bytes(head) + struct.pack("<HHIIIII", 0, 3, 0, len(idx), 0, 0, len(verts)) + bytes(24)
    for magic, size, payload in ((scgeom.S_INDICES, 2, struct.pack(f"<{len(idx)}H", *idx)),
                                 (scgeom.S_VERTS_F, 20, b"".join(struct.pack("<3f", *v) + bytes(8) for v in verts))):
        data += struct.pack("<II", magic, size) + payload
        data += bytes(-len(data) % 8)
    return ivo([(scgeom.CH_SKIN, data)])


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


def test_node_names_and_matrices_by_name():
    file = cga(IDENTITY, RIGHT_10, IDENTITY, names=["Body", "hardpoint_Gun", "body"], tables=(2, 5))
    assert scgeom.node_names(file) == ["Body", "hardpoint_Gun", "body"]
    assert scgeom.nodes(file) == {"body": IDENTITY, "hardpoint_gun": RIGHT_10}     # the first of a name counts
    with pytest.raises(scgeom.GeometryError, match="2 node names for 3 nodes"):
        scgeom.node_names(cga(IDENTITY, IDENTITY, IDENTITY, names=["a"]))


def test_matrices():
    turn = (0, -1, 0, 1, 1, 0, 0, 2, 0, 0, 1, 3)                 # a quarter turn left, then 1 right 2 forward 3 up
    assert scgeom.compose(RIGHT_10, turn) == pytest.approx((0, -1, 0, 11, 1, 0, 0, 2, 0, 0, 1, 3))
    assert scgeom.compose(turn, RIGHT_10) == pytest.approx((0, -1, 0, 1, 1, 0, 0, 12, 0, 0, 1, 3))
    assert scgeom.apply(turn, [(1, 0, 0)]) == [pytest.approx((1, 3, 3))]


def test_skinned_mesh_has_float_positions():
    verts, tris, subs = scgeom.mesh(skinm([(0, 0, 0), (0.5, 1.25, -2), (1, 0, 0)], [0, 1, 2]))
    assert verts[1] == pytest.approx((0.5, 1.25, -2)) and tris == [(0, 1, 2)] and subs == [(3, 0, 3)]


def test_damaged_parts_are_left_out():
    placed, tris = scgeom.model(cga(IDENTITY, RIGHT_10, names=["body", "wing_dmg"]), TWO)
    assert len(tris) == 12 and max(max(t) for t in tris) == 7                    # only the first box
    assert scgeom.DAMAGED.search("thruster_main_damaged_01") and not scgeom.DAMAGED.search("dmg_light")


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
    assert scgeom.mesh_names("x/Leg_SKIN.skin")[-2:] == ["x/Leg_SKIN_lod1.skinm", "x/Leg_SKIN.skinm"]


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
                                    "box": [12.25, 17.25, 4.5], "kind": "Spaceship", "parts": []}}


class LoadoutCore:
    """A vehicle with a default loadout of items, some with ports of their own, and a landing system."""
    struct_index = {"VehicleComponentParams": 1, "SGeometryResourceParams": 2,
                    "SEntityComponentDefaultLoadoutParams": 3, "SAttachableComponentParams": 4}

    def __init__(self):
        self.items = {}       # name -> (type, geometry, own loadout entries)
        self.add("Thruster", "MainThruster", "Objects/thr/main.cga")
        self.add("Mav", "ManneuverThruster", "Objects/thr/mav.cga")
        self.add("Gun", "WeaponGun", "Objects/w/gun.cgf")
        self.add("Gimbal", "Turret", "Objects/w/gimbal.cga", [self.entry("hardpoint_class_2", "Gun")])
        self.add("Bare", "TurretBase", "", [self.entry("seat", "Seat"), self.entry("hardpoint_gun", "Gun")])
        self.add("Empty", "Turret", "")
        self.add("Seat", "Seat", "Objects/seat.cga")
        self.add("Cooler", "Cooler", "Objects/cooler.cga")
        self.add("Pod", "ExternalFuelTank", "Objects/pod.cga")
        self.vehicle = [self.entry("hardpoint_thruster_main", "Thruster"),
                        self.entry("hardpoint_main_retro_left", "Thruster"),
                        self.entry("hardpoint_thruster_vtol_left", "Mav"),
                        {**self.entry("hardpoint_gimbal", "Gimbal"),
                         "loadout": {"entries": [self.entry("hardpoint_class_2", "Gun")]}},
                        self.entry("hardpoint_turret", "Bare"),
                        self.entry("hardpoint_empty", "Empty"),
                        self.entry("hardpoint_cooler", "Cooler"),
                        self.entry("hardpoint_pod", "Pod"),
                        self.entry("hardpoint_nothing", "Unknown"),
                        {"itemPortName": "hardpoint_by_ref", "entityClassName": "", "entityClassReference": {"_ref": "mav"}}]
        self.landing = {"gears": [
            {"bone": "hardpoint_gear_front", "geometry": {"path": "Objects/gear/front.cdf"}, "alwaysVisible": False},
            {"bone": "hardpoint_skid", "geometry": {"path": "Objects/gear/skid.cga"}, "alwaysVisible": True},
            None]}

    @staticmethod
    def entry(port, name):
        return {"itemPortName": port, "entityClassName": name, "entityClassReference": {"_ref": "0"}, "loadout": {"entries": []}}

    def add(self, name, kind, geometry, own=()):
        self.items[name] = (kind, geometry, list(own))

    def records_of(self, name):
        return [0]

    def record(self, i, depth=6):
        return {"_record": "EntityClassDefinition.ANVL_Arrow", "Components": [
            {"_ptr": "VehicleComponentParams", "_inst": 0}, {"_ptr": "SGeometryResourceParams", "_inst": 0},
            {"_ptr": "SEntityComponentDefaultLoadoutParams", "_inst": 0}]}

    def _item(self, name):
        if name not in self.items:
            return None
        return {"_record": f"EntityClassDefinition.{name}", "Components": [
            {"_ptr": "SAttachableComponentParams", "_inst": name}, {"_ptr": "SGeometryResourceParams", "_inst": name},
            {"_ptr": "SEntityComponentDefaultLoadoutParams", "_inst": name}]}

    def find_name(self, name, depth=4):
        return self._item(name.split(".", 1)[1])

    def find(self, ref, depth=4):
        rid = ref.get("_ref") if isinstance(ref, dict) else ref
        return self.landing if rid == "landing" else self._item("Mav") if rid == "mav" else None

    def instance(self, sidx, inst, depth=6):
        geo = lambda path: {"Geometry": {"Geometry": {"Geometry": {"path": path}}}}
        if (sidx, inst) == (1, 0):
            return {"vehicleName": "@x", "movementClass": "Spaceship", "landingSystem": {"_ref": "landing"}}
        if (sidx, inst) == (2, 0):
            return geo("Objects/Ships/ANVL_Arrow.cga")
        if (sidx, inst) == (3, 0):
            return {"loadout": {"entries": self.vehicle}}
        kind, geometry, own = self.items[inst]
        return {2: geo(geometry), 3: {"loadout": {"entries": own}}, 4: {"AttachDef": {"Type": kind}}}[sidx]


def test_parts_from_the_loadout_and_the_landing_system():
    from test_scdata import to_cryxml
    import xml.etree.ElementTree as ET

    cdf = ET.fromstring('<CharacterDefinition><Model File="front.chr"/><AttachmentList>'
                        '<Attachment Type="CA_SKIN" AName="Gear" Binding="Objects/Gear/Front_SKIN.skin"/>'
                        '<Attachment Type="CA_BONE" AName="Light" Binding="light.cgf"/></AttachmentList></CharacterDefinition>')
    asked = []

    def read(path):
        asked.append(path)
        return to_cryxml(cdf) if path.endswith("front.cdf") else None

    parts = scgeom.vehicles(LoadoutCore(), {}, read)["ANVL_Arrow"]["parts"]
    assert parts == [
        ["main", -1, "hardpoint_thruster_main", "objects/thr/main.cga"],
        ["mav", -1, "hardpoint_main_retro_left", "objects/thr/main.cga"],        # a retro thruster: with the mavs
        ["vtol", -1, "hardpoint_thruster_vtol_left", "objects/thr/mav.cga"],
        ["weapons", -1, "hardpoint_gimbal", "objects/w/gimbal.cga"],
        ["weapons", 3, "hardpoint_class_2", "objects/w/gun.cgf"],                # the vehicle's loadout for it
        ["weapons", -1, "hardpoint_turret", ""],                                 # no shape: only the place of its gun
        ["weapons", 5, "hardpoint_gun", "objects/w/gun.cgf"],                    # from the item's own loadout
        ["body", -1, "hardpoint_pod", "objects/pod.cga"],
        ["mav", -1, "hardpoint_by_ref", "objects/thr/mav.cga"],
        ["gear", -1, "hardpoint_gear_front", "objects/gear/front_skin.skin"],
        ["legs", -1, "hardpoint_skid", "objects/gear/skid.cga"],
    ]
    assert asked == ["Objects/gear/front.cdf"]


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
    code, body = model_reply(cache, "ship=ANVL_Arrow_Collector")
    assert code == 200 and body["source"] == "game" and body["name"] == "Anvil Arrow Collector"
    assert len(body["edges"]) == 24 * 6                           # two boxes of twelve edges
    assert list((tmp / "cache").glob("*.json"))
    (tmp / "models" / "ANVL_Arrow.stl").write_bytes(b"junk")
    assert model_reply(cache, "ship=ANVL_Arrow")[0] == 404           # an own file comes first
    assert model_reply(cache, "ship=AEGS_Gladius")[0] == 404         # not in the game's list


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


# ---------------------------------------------------------------- the parts on the ship
def at(x=0.0, y=0.0, z=0.0):
    return (1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z)


@pytest.fixture
def with_parts(tmp_path, monkeypatch):
    """A ship with a thruster, a left gimbal (and its gun) on its right side, a landing leg (a skinned
    mesh), a part on a port the ship does not have and one whose files are missing."""
    monkeypatch.setattr(scgeom, "MIN_TRIANGLES", 1)
    monkeypatch.setattr(scgeom, "PART_TRIANGLES", 20)              # the parts: lod1 (two boxes) is enough
    leg = skinm([(-0.2, 0, 0), (0.2, 0, 0), (0, 0.1, -1.5), (0, -0.1, -1.5)], [0, 1, 2, 0, 1, 3])
    p4k = tmp_path / "Data.p4k"
    make_p4k(p4k, {
        "Data\\Objects\\Ships\\Ship.cga": (cga(IDENTITY, at(y=-10), at(x=5), at(z=-3), names=[
            "body", "hardpoint_thruster_main", "hardpoint_gun_right", "hardpoint_gear"]), 0),
        "Data\\Objects\\Ships\\Ship.cgam": (ONE, 0),
        "Data\\Objects\\thr\\main.cga": (cga(IDENTITY, IDENTITY, names=["thruster", "thruster_dmg"]), 0),
        "Data\\Objects\\thr\\main_lod2.cgam": (ONE, 0),
        "Data\\Objects\\thr\\main_lod1.cgam": (TWO, 0),
        "Data\\Objects\\w\\gimbal_left.cga": (cga(IDENTITY, at(x=1), names=["gimbal", "hardpoint_class_2"]), 0),
        "Data\\Objects\\w\\gimbal_left.cgam": (ONE, 0),
        "Data\\Objects\\w\\gun.cgf": (cga(IDENTITY, names=["gun"]), 0),
        "Data\\Objects\\w\\gun.cgfm": (cgam([(0, CORNERS, CUBE)], lo=(-0.5, -0.5, -0.5), hi=(0.5, 0.5, 0.5)), 0),
        "Data\\Objects\\Gear\\Front_SKIN.skinm": (leg, 0),
    })
    ship = {"geometry": "Objects/Ships/Ship.cga", "name": "Ship", "box": [1, 2, 3], "kind": "Spaceship", "parts": [
        ["main", -1, "hardpoint_thruster_main", "objects/thr/main.cga"],
        ["weapons", -1, "hardpoint_gun_right", "objects/w/gimbal_left.cga"],
        ["weapons", 1, "hardpoint_class_2", "objects/w/gun.cgf"],
        ["gear", -1, "hardpoint_gear", "objects/gear/front_skin.skin"],
        ["weapons", -1, "hardpoint_nowhere", "objects/w/gun.cgf"],
        ["mav", -1, "hardpoint_thruster_main", "objects/missing.cga"],
    ]}
    with scdata.P4K(p4k) as pak:
        index = scgeom.index(pak.entries, {"Ship": ship}, p4k.stat().st_size)
    out = tmp_path / "sc"
    out.mkdir()
    scgeom.write(index, out)
    (tmp_path / "models").mkdir()
    game = scgeom.GameModels(out / scgeom.FILE, lambda: p4k)
    return index, game, models.ModelCache(tmp_path / "models", tmp_path / "cache", game=game)


def test_index_has_the_parts_and_their_files(with_parts):
    index, _game, _cache = with_parts
    files = index["files"]
    assert files["objects/gear/front_skin.skin"]["cga"] is None and len(files["objects/gear/front_skin.skin"]["meshes"]) == 1
    assert [m[0].rsplit("\\", 1)[-1] for m in files["objects/thr/main.cga"]["meshes"]] == ["main_lod2.cgam", "main_lod1.cgam"]
    assert index["vehicles"]["Ship"]["parts"][5] == ["mav", -1, "hardpoint_thruster_main", ""]       # no files


def test_parts_are_put_on_their_ports(with_parts):
    _index, game, _cache = with_parts
    parts = game.load("Ship")["parts"]
    assert [g for g, _v, _t in parts] == ["main", "weapons", "weapons", "gear"]
    box = lambda verts: [(round(min(v[i] for v in verts), 3), round(max(v[i] for v in verts), 3)) for i in range(3)]
    main, gimbal, gun, gear = parts
    assert len(main[2]) == 12                                     # lod1: its damaged look is left out
    assert box(main[1]) == [(-1, 1), (-12, -8), (-0.5, 0.5)]      # 10 m back
    assert box(gimbal[1]) == [(4, 6), (-2, 2), (-0.5, 0.5)]
    assert box(gun[1]) == [(3.5, 4.5), (-0.5, 0.5), (-0.5, 0.5)]  # the left gimbal mirrored: its gun inwards
    assert box(gear[1]) == [(-0.2, 0.2), (-0.1, 0.1), (-4.5, -3)]


def test_panel_gets_the_parts_in_groups(with_parts):
    _index, game, cache = with_parts
    code, body = model_reply(cache, "ship=Ship")
    assert code == 200 and set(body["parts"]) == {"main", "weapons", "gear"}
    assert all(len(e) % 6 == 0 and e for e in body["parts"].values())
    (x, y, z, r), = body["nozzles"]["main"]                      # the back of the thruster, as wide as it is
    hull_x = body["edges"][0::3]
    assert abs(x - (min(hull_x) + max(hull_x)) / 2) <= 1 and z == 0 and y < min(body["edges"][1::3]) and r > 0


def test_other_parts_make_another_model(with_parts, tmp_path):
    index, game, _cache = with_parts
    before = game.key("Ship")
    index["vehicles"]["Ship"]["parts"] = index["vehicles"]["Ship"]["parts"][:1]
    scgeom.write(index, tmp_path / "sc")
    assert game.key("Ship") != before and game.key("Ship").startswith(before.split(";parts:")[0])


def test_a_part_that_cannot_be_read_leaves_the_hull(with_parts, monkeypatch):
    _index, game, _cache = with_parts
    monkeypatch.setattr(scgeom, "node_names", lambda cga: (_ for _ in ()).throw(scgeom.GeometryError("odd")))
    m = game.load("Ship")
    assert m["parts"] == [] and len(m["tris"]) == 12


def test_pieces_a_light_version_leaves_out_come_from_heavier_ones(tmp_path, monkeypatch, caplog):
    """A light version (LOD) may leave pieces out: on the Gatac Hyūn lod5 has no arms for its engines (trial of
    01-01-2027). Each piece is drawn from the lightest version that has it (completed()), for the hull and the
    parts; the damaged look is not taken."""
    import logging

    monkeypatch.setattr(scgeom, "MIN_TRIANGLES", 1)             # the hull: lod1 is drawn
    monkeypatch.setattr(scgeom, "PART_TRIANGLES", 1)            # the thruster: lod2 is drawn
    box = lambda n, k=0: (n, CORNERS, [i + 8 * k for i in CUBE])
    p4k = tmp_path / "Data.p4k"
    make_p4k(p4k, {
        "Data\\Objects\\Ships\\Ship.cga": (cga(IDENTITY, at(x=5), at(x=-5), at(y=-10), names=[
            "body", "geo_thruster_arm", "geo_thruster_arm_dmg", "hardpoint_thruster_main"]), 0),
        "Data\\Objects\\Ships\\Ship_lod1.cgam": (cgam([box(0)]), 0),
        "Data\\Objects\\Ships\\Ship.cgam": (cgam([box(0), box(1, 1), box(2, 2)]), 0),
        "Data\\Objects\\thr\\main.cga": (cga(IDENTITY, at(z=2), names=["thruster", "nozzle"]), 0),
        "Data\\Objects\\thr\\main_lod2.cgam": (cgam([box(0)]), 0),
        "Data\\Objects\\thr\\main_lod1.cgam": (cgam([box(0), box(1, 1)]), 0),
    })
    ship = {"geometry": "Objects/Ships/Ship.cga", "name": "Ship", "box": [1, 2, 3], "kind": "Spaceship",
            "parts": [["main", -1, "hardpoint_thruster_main", "objects/thr/main.cga"]]}
    with scdata.P4K(p4k) as pak:
        index = scgeom.index(pak.entries, {"Ship": ship}, p4k.stat().st_size)
    out = tmp_path / "sc"
    out.mkdir()
    scgeom.write(index, out)
    game = scgeom.GameModels(out / scgeom.FILE, lambda: p4k)
    m = game.load("Ship")
    assert m["file"] == "Ship_lod1.cgam" and m["pieces"] == 1 and m["part_pieces"] == 1
    assert len(m["tris"]) == 24                                  # the body and the arm; not the damaged arm
    xs = [v[0] for v in m["verts"]]
    assert max(xs) == pytest.approx(6, abs=1e-3) and min(xs) == pytest.approx(-1, abs=1e-3)   # the arm at x 5
    (_g, thruster, t), = m["parts"]
    assert len(t) == 24 and max(v[2] for v in thruster) == pytest.approx(2.5, abs=1e-3)       # its nozzle too
    assert scgeom.completed([scgeom.mesh(cgam([box(0)]))])[1] == 0
    (tmp_path / "models").mkdir()
    caplog.set_level(logging.INFO, logger="bridge.models")
    code, _body = model_reply(models.ModelCache(tmp_path / "models", tmp_path / "cache", game=game), "ship=Ship")
    line, = [r.getMessage() for r in caplog.records if r.getMessage().startswith("MD01")]
    assert code == 200 and line.endswith("; 2 pieces from heavier versions (hull 1, parts 1); hull thinned in 2 pieces")
    assert len(m["owner"]) == len(m["verts"]) and set(m["owner"]) == {0, 1}          # body and arm: two pieces
    (nodes,) = m["part_owner"]                                   # the thruster: its body and its nozzle
    assert len(nodes) == len(thruster) and set(nodes) == {0, 1}


def test_vehicles_json_is_read_by_place_not_whole(tmp_path):
    """GameModels keeps only where each vehicle is in vehicles.json, and reads one when it is needed."""
    data = {"version": scgeom.VERSION, "build": "x", "p4k_size": 5,
            "vehicles": {"GAMA_Hyun": {"geometry": "g/hyun.cga", "name": "Gatac Hyūn", "parts": [["a", [1.5, [2]], {"k": "}"}]]},
                         "RSI_Aurora": {"geometry": "g/aurora.cga", "name": 'Aurora "MR"'}},
            "files": {"g/hyun.cga": {"cga": ["x", 1, 2, 3], "meshes": []}, "g/aurora.cga": {"cga": [], "meshes": [["m", 1]]}}}
    for spaced in (False, True):
        path = tmp_path / f"v{spaced}.json"
        path.write_text(json.dumps(data, indent=2 if spaced else None, ensure_ascii=False), encoding="utf-8")
        g = scgeom.GameModels(path, lambda: None)
        assert g._read("vehicles", "GAMA_Hyun") == data["vehicles"]["GAMA_Hyun"]
        assert g._read("vehicles", "RSI_Aurora") == data["vehicles"]["RSI_Aurora"]
        assert g._read("files", "g/aurora.cga") == data["files"]["g/aurora.cga"]
        assert g.find("GAMA_Hyun_Pirate")[0] == "GAMA_Hyun"                # the longest class it starts with
        assert g._index()["p4k_size"] == 5 and "parts" not in g._index()


class FakeDC:
    """Just enough of bridge.datacore.DataCore for the landing system and the state machine."""

    def __init__(self, instances, records=None):
        self.instances = instances                       # (struct, inst) -> dict
        self.struct_index = {s: s for s, _ in instances}
        self.records = records or {}

    def instance(self, sidx, inst, depth=6):
        return self.instances[(sidx, inst)]

    def find(self, ref, depth=4):
        return self.records.get(ref)


def test_leg_turns_only_where_a_leg_turns():
    gear = lambda bone, x, off=0.0: {"bone": bone, "spring": {"rotationalOffset": {"x": x, "y": 0, "z": 0},
                                                             "offset": {"x": off, "y": 0, "z": 0}}}
    dc = FakeDC({}, {"ls": {"gears": [gear("hardpoint_landing_gear_front_left", -73.2), gear("hardpoint_lg_other", 0, 2.5)]}})
    assert scgeom.leg_turns(dc, "ls") == {"hardpoint_landing_gear_front_left": [-73.2, 0.0, 0.0]}   # the offset is not a turn
    down = scgeom.apply(scgeom.turn_matrix([-73.2, 0, 0]), [(0, 0, -1)])[0]
    assert [round(v, 3) for v in down] == [0.0, -0.957, -0.289]            # along the hull towards its tail
    assert [round(v, 6) for v in scgeom.turn_matrix([0, 0, 0])] == [round(v, 6) for v in IDENTITY]


def test_landing_also_follows_the_states_after_the_gear():
    P = lambda s, i: {"_ptr": s, "_inst": i}
    st, sq, tk = "SInteractionState", "SReplicatedSequencerDefSequenceParams", "SSequencerSkeletonAnimationTaskParams"
    machine = {"StateTypes": [
        {"StateModifiers": [{"_type": "LandingGearStateModifier", "deploying": P(st, 1), "deployed": P(st, 2),
                             "retracting": P(st, 3), "retracted": P(st, 4)}]},
        {"StateModifiers": [{"_type": "AggregateStateModifier", "aggregateStateParams": [
            {"aggregateStates": [P(st, 2), P(st, 10)], "state": P(st, 11)},      # gear out + bay closed: opening
            {"aggregateStates": [P(st, 3)], "state": P(st, 13)}]}]}]}          # gear in: closing
    dc = FakeDC({
        ("SInteractionStateMachineParams", 0): machine,
        (st, 11): {"StateName": "Cargobay_LandingOverride_Opening", "EnterStatePlaySequence": P(sq, 1),
                   "Interactions": [{"NextState": P(st, 12)}]},
        (st, 12): {"StateName": "Cargobay_LandingOverride_Open", "EnterStatePlaySequence": P(sq, 2)},
        (st, 13): {"StateName": "Cargobay_Closing", "EnterStatePlaySequence": P(sq, 3)},
        (sq, 1): {"taskEntries": [{"task": P(tk, 1), "dependentTasks": [P(tk, 4)]}]},
        (sq, 2): {"taskEntries": [{"task": P(tk, 2)}]},
        (sq, 3): {"taskEntries": [{"task": P(tk, 3)}]},
        (tk, 1): {"animationName": "cargo_deploy"}, (tk, 2): {"animationName": "cargo_deploy"},
        (tk, 3): {"animationName": "cargo_retract"}, (tk, 4): {"animationName": "ramp_open"},
    })
    assert scgeom.landing_also(dc, {"SInteractionStateMachineParams": 0}) == ["cargo_deploy", "ramp_open"]
    assert scgeom.landing_also(dc, {}) == []


def test_a_turned_leg_is_drawn_turned():
    parts = [["legs", -1, "hardpoint_leg", "leg.cga"]]
    hull = {"hardpoint_leg": RIGHT_10}
    made = {"leg.cga": ([(0, 0, -1)], [(0, 0, 0)])}
    plain = scgeom.GameModels._place(parts, hull, made, {})
    turned = scgeom.GameModels._place(parts, hull, made, {}, {"hardpoint_leg": scgeom.turn_matrix([-90, 0, 0])})
    assert [round(v, 3) for v in plain[0][1][0]] == [10.0, 0.0, -1.0]
    assert [round(v, 3) for v in turned[0][1][0]] == [10.0, -1.0, 0.0]


def test_a_submesh_table_further_from_the_streams_is_found():
    """Some meshes have 8 more bytes between the submesh table and the streams (the kap combat light arms and
    helmet, 24-12-2026): the table that adds up is taken; one that adds up where it always was stays."""
    verts = [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]
    idx = [0, 1, 2, 0, 2, 3]
    good = skinm(verts, idx)
    assert len(scgeom.mesh(good)[1]) == 2
    head = bytearray(168)
    struct.pack_into("<5I", head, 0, 0, 0, len(verts), len(idx), 1)
    data = bytes(head) + struct.pack("<HHIIIII", 0, 3, 0, len(idx), 0, 0, len(verts)) + bytes(24) + bytes(8)
    for magic, size, payload in ((scgeom.S_INDICES, 2, struct.pack(f"<{len(idx)}H", *idx)),
                                 (scgeom.S_VERTS_F, 20, b"".join(struct.pack("<3f", *v) + bytes(8) for v in verts))):
        data += struct.pack("<II", magic, size) + payload
        data += bytes(-len(data) % 8)
    shifted = ivo([(scgeom.CH_SKIN, data)])
    v, t, subs = scgeom.mesh(shifted)
    assert len(v) == 4 and t == [(0, 1, 2), (0, 2, 3)] and subs == [(3, 0, 4)]
