"""A vehicle's own animations as poses for the panel's model: bridge/scanim.py and the poses in scgeom/models."""
import json
import math
import struct
import xml.etree.ElementTree as ET
import zlib

import pytest

from bridge import models, scanim, scdata, scgeom
from bridge.plugins.processors.models import model_reply
from test_scdata import make_p4k, to_cryxml
from test_scgeom import CORNERS, CUBE, cgam, ivo

FLT_MAX = 3.4028234663852886e38
LEVEL = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)


# ---------------------------------------------------------------- building the files
def at(x=0.0, y=0.0, z=0.0, turn=LEVEL):
    return turn[:3] + (x,) + turn[4:7] + (y,) + turn[8:11] + (z,)


def about_x(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (1.0, 0.0, 0.0, 0.0, 0.0, c, -s, 0.0, 0.0, s, c, 0.0)


def quat_x(degrees):
    h = math.radians(degrees) / 2
    return (math.sin(h), 0.0, 0.0, math.cos(h))


def skeleton(nodes) -> bytes:
    """A .cga with nodes (name, parent index or -1, matrix relative to the parent)."""
    worlds = []
    for _name, parent, local in nodes:
        worlds.append(local if parent < 0 else scgeom.compose(worlds[parent], local))
    data = bytearray(48 + scgeom.NODE_SIZE * len(nodes))
    struct.pack_into("<I", data, 4, len(nodes))
    for i, ((_name, parent, local), world) in enumerate(zip(nodes, worlds)):
        r = 48 + scgeom.NODE_SIZE * i
        struct.pack_into("<12f", data, r + 16, *world)
        struct.pack_into("<12f", data, r + 64, *local)
        struct.pack_into("<H", data, r + 132, 0xFFFF if parent < 0 else parent)
    blob = b"".join(name.encode() + b"\0" for name, _p, _m in nodes)
    struct.pack_into("<3I", data, 12, 0, 0, len(blob))
    data += struct.pack("<f12x", -1.0) + blob + bytes(8)
    return ivo([(0x12345678, b"\0" * 24), (scgeom.CH_NODES, bytes(data))])


def quat48(q) -> bytes:
    big = max(range(4), key=lambda i: abs(q[i]))
    if q[big] < 0:
        q = [-x for x in q]
    v = big << 46
    for shift, c in zip((0, 15, 30), [q[i] for i in range(4) if i != big]):
        v |= round((c + math.sqrt(0.5)) / math.sqrt(2) * 32767) << shift
    return struct.pack("<3H", v & 0xFFFF, (v >> 16) & 0xFFFF, v >> 32)


def keys(track):
    """(rotation format, rotation keys, position format, position keys) of a track as bytes."""
    rots, poss, pos_fmt = track
    rot = (0x8240, len(rots), b"".join(quat48(q) for q in rots)) if rots else (0, 0, b"")
    if not poss:
        return rot, (0, 0, b"")
    if pos_fmt == 0xC0:
        return rot, (0xC040, len(poss), b"".join(struct.pack("<3f", *p) for p in poss))
    # 16-bit steps of 1 cm from the lowest; an axis that does not move has the largest float as its step
    moving = [i for i in range(3) if any(p[i] != poss[0][i] for p in poss)]
    step = [0.01 if i in moving else FLT_MAX for i in range(3)]
    low = [min(p[i] for p in poss) for i in range(3)]
    body = struct.pack("<6f", *step, *low)
    for p in poss:
        body += struct.pack(f"<{len(moving)}H", *[round((p[i] - low[i]) / 0.01) for i in moving])
    return rot, (0xC240, len(poss), body)


def table(tracks: dict, base: int, records_at: int, data_at: int) -> tuple[bytes, bytes]:
    """The 24-byte records of tracks {node name: (rotations, positions, position format)} and their keys,
    for records at records_at and keys from data_at (offsets in the file part that starts at base)."""
    recs, data = b"", b""
    for i, track in enumerate(tracks.values()):
        r = records_at + 24 * i
        (rf, rc, rb), (pf, pc, pb) = keys(track)
        rv = data_at + len(data)
        data += rb + bytes(-len(rb) % 4)
        pv = data_at + len(data)
        data += pb + bytes(-len(pb) % 4)
        recs += struct.pack("<HHIIHHII", rc, rf, 0, rv - r, pc, pf, 0, pv - r)
    return recs, data


def hashes(tracks) -> bytes:
    return b"".join(struct.pack("<I", zlib.crc32(n.encode())) for n in tracks)


def caf_file(tracks: dict) -> bytes:
    nb = len(tracks)
    recs, data = table(tracks, 0, 12 + 4 * nb, 12 + 28 * nb)
    block = b"#caf" + struct.pack("<HHI", nb, 0xFFFF, 0) + hashes(tracks) + recs + data
    return ivo([(0x4733C6ED, bytes(48)), (scanim.CH_CAF, block)])


def dba_file(anims: dict) -> bytes:
    """anims: {animations/…/name.caf: tracks}."""
    body = bytearray(b"\0\0\0\0#dba")
    blocks = []
    pos = 8
    for tracks in anims.values():
        blocks.append(pos)
        pos += 12 + 28 * len(tracks)
    data = b""
    for (_name, tracks), start in zip(anims.items(), blocks):
        nb = len(tracks)
        recs, keydata = table(tracks, 0, start + 8 + 4 * nb, pos + len(data))
        body += struct.pack("<HHI", nb, 0xAA55, 0) + hashes(tracks) + recs + bytes(4)
        data += keydata
    body += data
    names = b"".join(name.encode() + b"\0" for name in anims)
    return ivo([(scanim.CH_DBA, bytes(body)), (scanim.CH_DBA_NAMES, b"\0" * 8 + names)])


def xml(tag, children=(), **attrib):
    el = ET.Element(tag, {k: str(v) for k, v in attrib.items()})
    el.extend(children)
    return el


def adb_file(groups) -> bytes:
    """groups: {group: [(Tags, FragTags, [(animation, speed)])]}."""
    frags = []
    for group, fragments in groups.items():
        frags.append(xml(group, [xml("Fragment", [xml("AnimLayer", [
            xml("Animation", name=name, **({"speed": speed} if speed != 1 else {})) for name, speed in anims])],
            Tags=tags, FragTags=fragtags) for tags, fragtags, anims in fragments]))
    return to_cryxml(xml("AnimDB", [xml("FragmentList", frags)], FragDef="x.xml"))


def chrparams_file(entries) -> bytes:
    return to_cryxml(xml("Params", [xml("AnimationList", [xml("Animation", name=n, path=p) for n, p in entries])]))


# ---------------------------------------------------------------- reading the keys
@pytest.mark.parametrize("q", [(0, 0, 0, 1), quat_x(90), quat_x(-132), (0.5, -0.5, 0.5, 0.5), (0.1, 0.7, -0.2, 0.676)])
def test_rotation_keys_are_48_bit_quaternions(q):
    n = math.sqrt(sum(x * x for x in q))
    q = [x / n for x in q]
    got = scanim.rotation(quat48(q), 0x8240, 0, 0)
    assert abs(sum(a * b for a, b in zip(got, q))) == pytest.approx(1, abs=1e-6)


def test_position_keys_floats_and_steps():
    floats = struct.pack("<6f", 1, 2, 3, 4, 5, 6)
    assert scanim.position(floats, 0xC040, 0, 1) == (4, 5, 6)
    _rot, (fmt, _n, body) = keys((None, [(1.0, 2.0, 3.0), (1.0, 2.5, 2.0)], 0xC2))
    assert scanim.position(body, fmt, 0, 1) == pytest.approx((1.0, 2.5, 2.0))         # x stays: no steps for it
    assert len(body) == 24 + 2 * 2 * 2
    with pytest.raises(scanim.AnimError):
        scanim.position(floats, 0xD040, 0, 0)
    with pytest.raises(scanim.AnimError):
        scanim.rotation(floats, 0x8040, 0, 0)


def test_tracks_of_a_caf_and_their_ends():
    data = caf_file({"wing": ([quat_x(0), quat_x(45), quat_x(90)], None, 0),
                     "door": (None, [(0, 0, 0), (0, 0, -1.5)], 0xC0)})
    tracks = scanim.caf(data)
    assert [t[0] for t in tracks] == [zlib.crc32(b"wing"), zlib.crc32(b"door")]
    ends = scanim.ends(data, tracks)
    q0, p0, q1, p1 = ends[zlib.crc32(b"wing")]
    assert p0 is None and p1 is None and q1 == pytest.approx(quat_x(90), abs=1e-4)
    assert ends[zlib.crc32(b"door")][1:4:2] == ((0, 0, 0), (0, 0, -1.5))
    backwards = scanim.ends(data, tracks, reverse=True)[zlib.crc32(b"door")]
    assert backwards[1] == (0, 0, -1.5) and backwards[3] == (0, 0, 0)
    with pytest.raises(scanim.AnimError):
        scanim.caf(ivo([(0x1234, b"x" * 8)]))


def test_animations_of_a_dba_by_name():
    data = dba_file({"animations/ships/x/open.caf": {"a": (None, [(0, 0, 0), (1, 0, 0)], 0xC0)},
                     "animations/ships/x/fold.caf": {"b": ([quat_x(0), quat_x(30)], None, 0),
                                                     "c": (None, [(0, 0, 0), (0, 2, 0)], 0xC2)}})
    anims = scanim.dba(data)
    assert list(anims) == ["animations/ships/x/open.caf", "animations/ships/x/fold.caf"]
    fold = scanim.ends(data, anims["animations/ships/x/fold.caf"])
    assert fold[zlib.crc32(b"c")][3] == pytest.approx((0, 2, 0))
    assert fold[zlib.crc32(b"b")][2] == pytest.approx(quat_x(30), abs=1e-4)


# ---------------------------------------------------------------- which animations, and where
ADB = adb_file({
    "Landing_Gear": [("Landing_Gear", "Deploy", [("landing_gear_extend", 1)]),
                     ("Landing_Gear", "Retract", [("landing_gear_extend", -1)]),
                     ("", "Deploy", [("hull_open", 1)]),
                     ("Landing_Gear_A", "Deploy", [("hull_close", -1)]),
                     ("", "Compress", [("hull_squash", 1)])],
    "VTOL": [("", "None", [("vtol_turn", 1)]), ("", "Off", [("vtol_turn_back", 1)])],
    "Canopy": [("", "Open", [("canopy_open", 1)])],
})


def test_what_plays_when_the_gear_goes_out_and_vtol_turns_on():
    assert scanim.deploy_names(ADB) == {
        "gear": [("landing_gear_extend", False), ("hull_open", False), ("hull_close", True)],
        "vtol": [("vtol_turn", False)],
    }


def files():
    """A hull (body, a wing on it, a tip on the wing) and a landing leg with its own skeleton."""
    return {
        "Objects/Ship/ship.cga": skeleton([("body", -1, LEVEL), ("wing", 0, at(x=2)), ("tip", 1, at(x=3)),
                                           ("hardpoint_leg", 0, at(z=-1))]),
        "Objects/Ship/ship.chrparams": chrparams_file([
            ("#filepath", "Animations/Ships/Ship"), ("$TracksDatabase", "Animations/Ships/Ship.dba"),
            ("hull_open", "ship_open.caf")]),
        # nothing that moves: keys that stay the same, and a node the hull does not have
        "Animations/Ships/Ship/ship_open.caf": caf_file({
            "wing": ([quat_x(0), quat_x(0)], None, 0), "tip": (None, [(3, 0, 0), (3, 0, 0)], 0xC0),
            "nothing": (None, [(0, 0, 0), (9, 9, 9)], 0xC0)}),
        # hull_close is played backwards: the wing folds up; vtol_turn lifts it 1 m
        "Animations/Ships/Ship.dba": dba_file({
            "animations/ships/ship/hull_close.caf": {"wing": ([about_q(-90), about_q(0)], None, 0)},
            "animations/ships/ship/vtol_turn.caf": {"wing": (None, [(2, 0, 0), (2, 0, 1)], 0xC2)}}),
        "Objects/Ship/leg.cga": skeleton([("leg", -1, LEVEL), ("foot", 0, at(z=-0.5))]),
        "Objects/Ship/leg.chrparams": chrparams_file([("#filepath", "Animations/Ships/Leg"),
                                                      ("landing_gear_extend", "leg_out.caf")]),
        "Animations/Ships/Leg/leg_out.caf": caf_file({"foot": (None, [(0, 0, -0.5), (0, 0, -2)], 0xC0)}),
        "Animations/Mannequin/ADB/Ships/ship.adb": ADB,
    }


def about_q(degrees):
    """A turn about y (a wing that folds up)."""
    h = math.radians(degrees) / 2
    return (0.0, math.sin(h), 0.0, math.cos(h))


def reader(store, reads=None):
    lower = {k.lower(): v for k, v in store.items()}

    def read(path):
        if reads is not None:
            reads.append(path.lower())
        return lower.get(path.replace("\\", "/").lower())
    return read


def test_poses_of_a_skeleton_through_its_chrparams():
    store = files()
    read = reader(store)
    got = scanim.poses(ADB, store["Objects/Ship/ship.chrparams"], ["body", "wing", "tip", "hardpoint_leg"], read)
    assert set(got) == {"gear", "vtol"}
    q0, p0, q1, p1 = got["gear"]["wing"]                          # played backwards: from flat to up
    assert p0 is None and q0 == pytest.approx(about_q(0), abs=1e-4) and q1 == pytest.approx(about_q(-90), abs=1e-4)
    assert "tip" not in got["gear"] and "nothing" not in str(got)  # does not move / not in the skeleton
    assert got["vtol"]["wing"][3] == pytest.approx([2, 0, 1])
    assert scanim.poses(ADB, store["Objects/Ship/leg.chrparams"], ["leg", "foot"], read) == {
        "gear": {"foot": [None, [0, 0, -0.5], None, [0, 0, -2]]}}


def test_vehicles_get_their_poses_once_per_model():
    reads = []
    ship = {"geometry": "Objects/Ship/ship.cga", "animations": "Ships/ship.adb",
            "parts": [["legs", -1, "hardpoint_leg", "Objects/Ship/leg.cga"],
                      ["weapons", -1, "hardpoint_leg", "Objects/Ship/leg.cga"]]}
    vehicles = {"Ship": dict(ship), "Ship_Variant": dict(ship), "Still": {"geometry": "Objects/Ship/ship.cga"},
                "Odd": {**ship, "animations": "Ships/missing.adb", "parts": []}}
    assert scanim.add_poses(vehicles, reader(files(), reads)) == 2
    assert set(vehicles["Ship"]["poses"]) == {"gear", "vtol"} and vehicles["Ship_Variant"]["poses"] == vehicles["Ship"]["poses"]
    assert vehicles["Ship"]["part_poses"] == {"gear": {"Objects/Ship/leg.cga": {"foot": [None, [0, 0, -0.5], None, [0, 0, -2]]}}}
    assert "poses" not in vehicles["Still"] and "poses" not in vehicles["Odd"]
    assert reads.count("objects/ship/ship.cga") == 1 and reads.count("animations/mannequin/adb/ships/ship.adb") == 1
    json.dumps(vehicles)                                           # it goes into vehicles.json


# ---------------------------------------------------------------- posing the model
def test_a_node_takes_its_children_along():
    data = files()["Objects/Ship/ship.cga"]
    worlds = scgeom.posed(data, {"wing": (about_q(-90), None)})        # the wing up: its tip goes above it
    assert worlds[2][3:12:4] == pytest.approx((2, 0, 3), abs=1e-6)
    assert worlds[0] == scgeom.node_matrices(data)[0] and worlds[3] == scgeom.node_matrices(data)[3]
    assert scgeom.posed(data, {"wing": (None, (2, 0, 1))})[2][3:12:4] == pytest.approx((5, 0, 1))
    assert scgeom.posed(data, {}) == scgeom.node_matrices(data)


def test_the_states_to_draw():
    poses = {"gear": {"wing": [[0, 0, 0, 1], None, [0, 1, 0, 0], None]}, "vtol": {"tip": [None, [0, 0, 0], None, [0, 0, 1]]}}
    parts = {"gear": {"leg.cga": {"foot": [None, [0, 0, 0], None, [0, 0, -2]]}}}
    got = {name: (hull, part) for name, hull, part in scgeom.states(poses, parts)}
    assert list(got) == ["flight", "landed", "vtol"]
    assert got["flight"] == ({"wing": ([0, 0, 0, 1], None), "tip": (None, [0, 0, 0])}, {"leg.cga": {"foot": (None, [0, 0, 0])}})
    assert got["landed"][0]["wing"] == ([0, 1, 0, 0], None) and got["landed"][1]["leg.cga"]["foot"] == (None, [0, 0, -2])
    assert got["vtol"][0]["tip"] == (None, [0, 0, 1]) and got["vtol"][0]["wing"] == ([0, 0, 0, 1], None)
    assert [s[0] for s in scgeom.states(None)] == ["flight"]
    both = {"gear": {"wing": [[0, 0, 0, 1], None, [0, 1, 0, 0], None]}, "vtol": {"wing": [None, [2, 0, 0], None, [2, 0, 1]]}}
    got = {name: hull for name, hull, _p in scgeom.states(both)}  # one node in both: each takes its own part
    assert got["landed"]["wing"] == ([0, 1, 0, 0], [2, 0, 0]) and got["vtol"]["wing"] == ([0, 0, 0, 1], [2, 0, 1])


def box(x0, x1, y0, y1, z0, z1):
    return [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]


def test_how_a_landed_ship_stands():
    hull = box(-2, 2, -6, 6, -1, 1)
    legs = [("gear", box(-0.1, 0.1, 4, 4.2, -2.5, -1), []), ("gear", box(-2.1, -1.9, -4, -3.8, -2.5, -1), []),
            ("gear", box(1.9, 2.1, -4, -3.8, -2.5, -1), [])]
    assert scgeom.stance(hull, legs) is None                       # on three legs under it: level
    nose_down = [(g, [(x, y, z + (0.6 if y > 0 else 0)) for x, y, z in v], t) for g, v, t in legs]
    assert scgeom.stance(hull, nose_down) is None                  # a few degrees: drawn level all the same
    tail = [("legs", box(x - 0.1, x + 0.1, -8, -6, z - 0.1, z + 0.1), []) for x, z in ((-1.5, -0.8), (1.5, -0.8), (0, 0.8))]
    turn = scgeom.stance(hull, tail)                               # its legs behind it: it stands on its tail
    assert scgeom.apply(turn, [(0, 1, 0)])[0] == pytest.approx((0, 0, 1), abs=1e-6)
    aside = [(g, [(x, y - (0.8 if x > 0 else 0), z) for x, y, z in v], t) for g, v, t in tail]
    turn = scgeom.stance(hull, aside)                              # one leg longer: still never sideways
    assert scgeom.apply(turn, [(1, 0, 0)])[0] == pytest.approx((1, 0, 0), abs=1e-6)
    assert scgeom.stance(hull, legs[:2]) is None                   # two legs: it cannot be told
    sunk = [(g, [(x, y, z + 2.5) for x, y, z in v], t) for g, v, t in legs]
    assert scgeom.stance(hull, sunk) is None                       # the hull would go through the ground
    assert scgeom.stance(hull, legs + [("weapons", box(0, 0.1, 0, 0.1, -9, -8), [])]) is None


def test_the_model_in_its_poses_on_one_scale():
    flight = box(-1, 1, -2, 2, -0.5, 0.5)
    tris = [(a, b, c) for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
            for a, b, c in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]
    landed = [(x, y, z * 2) for x, y, z in flight]                  # twice as high
    out = models.shape(flight, tris, parts=[("gear", box(0, 0.2, 0, 0.2, -1, -0.5), tris)],
                       poses={"landed": {"verts": landed, "tris": tris, "parts": []}})
    assert set(out["poses"]) == {"landed"} and "parts" not in out["poses"]["landed"]
    assert max(abs(v) for v in out["poses"]["landed"]["edges"][2::3]) == 2 * max(abs(v) for v in out["edges"][2::3])
    assert max(math.dist((0, 0, 0), out["edges"][i:i + 3]) for i in range(0, len(out["edges"]), 3)) < 1000
    assert "poses" not in models.shape(flight, tris)


def test_a_pose_of_the_same_mesh_follows_flight_line_for_line():
    """The panel moves the drawing from flight to landed while the gear goes out: a pose that is the same
    mesh with its vertices moved comes as the same lines in the same order ('morph'), and a ship that
    stands on its tail gets those lines before the turn, with the turn to do ('turn')."""
    flight = box(-1, 1, -2, 2, -0.5, 0.5)
    tris = [(a, b, c) for q in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
            for a, b, c in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]
    leg = box(0, 0.2, 0, 0.2, -1, -0.5)
    landed = [(x, y, z * 2) for x, y, z in flight]
    out = models.shape(flight, tris, parts=[("gear", leg, tris)],
                       poses={"landed": {"verts": landed, "tris": tris,
                                         "parts": [("gear", [(x, y, z - 1) for x, y, z in leg], tris)]}})
    pose = out["poses"]["landed"]
    assert pose["morph"] == ["edges", "gear", "faces"] and "turn" not in pose
    assert len(pose["edges"]) == len(out["edges"]) and len(pose["parts"]["gear"]) == len(out["parts"]["gear"])
    assert len(pose["faces"]) == len(out["faces"]) == 12 * 9                   # the box's 12 triangles, moved
    assert len(pose["part_faces"]["gear"]) == len(out["part_faces"]["gear"]) == 12 * 9   # the gear's, moved too
    assert min(pose["part_faces"]["gear"][2::3]) < min(out["part_faces"]["gear"][2::3])  # the foot lower: out
    for i in range(0, len(out["edges"]), 3):                   # the same corner, only higher or lower
        assert pose["edges"][i:i + 2] == out["edges"][i:i + 2]
        assert abs(pose["edges"][i + 2]) >= abs(out["edges"][i + 2])

    # standing on its tail: drawn turned a quarter about x; the lines come unturned, with the turn
    up = scgeom._turn((0.0, -1.0, 0.0), (0.0, 0.0, -1.0))
    turned = models.shape(flight, tris, poses={"landed": {"verts": scgeom.apply(up, flight), "tris": tris,
                                                          "parts": [], "turn": up}})
    pose = turned["poses"]["landed"]
    angle, ty, tz = pose["turn"]
    assert angle == pytest.approx(math.pi / 2, abs=1e-4) and pose["edges"] == turned["edges"]
    c, s = math.cos(angle), math.sin(angle)
    done = [(x, c * y - s * z + ty, s * y + c * z + tz) for x, y, z in zip(*[iter(pose["edges"])] * 3)]
    assert max(abs(z) for _x, _y, z in done) > max(abs(z) for _x, _y, z in zip(*[iter(turned["edges"])] * 3))
    lo = [min(p[k] for p in done) for k in range(3)]
    hi = [max(p[k] for p in done) for k in range(3)]
    assert (hi[2] - lo[2]) / (hi[0] - lo[0]) == pytest.approx(2, rel=0.02)    # 4 m long, 2 m wide: now standing
    assert max(math.dist((0, 0, 0), p) for p in done) <= 1001                  # within the drawing's radius

    # another mesh: lines of its own, drawn as they are
    other = models.shape(flight, tris, poses={"landed": {"verts": flight[:6], "tris": tris[:2], "parts": []}})
    assert "morph" not in other["poses"]["landed"]


# ---------------------------------------------------------------- the panel gets it
@pytest.fixture
def posed_ship(tmp_path, monkeypatch):
    """A ship whose wing folds up for landing, on a landing leg that unfolds."""
    monkeypatch.setattr(scgeom, "MIN_TRIANGLES", 1)
    monkeypatch.setattr(scgeom, "PART_TRIANGLES", 1)
    store = files()
    p4k = tmp_path / "Data.p4k"
    make_p4k(p4k, {
        "Data\\Objects\\Ship\\ship.cga": (store["Objects/Ship/ship.cga"], 0),
        "Data\\Objects\\Ship\\ship.cgam": (cgam([(0, CORNERS, CUBE), (2, CORNERS, CUBE)]), 0),
        "Data\\Objects\\Ship\\leg.cga": (store["Objects/Ship/leg.cga"], 0),
        "Data\\Objects\\Ship\\leg.cgam": (cgam([(1, CORNERS, CUBE)], lo=(-0.1, -0.1, -0.1), hi=(0.1, 0.1, 0.1)), 0),
    })
    ship = {"geometry": "Objects/Ship/ship.cga", "name": "Ship", "box": [1, 2, 3], "kind": "Spaceship",
            "animations": "Ships/ship.adb", "parts": [["gear", -1, "hardpoint_leg", "objects/ship/leg.cga"]]}
    vehicles = {"Ship": ship, "Plain": {**ship, "animations": ""}}
    scanim.add_poses(vehicles, reader(store))
    with scdata.P4K(p4k) as pak:
        index = scgeom.index(pak.entries, vehicles, p4k.stat().st_size)
    out = tmp_path / "sc"
    out.mkdir()
    scgeom.write(index, out)
    (tmp_path / "models").mkdir()
    game = scgeom.GameModels(out / scgeom.FILE, lambda: p4k)
    return game, models.ModelCache(tmp_path / "models", tmp_path / "cache", game=game)


def test_the_game_model_comes_in_its_poses(posed_ship):
    game, cache = posed_ship
    m = game.load("Ship")
    assert set(m["poses"]) == {"landed", "vtol"}
    top = lambda verts: max(v[2] for v in verts)
    assert top(m["verts"]) == pytest.approx(0.5, abs=1e-3)             # in flight the tip lies flat
    landed = m["poses"]["landed"]
    assert top(landed["verts"]) == pytest.approx(4, abs=1e-3)           # landed the wing is up, the tip on top
    (_g, flight_leg, _t), = m["parts"]
    (_g, landed_leg, _t), = landed["parts"]
    assert min(v[2] for v in flight_leg) == pytest.approx(-1.6, abs=1e-3)   # the foot in: 0.5 m under the leg
    assert min(v[2] for v in landed_leg) == pytest.approx(-3.1, abs=1e-3)   # out: 2 m under it
    assert game.load("Plain")["poses"] == {}
    assert game.key("Ship") != game.key("Plain")
    code, body = model_reply(cache, "ship=Ship")
    assert code == 200 and set(body["poses"]) == {"landed", "vtol"} and body["poses"]["landed"]["parts"]["gear"]
    assert body["part_faces"]["gear"] and body["poses"]["landed"]["part_faces"]["gear"]   # the leg filled too
    assert "poses" not in model_reply(cache, "ship=Plain")[1]
