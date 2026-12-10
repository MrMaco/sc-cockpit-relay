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
from the lightest version (LOD) that still has the shape. Nothing of it leaves your machine.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import struct
from pathlib import Path
from typing import Callable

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


def nodes(cga: bytes) -> dict[str, tuple[float, ...]]:
    """Node name (in lower case) -> its matrix; the first of a name counts."""
    out: dict[str, tuple[float, ...]] = {}
    for name, m in zip(node_names(cga), node_matrices(cga)):
        out.setdefault(name.lower(), m)
    return out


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
    table = pos - SUBMESH_SIZE * ns
    raw_subs = [struct.unpack_from("<HHIIIII", cgam, table + SUBMESH_SIZE * i) for i in range(ns)]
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


DAMAGED = re.compile(r"(_dmg|_damaged?|_destroyed)(_|\d|$)", re.I)   # what a part looks like when it is shot off


def model(cga: bytes, cgam: bytes) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """The whole vehicle: every part put in its place (x right, y forward, z up, in metres). Parts on a
    node for the damaged look (…_dmg) are left out: they lie on top of the whole one."""
    nodes = node_matrices(cga)
    try:
        names = node_names(cga)
    except GeometryError:
        names = []
    verts, tris, subs = mesh(cgam)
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


def _components(rec: dict) -> dict[str, int]:
    return {c["_ptr"]: c["_inst"] for c in rec.get("Components") or [] if isinstance(c, dict) and "_ptr" in c}


def _geometry(g: dict) -> str:
    return str((((g.get("Geometry") or {}).get("Geometry") or {}).get("Geometry") or {}).get("path") or "")


class _Items:
    """Items of the game database by class name or reference: (type, geometry, own loadout entries)."""

    def __init__(self, dc):
        self.dc = dc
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
        dc, si = self.dc, self.dc.struct_index
        rec = dc.find_name(f"EntityClassDefinition.{name}", depth=0) if name else dc.find(ref, depth=0)
        if rec is None:
            return None
        ptrs = _components(rec)
        kind = geometry = ""
        if "SAttachableComponentParams" in ptrs and "SAttachableComponentParams" in si:
            a = dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=3)
            kind = str((a.get("AttachDef") or {}).get("Type") or "")
        if kind not in PART_GROUPS:
            return (kind, "", [])                  # inside the hull: nothing more needed
        if "SGeometryResourceParams" in ptrs:
            geometry = _geometry(dc.instance(si["SGeometryResourceParams"], ptrs["SGeometryResourceParams"], depth=5))
        return (kind, geometry, loadout_entries(dc, ptrs))


def loadout_entries(dc, ptrs: dict[str, int]) -> list:
    """The default loadout of an entity: its entries ({itemPortName, entityClassName, loadout ...})."""
    sidx = dc.struct_index.get("SEntityComponentDefaultLoadoutParams")
    if sidx is None or "SEntityComponentDefaultLoadoutParams" not in ptrs:
        return []
    lo = dc.instance(sidx, ptrs["SEntityComponentDefaultLoadoutParams"], depth=4 + 3 * MAX_DEPTH)
    return list((lo.get("loadout") or {}).get("entries") or [])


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


def cdf_skins(cdf: bytes) -> list[str]:
    """The skinned meshes a character file (.cdf, CryXmlB) puts on its bones."""
    from .scdata import cryxml_to_element

    root = cryxml_to_element(cdf)
    return [a.get("Binding", "") for a in root.iter("Attachment")
            if a.get("Type") == "CA_SKIN" and a.get("Binding", "").lower().endswith(".skin")]


