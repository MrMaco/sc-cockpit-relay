"""Ship shapes from the game files: the meshes the game's own holograms are made of.

The mobiGlas and the ship's displays show a hologram of your vehicle: that is the vehicle's own
geometry drawn with a hologram material (VehicleComponentParams.augmentedRealityMaterial). This module
reads that geometry from Data.p4k, so the panel can draw the ship you sit in without a file of your own.

A vehicle's geometry (SGeometryResourceParams in the game database: Objects/Spaceships/Ships/ANVL/
Arrow/ANVL_Arrow.cga) comes in CryEngine's "#ivo" format, as a pair of files:
  .cga   the node tree: every part (body, nose, wing_left ...) with its place on the ship
  .cgam  the mesh: indices, and vertices as int16 per axis within the mesh's box, per part
         (submesh) the node it belongs to; _lod1/_lod2/_lod3 are lighter versions.
Each part's vertices are in the part's own space; its node's world matrix puts it on the ship.
Axes as in the game: x to the right, y forward, z up.

Thrusters, guns, turrets and the landing gear are items with geometry of their own, put on the ship
at its hardpoints (nodes of the ship's .cga) by its default loadout: see "the parts on the hardpoints"
below. A landing leg that folds is a skinned mesh (.skin/.skinm, positions as floats).

python -m bridge.scdata notes in cache/sc/vehicles.json which vehicle has which model and where its
files are in Data.p4k; the bridge reads just those files when you take a seat (bridge/models.py),
from the lightest version (LOD) that still has the shape, with the pieces (nodes) that version leaves out
taken from heavier versions (completed()). Nothing of it leaves your machine.
"""
from __future__ import annotations

import hashlib
import json
import mmap
import logging
import math
import re
import struct
from pathlib import Path
from typing import Callable

from .gamedb import GameDB, components as _components

log = logging.getLogger("bridge.scgeom")

SIG = b"#ivo"
CH_NODES = 0x70697FDA          # the node tree (in the .cga)
CH_SKIN = 0xB8757777           # the mesh (in the .cgam)
S_INDICES = 0xEECDC168
S_VERTS = 0xB3A70D5E           # 16 bytes: position (3 × int16), then normal and uv
S_VERTS_F = 0x91329AE9         # skinned meshes (.skinm): 20 bytes, position (3 × float), colour and uv
STREAMS = {S_INDICES, S_VERTS, 0x38A581FE, 0xEE057252, 0x9D51C5EE, 0x91329AE9, 0xD9EED421, 0x677C7B23,
           0x6ECA3708, 0xB95E9A1B, 0x9CF3F615}
NODE_SIZE = 208
SUBMESH_SIZE = 48
MAX_LOD = 9
MIN_TRIANGLES = 8000           # the lightest LOD with at least this many triangles is drawn
PART_TRIANGLES = 400           # the same for a part (a thruster, a gun, a landing leg)
FILE = "vehicles.json"
VERSION = 2
MODEL_VERSION = 3       # how a model is put together (bumped: the cached models are made again); 2: leg turns;
                        # 3: pieces that the drawn version leaves out, from heavier versions (completed())
IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)


class GeometryError(Exception):
    pass


def chunks(data: bytes) -> list[tuple[int, int, int]]:
    """(type, start, end) of every chunk of an #ivo file."""
    if len(data) < 16 or data[:4] != SIG:
        raise GeometryError("not an #ivo file")
    _sig, _ver, count, table = struct.unpack_from("<4sIII", data, 0)
    if count > 10000 or table + 16 * count > len(data):
        raise GeometryError("broken chunk table")
    out = [struct.unpack_from("<IIQ", data, table + 16 * i) for i in range(count)]
    starts = sorted(o for _t, _v, o in out)
    result = []
    for kind, _ver, start in out:
        later = [s for s in starts if s > start]
        result.append((kind, start, later[0] if later else len(data)))
    return result


def _chunk(data: bytes, kind: int) -> tuple[int, int]:
    for k, start, end in chunks(data):
        if k == kind:
            return start, end
    raise GeometryError(f"no chunk {kind:#010x}")


def node_matrices(cga: bytes) -> list[tuple[float, ...]]:
    """World matrix (3 × 4, row by row: rotation and translation) of every node of a .cga."""
    start, end = _chunk(cga, CH_NODES)
    count = struct.unpack_from("<I", cga, start + 4)[0]
    if not 0 < count < 20000 or start + 48 + NODE_SIZE * count > end:
        raise GeometryError("unexpected node table")
    out = []
    for i in range(count):
        m = struct.unpack_from("<12f", cga, start + 48 + NODE_SIZE * i + 16)
        det = (m[0] * (m[5] * m[10] - m[6] * m[9]) - m[1] * (m[4] * m[10] - m[6] * m[8])
               + m[2] * (m[4] * m[9] - m[5] * m[8]))
        if not 0.5 < abs(det) < 2.0:                     # a part may be scaled a little, never more
            raise GeometryError(f"node {i}: not a transform (determinant {det:.3g})")
        out.append(m)
    return out


def node_names(cga: bytes) -> list[str]:
    """The name of every node of a .cga, in the order of node_matrices (hardpoint_thruster_main ...).
    After the node records: 16 bytes, two tables of 16-bit numbers (their lengths in the header's
    fourth and fifth number), then the names, each ended by a zero (their size in the sixth)."""
    start, end = _chunk(cga, CH_NODES)
    head = struct.unpack_from("<12I", cga, start)
    count = head[1]
    at = start + 48 + NODE_SIZE * count + 16 + 2 * (head[3] + head[4])
    if not 0 < count < 20000 or at + head[5] > end:
        raise GeometryError("unexpected node table")
    names = bytes(cga[at:at + head[5]]).split(b"\0")
    if len(names) < count:
        raise GeometryError(f"{len(names)} node names for {count} nodes")
    return [n.decode("utf-8", "replace") for n in names[:count]]


def nodes(cga: bytes, worlds=None) -> dict[str, tuple[float, ...]]:
    """Node name (in lower case) -> its matrix; the first of a name counts. worlds: another pose (posed())."""
    out: dict[str, tuple[float, ...]] = {}
    for name, m in zip(node_names(cga), worlds or node_matrices(cga)):
        out.setdefault(name.lower(), m)
    return out


def node_tree(cga: bytes) -> tuple[list[str], list[tuple[float, ...]], list[tuple[float, ...]], list[int]]:
    """(names, world matrices, local matrices, parent index or -1) of every node of a .cga. A node
    record has its world matrix at 16, its matrix relative to its parent at 64 (both 3 × 4, row by row)
    and the index of its parent at 132 (0xFFFF: none)."""
    start, end = _chunk(cga, CH_NODES)
    names = node_names(cga)
    worlds = node_matrices(cga)
    locals_, parents = [], []
    for i in range(len(worlds)):
        rec = start + 48 + NODE_SIZE * i
        locals_.append(struct.unpack_from("<12f", cga, rec + 64))
        parent = struct.unpack_from("<H", cga, rec + 132)[0]
        parents.append(parent if parent < len(worlds) and parent != i else -1)
    return names, worlds, locals_, parents


def quat_matrix(q, p) -> tuple[float, ...]:
    """The 3 × 4 matrix of a rotation (quaternion x, y, z, w) and a position."""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    return (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), p[0],
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), p[1],
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), p[2])


