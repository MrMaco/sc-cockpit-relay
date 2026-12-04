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

python -m bridge.scdata notes in cache/sc/vehicles.json which vehicle has which model and where its
files are in Data.p4k; the bridge reads just those files when you take a seat (bridge/models.py),
from the lightest version (LOD) that still has the shape. Nothing of it leaves your machine.
"""
from __future__ import annotations

import json
import logging
import struct
from pathlib import Path
from typing import Callable

log = logging.getLogger("bridge.scgeom")

SIG = b"#ivo"
CH_NODES = 0x70697FDA          # the node tree (in the .cga)
CH_SKIN = 0xB8757777           # the mesh (in the .cgam)
S_INDICES = 0xEECDC168
S_VERTS = 0xB3A70D5E           # 16 bytes: position (3 × int16), then normal and uv
STREAMS = {S_INDICES, S_VERTS, 0x38A581FE, 0xEE057252, 0x9D51C5EE, 0x91329AE9, 0xD9EED421, 0x677C7B23,
           0x6ECA3708, 0xB95E9A1B, 0x9CF3F615}
NODE_SIZE = 208
SUBMESH_SIZE = 48
MAX_LOD = 9
MIN_TRIANGLES = 8000           # the lightest LOD with at least this many triangles is drawn
FILE = "vehicles.json"
VERSION = 1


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
    if S_INDICES not in streams or S_VERTS not in streams:
        raise GeometryError(f"unknown vertex format (streams {[f'{m:#010x}' for m in streams]})")
    io, isize = streams[S_INDICES]
    if isize not in (2, 4) or io + ni * isize > end:
        raise GeometryError("broken index stream")
    idx = struct.unpack_from(f"<{ni}{'H' if isize == 2 else 'I'}", cgam, io)
    vo, vsize = streams[S_VERTS]
    if vo + nv * vsize > end:
        raise GeometryError("broken vertex stream")
    verts = []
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


def model(cga: bytes, cgam: bytes) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """The whole vehicle: every part put in its place (x right, y forward, z up, in metres)."""
    nodes = node_matrices(cga)
    verts, tris, subs = mesh(cgam)
    out = list(verts)
    for node, first, count in subs:
        if node >= len(nodes):
            raise GeometryError(f"submesh of node {node}, the tree has {len(nodes)}")
        m = nodes[node]
        for v in range(first, min(first + count, len(verts))):
            x, y, z = verts[v]
            out[v] = (m[0] * x + m[1] * y + m[2] * z + m[3],
                      m[4] * x + m[5] * y + m[6] * z + m[7],
                      m[8] * x + m[9] * y + m[10] * z + m[11])
    return out, tris


def triangles(cgam: bytes) -> int:
    """Number of triangles of a mesh file, from its header."""
    start, _end = _chunk(cgam, CH_SKIN)
    return struct.unpack_from("<I", cgam, start + 12)[0] // 3


def mesh_names(geometry: str) -> list[str]:
    """Objects/…/ANVL_Arrow.cga -> its possible mesh files, lightest first (…_lod9.cgam … _lod1, …ANVL_Arrow.cgam)."""
    base = geometry[:-4] if geometry.lower().endswith((".cga", ".cgf")) else geometry
    ext = "cgam" if geometry.lower().endswith(".cga") else "cgfm"
    return [f"{base}_lod{n}.{ext}" for n in range(MAX_LOD, 0, -1)] + [f"{base}.{ext}"]


# ---------------------------------------------------------------- which vehicle has which geometry
def vehicles(dc, names: dict[str, str]) -> dict[str, dict]:
    """Every vehicle in the game database (an entity with VehicleComponentParams) with its geometry
    file, its name from global.ini (keys in lower case), its box and how it moves."""
    vc = dc.struct_index.get("VehicleComponentParams")
    geo = dc.struct_index.get("SGeometryResourceParams")
    out: dict[str, dict] = {}
    if vc is None or geo is None:
        return out
    for i in dc.records_of("EntityClassDefinition"):
        rec = dc.record(i, depth=0)                   # only the component pointers: quick
        ptrs = {c["_ptr"]: c["_inst"] for c in rec.get("Components") or [] if isinstance(c, dict) and "_ptr" in c}
        if "VehicleComponentParams" not in ptrs or "SGeometryResourceParams" not in ptrs:
            continue
        v = dc.instance(vc, ptrs["VehicleComponentParams"], depth=2)
        g = dc.instance(geo, ptrs["SGeometryResourceParams"], depth=5)
        path = str((((g.get("Geometry") or {}).get("Geometry") or {}).get("Geometry") or {}).get("path") or "")
        if not path.lower().endswith((".cga", ".cgf")):
            continue
        box = v.get("maxBoundingBoxSize") or {}
        name = names.get(str(v.get("vehicleName") or "").lstrip("@").lower(), "")
        out[rec["_record"].split(".", 1)[-1]] = {
            "geometry": path.replace("\\", "/"),
            "name": " ".join(name.replace("\\n", " ").split()),
            "box": [round(float(box.get(k) or 0), 2) for k in "xyz"],
            "kind": str(v.get("movementClass") or ""),
        }
    return out


def _norm(name: str) -> str:
    return name.lower().replace("\\", "/")


def index(entries, found: dict[str, dict], p4k_size: int, build: str = "") -> dict:
    """vehicles.json: per vehicle its name and model, per model where its files are in Data.p4k
    ([name, offset, packed size, size, method]; the meshes lightest first)."""
    want: dict[str, tuple[str, int]] = {}
    for geometry in {v["geometry"] for v in found.values()}:
        key = _norm(geometry)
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
              for k, f in files.items() if f["cga"] and f["meshes"]}
    vehicles = {cls: {**v, "geometry": _norm(v["geometry"])} for cls, v in sorted(found.items())
                if _norm(v["geometry"]) in models}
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
        files = found[2]
        return ";".join(f"{f[0]}@{f[1]}:{f[3]}" for f in [files["cga"], *files["meshes"]])

    def load(self, ship_class: str) -> dict:
        """{'verts', 'tris', 'file', 'name'} of the vehicle, from the lightest mesh with enough triangles."""
        from .scdata import Entry, read_entries

        found = self.find(ship_class)
        path = self.p4k()
        if found is None or path is None:
            raise GeometryError(f"no game model for {ship_class}")
        cls, vehicle, files = found

        def entry(place) -> Entry:
            name, offset, csize, usize, method = place
            return Entry(name, method, csize, usize, offset, 0, ())

        cga, = read_entries(path, [entry(files["cga"])])
        for place in files["meshes"]:
            data, = read_entries(path, [entry(place)])
            if triangles(data) >= MIN_TRIANGLES:
                break
        verts, tris = model(cga, data)
        return {"verts": verts, "tris": tris, "file": place[0].replace("\\", "/").rsplit("/", 1)[-1],
                "name": vehicle.get("name") or cls.replace("_", " "), "class": cls}