# ---------------------------------------------------------------- which vehicle has which geometry
def vehicles(dc, names: dict[str, str], read: Callable[[str], bytes | None] | None = None) -> dict[str, dict]:
    """Every vehicle in the game database (an entity with VehicleComponentParams) with its geometry
    file, its name from global.ini (keys in lower case), its box, how it moves and its parts. read:
    a file from Data.p4k by its name (for the landing legs' .cdf files)."""
    vc = dc.struct_index.get("VehicleComponentParams")
    geo = dc.struct_index.get("SGeometryResourceParams")
    out: dict[str, dict] = {}
    if vc is None or geo is None:
        return out
    items = _Items(dc)

    def skin_of(path: str) -> list[str]:
        data = read(path) if read else None
        try:
            return cdf_skins(data) if data else []
        except Exception as err:  # noqa: BLE001 - one odd file must not stop the rest
            log.debug("%s: %s", path, err)
            return []

    for i in dc.records_of("EntityClassDefinition"):
        rec = dc.record(i, depth=0)                   # only the component pointers: quick
        ptrs = _components(rec)
        if "VehicleComponentParams" not in ptrs or "SGeometryResourceParams" not in ptrs:
            continue
        v = dc.instance(vc, ptrs["VehicleComponentParams"], depth=2)
        path = _geometry(dc.instance(geo, ptrs["SGeometryResourceParams"], depth=5))
        if not path.lower().endswith((".cga", ".cgf")):
            continue
        box = v.get("maxBoundingBoxSize") or {}
        name = names.get(str(v.get("vehicleName") or "").lstrip("@").lower(), "")
        found = parts(items, loadout_entries(dc, ptrs)) + landing_gear(dc, v.get("landingSystem"), skin_of)
        out[rec["_record"].split(".", 1)[-1]] = {
            "geometry": path.replace("\\", "/"),
            "name": " ".join(name.replace("\\n", " ").split()),
            "box": [round(float(box.get(k) or 0), 2) for k in "xyz"],
            "kind": str(v.get("movementClass") or ""),
            "parts": found,
        }
    return out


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
class GameModels:
    """The game's own model of a vehicle, through vehicles.json. p4k: where Data.p4k is now (the
    game folder from config.yaml); its size must still be the one vehicles.json was made from."""

    def __init__(self, index_file: Path, p4k: Callable[[], Path | None]):
        self.index_file = Path(index_file)
        self._p4k = p4k
        self._data: dict | None = None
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
                data = json.loads(self.index_file.read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                self._say(f"{self.index_file.name}: {err}")
                return None
            if (isinstance(data, dict) and data.get("version") == VERSION
                    and isinstance(data.get("vehicles"), dict) and isinstance(data.get("files"), dict)):
                self._data = data
                self._lower = {k.lower(): k for k in data["vehicles"]}
            else:
                self._say(f"{self.index_file.name}: made by another version; run python -m bridge.scdata again")
        return self._data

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
        vehicle = data["vehicles"][key]
        files = data["files"].get(vehicle.get("geometry"))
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
        made = ";".join(f"{f[0]}@{f[1]}:{f[3]}" for f in [files["cga"], *files["meshes"]])
        parts = json.dumps(vehicle.get("parts") or [], separators=(",", ":"))
        return f"{made};parts:{hashlib.sha1(parts.encode()).hexdigest()[:12]}"

    def load(self, ship_class: str) -> dict:
        """{'verts', 'tris', 'file', 'name', 'class', 'parts'} of the vehicle, from the lightest mesh with
        enough triangles; parts: [(group, verts, tris)] of every part that could be placed, in ship space."""
        from .scdata import read_entries

        found = self.find(ship_class)
        path = self.p4k()
        if found is None or path is None:
            raise GeometryError(f"no game model for {ship_class}")
        cls, vehicle, files = found
        cga, = read_entries(path, [_entry(files["cga"])])
        for place in files["meshes"]:
            data, = read_entries(path, [_entry(place)])
            if triangles(data) >= MIN_TRIANGLES:
                break
        verts, tris = model(cga, data)
        try:
            placed = self._parts(path, vehicle.get("parts") or [], cga)
        except (GeometryError, OSError, ValueError, KeyError, IndexError, struct.error) as err:
            log.info("%s: the parts could not be placed (%s); the hull alone is drawn", cls, err)
            placed = []
        return {"verts": verts, "tris": tris, "file": place[0].replace("\\", "/").rsplit("/", 1)[-1],
                "name": vehicle.get("name") or cls.replace("_", " "), "class": cls, "parts": placed}

    def _parts(self, path: Path, parts: list, cga: bytes) -> list[tuple[str, list, list]]:
        from .scdata import read_entries

        data = self._index() or {}
        known = data.get("files") or {}
        shapes = sorted({p[3] for p in parts if p[3] in known})
        if not parts or not shapes:
            return []
        files = {g: known[g] for g in shapes}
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
        made: dict[str, tuple[list, list]] = {}
        maps: dict[str, dict] = {}
        for g in shapes:
            try:
                if g in node_files:
                    made[g] = model(node_files[g], meshes[g])
                    maps[g] = nodes(node_files[g])
                else:                                   # a skinned mesh: already where its bones are
                    v, t, _subs = mesh(meshes[g])
                    made[g] = (v, t)
            except GeometryError as err:
                log.debug("%s: %s", g, err)
        hull = nodes(cga)
        where: list[tuple[float, ...] | None] = []
        out = []
        for group, parent, port, g in parts:
            if parent < 0 or parent >= len(where):
                m = hull.get(port.lower())
                place = m                              # a port the vehicle does not have: left out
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
        return out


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