def posed(cga: bytes, pose: dict[str, tuple]) -> list[tuple[float, ...]]:
    """The world matrix of every node with some nodes in another pose: node name -> (rotation or None,
    position or None) relative to its parent (bridge/scanim.py); the nodes under a node follow it."""
    if not pose:
        return node_matrices(cga)
    names, worlds, locals_, parents = node_tree(cga)
    moved = {}
    for i, name in enumerate(names):
        if name in pose and i not in moved:
            moved[i] = pose[name]
    out: list[tuple[float, ...] | None] = [None] * len(worlds)

    def world(i: int, depth: int = 0) -> tuple[float, ...]:
        if out[i] is not None:
            return out[i]
        local = locals_[i]
        if i in moved:
            q, p = moved[i]
            here = (local[3], local[7], local[11])
            local = quat_matrix(q, p or here) if q is not None else local[:3] + (p[0],) + local[4:7] + (p[1],) + local[8:11] + (p[2],)
        par = parents[i]
        if par < 0 or depth > 200:
            # a root keeps its own place; one that moves turns about it
            out[i] = worlds[i] if i not in moved else compose(_unlocal(worlds[i], locals_[i]), local)
        else:
            out[i] = compose(world(par, depth + 1), local)
        return out[i]

    for i in range(len(worlds)):
        world(i)
    return out


def _unlocal(world, local) -> tuple[float, ...]:
    """world × local⁻¹: where a root's local matrix counts from."""
    return compose(world, invert(local))


def invert(m) -> tuple[float, ...]:
    """The inverse of a 3 × 4 matrix (rotation and translation)."""
    a, b, c, d, e, f, g, h, i = m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g) or 1.0
    r = ((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
         (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
         (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det)
    t = (m[3], m[7], m[11])
    return (r[0], r[1], r[2], -(r[0] * t[0] + r[1] * t[1] + r[2] * t[2]),
            r[3], r[4], r[5], -(r[3] * t[0] + r[4] * t[1] + r[5] * t[2]),
            r[6], r[7], r[8], -(r[6] * t[0] + r[7] * t[1] + r[8] * t[2]))


def compose(a, b) -> tuple[float, ...]:
    """The 3 × 4 matrix that does b, then a."""
    return tuple(
        sum(a[r * 4 + k] * b[k * 4 + c] for k in range(3)) + (a[r * 4 + 3] if c == 3 else 0.0)
        for r in range(3) for c in range(4))


def apply(m, verts) -> list[tuple[float, float, float]]:
    return [(m[0] * x + m[1] * y + m[2] * z + m[3], m[4] * x + m[5] * y + m[6] * z + m[7],
             m[8] * x + m[9] * y + m[10] * z + m[11]) for x, y, z in verts]


def mesh(cgam: bytes) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]], list[tuple[int, int, int]]]:
    """(vertices in their part's space, triangles, submeshes as (node, first vertex, vertex count))."""
    start, end = _chunk(cgam, CH_SKIN)
    _flags, _x, nv, ni, ns = struct.unpack_from("<5I", cgam, start)
    if not nv or not ni or ns > 100000:
        raise GeometryError("empty mesh")
    lo = struct.unpack_from("<3f", cgam, start + 48)
    hi = struct.unpack_from("<3f", cgam, start + 60)
    half = [(hi[k] - lo[k]) / 2 for k in range(3)]
    mid = [(hi[k] + lo[k]) / 2 for k in range(3)]
    # the streams follow the submesh table; find the first one (the table's place differs a little)
    pos = None
    for o in range(start + 72, min(end - 8, start + 72 + 4096 + SUBMESH_SIZE * ns), 4):
        magic, size = struct.unpack_from("<II", cgam, o)
        if magic in STREAMS and size in (2, 4, 8, 12, 16, 20, 24) and o - SUBMESH_SIZE * ns >= start + 72:
            pos = o
            break
    if pos is None:
        raise GeometryError("no data streams found")
    raw_subs = _submesh_table(cgam, start, pos, ns, nv, ni)
    streams: dict[int, tuple[int, int]] = {}
    while pos + 8 <= end:
        magic, size = struct.unpack_from("<II", cgam, pos)
        if size == 0 or size > 64:
            break
        count = ni if magic == S_INDICES else nv
        streams[magic] = (pos + 8, size)
        pos = (pos + 8 + count * size + 7) // 8 * 8
    vstream = S_VERTS if S_VERTS in streams else S_VERTS_F
    if S_INDICES not in streams or vstream not in streams:
        raise GeometryError(f"unknown vertex format (streams {[f'{m:#010x}' for m in streams]})")
    io, isize = streams[S_INDICES]
    if isize not in (2, 4) or io + ni * isize > end:
        raise GeometryError("broken index stream")
    idx = struct.unpack_from(f"<{ni}{'H' if isize == 2 else 'I'}", cgam, io)
    vo, vsize = streams[vstream]
    if vo + nv * vsize > end or (vstream == S_VERTS_F and vsize not in (16, 20)):
        raise GeometryError("broken vertex stream")
    verts = []
    if vstream == S_VERTS_F and vsize == 20:              # floats, in metres
        for i in range(nv):
            verts.append(struct.unpack_from("<3f", cgam, vo + vsize * i))
    else:
        for i in range(nv):
            x, y, z = struct.unpack_from("<3h", cgam, vo + vsize * i)
            verts.append((x / 32767 * half[0] + mid[0], y / 32767 * half[1] + mid[1], z / 32767 * half[2] + mid[2]))
    # indices count from a base vertex that starts over now and then (16 bits cannot reach past 65535):
    # a run of submeshes shares one base, and a submesh whose indices do not fit the current base starts a new one
    tris: list[tuple[int, int, int]] = []
    subs = []
    base = 0
    for _mat, node, first, count, fv, _z, nvx in raw_subs:
        seg = idx[first:first + count]
        if not seg or first + count > ni:
            continue
        lo_i, hi_i = min(seg), max(seg)
        if not (fv <= lo_i + base and hi_i + base < fv + nvx):
            base = fv - lo_i
        if hi_i + base >= nv or lo_i + base < 0:
            continue
        subs.append((node, fv, nvx))
        tris.extend((seg[i] + base, seg[i + 1] + base, seg[i + 2] + base) for i in range(0, count - count % 3, 3))
    return verts, tris, subs


def _submesh_table(cgam: bytes, start: int, pos: int, ns: int, nv: int, ni: int) -> list[tuple]:
    """The submesh table: right before the first stream, or 8 bytes further away in some files (the kap
    combat light arms and helmet: 8 bytes more between the table and the streams, proef 24-12-2026). Another
    place is taken only when the usual one does not add up and that one does: every submesh inside the
    mesh, a whole number of triangles, all of them together the mesh's indices."""
    def read(table: int) -> list[tuple]:
        return [struct.unpack_from("<HHIIIII", cgam, table + SUBMESH_SIZE * i) for i in range(ns)]

    def adds_up(subs: list[tuple]) -> bool:
        return bool(subs) and all(count and count % 3 == 0 and first + count <= ni and fv + nvx <= nv
                                  for _m, _n, first, count, fv, _z, nvx in subs) \
            and sum(s[3] for s in subs) == ni

    usual = pos - SUBMESH_SIZE * ns
    first = read(usual)
    if adds_up(first):
        return first
    for shift in (-8, 8, -16, 16):
        table = usual + shift
        if table >= start + 72 and table + SUBMESH_SIZE * ns <= len(cgam):
            other = read(table)
            if adds_up(other):
                return other
    return first


