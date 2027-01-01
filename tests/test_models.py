"""Own vehicle models: finding the file, reading STL/OBJ, thinning out and the /dash/model reply."""
import logging
import math
import struct

import pytest

from bridge import models
from bridge.plugins.processors.models import model_reply


def cube_tris(size=(4.0, 2.0, 1.0)):
    """A box (12 triangles) as a list of vertex triples, longest along x and flattest along z."""
    sx, sy, sz = size
    c = [(x * sx, y * sy, z * sz) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = []
    for a, b, cc, d in quads:
        tris += [(c[a], c[b], c[cc]), (c[a], c[cc], c[d])]
    return tris


def binary_stl(tris):
    data = bytearray(80) + struct.pack("<I", len(tris))
    for t in tris:
        data += struct.pack("<12fH", 0, 0, 0, *t[0], *t[1], *t[2], 0)
    return bytes(data)


def ascii_stl(tris):
    lines = ["solid box"]
    for t in tris:
        lines += ["facet normal 0 0 0", "outer loop"] + [f"vertex {x} {y} {z}" for x, y, z in t] + ["endloop", "endfacet"]
    return ("\n".join(lines + ["endsolid box"]) + "\n").encode()


def obj_quads(size=(4.0, 2.0, 1.0)):
    sx, sy, sz = size
    c = [(x * sx, y * sy, z * sz) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    text = "\n".join(f"v {x} {y} {z}" for x, y, z in c) + "\n"
    text += "\n".join("f " + " ".join(f"{i + 1}/1/1" for i in q) for q in quads) + "\n"
    return text.encode()


def test_box_keeps_its_twelve_edges(tmp_path):
    for name, data in (("a.stl", binary_stl(cube_tris())), ("b.stl", ascii_stl(cube_tris())), ("c.obj", obj_quads())):
        p = tmp_path / name
        p.write_bytes(data)
        m = models.build(p)
        assert len(m["edges"]) // 6 == 12, name           # the diagonals of the faces are flat: gone
        assert max(abs(v) for v in m["edges"]) <= 1000


def test_orientation_longest_forward_flattest_down(tmp_path):
    p = tmp_path / "box.stl"
    p.write_bytes(binary_stl(cube_tris((4.0, 2.0, 1.0))))
    e = models.build(p)["edges"]
    span = [max(e[i::3]) - min(e[i::3]) for i in range(3)]
    assert span[1] > span[0] > span[2]                       # y = length, x = width, z = height
    turned = models.build(p, rotate=[0, 0, 90])["edges"]
    span2 = [max(turned[i::3]) - min(turned[i::3]) for i in range(3)]
    assert span2[0] > span2[1]                               # turned a quarter: now wide along x


def test_big_model_is_thinned_out(tmp_path, monkeypatch):
    # a finely divided sphere: thousands of triangles, few edges after thinning
    tris = []
    n = 60
    pts = [[(math.sin(math.pi * i / n) * math.cos(2 * math.pi * j / n),
             math.sin(math.pi * i / n) * math.sin(2 * math.pi * j / n), math.cos(math.pi * i / n))
            for j in range(n)] for i in range(n + 1)]
    for i in range(n):
        for j in range(n):
            a, b, c, d = pts[i][j], pts[i][(j + 1) % n], pts[i + 1][(j + 1) % n], pts[i + 1][j]
            tris += [(a, b, c), (a, c, d)]
    p = tmp_path / "ball.stl"
    p.write_bytes(binary_stl(tris))
    monkeypatch.setattr(models, "MAX_EDGES", 800)
    m = models.build(p)
    assert 0 < len(m["edges"]) // 6 <= 800
    assert m["triangles"] == len(tris)


def test_broken_and_too_big_files(tmp_path, monkeypatch):
    p = tmp_path / "x.stl"
    p.write_bytes(b"not a model at all")
    with pytest.raises(models.ModelError):
        models.build(p)
    monkeypatch.setattr(models, "MAX_BYTES", 10)
    p.write_bytes(binary_stl(cube_tris()))
    with pytest.raises(models.ModelError):
        models.build(p)


def test_find_by_class_prefix_and_settings(tmp_path):
    (tmp_path / "RSI_Constellation.stl").write_bytes(binary_stl(cube_tris()))
    (tmp_path / "rsi_constellation_taurus.obj").write_bytes(obj_quads())
    (tmp_path / "vulture-print.stl").write_bytes(binary_stl(cube_tris()))
    (tmp_path / "models.yaml").write_text("AEGS_Vulture: {file: vulture-print.stl, rotate: [0, 0, 180]}\n"
                                          "GAMA_Hyun: {file: ../../etc/passwd}\n")
    assert models.find(tmp_path, "RSI_Constellation_Andromeda")[0].name == "RSI_Constellation.stl"
    assert models.find(tmp_path, "RSI_Constellation_Taurus")[0].name == "rsi_constellation_taurus.obj"
    assert models.find(tmp_path, "RSI_Constellationx") is None              # not a variant
    path, rot = models.find(tmp_path, "AEGS_Vulture")
    assert path.name == "vulture-print.stl" and rot == [0.0, 0.0, 180.0]
    assert models.find(tmp_path, "GAMA_Hyun") is None                       # outside models/: refused
    assert models.find(tmp_path, "../secret") is None
    assert models.find(tmp_path / "missing", "AEGS_Vulture") is None


def test_cache_and_reply(tmp_path):
    folder = tmp_path / "models"
    folder.mkdir()
    (folder / "AEGS_Vulture.stl").write_bytes(binary_stl(cube_tris()))
    cache = models.ModelCache(folder, tmp_path / "cache")
    code, body = model_reply(cache, "ship=AEGS_Vulture")
    assert code == 200 and body["file"] == "AEGS_Vulture.stl" and len(body["edges"]) == 72
    assert list((tmp_path / "cache").glob("*.json"))                          # kept on disk
    again = models.ModelCache(folder, tmp_path / "cache")
    assert again.get("AEGS_Vulture")["edges"] == body["edges"]
    assert model_reply(cache, "ship=ANVL_Arrow")[0] == 404
    assert model_reply(cache, "")[0] == 404
    (folder / "ANVL_Arrow.stl").write_bytes(b"junk")
    assert model_reply(cache, "ship=ANVL_Arrow")[0] == 404        # bad file: generic shape
    assert model_reply(None, "ship=AEGS_Vulture")[0] == 404


def test_the_hull_comes_as_triangles_too(tmp_path):
    """The panel fills the hull (its hologram look): 'faces' are the hull's triangles, thinned to at most
    MAX_FACES on a coarser grid, on the same scale as the lines; flat and double ones are dropped."""
    p = tmp_path / "box.stl"
    p.write_bytes(binary_stl(cube_tris()))
    m = models.build(p)
    assert len(m["faces"]) == 12 * 9 and max(abs(v) for v in m["faces"]) <= 1000
    assert set(m["faces"][0::3]) <= set(m["edges"][0::3])                   # the same corners as the lines
    # a round hull of many triangles: thinned until at most 'most' are left
    nu, nv, verts, tris = 40, 30, [], []
    for i in range(nu + 1):
        a = math.pi * i / nu
        verts += [(math.sin(a) * math.cos(2 * math.pi * j / nv) * 5, math.cos(a) * 20,
                   math.sin(a) * math.sin(2 * math.pi * j / nv) * 3) for j in range(nv)]
    for i in range(nu):
        for j in range(nv):
            a, b = i * nv + j, i * nv + (j + 1) % nv
            tris += [(a, b, a + nv), (b, b + nv, a + nv)]
    remap, kept, _pts = models._faces(verts, tris, most=300)
    assert 0 < len(kept) <= 300 and len(remap) == len(verts)
    assert all(len(set(t)) == 3 for t in kept) and len({tuple(sorted(t)) for t in kept}) == len(kept)
    assert len(models._faces(verts, tris)[1]) == len(models._faces(verts, tris, most=models.MAX_FACES)[1]) <= 4000


def test_the_reply_has_the_faces_and_old_cached_models_are_made_again(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="bridge.models")
    folder = tmp_path / "models"
    folder.mkdir()
    (folder / "AEGS_Vulture.stl").write_bytes(binary_stl(cube_tris()))
    cache = models.ModelCache(folder, tmp_path / "cache")
    code, body = model_reply(cache, "ship=AEGS_Vulture")
    assert code == 200 and len(body["faces"]) == 12 * 9
    assert models.ModelCache.OWN_RECIPE == "own-2" and models.ModelCache.GAME_RECIPE == "game-9"
    made = [r.getMessage() for r in caplog.records if r.getMessage().startswith("MD01 ")]
    assert made == [("MD01 OK - Model AEGS_Vulture.stl for AEGS_Vulture (AEGS_Vulture.stl) made: "
                     "12 triangles → 12 edges, 12 filled triangles for the hull and 0 for its parts")]
    (folder / "ANVL_Arrow.stl").write_bytes(b"junk")
    caplog.clear()
    assert model_reply(cache, "ship=ANVL_Arrow")[0] == 404
    fail = [r for r in caplog.records if r.getMessage().startswith("MD01 ")]
    assert len(fail) == 1 and fail[0].levelname == "WARNING"
    assert fail[0].getMessage().startswith("MD01 FAIL - model for ANVL_Arrow could not be made: ")


def test_the_parts_come_as_triangles_too():
    """Gear, weapons, thrusters: each group filled like the hull, at most PART_FACES triangles, on its scale."""
    hull = [(x, y, z) for x in (-1, 1) for y in (-2, 2) for z in (-0.5, 0.5)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = [(q[0], q[1], q[2]) for q in quads] + [(q[0], q[2], q[3]) for q in quads]
    gun = [(x * 0.1 + 0.8, y * 0.4 + 1.5, z * 0.1) for x, y, z in hull]
    out = models.shape(hull, tris, parts=[("weapons", gun, tris), ("weapons", [(-x, y, z) for x, y, z in gun], tris)])
    faces = out["part_faces"]["weapons"]
    assert len(faces) == 24 * 9 and max(abs(v) for v in faces) <= 1000          # two guns of 12 triangles
    assert min(faces[0::3]) < 0 < max(faces[0::3])                              # one left, one right
    assert set(models.PART_FACES) == set(models.PART_EDGES)
    assert sum(models.PART_FACES.values()) <= models.MAX_FACES


def grid_box(x0, x1, y0, y1, z0, z1, n):
    """A box with every face cut into n × n squares (two triangles each): (verts, tris)."""
    verts, tris = [], []

    def face(o, u, v):
        base = len(verts)
        for i in range(n + 1):
            for j in range(n + 1):
                verts.append(tuple(o[k] + u[k] * i / n + v[k] * j / n for k in range(3)))
        for i in range(n):
            for j in range(n):
                a = base + i * (n + 1) + j
                tris.extend([(a, a + n + 1, a + 1), (a + 1, a + n + 1, a + n + 2)])

    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    face((x0, y0, z0), (dx, 0, 0), (0, dy, 0))
    face((x0, y0, z1), (0, dy, 0), (dx, 0, 0))
    face((x0, y0, z0), (0, 0, dz), (dx, 0, 0))
    face((x0, y1, z0), (dx, 0, 0), (0, 0, dz))
    face((x0, y0, z0), (0, dy, 0), (0, 0, dz))
    face((x1, y0, z0), (0, 0, dz), (0, dy, 0))
    return verts, tris


def test_pieces_are_thinned_each_on_its_own_grid(monkeypatch):
    """A small piece against a big one (an engine pod against the Hyūn's hull, 01-01-2027): thinned as one, the
    small one merges into the big one's cells and goes; piece by piece it stays, close to where it touches."""
    a_v, a_t = grid_box(0, 20, 0, 30, 0, 10, 12)
    b_v, b_t = grid_box(20.05, 24, 5, 12, 2, 6, 6)                 # 5 cm beside the big one
    verts = a_v + b_v
    tris = a_t + [(x + len(a_v), y + len(a_v), z + len(a_v)) for x, y, z in b_t]
    owner = [0] * len(a_v) + [1] * len(b_v)

    def of_b(remap, kept):
        from_b = {r for v, r in enumerate(remap) if owner[v] == 1} - {r for v, r in enumerate(remap) if owner[v] == 0}
        return [t for t in kept if set(t) <= from_b]

    remap, kept, _pts = models._faces(verts, tris, 300)
    assert of_b(remap, kept) == []                                  # as one: the small piece is gone
    remap, kept, pts = models._faces_by_piece(verts, tris, owner, 300)
    small = of_b(remap, kept)
    assert len(small) >= models.PIECE_FACES and len(kept) <= 300 + models.PIECE_FACES and len(remap) == len(verts)
    big_x = max(pts[p][0] for t in kept if t not in small for p in t)
    assert min(pts[p][0] for t in small for p in t) - big_x < 1.0   # still beside it

    # a small piece gets a bigger share than by its area alone (the Hyūn's pods: their surface pulled back 0.49 m
    # by area, 0.08 m by area^0.75), the whole about as many
    monkeypatch.setattr(models, "PIECE_SHARE", 1.0)
    remap1, kept1, _p = models._faces_by_piece(verts, tris, owner, 300)
    assert models.PIECE_SHARE == 1.0 and len(of_b(remap1, kept1)) < len(small)
    monkeypatch.undo()
    assert models.PIECE_SHARE == 0.75

    # in shape(): the faces of the hull by piece, and in a pose of the same mesh they move along one for one
    up = [(x, y, z + 1) for x, y, z in verts]
    out = models.shape(verts, tris, owner=owner, poses={"landed": {"verts": up, "tris": tris, "parts": []}})
    assert 0 < len(out["faces"]) // 9 <= models.MAX_FACES
    assert "faces" in out["poses"]["landed"]["morph"] and len(out["poses"]["landed"]["faces"]) == len(out["faces"])


def test_nothing_stretches_when_pieces_move_apart_in_a_pose():
    """Landed, the Hyūn's legs move away from its hull: a point merged from vertices of both lay between them and
    its lines stretched across (01-01-2027). Merged piece by piece, no line or triangle stretches; the same for
    the nodes of one part (a landing leg that folds) with part_owner."""
    a_v, a_t = grid_box(0, 20, 0, 30, 0, 10, 12)
    b_v, b_t = grid_box(20.05, 24, 5, 12, 2, 6, 6)
    verts = a_v + b_v
    tris = a_t + [(x + len(a_v), y + len(a_v), z + len(a_v)) for x, y, z in b_t]
    owner = [0] * len(a_v) + [1] * len(b_v)
    moved = a_v + [(x + 5, y, z) for x, y, z in b_v]               # the small piece 5 m away

    def stretched(out, key="edges", group=None, n=6):
        flat = out[key] if group is None else out[key][group]
        posed = out["poses"]["landed"][key] if group is None else out["poses"]["landed"][key][group]
        runs = [(flat[i:i + n], posed[i:i + n]) for i in range(0, len(flat) - n + 1, n)]
        size = lambda f: max(math.dist(f[j:j + 3], f[k:k + 3]) for j in range(0, n, 3) for k in range(j + 3, n, 3))
        return sum(1 for f, p in runs if size(p) > 2 * size(f) + 20)   # in thousandths of the radius

    pose = {"landed": {"verts": moved, "tris": tris, "parts": []}}
    assert stretched(models.shape(verts, tris, poses=pose)) > 0      # merged as one: lines across the gap
    out = models.shape(verts, tris, poses=pose, owner=owner)
    assert stretched(out) == 0 and stretched(out, "faces", n=9) == 0

    leg = [("legs", verts, tris)]                                  # the same as one part with two nodes
    hull = [(0, 0, 0), (20, 0, 0), (0, 30, 0)]
    pose = {"landed": {"verts": hull, "tris": [(0, 1, 2)], "parts": [("legs", moved, tris)], "part_owner": [owner]}}
    out = models.shape(hull, [(0, 1, 2)], parts=leg, poses=pose, part_owner=[owner])
    assert "legs" in out["poses"]["landed"]["morph"]
    assert stretched(out, "parts", "legs") == 0 and stretched(out, "part_faces", "legs", n=9) == 0
