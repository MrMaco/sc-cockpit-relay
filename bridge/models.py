"""Vehicle models for the panel's wireframe: models/<class>.stl or .obj → a light set of edges.

The panel (dash/model.js) draws the ship you sit in. After python -m bridge.scdata it is the game's own
model of it (bridge/scgeom.py: read from your Data.p4k, kept in cache/), otherwise a generic shape for
the kind of vehicle. Put a model of a ship in the models/ folder, named after its class as the game
reports it (sc_ship, for example AEGS_Vulture.stl), and the panel draws that one instead. A file
whose name is the start of the class works for every variant (RSI_Constellation.stl for
RSI_Constellation_Andromeda and _Taurus). models/models.yaml can point a class to another file and
turn a model that lies the wrong way:

    AEGS_Vulture: {file: vulture-print.stl, rotate: [0, 0, 180]}   # degrees around x, y, z

The flattest side is taken as the bottom and the longest side as the length; 'rotate' turns the
model further from there (for a bike that lies on its side, or a nose that points backwards).

The models are your own files: nothing from the game is shipped with this project. A model of
millions of triangles is thinned out first (vertices on a coarse grid are merged), then only the
edges that make the shape are kept: the outline and the creases (30 degrees and sharper, or finer
ones down to 6 degrees for a smooth model, as long as the drawing stays light).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import struct
import threading
from pathlib import Path
from typing import Any

from . import config

log = logging.getLogger("bridge.models")

SUFFIXES = (".stl", ".obj")
MAX_BYTES = 200 * 1024 * 1024
MAX_TRIANGLES = 3_000_000
MAX_EDGES = 9000
MAX_FACES = 4000                      # the hull's triangles for the filled drawing (the panel's hologram look)
PIECE_FACES = 8                       # at least this many for every piece when they are thinned piece by piece
PIECE_SHARE = 0.75                    # a piece's share of them goes by its area to this power: small pieces get more
GRID = 90                     # cells along the longest side when thinning out
CLASS_OK = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")


class ModelError(Exception):
    pass


# ------------------------------------------------------------------ finding the file
def _settings(folder: Path) -> dict:
    f = folder / "models.yaml"
    if not f.is_file():
        return {}
    try:
        data = config.load_yaml(f) or {}
    except Exception as err:  # noqa: BLE001 - a broken file must not break the panel
        log.warning("models/models.yaml: %s", err)
        return {}
    return data if isinstance(data, dict) else {}


def find(folder: Path, ship_class: str) -> tuple[Path, list[float] | None] | None:
    """The model file for this class and its rotation, or None."""
    if not ship_class or not CLASS_OK.match(ship_class) or not folder.is_dir():
        return None
    cls = ship_class.lower()
    settings = {str(k).lower(): v for k, v in _settings(folder).items()}
    files = {p.stem.lower(): p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUFFIXES}

    def rotation(entry: Any) -> list[float] | None:
        rot = entry.get("rotate") if isinstance(entry, dict) else None
        if isinstance(rot, list) and len(rot) == 3 and all(isinstance(x, (int, float)) for x in rot):
            return [float(x) for x in rot]
        return None

    # the longest name that is the class itself or its start (followed by "_")
    names = sorted(set(settings) | set(files), key=len, reverse=True)
    for name in names:
        if cls != name and not cls.startswith(name + "_"):
            continue
        entry = settings.get(name)
        if isinstance(entry, dict) and entry.get("file"):
            p = (folder / str(entry["file"])).resolve()
            if p.parent != folder.resolve() or not p.is_file() or p.suffix.lower() not in SUFFIXES:
                log.warning("models/models.yaml: %s: file %s not found in models/", name, entry["file"])
                continue
            return p, rotation(entry)
        if name in files:
            return files[name], rotation(entry)
    return None


# ------------------------------------------------------------------ reading
def read_stl(data: bytes) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + count * 50 == len(data):
            if count > MAX_TRIANGLES:
                raise ModelError(f"{count} triangles; at most {MAX_TRIANGLES}")
            verts: list[tuple[float, float, float]] = []
            tris = []
            for rec in struct.iter_unpack("<12fH", data[84:]):
                i = len(verts)
                verts.extend((rec[3:6], rec[6:9], rec[9:12]))
                tris.append((i, i + 1, i + 2))
            return verts, tris
    text = data.decode("ascii", errors="replace")
    if "facet" not in text:
        raise ModelError("not an STL file")
    nums = re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", text)
    if len(nums) // 3 > MAX_TRIANGLES:
        raise ModelError(f"{len(nums) // 3} triangles; at most {MAX_TRIANGLES}")
    try:
        verts = [(float(a), float(b), float(c)) for a, b, c in nums]
    except ValueError as err:
        raise ModelError(f"broken STL: {err}") from err
    return verts, [(i, i + 1, i + 2) for i in range(0, len(verts) - 2, 3)]


def read_obj(data: bytes) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    verts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        if line.startswith("v "):
            parts = line.split()
            try:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
            except (ValueError, IndexError):
                continue
        elif line.startswith("f "):
            idx = []
            for tok in line.split()[1:]:
                try:
                    n = int(tok.split("/")[0])
                except ValueError:
                    continue
                idx.append(n - 1 if n > 0 else len(verts) + n)
            for k in range(1, len(idx) - 1):           # a polygon becomes a fan of triangles
                tris.append((idx[0], idx[k], idx[k + 1]))
            if len(tris) > MAX_TRIANGLES:
                raise ModelError(f"more than {MAX_TRIANGLES} triangles")
    n = len(verts)
    tris = [t for t in tris if all(0 <= i < n for i in t)]
    if not tris:
        raise ModelError("no faces in the OBJ file")
    return verts, tris


def read(path: Path):
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise ModelError(f"{size // (1024 * 1024)} MB; at most {MAX_BYTES // (1024 * 1024)} MB")
    data = path.read_bytes()
    return read_obj(data) if path.suffix.lower() == ".obj" else read_stl(data)


# ------------------------------------------------------------------ turning it the right way
def _rotate(verts, degrees: list[float]):
    rx, ry, rz = (math.radians(d) for d in degrees)
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    out = []
    for x, y, z in verts:
        y, z = y * cx - z * sx, y * sx + z * cx
        x, z = x * cy + z * sy, -x * sy + z * cy
        x, y = x * cz - y * sz, x * sz + y * cz
        out.append((x, y, z))
    return out


def _auto_orient(verts):
    """Flattest side down (z), longest side forward (y)."""
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    ext = [hi[i] - lo[i] for i in range(3)]
    order = sorted(range(3), key=lambda i: ext[i])          # smallest, middle, largest
    up, side, fwd = order[0], order[1], order[2]
    return [(v[side], v[fwd], v[up]) for v in verts]


# ------------------------------------------------------------------ edges
CREASES = (30.0, 20.0, 12.0, 6.0)   # degrees; the lowest that still gives a light drawing is used
GAME_CREASES = (60.0, 45.0) + CREASES   # the game's models are detailed: they may need fewer lines
TARGET_EDGES = 3500


def _merge(verts, grid: int = GRID, cell: float | None = None, owner=None) -> tuple[list[int], list[tuple[float, float, float]]]:
    """Vertices merged on a grid of grid cells along the longest side, or of cells of this size: per vertex
    the point it became (remap), and the points (the middle of the vertices merged into each). owner: the
    piece of every vertex; vertices of two pieces are then never merged. A point of two pieces lies between
    them, and in a pose where they move apart every line to it stretches across the gap: on the Gatac Hyūn
    landed 519 lines up to 14 m between its legs and its hull (01-01-2027)."""
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    longest = max(hi[i] - lo[i] for i in range(3)) or 1.0
    cell = cell or longest / grid
    ids: dict[tuple, int] = {}
    sums: list[list[float]] = []
    remap = []
    pieces = owner if owner is not None and len(owner) == len(verts) else None
    for n, (x, y, z) in enumerate(verts):
        key = (int((x - lo[0]) // cell), int((y - lo[1]) // cell), int((z - lo[2]) // cell))
        if pieces is not None:
            key = (pieces[n], *key)
        i = ids.get(key)
        if i is None:
            i = ids[key] = len(sums)
            sums.append([0.0, 0.0, 0.0, 0])
        s = sums[i]
        s[0] += x
        s[1] += y
        s[2] += z
        s[3] += 1
        remap.append(i)
    return remap, [(s[0] / s[3], s[1] / s[3], s[2] / s[3]) for s in sums]


def _moved(remap: list[int], verts) -> list[tuple[float, float, float]]:
    """The merged points again, for the same vertices in another pose (where they are now)."""
    sums = [[0.0, 0.0, 0.0, 0] for _ in range(max(remap) + 1 if remap else 0)]
    for i, (x, y, z) in zip(remap, verts):
        s = sums[i]
        s[0] += x
        s[1] += y
        s[2] += z
        s[3] += 1
    return [(s[0] / s[3], s[1] / s[3], s[2] / s[3]) if s[3] else (0.0, 0.0, 0.0) for s in sums]


def _folds(tris, remap: list[int], pts) -> list[tuple[float, int, int]]:
    """Every edge between merged points as (angle between its two faces in degrees, point, point); 180 is an
    open edge."""
    seen = set()
    adj: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for a, b, c in tris:
        a, b, c = remap[a], remap[b], remap[c]
        if a == b or b == c or a == c:
            continue
        key = tuple(sorted((a, b, c)))
        if key in seen:
            continue
        seen.add(key)
        pa, pb, pc = pts[a], pts[b], pts[c]
        ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln == 0:
            continue
        n = (nx / ln, ny / ln, nz / ln)
        for e in ((a, b), (b, c), (c, a)):
            adj.setdefault((e[0], e[1]) if e[0] < e[1] else (e[1], e[0]), []).append(n)
    out = []
    for (a, b), normals in adj.items():
        if len(normals) == 1:
            angle = 180.0
        else:
            n0 = normals[0]
            # normals may point either way (faces in any winding): the fold is the smallest angle
            low = min(abs(n0[0] * n[0] + n0[1] * n[1] + n0[2] * n[2]) for n in normals[1:])
            angle = math.degrees(math.acos(max(-1.0, min(1.0, low))))
        out.append((angle, a, b))
    return out


def edges(verts, tris, grid: int = GRID,
          cell: float | None = None) -> list[tuple[float, tuple[float, float, float], tuple[float, float, float]]]:
    """Every edge of the thinned-out mesh with the angle (degrees) between its two faces (180 = an open edge).
    Vertices are merged on a grid of grid cells along the longest side, or of cells of this size."""
    remap, pts = _merge(verts, grid, cell)
    return [(angle, pts[a], pts[b]) for angle, a, b in _folds(tris, remap, pts)]


def pick(lines, target: int = TARGET_EDGES, creases: tuple[float, ...] = CREASES):
    """The edges that make the shape: sharp creases, and finer ones as long as the drawing stays light."""
    chosen = creases[0]
    for crease in creases[1:]:
        if sum(1 for e in lines if e[0] >= crease) > target:
            break
        chosen = crease
    return [(a, b) for angle, a, b in lines if angle >= chosen]


def _longest(lines, most: int):
    if len(lines) > most:                 # still too many: keep the longest
        lines = sorted(lines, key=lambda e: -sum((e[0][i] - e[1][i]) ** 2 for i in range(3)))[:most]
    return lines


def _longest_of(pairs, pts, most: int):
    """The same for edges as (point, point) numbers into pts."""
    if len(pairs) > most:
        pairs = sorted(pairs, key=lambda e: -math.dist(pts[e[0]], pts[e[1]]))[:most]
    return pairs


def _flat(lines, center, radius) -> list[int]:
    """Lines (two points) or triangles (three) as flat ints, in thousandths of the radius from the middle."""
    return [round((p[i] - center[i]) / radius * 1000) for e in lines for p in e for i in range(3)]


def _faces(verts, tris, most: int = MAX_FACES):
    """The hull's triangles for the filled drawing: the vertices merged on a grid coarse enough to leave at most
    `most` (flat and double ones dropped). Returns (remap, triangles as point numbers, points)."""
    grid = GRID
    while True:
        remap, pts = _merge(verts, grid)
        seen: set[tuple[int, int, int]] = set()
        kept = []
        for a, b, c in tris:
            t = (remap[a], remap[b], remap[c])
            if t[0] == t[1] or t[1] == t[2] or t[0] == t[2]:
                continue
            key = tuple(sorted(t))
            if key not in seen:
                seen.add(key)
                kept.append(t)
        if len(kept) <= most or grid <= 12:
            return remap, kept[:most], pts
        grid = int(grid * 0.8)


def _area(verts, t) -> float:
    a, b, c = (verts[i] for i in t)
    u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    w = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    return 0.5 * math.sqrt((u[1] * w[2] - u[2] * w[1]) ** 2 + (u[2] * w[0] - u[0] * w[2]) ** 2
                           + (u[0] * w[1] - u[1] * w[0]) ** 2)


def _faces_by_piece(verts, tris, owner, most: int = MAX_FACES):
    """As _faces, with every piece (owner: the piece of each vertex, a node of the ship or one part) thinned on its
    own grid, with a share of `most` by its area to the power PIECE_SHARE (at least PIECE_FACES). Thinned as
    one, vertices of two pieces merge into one cell and whatever lies between them goes: on the Gatac Hyūn the
    engine pods then floated 1.5 m from the hull they touch (a trial on 01-01-2027; piece by piece 3 to 7 cm).
    A share by area alone left the pods so few triangles that their coarse grid pulled their surface back half
    a metre (cell means); by area^0.75 8 cm, as with twice the triangles. Returns (remap, triangles as point
    numbers, points) for all vertices, as _faces does."""
    by: dict[int, list] = {}
    for t in tris:
        by.setdefault(owner[t[0]], []).append(t)
    areas = {k: sum(_area(verts, t) for t in ts) ** PIECE_SHARE for k, ts in by.items()}
    total = sum(areas.values()) or 1.0
    remap = [-1] * len(verts)
    pts: list = []
    kept: list = []
    for k in sorted(by):
        ts = by[k]
        used = sorted({i for t in ts for i in t})
        local = {v: n for n, v in enumerate(used)}
        l_remap, l_kept, l_pts = _faces([verts[i] for i in used], [(local[a], local[b], local[c]) for a, b, c in ts],
                                        max(PIECE_FACES, round(most * areas[k] / total)))
        base = len(pts)
        pts.extend(l_pts)
        for v, r in zip(used, l_remap):
            remap[v] = base + r
        kept.extend((a + base, b + base, c + base) for a, b, c in l_kept)
    if -1 in remap:                                      # vertices of no triangle: one point of their own
        spare = len(pts)
        pts.append(verts[remap.index(-1)])
        remap = [spare if r < 0 else r for r in remap]
    return remap, kept, pts


# The parts of a game model (bridge/scgeom.py) in groups, so the panel can show what the ship does;
# at most this many lines per group (as many as the hull's TARGET_EDGES for all of them together).
PART_EDGES = {"body": 600, "gear": 500, "legs": 500, "vtol": 400, "main": 400, "mav": 500, "weapons": 1000}
# and at most this many filled triangles per group, like the hull's (MAX_FACES), so the panel fills them too
PART_FACES = {"body": 800, "gear": 500, "legs": 500, "vtol": 300, "main": 300, "mav": 400, "weapons": 800}
PART_CELL = 0.6                       # parts are small: merged on a finer grid than the hull's
NOZZLES = ("main", "vtol")            # where their exhaust comes out: main to the back, vtol down


def shape(verts, tris, creases: tuple[float, ...] = CREASES, parts=(), poses=None, owner=None, part_owner=None) -> dict:
    """{'edges': flat list of ints (x1,y1,z1,x2,y2,z2 ... in thousandths of the radius), 'faces': the hull's
    triangles the same way (x1,y1,z1,x2,y2,z2,x3,y3,z3 ..., at most MAX_FACES: the panel fills them), 'triangles',
    'grid'};
    parts [(group, verts, tris)] add 'parts' {group: edges}, 'part_faces' {group: triangles, at most PART_FACES}
    and 'nozzles' {group: [x, y, z, r] per part}.
    poses {'landed': {'verts', 'tris', 'parts', 'turn'?}, ...}: the same ship in other poses (bridge/scgeom.py),
    as 'poses' {'landed': {'edges', 'parts', 'nozzles'}} on the same scale and middle, so they lie on
    top of each other.

    Where a pose is the same mesh with its vertices moved (the game's poses are), its lines are the same
    lines as in flight, in the same order, so the panel can move the drawing from one to the other while
    the gear goes out: its 'morph' lists what follows ('edges', and the groups of parts). A ship that
    stands on its tail when landed (scgeom.stance: 'turn', a turn about x) then gets its lines before that
    turn and 'turn' [angle in radians, y, z] (the move in thousandths), for the panel to turn it as well;
    without 'morph' the pose comes as it is drawn. The faces follow the same way ('faces' in 'morph'; a group's
    part_faces with its lines).

    owner: the piece (node) of every hull vertex (bridge/scgeom.py GameModels.load): the faces are then thinned
    and the lines merged piece by piece (_faces_by_piece, _merge), as the parts always are, one part at a time;
    part_owner: per part the node of every vertex of it (a landing leg that folds), so that it is by node too. A
    pose has its own 'part_owner'."""
    if not tris:
        raise ModelError("no triangles")
    base = _lines(verts, tris, creases, parts, owner, part_owner)
    others = {}
    for name, p in (poses or {}).items():
        try:
            others[name] = _pose(base, p, creases)
        except ModelError as err:
            log.info("pose %s left out: %s", name, err)
    # the middle and the size: of the hull and what is always on it (not the legs), in every pose as drawn
    pts = []
    for made in (base, *others.values()):
        lines, groups = made["lines"], made["groups"]
        turn = made.get("turn")
        drawn = [p for e in lines for p in e] + [p for g, ls in groups.items() if g not in ("gear", "legs")
                                                 for e in ls for p in e]
        pts += _turned(turn, drawn) if turn else drawn
    center = [(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2 for i in range(3)]
    radius = max(math.dist(p, center) for p in pts) or 1.0
    out = _packed(base, center, radius)
    out.update({"triangles": len(tris) + sum(len(t) for _g, _v, t in parts or ()), "grid": base["grid"]})
    if others:
        out["poses"] = {name: _packed(made, center, radius) for name, made in others.items()}
    return out


def _x_turn(m) -> float | None:
    """The angle (radians) of a 3 × 4 matrix that only turns about x (no move), else None."""
    if m is None or len(m) != 12:
        return None
    c, s = m[5], m[9]
    plain = (abs(m[0] - 1) < 1e-6 and max(abs(m[i]) for i in (1, 2, 3, 4, 7, 8, 11)) < 1e-6
             and abs(m[6] + s) < 1e-6 and abs(m[10] - c) < 1e-6)
    return math.atan2(s, c) if plain else None


def _turned(turn: float, pts):
    c, s = math.cos(turn), math.sin(turn)
    return [(x, c * y - s * z, s * y + c * z) for x, y, z in pts]


def _gather(parts, part_owner=None):
    """The parts per group as one mesh each ({group: (verts, tris, the piece of every vertex)}: the part, or the
    part and its node with part_owner), and where the exhaust comes out."""
    by_group: dict[str, tuple[list, list, list]] = {}
    nozzles: dict[str, list] = {}
    for n, (group, pverts, ptris) in enumerate(parts or ()):
        if not ptris:
            continue
        gv, gt, go = by_group.setdefault(group, ([], [], []))
        base = len(gv)
        gv.extend(pverts)
        nodes = part_owner[n] if part_owner is not None and n < len(part_owner) else None
        go.extend([n * 100000 + k for k in nodes] if nodes is not None and len(nodes) == len(pverts)
                  else [n * 100000] * len(pverts))
        gt.extend((a + base, b + base, c + base) for a, b, c in ptris)
        if group in NOZZLES:
            lo = [min(v[i] for v in pverts) for i in range(3)]
            hi = [max(v[i] for v in pverts) for i in range(3)]
            mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
            if group == "main":     # the back of the thruster, as wide as it is
                nozzles.setdefault(group, []).append((mid[0], lo[1], mid[2], max(hi[0] - lo[0], hi[2] - lo[2]) / 2))
            else:                   # the bottom of it
                nozzles.setdefault(group, []).append((mid[0], mid[1], lo[2], max(hi[0] - lo[0], hi[1] - lo[1]) / 2))
    return by_group, nozzles


def _lines(verts, tris, creases, parts, owner=None, part_owner=None) -> dict:
    """One pose in metres: {'lines', 'grid', 'groups' {group: lines}, 'nozzles' {group: [(x, y, z, r)]},
    'faces', 'group_faces' {group: triangles}, 'keys'}: keys {'edges' or a group: (remap, edges as point
    numbers, vertex count); 'faces' or group + ':faces': the same for triangles}, to draw the same lines
    and triangles in another pose (_pose)."""
    if not tris:
        raise ModelError("no triangles")
    grid = GRID
    remap, pts = _merge(verts, grid, owner=owner)
    pairs = pick(_folds(tris, remap, pts), creases=creases)
    while len(pairs) > MAX_EDGES and grid > 20:
        grid = int(grid * 0.75)
        remap, pts = _merge(verts, grid, owner=owner)
        pairs = pick(_folds(tris, remap, pts), creases=creases)
    pairs = _longest_of(pairs, pts, MAX_EDGES)
    if not pairs:
        raise ModelError("no edges found")
    keys = {"edges": (remap, pairs, len(verts))}
    f_remap, f_tris, f_pts = (_faces_by_piece(verts, tris, owner) if owner is not None and len(owner) == len(verts)
                              else _faces(verts, tris))
    keys["faces"] = (f_remap, f_tris, len(verts))
    longest = max(max(v[i] for v in verts) - min(v[i] for v in verts) for i in range(3)) or 1.0
    cell = longest / grid * PART_CELL
    by_group, nozzles = _gather(parts, part_owner)
    groups, group_faces = {}, {}
    for group, (gv, gt, go) in by_group.items():
        most = PART_EDGES.get(group, 400)
        g_remap, g_pts = _merge(gv, cell=cell, owner=go)
        found = _longest_of(pick(_folds(gt, g_remap, g_pts), target=most, creases=creases), g_pts, most * 3 // 2)
        if found:
            groups[group] = [(g_pts[a], g_pts[b]) for a, b in found]
            keys[group] = (g_remap, found, len(gv))
            pf_remap, pf_tris, pf_pts = _faces_by_piece(gv, gt, go, PART_FACES.get(group, 300))
            if pf_tris:
                group_faces[group] = [(pf_pts[a], pf_pts[b], pf_pts[c]) for a, b, c in pf_tris]
                keys[group + ":faces"] = (pf_remap, pf_tris, len(gv))
    return {"lines": [(pts[a], pts[b]) for a, b in pairs], "grid": grid, "groups": groups, "nozzles": nozzles,
            "keys": keys, "cell": cell, "faces": [(f_pts[a], f_pts[b], f_pts[c]) for a, b, c in f_tris],
            "group_faces": group_faces}


def _pose(base: dict, p: dict, creases) -> dict:
    """Another pose: the same lines as base where its mesh is the same (morph), else lines of its own."""
    verts, tris, parts = p["verts"], p["tris"], p.get("parts") or ()
    angle = _x_turn(p.get("turn"))
    if p.get("turn") is not None and angle is not None:
        verts = _turned(-angle, verts)                         # back to before the turn, to follow flight
        parts = [(g, _turned(-angle, v), t) for g, v, t in parts]
    key = base["keys"]["edges"]
    if not tris or len(verts) != key[2]:
        own = _lines(p["verts"], p["tris"], creases, p.get("parts") or ())    # as it is drawn, turn and all
        own.pop("keys")
        return own
    pts = _moved(key[0], verts)
    made = {"lines": [(pts[a], pts[b]) for a, b in key[1]], "grid": base["grid"], "groups": {}, "morph": ["edges"],
            "group_faces": {}}
    by_group, made["nozzles"] = _gather(parts, p.get("part_owner"))
    for group, (gv, gt, go) in by_group.items():
        g_key = base["keys"].get(group)
        if g_key is not None and len(gv) == g_key[2]:
            g_pts = _moved(g_key[0], gv)
            made["groups"][group] = [(g_pts[a], g_pts[b]) for a, b in g_key[1]]
            made["morph"].append(group)
            pf_key = base["keys"].get(group + ":faces")
            if pf_key is not None:                                 # its triangles move along, one for one
                pf_pts = _moved(pf_key[0], gv)
                made["group_faces"][group] = [(pf_pts[a], pf_pts[b], pf_pts[c]) for a, b, c in pf_key[1]]
            continue
        most = PART_EDGES.get(group, 400)
        g_remap, g_pts = _merge(gv, cell=base["cell"], owner=go)
        found = _longest_of(pick(_folds(gt, g_remap, g_pts), target=most, creases=creases), g_pts, most * 3 // 2)
        if found:
            made["groups"][group] = [(g_pts[a], g_pts[b]) for a, b in found]
            _pf_remap, pf_tris, pf_pts = _faces_by_piece(gv, gt, go, PART_FACES.get(group, 300))
            if pf_tris:
                made["group_faces"][group] = [(pf_pts[a], pf_pts[b], pf_pts[c]) for a, b, c in pf_tris]
    f_key = base["keys"].get("faces")
    if f_key is not None and len(verts) == f_key[2]:               # the same triangles, moved with the mesh
        f_pts = _moved(f_key[0], verts)
        made["faces"] = [(f_pts[a], f_pts[b], f_pts[c]) for a, b, c in f_key[1]]
        made["morph"].append("faces")
    if p.get("turn") is not None:
        if angle is None:                                      # a turn the panel cannot follow: drawn turned
            m = p["turn"]
            move = lambda pts: [(m[0] * x + m[1] * y + m[2] * z + m[3], m[4] * x + m[5] * y + m[6] * z + m[7],
                                 m[8] * x + m[9] * y + m[10] * z + m[11]) for x, y, z in pts]
            made["lines"] = [tuple(move(e)) for e in made["lines"]]
            made["groups"] = {g: [tuple(move(e)) for e in ls] for g, ls in made["groups"].items()}
            made["nozzles"] = {g: [(*move([n[:3]])[0], n[3]) for n in ns] for g, ns in made["nozzles"].items()}
            if made.get("faces"):
                made["faces"] = [tuple(move(t)) for t in made["faces"]]
            made["group_faces"] = {g: [tuple(move(t)) for t in ts] for g, ts in made["group_faces"].items()}
        else:
            made["turn"] = angle
    return made


def _packed(made: dict, center, radius) -> dict:
    out = {"edges": _flat(made["lines"], center, radius)}
    if made.get("faces"):
        out["faces"] = _flat(made["faces"], center, radius)
    if made["groups"]:
        out["parts"] = {g: _flat(ls, center, radius) for g, ls in made["groups"].items()}
    if made.get("group_faces"):
        out["part_faces"] = {g: _flat(ts, center, radius) for g, ts in made["group_faces"].items()}
    if made["nozzles"]:
        scale = lambda n: [round((n[i] - center[i]) / radius * 1000) for i in range(3)] + [round(n[3] / radius * 1000)]
        out["nozzles"] = {g: [scale(n) for n in ns] for g, ns in made["nozzles"].items()}
    if made.get("morph"):
        out["morph"] = made["morph"]
    if made.get("turn") is not None:
        # turned about x through the origin in metres = turned about x and moved, on the panel's scale
        c, s = math.cos(made["turn"]), math.sin(made["turn"])
        ty = (c * center[1] - s * center[2] - center[1]) / radius * 1000
        tz = (s * center[1] + c * center[2] - center[2]) / radius * 1000
        out["turn"] = [round(made["turn"], 5), round(ty), round(tz)]
    return out


def build(path: Path, rotate: list[float] | None = None) -> dict:
    """An own model file as edges: {'file', 'edges', 'triangles', 'grid'}."""
    verts, tris = read(path)
    if not tris:
        raise ModelError("no triangles")
    verts = _auto_orient(verts)
    if rotate:
        verts = _rotate(verts, rotate)
    return {"file": path.name, **shape(verts, tris)}


def build_game(game, ship_class: str) -> dict:
    """The game's own model (bridge/scgeom.py) as edges; it already lies the right way."""
    m = game.load(ship_class)
    owner = m.get("owner")
    return {"file": m["file"], "name": m["name"], "source": "game",
            "pieces": m.get("pieces", 0), "part_pieces": m.get("part_pieces", 0),
            "thinned": len(set(owner)) if owner else 0,
            **shape(m["verts"], m["tris"], GAME_CREASES, m.get("parts") or (), m.get("poses"), owner,
                    m.get("part_owner"))}


class ModelCache:
    """Built models in memory and in cache/models/, so a big file is only worked through once.
    An own file in models/ comes first; without one, the game's own model when there is one (game:
    a bridge.scgeom.GameModels, after python -m bridge.scdata)."""

    GAME_RECIPE = "game-9"           # change when the way game models are drawn changes (4: poses that move; 5: faces;
                                     # 6: the parts' faces; 7: the faces thinned piece by piece; 8: the lines too,
                                     # and the parts by node; 9: small pieces a bigger share)
    OWN_RECIPE = "own-2"             # the same for a model of your own (2: faces)

    def __init__(self, folder: Path, cache_dir: Path, game=None):
        self.folder = Path(folder)
        self.cache_dir = Path(cache_dir)
        self.game = game
        self._mem: dict[str, dict] = {}
        self._lock = threading.Lock()

    def get(self, ship_class: str) -> dict | None:
        found = find(self.folder, ship_class)
        if found is not None:
            path, rotate = found
            st = path.stat()
            key = f"{self.OWN_RECIPE}:{path.name}:{st.st_size}:{st.st_mtime_ns}:{rotate}"
            return self._cached(key, f"Model {path.name} for {ship_class}", lambda: build(path, rotate))
        if self.game is None or not CLASS_OK.match(ship_class or ""):
            return None
        made_from = self.game.key(ship_class)
        if made_from is None:
            return None
        return self._cached(f"{self.GAME_RECIPE}:{made_from}", f"Game model for {ship_class}",
                            lambda: build_game(self.game, ship_class))

    def _cached(self, made_from: str, what: str, make) -> dict:
        key = hashlib.sha1(made_from.encode()).hexdigest()[:16]
        with self._lock:
            if key in self._mem:
                return self._mem[key]
            disk = self.cache_dir / f"{key}.json"
            try:
                model = json.loads(disk.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.info("%s: working through it…", what)
                model = make()
                heavier = (f"; {model['pieces'] + model.get('part_pieces', 0)} pieces from heavier versions (hull "
                           f"{model['pieces']}, parts {model.get('part_pieces', 0)}); hull thinned in "
                           f"{model.get('thinned', 0)} pieces") if "pieces" in model else ""
                log.info("MD01 OK - %s (%s) made: %d triangles → %d edges, %d filled triangles for the hull and %d "
                         "for its parts%s", what, model["file"], model["triangles"], len(model["edges"]) // 6,
                         len(model.get("faces") or ()) // 9,
                         sum(len(f) for f in (model.get("part_faces") or {}).values()) // 9, heavier)
                try:
                    self.cache_dir.mkdir(parents=True, exist_ok=True)
                    disk.write_text(json.dumps(model, separators=(",", ":")), encoding="utf-8")
                except OSError as err:
                    log.debug("model cache not written: %s", err)
            self._mem[key] = model
            return model