DAMAGED = re.compile(r"(_dmg|_damaged?|_destroyed)(_|\d|$)", re.I)   # what a part looks like when it is shot off


def model(cga: bytes, cgam: bytes, worlds=None, meshed=None) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """The whole vehicle: every part put in its place (x right, y forward, z up, in metres). Parts on a
    node for the damaged look (…_dmg) are left out: they lie on top of the whole one. worlds: the node
    matrices of another pose (posed()); meshed: mesh(cgam) when it is already read."""
    nodes = worlds or node_matrices(cga)
    try:
        names = node_names(cga)
    except GeometryError:
        names = []
    verts, tris, subs = meshed or mesh(cgam)
    out = list(verts)
    hidden = bytearray(len(verts))
    for node, first, count in subs:
        if node >= len(nodes):
            raise GeometryError(f"submesh of node {node}, the tree has {len(nodes)}")
        if node < len(names) and DAMAGED.search(names[node]):
            end = min(first + count, len(verts))
            hidden[first:end] = b"\x01" * max(0, end - first)
            continue
        m = nodes[node]
        for v in range(first, min(first + count, len(verts))):
            x, y, z = verts[v]
            out[v] = (m[0] * x + m[1] * y + m[2] * z + m[3],
                      m[4] * x + m[5] * y + m[6] * z + m[7],
                      m[8] * x + m[9] * y + m[10] * z + m[11])
    if any(hidden):
        tris = [t for t in tris if not (hidden[t[0]] or hidden[t[1]] or hidden[t[2]])]
    return out, tris


def _owners(count: int, subs) -> list[int]:
    """Per vertex the node it belongs to (-1: none)."""
    owner = [-1] * count
    for node, first, n in subs:
        owner[first:min(first + n, count)] = [node] * max(0, min(first + n, count) - first)
    return owner


def completed(versions, names=()) -> tuple[tuple[list, list, list], int]:
    """One mesh from versions of it (as mesh() gives them): the first, the one that is drawn, as it is, with
    every piece (node) that only heavier versions have, from the lightest of those. A light version (LOD)
    leaves pieces out: on the Gatac Hyūn lod5 has 22 of the 130 nodes of the hull, without the arms that
    hold its engines or the mounts of its guns (a trial on 01-01-2027). Pieces of the damaged look (names,
    DAMAGED) are not taken. Returns the mesh and how many pieces were taken from heavier versions."""
    verts, tris, subs = (list(x) for x in versions[0])
    owner = _owners(len(verts), subs)
    have = {owner[t[0]] for t in tris if owner[t[0]] >= 0}
    added = 0
    for v2, t2, s2 in versions[1:]:
        owner2 = _owners(len(v2), s2)
        new: dict[int, list] = {}
        for t in t2:
            node = owner2[t[0]]
            if node < 0 or node in have or (node < len(names) and DAMAGED.search(names[node])):
                continue
            new.setdefault(node, []).append(t)
        for node, ts in sorted(new.items()):
            first = len(verts)
            moved: dict[int, int] = {}
            for t in ts:
                for v in t:
                    if v not in moved:
                        moved[v] = len(verts)
                        verts.append(v2[v])
            tris.extend((moved[a], moved[b], moved[c]) for a, b, c in ts)
            subs.append((node, first, len(verts) - first))
            have.add(node)
            added += 1
    return (verts, tris, subs), added


def triangles(cgam: bytes) -> int:
    """Number of triangles of a mesh file, from its header."""
    start, _end = _chunk(cgam, CH_SKIN)
    return struct.unpack_from("<I", cgam, start + 12)[0] // 3


def mesh_names(geometry: str) -> list[str]:
    """Objects/…/ANVL_Arrow.cga -> its possible mesh files, lightest first (…_lod9.cgam … _lod1, …ANVL_Arrow.cgam).
    A .cgf has .cgfm files, a skinned mesh (.skin, a landing leg that folds) .skinm files."""
    low = geometry.lower()
    base = geometry[:-4] if low.endswith((".cga", ".cgf")) else geometry[:-5] if low.endswith(".skin") else geometry
    ext = {".cga": "cgam", ".cgf": "cgfm", "skin": "skinm"}.get(low[-4:], "cgam")
    return [f"{base}_lod{n}.{ext}" for n in range(MAX_LOD, 0, -1)] + [f"{base}.{ext}"]


# ---------------------------------------------------------------- the parts on the hardpoints
# Thrusters, guns, turrets, missile racks and the landing gear are items of their own: the vehicle's
# default loadout (SEntityComponentDefaultLoadoutParams) names an item per item port, the item has its
# own geometry, and the port is a node of the vehicle's .cga (a helper: hardpoint_thruster_main) where
# the item goes; an item can have ports of its own (a gimbal and its gun). The landing gear is in the
# vehicle's landing system (VehicleLandingGearSystem: per leg a node and a geometry). Items inside the
# hull (power plant, coolers, shield generators ...) are left out. Each part goes in a group, so the
# panel can show what the ship does: gear (legs that go into the hull) and legs (that stay outside),
# vtol, main and mav (manoeuvring and retro) thrusters, weapons, and body (modules, pods, fuel tanks).
PART_GROUPS = {
    "MainThruster": "main", "ManneuverThruster": "mav",
    "WeaponGun": "weapons", "WeaponMining": "weapons", "WeaponAttachment": "weapons", "Turret": "weapons",
    "TurretBase": "weapons", "MissileLauncher": "weapons", "Missile": "weapons", "WeaponDefensive": "weapons",
    "UtilityTurret": "weapons", "ToolArm": "weapons", "TractorBeam": "weapons", "SalvageHead": "weapons",
    "Bomb": "weapons", "BombLauncher": "weapons", "EMP": "weapons", "QuantumInterdictionGenerator": "weapons",
    "WeaponMount": "weapons", "GroundVehicleMissileLauncher": "weapons", "TowingBeam": "weapons",
    "Module": "body", "AttachedPart": "body", "ExternalFuelTank": "body", "Container": "body",
}
GROUPS = ("body", "gear", "legs", "vtol", "main", "mav", "weapons")
SHAPES = (".cga", ".cgf", ".skin")
MAX_DEPTH = 4                  # ports in ports in ports: a turret, its gimbal, its gun, the gun's barrel


def _geometry(g: dict) -> str:
    return str((((g.get("Geometry") or {}).get("Geometry") or {}).get("Geometry") or {}).get("path") or "")


class _Items:
    """Items of the game database by class name or reference: (type, geometry, own loadout entries), through the
    run's reader of the game database (bridge/gamedb.py)."""

    def __init__(self, dc, db: GameDB | None = None):
        self.dc = dc
        self.db = db or GameDB(dc)
        self.memo: dict[str, tuple[str, str, list] | None] = {}

    def get(self, entry: dict) -> tuple[str, str, list] | None:
        name = str(entry.get("entityClassName") or "")
        ref = entry.get("entityClassReference")
        key = name or str((ref or {}).get("_ref") if isinstance(ref, dict) else ref or "")
        if not key:
            return None
        if key not in self.memo:
            self.memo[key] = self._read(name, ref)
        return self.memo[key]

    def _read(self, name: str, ref) -> tuple[str, str, list] | None:
        rec = self.db.entity(name) if name else self.db.record(ref, 0)
        if rec is None:
            return None
        ptrs = _components(rec)
        geometry = ""
        kind = str(self.db.attach(ptrs).get("Type") or "")
        if kind not in PART_GROUPS:
            return (kind, "", [])                  # inside the hull: nothing more needed
        if "SGeometryResourceParams" in ptrs:
            geometry = _geometry(self.db.part(ptrs, "SGeometryResourceParams", 5) or {})
        return (kind, geometry, loadout_entries(self.dc, ptrs, self.db))


def loadout_entries(dc, ptrs: dict[str, int], db: GameDB | None = None) -> list:
    """The default loadout of an entity: its entries ({itemPortName, entityClassName, loadout ...})."""
    return (db or GameDB(dc)).loadout(ptrs, 4 + 3 * MAX_DEPTH)


def parts(items: _Items, entries: list) -> list[list]:
    """[group, parent (index in this list, -1: the vehicle), port, geometry] of every outside item."""
    out: list[list] = []

    def walk(entries, parent: int, depth: int) -> None:
        for e in entries or []:
            port = str(e.get("itemPortName") or "")
            item = items.get(e) if port else None
            if item is None or item[0] not in PART_GROUPS:
                continue
            kind, geometry, own = item
            group = PART_GROUPS[kind]
            if group in ("main", "mav") and "vtol" in port.lower():
                group = "vtol"
            elif group == "main" and "retro" in port.lower():
                group = "mav"
            i = len(out)
            out.append([group, parent, port, _norm(geometry) if geometry.lower().endswith(SHAPES) else ""])
            if depth < MAX_DEPTH:
                walk(((e.get("loadout") or {}).get("entries") if isinstance(e.get("loadout"), dict) else None) or own,
                     i, depth + 1)

    walk(entries, -1, 0)
    # an item without a shape of its own only counts as the place of its children
    keep = [bool(p[3]) for p in out]
    for i in range(len(out) - 1, -1, -1):
        if keep[i] and out[i][1] >= 0:
            keep[out[i][1]] = True
    new_index, kept = {}, []
    for i, p in enumerate(out):
        if keep[i]:
            new_index[i] = len(kept)
            kept.append([p[0], new_index.get(p[1], -1), p[2], p[3]])
    return kept


def landing_gear(dc, ref, skin_of: Callable[[str], list[str]] | None = None) -> list[list]:
    """The legs of a landing system as parts: [group, -1, node, geometry]. A leg drawn as a character
    (.cdf: a skinned mesh with bones, to fold it) is its .skin (skin_of reads the .cdf)."""
    rec = dc.find(ref, depth=4) if ref else None
    out = []
    for g in (rec or {}).get("gears") or []:
        if not isinstance(g, dict):
            continue
        bone = str(g.get("bone") or "")
        path = str((g.get("geometry") or {}).get("path") or "")
        group = "legs" if g.get("alwaysVisible") else "gear"
        shapes = skin_of(path) if path.lower().endswith(".cdf") and skin_of else [path]
        for shape in shapes:
            if bone and shape.lower().endswith(SHAPES):
                out.append([group, -1, bone, _norm(shape)])
    return out


def leg_turns(dc, ref) -> dict[str, list[float]]:
    """How each landing leg turns on its bone: {bone: [x, y, z]} in degrees, from the landing system's
    spring.rotationalOffset, for the legs where that is not nothing: only the Gatac ships that stand on
    their tail (Syulen -90° about x, Hyūn -73.2°), whose legs would otherwise lie along the ground. (The
    spring's offset is where the spring pushes, not where the leg is drawn: left out.)"""
    rec = dc.find(ref, depth=4) if ref else None
    out: dict[str, list[float]] = {}
    for g in (rec or {}).get("gears") or []:
        if not isinstance(g, dict) or not g.get("bone"):
            continue
        rot = (g.get("spring") or {}).get("rotationalOffset") or {}
        turn = [round(float(rot.get(k) or 0), 4) for k in "xyz"]
        if any(turn):
            out[str(g["bone"])] = turn
    return out


def turn_matrix(turn) -> tuple[float, ...]:
    """A 3 × 4 matrix from [x, y, z] (leg_turns): the turn in degrees about x, then y, then z (as the
    game's Ang3); a fourth to sixth number would be an offset."""
    x, y, z, *off = [float(v) for v in turn] + [0.0] * (6 - len(turn))
    cx, sx = math.cos(math.radians(x)), math.sin(math.radians(x))
    cy, sy = math.cos(math.radians(y)), math.sin(math.radians(y))
    cz, sz = math.cos(math.radians(z)), math.sin(math.radians(z))
    rx = (1, 0, 0, 0, 0, cx, -sx, 0, 0, sx, cx, 0)
    ry = (cy, 0, sy, 0, 0, 1, 0, 0, -sy, 0, cy, 0)
    rz = (cz, -sz, 0, 0, sz, cz, 0, 0, 0, 0, 1, 0)
    m = compose(rz, compose(ry, rx))
    return (*m[0:3], off[0], *m[4:7], off[1], *m[8:11], off[2])


def cdf_skins(cdf: bytes) -> list[str]:
    """The skinned meshes a character file (.cdf, CryXmlB) puts on its bones."""
    from .scdata import cryxml_to_element

    root = cryxml_to_element(cdf)
    return [a.get("Binding", "") for a in root.iter("Attachment")
            if a.get("Type") == "CA_SKIN" and a.get("Binding", "").lower().endswith(".skin")]


# ---------------------------------------------------------------- which vehicle has which geometry
def vehicles(dc, names: dict[str, str], read: Callable[[str], bytes | None] | None = None,
             db: GameDB | None = None) -> dict[str, dict]:
    """Every vehicle in the game database (an entity with VehicleComponentParams) with its geometry
    file, its name from global.ini (keys in lower case), its box, how it moves and its parts. read:
    a file from Data.p4k by its name (for the landing legs' .cdf files)."""
    vc = dc.struct_index.get("VehicleComponentParams")
    geo = dc.struct_index.get("SGeometryResourceParams")
    anim = dc.struct_index.get("SAnimationControllerParams")
    out: dict[str, dict] = {}
    if vc is None or geo is None:
        return out
    items = _Items(dc, db or GameDB(dc, names))

    def skin_of(path: str) -> list[str]:
        data = read(path) if read else None
        try:
            return cdf_skins(data) if data else []
        except Exception as err:  # noqa: BLE001 - one odd file must not stop the rest
            log.debug("%s: %s", path, err)
            return []

    for _i, cls, ptrs in items.db.entities():          # only the component pointers: quick
        if "VehicleComponentParams" not in ptrs or "SGeometryResourceParams" not in ptrs:
            continue
        v = items.db.part(ptrs, "VehicleComponentParams", 2)
        path = _geometry(items.db.part(ptrs, "SGeometryResourceParams", 5))
        if not path.lower().endswith((".cga", ".cgf")):
            continue
        box = v.get("maxBoundingBoxSize") or {}
        name = names.get(str(v.get("vehicleName") or "").lstrip("@").lower(), "")
        found = parts(items, loadout_entries(dc, ptrs, items.db)) + landing_gear(dc, v.get("landingSystem"), skin_of)
        try:
            turns = leg_turns(dc, v.get("landingSystem"))
        except (KeyError, ValueError, TypeError) as err:
            log.debug("%s: %s", cls, err)
            turns = {}
        adb = ""
        if anim is not None and "SAnimationControllerParams" in ptrs:
            adb = str(dc.instance(anim, ptrs["SAnimationControllerParams"], depth=1).get("AnimationDatabase") or "")
        try:
            also = landing_also(dc, ptrs) if adb else []
        except (KeyError, ValueError, IndexError, TypeError, AttributeError) as err:
            log.debug("%s: %s", cls, err)
            also = []
        out[cls] = {
            "geometry": path.replace("\\", "/"),
            "name": " ".join(name.replace("\\n", " ").split()),
            "box": [round(float(box.get(k) or 0), 2) for k in "xyz"],
            "kind": str(v.get("movementClass") or ""),
            "parts": found,
            **({"animations": adb.replace("\\", "/")} if adb else {}),
            **({"landing_also": also} if also else {}),
            **({"leg_turns": turns} if turns else {}),
        }
    return out


def landing_also(dc, ptrs: dict) -> list[str]:
    """The animations a vehicle plays by itself once its landing gear is out, besides the gear's own: its
    interaction state machine (SInteractionStateMachineParams) has states that follow the gear's state
    (an AggregateStateModifier over the LandingGearStateModifier's deploying or deployed state), and
    each state plays a sequence (SEntityComponentSequencerParams) of animation tasks. The Gatac Hyūn
    opens its cargo bay that way when it lands (Cargobay_LandingOverride_Open: cargo_deploy). A state
    that closes or retracts something is left out; from such a state the states that follow by
    themselves count too (two steps at most)."""
    machine_at = ptrs.get("SInteractionStateMachineParams")
    if machine_at is None:
        return []
    S = dc.struct_index

    def get(ptr, depth: int = 3) -> dict | None:
        if not isinstance(ptr, dict) or "_ptr" not in ptr or ptr["_ptr"] not in S:
            return None
        return dc.instance(S[ptr["_ptr"]], ptr["_inst"], depth)

    machine = dc.instance(S["SInteractionStateMachineParams"], machine_at, depth=6)
    gear: set[int] = set()
    mods = [m for st in machine.get("StateTypes") or [] for m in st.get("StateModifiers") or [] if isinstance(m, dict)]
    for m in mods:
        if m.get("_type") == "LandingGearStateModifier":
            gear |= {m[k]["_inst"] for k in ("deploying", "deployed") if isinstance(m.get(k), dict)}
    todo = []
    for m in mods:
        if m.get("_type") == "AggregateStateModifier":
            for agg in m.get("aggregateStateParams") or []:
                states = {p["_inst"] for p in agg.get("aggregateStates") or [] if isinstance(p, dict)}
                if states & gear and isinstance(agg.get("state"), dict):
                    todo.append((agg["state"], 0))
    names: list[str] = []
    seen: set[int] = set()
    while todo:
        ptr, step = todo.pop(0)
        if ptr["_inst"] in seen:
            continue
        seen.add(ptr["_inst"])
        state = get(ptr) or {}
        if any(w in str(state.get("StateName") or "").lower() for w in ("clos", "retract")):
            continue
        sequence = get(state.get("EnterStatePlaySequence"), 4) or {}
        for entry in sequence.get("taskEntries") or []:
            tasks = [entry.get("task"), *(entry.get("dependentTasks") or [])] if isinstance(entry, dict) else []
            for t in tasks:
                task = t if isinstance(t, dict) and "animationName" in t else get(t, 1)
                name = str((task or {}).get("animationName") or "")
                if name and name not in names and not any(w in name.lower() for w in ("close", "retract")):
                    names.append(name)
        if step < 2:
            todo += [(tr["NextState"], step + 1) for tr in state.get("Interactions") or []
                     if isinstance(tr, dict) and isinstance(tr.get("NextState"), dict)]
    return names


def _norm(name: str) -> str:
    return name.lower().replace("\\", "/")


def index(entries, found: dict[str, dict], p4k_size: int, build: str = "") -> dict:
    """vehicles.json: per vehicle its name, model and parts, per model where its files are in Data.p4k
    ([name, offset, packed size, size, method]; the meshes lightest first; no node file for a .skin)."""
    want: dict[str, tuple[str, int]] = {}
    shapes = {v["geometry"] for v in found.values()}
    shapes |= {p[3] for v in found.values() for p in v.get("parts", ()) if p[3]}
    for geometry in shapes:
        key = _norm(geometry)
        if not key.endswith(".skin"):
            want[_norm("data/" + geometry)] = (key, -1)
        for n, mesh_file in enumerate(mesh_names(geometry)):
            want[_norm("data/" + mesh_file)] = (key, n)
    files: dict[str, dict] = {}
    for e in entries:
        hit = want.get(_norm(e.name))
        if hit is None:
            continue
        key, n = hit
        f = files.setdefault(key, {"cga": None, "meshes": {}})
        place = [e.name, e.offset, e.csize, e.usize, e.method]
        if n < 0:
            f["cga"] = place
        else:
            f["meshes"][n] = place
    models = {k: {"cga": f["cga"], "meshes": [f["meshes"][n] for n in sorted(f["meshes"])]}
              for k, f in files.items() if (f["cga"] or k.endswith(".skin")) and f["meshes"]}
    vehicles = {}
    for cls, v in sorted(found.items()):
        if _norm(v["geometry"]) not in models:
            continue
        # a part whose files are missing is drawn as nothing, but still holds its children
        kept = [[g, parent, port, geometry if geometry in models else ""]
                for g, parent, port, geometry in v.get("parts", ())]
        vehicles[cls] = {**v, "geometry": _norm(v["geometry"]), "parts": kept}
    return {"version": VERSION, "build": build, "p4k_size": p4k_size, "vehicles": vehicles, "files": models}


def write(data: dict, out_dir: Path) -> Path:
    path = Path(out_dir) / FILE
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return path


# ---------------------------------------------------------------- reading them back while the bridge runs
_TOKEN = re.compile(rb'"(?:[^"\\]|\\.)*"|[{}\[\]:]')       # strings, ':' and brackets (not numbers or commas)


def _places(buf, deep=("vehicles", "files")) -> tuple[dict, dict]:
    """Where the members of the root JSON object are in buf (bytes or mmap): ({key: (start, end)},
    {deep key: {member: (start, end)}}). Reads no value, so it builds nothing big."""
    root: dict = {}
    sections: dict = {}
    stack: list[int] = []
    open_member: dict[int, list] = {}        # depth -> [key, start, where it goes]
    last = None                              # the last string: a key when a ':' follows
    section = None
    for m in _TOKEN.finditer(buf):
        c = buf[m.start()]
        depth = len(stack)
        if c == 0x22:                                          # "
            last = m.span()
            continue
        if c == 0x3A:                                          # :
            if last and (depth == 1 or (depth == 2 and section is not None)):
                key = json.loads(bytes(buf[last[0]:last[1]]).decode("utf-8"))
                prev = open_member.get(depth)
                if prev:
                    prev[2][prev[0]] = (prev[1], buf.rfind(b",", prev[1], last[0]))
                open_member[depth] = [key, m.end(), root if depth == 1 else sections[section]]
            last = None
            continue
        last = None
        if c in (0x7B, 0x5B):                                  # { [
            if depth == 1 and c == 0x7B and open_member.get(1) and open_member[1][0] in deep:
                section = open_member[1][0]
                sections[section] = {}
            stack.append(c)
            continue
        if c == 0x7D and depth in open_member:                 # } closes the object of these members
            key, start, where = open_member.pop(depth)
            where[key] = (start, m.start())
            if depth == 2:
                section = None
        if not stack:
            raise ValueError("not one JSON object")
        stack.pop()
    return root, sections


class GameModels:
    """The game's own model of a vehicle, through vehicles.json. p4k: where Data.p4k is now (the
    game folder from config.yaml); its size must still be the one vehicles.json was made from.

    vehicles.json is some 12 MB, well over 100 MB as Python objects: so only where each vehicle and each
    file list is in it stays in memory, and find() reads the one it needs from the file."""

    def __init__(self, index_file: Path, p4k: Callable[[], Path | None]):
        self.index_file = Path(index_file)
        self._p4k = p4k
        self._data: dict | None = None          # version, build, p4k_size, and where vehicles and files are
        self._lower: dict[str, str] = {}
        self._stamp = None
        self._said: set[str] = set()

    def _say(self, text: str) -> None:
        if text not in self._said:
            self._said.add(text)
            log.info("%s", text)

    def _index(self) -> dict | None:
        try:
            st = self.index_file.stat()
        except OSError:
            return None
        stamp = (st.st_size, st.st_mtime_ns)
        if stamp != self._stamp:
            self._stamp, self._data, self._lower = stamp, None, {}
            try:
                with open(self.index_file, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
                    top, sections = _places(buf)
                    data = {k: json.loads(bytes(buf[a:b])) for k, (a, b) in top.items() if k not in sections}
                data.update(vehicles=sections.get("vehicles"), files=sections.get("files"))
            except (OSError, ValueError, IndexError) as err:
                self._say(f"{self.index_file.name}: {err}")
                return None
            if (data.get("version") == VERSION
                    and isinstance(data.get("vehicles"), dict) and isinstance(data.get("files"), dict)):
                self._data = data
                self._lower = {k.lower(): k for k in data["vehicles"]}
            else:
                self._say(f"{self.index_file.name}: made by another version; run python -m bridge.scdata again")
        return self._data

    def _read(self, kind: str, key) -> dict | None:
        """One vehicle (kind 'vehicles') or one file list ('files') from vehicles.json."""
        data = self._index()
        where = (data or {}).get(kind, {}).get(key) if key is not None else None
        if where is None:
            return None
        start, end = where
        try:
            with open(self.index_file, "rb") as f:
                f.seek(start)
                return json.loads(f.read(end - start).decode("utf-8"))
        except (OSError, ValueError) as err:
            self._say(f"{self.index_file.name}: {err}")
            return None

    def classes(self) -> set[str] | None:
        """Every vehicle class in the game files (lower case), or None without a vehicles.json."""
        return set(self._lower) if self._index() else None

    def find(self, ship_class: str) -> tuple[str, dict, dict] | None:
        """(class in the game database, vehicle, its files) for the class or the longest that it starts with."""
        data = self._index()
        if not data or not ship_class:
            return None
        cls = ship_class.lower()
        key = self._lower.get(cls)
        if key is None:
            starts = [k for k in self._lower if cls.startswith(k + "_")]
            key = self._lower[max(starts, key=len)] if starts else None
        if key is None:
            return None
        vehicle = self._read("vehicles", key)
        files = self._read("files", vehicle.get("geometry")) if vehicle else None
        return (key, vehicle, files) if files else None

    def p4k(self) -> Path | None:
        data = self._index()
        path = self._p4k()
        if data is None or path is None or not Path(path).is_file():
            return None
        if Path(path).stat().st_size != data.get("p4k_size"):
            self._say("Data.p4k has changed since vehicles.json was made (a patch?): the panel draws generic "
                      "shapes until you run python -m bridge.scdata again")
            return None
        return Path(path)

    def key(self, ship_class: str) -> str | None:
        """What the model is made from, for the cache; None when there is no game model to read."""
        found = self.find(ship_class)
        if found is None or self.p4k() is None:
            return None
        _cls, vehicle, files = found
        made = f"m{MODEL_VERSION};" + ";".join(f"{f[0]}@{f[1]}:{f[3]}" for f in [files["cga"], *files["meshes"]])
        parts = json.dumps([vehicle.get("parts") or [], vehicle.get("poses") or {}, vehicle.get("part_poses") or {},
                            vehicle.get("leg_turns") or {}], separators=(",", ":"))
        return f"{made};parts:{hashlib.sha1(parts.encode()).hexdigest()[:12]}"

    def load(self, ship_class: str) -> dict:
        """{'verts', 'tris', 'file', 'name', 'class', 'parts', 'owner'} of the vehicle, from the lightest mesh with
        enough triangles; parts: [(group, verts, tris)] of every part that could be placed, in ship space;
        owner: the node of every vertex (the same in every pose), so it can be thinned piece by piece.
        With the game's poses (vehicles.json 'poses', bridge/scanim.py) this is the ship in flight, and
        'poses' has {'landed': {'verts', 'tris', 'parts'}, 'vtol': {...}} as well; a landed ship that stands
        on its tail is in it turned, with that turn as 'turn' (stance)."""
        from .scdata import read_entries

        found = self.find(ship_class)
        path = self.p4k()
        if found is None or path is None:
            raise GeometryError(f"no game model for {ship_class}")
        cls, vehicle, files = found
        cga, = read_entries(path, [_entry(files["cga"])])
        meshes = files["meshes"]
        for k, place in enumerate(meshes):
            data, = read_entries(path, [_entry(place)])
            if triangles(data) >= MIN_TRIANGLES:
                break
        versions = [mesh(data)]
        for heavier in read_entries(path, [_entry(m) for m in meshes[k + 1:]]) if k + 1 < len(meshes) else ():
            try:
                versions.append(mesh(heavier))
            except (GeometryError, struct.error) as err:
                log.debug("%s: a heavier version not read (%s)", cls, err)
        try:
            names = node_names(cga)
        except GeometryError:
            names = []
        meshed, pieces = completed(versions, names)
        parts = vehicle.get("parts") or []
        part_pieces = 0
        try:
            shapes = self._part_shapes(path, parts)
            part_pieces = sum(shapes[4].values()) if shapes and len(shapes) > 4 else 0
        except (GeometryError, OSError, ValueError, KeyError, IndexError, struct.error) as err:
            log.info("%s: the parts could not be placed (%s); the hull alone is drawn", cls, err)
            shapes = None
        made = {}
        turns = {port.lower(): turn_matrix(t) for port, t in (vehicle.get("leg_turns") or {}).items()}
        for state, pose, part_pose in states(vehicle.get("poses"), vehicle.get("part_poses")):
            try:
                worlds = posed(cga, pose)
                verts, tris = model(cga, None, worlds, meshed)
                hull = nodes(cga, worlds)
            except (GeometryError, ValueError, IndexError, struct.error) as err:
                if state != "flight":
                    log.info("%s: pose %s left out (%s)", cls, state, err)
                    continue
                verts, tris = model(cga, None, None, meshed)
                try:
                    hull = nodes(cga)
                except GeometryError:
                    hull = {}
            files_of: list[str] = []
            placed = self._place(parts, hull, *self._posed_parts(shapes, part_pose), turns, files_of) if shapes else []
            node_of = shapes[5] if shapes and len(shapes) > 5 else {}
            turn = stance(verts, placed) if state == "landed" else None
            if turn is not None:
                verts = apply(turn, verts)
                placed = [(g, apply(turn, v), t) for g, v, t in placed]
            made[state] = {"verts": verts, "tris": tris, "parts": placed,
                           "part_owner": [node_of.get(g) for g in files_of]}    # the node of every vertex of a part
            if turn is not None:
                made[state]["turn"] = turn              # already turned; the panel can turn it bit by bit
        flight = made.pop("flight")
        owner = _owners(len(meshed[0]), meshed[2])         # the piece (node) of every hull vertex, in every pose
        return {**flight, "file": place[0].replace("\\", "/").rsplit("/", 1)[-1],
                "name": vehicle.get("name") or cls.replace("_", " "), "class": cls, "poses": made,
                "pieces": pieces, "part_pieces": part_pieces,
                "owner": owner if len(owner) == len(flight["verts"]) else None}

    @staticmethod
    def _posed_parts(shapes: tuple, part_pose: dict) -> tuple[dict, dict]:
        """The parts' shapes and nodes with some parts in another pose (their own landing legs, say)."""
        made, maps, node_files, meshes = shapes[:4]
        if not part_pose:
            return made, maps
        made, maps = dict(made), dict(maps)
        for g, pose in part_pose.items():
            if g not in node_files or g not in made:
                continue
            try:
                worlds = posed(node_files[g], pose)
                m = meshes[g]                           # completed() made it, or the file when that failed
                made[g] = model(node_files[g], m, worlds) if isinstance(m, bytes) else model(node_files[g], None, worlds, m)
                maps[g] = nodes(node_files[g], worlds)
            except (GeometryError, ValueError, IndexError, struct.error) as err:
                log.debug("%s: %s", g, err)
        return made, maps

    def _part_shapes(self, path: Path, parts: list) -> tuple[dict, dict, dict, dict, dict, dict]:
        """Every part's shape (in its own space) and its nodes, read once for every pose; the files they
        come from (.cga, and its mesh as completed() made it), to put a part in another pose; per part
        file how many pieces came from heavier versions; and per part file the node of every vertex."""
        from .scdata import read_entries

        data = self._index() or {}
        known = data.get("files") or {}
        shapes = sorted({p[3] for p in parts if p[3] in known})
        if not parts or not shapes:
            return {}, {}, {}, {}, {}, {}
        files = {g: self._read("files", g) for g in shapes}
        with_nodes = [g for g in shapes if files[g]["cga"]]
        node_files = dict(zip(with_nodes, read_entries(path, [_entry(files[g]["cga"]) for g in with_nodes])))
        # per shape the lightest mesh with enough triangles: read in rounds, lightest first
        meshes: dict[str, bytes] = {}
        step = dict.fromkeys(shapes, 0)
        todo = shapes
        while todo:
            got = read_entries(path, [_entry(files[g]["meshes"][step[g]]) for g in todo])
            again = []
            for g, mesh_file in zip(todo, got):
                meshes[g] = mesh_file
                if triangles(mesh_file) < PART_TRIANGLES and step[g] + 1 < len(files[g]["meshes"]):
                    step[g] += 1
                    again.append(g)
            todo = again
        # a part with nodes: the pieces its drawn version leaves out, from heavier versions (completed())
        later = [(g, m) for g in with_nodes for m in files[g]["meshes"][step[g] + 1:]]
        heavier: dict[str, list] = {}
        for (g, _m), got in zip(later, read_entries(path, [_entry(m) for _g, m in later]) if later else ()):
            heavier.setdefault(g, []).append(got)
        meshed: dict[str, tuple] = {}
        added: dict[str, int] = {}
        for g in with_nodes:
            try:
                versions = [mesh(meshes[g])]
                for more in heavier.get(g, ()):
                    try:
                        versions.append(mesh(more))
                    except (GeometryError, struct.error):
                        continue
                try:
                    names = node_names(node_files[g])
                except GeometryError:
                    names = []
                meshed[g], added[g] = completed(versions, names)
            except (GeometryError, struct.error) as err:
                log.debug("%s: %s", g, err)
        made: dict[str, tuple[list, list]] = {}
        maps: dict[str, dict] = {}
        for g in shapes:
            try:
                if g in node_files:
                    made[g] = model(node_files[g], None, None, meshed[g]) if g in meshed else model(node_files[g], meshes[g])
                    maps[g] = nodes(node_files[g])
                else:                                   # a skinned mesh: already where its bones are
                    v, t, _subs = mesh(meshes[g])
                    made[g] = (v, t)
            except GeometryError as err:
                log.debug("%s: %s", g, err)
        node_of = {g: _owners(len(m[0]), m[2]) for g, m in meshed.items()}      # per part file: the node of each vertex
        return made, maps, node_files, {**meshes, **meshed}, added, node_of

    @staticmethod
    def _place(parts: list, hull: dict, made: dict, maps: dict, turns: dict | None = None,
               files_of: list | None = None) -> list[tuple[str, list, list]]:
        """The parts on the hull's ports (and on each other's), in ship space. turns: per port (lower
        case) a 3 × 4 matrix the part turns by on it (a landing leg's spring.rotationalOffset); files_of
        gets the file of every part placed, in the same order."""
        turns = turns or {}
        where: list[tuple[float, ...] | None] = []
        out = []
        for group, parent, port, g in parts:
            if parent < 0 or parent >= len(where):
                m = hull.get(port.lower())
                place = m                              # a port the vehicle does not have: left out
                if place is not None and port.lower() in turns:
                    place = compose(place, turns[port.lower()])   # a landing leg's own turn on its bone
            elif where[parent] is None:
                place = None
            else:
                above = parts[parent][3]
                m = maps.get(above, {}).get(port.lower())
                place = compose(where[parent], m) if m else where[parent]
            if place is not None and g and mirrored(port, g) and _det(place) > 0:
                place = compose(place, MIRROR_X)       # unless the port is a mirror itself
            where.append(place)
            if place is not None and g in made and group in GROUPS:
                v, t = made[g]
                out.append((group, apply(place, v), t))
                if files_of is not None:
                    files_of.append(g)
        return out


def states(poses: dict | None, part_poses: dict | None = None) -> list[tuple[str, dict, dict]]:
    """The poses to draw, from vehicles.json: 'poses' {'gear': {node: [q0, p0, q1, p1]}, 'vtol': ...}
    moves nodes of the hull, 'part_poses' {'gear': {part geometry: {node: [...]}}, 'vtol': ...} nodes of
    parts (landing legs with their own skeleton). [(name, hull pose, {part geometry: pose})]: flight
    (everything before), landed (the gear after) and vtol (VTOL after); landed and vtol only when
    something moves for them."""
    poses = poses if isinstance(poses, dict) else {}
    part_poses = part_poses if isinstance(part_poses, dict) else {}

    def take(moves, end: int) -> dict:
        if not isinstance(moves, dict):
            return {}
        return {node: (v[2 * end], v[2 * end + 1]) for node, v in moves.items()
                if isinstance(v, list) and len(v) == 4 and (v[2 * end] is not None or v[2 * end + 1] is not None)}

    def merge(into: dict, moves: dict) -> None:
        for node, (q, p) in moves.items():         # a node both move: rotation and position each from the
            old = into.get(node, (None, None))       # pose that is drawn, else from the other
            into[node] = (q if q is not None else old[0], p if p is not None else old[1])

    def state(gear: int, vtol: int, first: str) -> tuple[dict, dict]:
        ends = {"gear": gear, "vtol": vtol}
        order = [w for w in ("gear", "vtol") if w != first] + [first]
        hull: dict = {}
        parts: dict[str, dict] = {}
        for which in order:
            merge(hull, take(poses.get(which), ends[which]))
            for g, moves in (part_poses.get(which) or {}).items():
                merge(parts.setdefault(g, {}), take(moves, ends[which]))
        return hull, {g: p for g, p in parts.items() if p}

    out = [("flight", *state(0, 0, "gear"))]
    if poses.get("gear") or part_poses.get("gear"):
        out.append(("landed", *state(1, 0, "gear")))
    if poses.get("vtol") or part_poses.get("vtol"):
        out.append(("vtol", *state(0, 1, "vtol")))
    return out


LEGS = ("gear", "legs")
STANCE_POINTS = 4000           # hull points looked at to see whether it rests on its legs
STANCE_SLACK = 0.06            # how far (of its size) the hull may reach past the plane under the feet
STANCE_UPRIGHT = 45            # degrees: a ship this far from level stands on its tail; less: drawn level


def stance(verts, parts) -> tuple[float, ...] | None:
    """How a landed vehicle stands, when it stands on its tail (the Gatac Syulen and Hyūn: "vertically
    orientated upon landing"): the turn (a 3 × 4 matrix, nose up, never sideways) that puts the plane
    under the feet of its landing legs level. None for a ship that sits (about) level on its legs, as
    most do: a few degrees either way are within what the legs in their default pose can tell, so
    those are drawn level; also None when it cannot be told (fewer than three legs) or the hull would
    go through the ground. The feet: of every leg the point lowest along "down"; down starts as -z
    and follows the plane through the feet until it settles."""
    legs = [v for g, v, _t in parts if g in LEGS and v]
    if len(legs) < 3 or not verts:
        return None
    step = max(1, len(verts) // STANCE_POINTS)
    points = list(verts[::step]) + [p for g, v, _t in parts if g not in LEGS for p in v[::max(1, len(v) // 200)]]
    legs = [v[::max(1, len(v) // 400)] for v in legs]
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    size = math.dist(lo, hi) or 1.0
    mid = [(lo[i] + hi[i]) / 2 for i in range(3)]
    down = (0.0, 0.0, -1.0)
    for _ in range(12):
        feet = [max(leg, key=lambda p: _dot(p, down)) for leg in legs]
        normal = _plane(feet, down)
        if normal is None:
            return None
        away = _dot([sum(f[i] for f in feet) / len(feet) - mid[i] for i in range(3)], normal)
        if away < -0.01 * size or (abs(away) <= 0.01 * size and _dot(normal, down) < 0):
            normal = tuple(-x for x in normal)             # down: from the middle of the ship to its feet
        settled = _dot(normal, down) > math.cos(math.radians(0.2))
        down = normal
        if settled:
            break
    ground = max(_dot(f, down) for f in [max(leg, key=lambda p: _dot(p, down)) for leg in legs])
    if max(_dot(p, down) for p in points) > ground + STANCE_SLACK * size:
        return None                                        # the hull would be under the ground
    length = math.hypot(down[1], down[2])
    if length < 1e-6 or math.degrees(math.acos(max(-1.0, min(1.0, -down[2] / length)))) < STANCE_UPRIGHT:
        return None
    return _turn((0.0, down[1] / length, down[2] / length), (0.0, 0.0, -1.0))


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _plane(points, down) -> tuple[float, float, float] | None:
    """The normal of the plane that fits the points best (the least spread); with points on a line, the
    plane through that line that is closest to level for 'down'."""
    n = len(points)
    c = [sum(p[i] for p in points) / n for i in range(3)]
    q = [[sum((p[i] - c[i]) * (p[j] - c[j]) for p in points) for j in range(3)] for i in range(3)]
    values, vectors = _eigen(q)
    order = sorted(range(3), key=lambda k: values[k])
    if values[order[2]] <= 1e-12:
        return None
    if values[order[1]] < 1e-4 * values[order[2]]:          # on a line: keep down as far as it can
        line = [vectors[r][order[2]] for r in range(3)]
        d = _dot(down, line)
        v = [down[i] - d * line[i] for i in range(3)]
    else:
        v = [vectors[r][order[0]] for r in range(3)]
    length = math.sqrt(_dot(v, v))
    return tuple(x / length for x in v) if length > 1e-9 else None


def _eigen(a):
    """Eigenvalues and eigenvectors (as columns) of a symmetric 3 × 3 matrix (Jacobi)."""
    a = [row[:] for row in a]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    for _ in range(50):
        p, q = max(((0, 1), (0, 2), (1, 2)), key=lambda ij: abs(a[ij[0]][ij[1]]))
        if abs(a[p][q]) < 1e-15:
            break
        theta = (a[q][q] - a[p][p]) / (2 * a[p][q])
        t = (1 if theta >= 0 else -1) / (abs(theta) + math.sqrt(theta * theta + 1))
        cos = 1 / math.sqrt(t * t + 1)
        sin = t * cos
        for k in range(3):
            akp, akq = a[k][p], a[k][q]
            a[k][p], a[k][q] = cos * akp - sin * akq, sin * akp + cos * akq
        for k in range(3):
            apk, aqk = a[p][k], a[q][k]
            a[p][k], a[q][k] = cos * apk - sin * aqk, sin * apk + cos * aqk
        for k in range(3):
            vkp, vkq = v[k][p], v[k][q]
            v[k][p], v[k][q] = cos * vkp - sin * vkq, sin * vkp + cos * vkq
    return [a[i][i] for i in range(3)], v


def _turn(a, b) -> tuple[float, ...]:
    """The shortest turn (3 × 4 matrix) that takes direction a to direction b."""
    axis = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    s = math.sqrt(_dot(axis, axis))
    c = _dot(a, b)
    if s < 1e-9:
        return (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0) if c > 0 else \
               (1.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0)
    x, y, z = (k / s for k in axis)
    t = 1 - c
    return (t * x * x + c, t * x * y - s * z, t * x * z + s * y, 0.0,
            t * x * y + s * z, t * y * y + c, t * y * z - s * x, 0.0,
            t * x * z - s * y, t * y * z + s * x, t * z * z + c, 0.0)


MIRROR_X = (-1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)


def _side(name: str) -> str:
    low = name.lower()
    left = re.search(r"(^|[^a-z])left([^a-z]|$)", low) is not None
    right = re.search(r"(^|[^a-z])right([^a-z]|$)", low) is not None
    return "left" if left and not right else "right" if right and not left else ""


def mirrored(port: str, geometry: str) -> bool:
    """One part made for both sides: a left thruster on the right port is the left one mirrored."""
    stem = geometry.rsplit("/", 1)[-1]
    a, b = _side(port), _side(stem)
    return bool(a and b and a != b)


def _det(m) -> float:
    return (m[0] * (m[5] * m[10] - m[6] * m[9]) - m[1] * (m[4] * m[10] - m[6] * m[8])
            + m[2] * (m[4] * m[9] - m[5] * m[8]))


def _entry(place):
    from .scdata import Entry

    name, offset, csize, usize, method = place
    return Entry(name, method, csize, usize, offset, 0, ())
