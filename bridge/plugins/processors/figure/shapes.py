"""The body status figure from the game's own models: silhouettes seen from the front.

python -m bridge.scdata asks the plugin for its part of the game data (Figure.game_data → index()):
cache/sc/figure.json says where in Data.p4k the body's parts are (male_v7 and female_v2, body/anatomy:
torso, arms, legs) and, per armour item (core, arms, legs, helmet), which model it has for a man and for a
woman (SGeometryResourceParams; its Geometry.path itself is the crate the item comes in):

  {"version": 1, "build": "…", "p4k_size": <bytes>, "made": <epoch>,
   "meshes": {"objects/…/m_body_torso.skin": [[name, offset, packed size, size, method], …]},   lightest first
   "body":   {"male": {"torso": "objects/…/m_body_torso.skin", "arml": …}, "female": {…}},
   "armour": {"rrs_specialist_heavy_core_04_03_01": {"slot": "core", "male": "objects/…", "female": "objects/…"}}}

While the bridge runs, a part becomes a silhouette once (silhouette()): its lightest mesh with enough
triangles seen from the front (x right, z up), filled on a grid of CELL_MM, its outline traced and made
simpler, as an SVG path in millimetres (y = -z, so up is up: the panel's viewBox is VIEW). Kept in
cache/figure/ (not in git), so a part is read from Data.p4k only once. The game stores the body in an
A-pose (arms half down) with the feet at 0; armour lies on it in the same space (proef 6, 24-12-2026).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from pathlib import Path

VERSION = 1
FILE = "figure.json"
RECIPE = "silhouette-2"          # change when the way a silhouette is made changes (the cache starts over;
#                                  2: scgeom reads meshes whose submesh table lies 8 bytes further, 24-12-2026)
CELL_MM = 5
FRAME = (-800, -20, 800, 1950)   # x0, z0, x1, z1 in mm: the figure with its arms, the helmet on top
VIEW = (FRAME[0], -FRAME[3], FRAME[2] - FRAME[0], FRAME[3] - FRAME[1])     # the SVG viewBox
NEED_TRIANGLES = 1500            # the lightest mesh with at least this many (a lighter one is too rough)
MAX_POINTS = 260                 # per part, all its rings together
MIN_RING_CELLS = 6               # smaller islands and holes are noise
BODY = {"male": "Objects/Characters/Human/male_v7/body/anatomy/m_body_{}.skin",
        "female": "Objects/Characters/Human/female_v2/body/anatomy/f_body_{}.skin"}
PARTS = ("torso", "arml", "armr", "legl", "legr")
SLOTS = {"Char_Armor_Torso": "core", "Char_Armor_Arms": "arms", "Char_Armor_Legs": "legs",
         "Char_Armor_Helmet": "helmet"}
CHAR_PATH = re.compile(r'"path": "(Objects/Characters/Human/[^"]+\.(?:skin|cdf))"', re.I)


def norm(path: str) -> str:
    return path.replace("\\", "/").lower()


# ---------------------------------------------------------------- scdata: cache/sc/figure.json
def index(dc, read, entry, p4k_size: int, build: str = "") -> dict:
    """figure.json (see the module): read(path) gives a file under Data/ (or None), entry(path) where it is."""
    from ....scgeom import _components, cdf_skins, mesh_names

    meshes: dict[str, list] = {}

    def keep(skin: str) -> str:
        """The .skin if its mesh files are there (their places kept), else ''."""
        key = norm(skin)
        if key not in meshes:
            places = []
            for m in mesh_names(skin):
                e = entry(m)
                if e is not None:
                    places.append([e.name, e.offset, e.csize, e.usize, e.method])
            meshes[key] = places
        return key if meshes[key] else ""

    def skin_of(path: str) -> str:
        if path.lower().endswith(".cdf"):
            data = read(path)
            try:
                found = cdf_skins(data) if data else []
            except Exception:  # noqa: BLE001 - a file the reader does not know: that item has no shape
                found = []
            return next((keep(s) for s in found if keep(s)), "")
        return keep(path)

    body = {sex: {p: keep(pattern.format(p)) for p in PARTS} for sex, pattern in BODY.items()}
    body = {sex: {p: k for p, k in parts.items() if k} for sex, parts in body.items()}
    armour: dict[str, dict] = {}
    si = dc.struct_index
    if "SAttachableComponentParams" in si and "SGeometryResourceParams" in si:
        for i in dc.records_of("EntityClassDefinition"):
            if "/characters/human/" not in dc.text(dc.records[i][1]).lower():
                continue
            rec = dc.record(i, depth=0)
            ptrs = _components(rec)
            if "SAttachableComponentParams" not in ptrs or "SGeometryResourceParams" not in ptrs:
                continue
            a = dc.instance(si["SAttachableComponentParams"], ptrs["SAttachableComponentParams"], depth=3)
            slot = SLOTS.get(str((a.get("AttachDef") or {}).get("Type") or ""))
            if not slot:
                continue
            g = json.dumps(dc.instance(si["SGeometryResourceParams"], ptrs["SGeometryResourceParams"], depth=6))
            # the model worn on the body first: a _prop is the item lying loose (the odyssey helmet's lies at
            # the feet, 24-12-2026); one that has only a _prop is kept and then fails placed() (drawn shape)
            paths = sorted(CHAR_PATH.findall(g), key=lambda p: "_prop" in p.lower())
            item = {"slot": slot}
            for sex, word in (("male", "/male_v"), ("female", "/female_v")):
                got = next((k for k in (skin_of(p) for p in paths if word in p.lower()) if k), "")
                if got:
                    item[sex] = got
            if len(item) > 1:
                armour[str(rec.get("_record") or "").split(".", 1)[-1].lower()] = item
    used = {k for parts in body.values() for k in parts.values()} | {
        v for item in armour.values() for s, v in item.items() if s != "slot"}
    return {"version": VERSION, "build": build, "p4k_size": p4k_size, "made": int(time.time()),
            "meshes": {k: v for k, v in meshes.items() if k in used and v}, "body": body, "armour": armour}


def write(data: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


def load(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == VERSION else None


# ---------------------------------------------------------------- a mesh seen from the front
def raster(verts, tris) -> tuple[bytearray, int, int]:
    """The cells of FRAME (CELL_MM) whose middle lies in a triangle seen from the front (x, z in metres)."""
    w = (FRAME[2] - FRAME[0]) // CELL_MM
    h = (FRAME[3] - FRAME[1]) // CELL_MM
    grid = bytearray(w * h)
    pts = [((x * 1000 - FRAME[0]) / CELL_MM - 0.5, (z * 1000 - FRAME[1]) / CELL_MM - 0.5) for x, _y, z in verts]
    for a, b, c in tris:
        (ax, az), (bx, bz), (cx, cz) = pts[a], pts[b], pts[c]
        area = (bx - ax) * (cz - az) - (bz - az) * (cx - ax)
        if area == 0:
            continue
        x0, x1 = max(0, math.ceil(min(ax, bx, cx))), min(w - 1, math.floor(max(ax, bx, cx)))
        z0, z1 = max(0, math.ceil(min(az, bz, cz))), min(h - 1, math.floor(max(az, bz, cz)))
        if x0 > x1 or z0 > z1:
            continue
        for iz in range(z0, z1 + 1):
            row = iz * w
            for ix in range(x0, x1 + 1):
                if grid[row + ix]:
                    continue
                w0 = (bx - ax) * (iz - az) - (bz - az) * (ix - ax)
                w1 = (cx - bx) * (iz - bz) - (cz - bz) * (ix - bx)
                w2 = (ax - cx) * (iz - cz) - (az - cz) * (ix - cx)
                if (w0 >= 0 and w1 >= 0 and w2 >= 0) if area > 0 else (w0 <= 0 and w1 <= 0 and w2 <= 0):
                    grid[row + ix] = 1
    return grid, w, h


def rings(grid: bytearray, w: int, h: int) -> list[list[tuple[int, int]]]:
    """The outlines of the filled cells as closed rings of cell corners (filled on the left)."""
    filled = lambda x, z: 0 <= x < w and 0 <= z < h and grid[z * w + x]
    nxt: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for z in range(h):
        for x in range(w):
            if not grid[z * w + x]:
                continue
            if not filled(x, z - 1):
                nxt.setdefault((x, z), []).append((x + 1, z))
            if not filled(x + 1, z):
                nxt.setdefault((x + 1, z), []).append((x + 1, z + 1))
            if not filled(x, z + 1):
                nxt.setdefault((x + 1, z + 1), []).append((x, z + 1))
            if not filled(x - 1, z):
                nxt.setdefault((x, z + 1), []).append((x, z))
    out = []
    while nxt:
        start = next(iter(nxt))
        ring, p = [start], start
        while True:
            ends = nxt.get(p)
            if not ends:
                break
            q = ends.pop()
            if not ends:
                del nxt[p]
            if q == start:
                break
            ring.append(q)
            p = q
        if len(ring) >= 4:
            out.append(ring)
    return out


def _area(ring) -> float:
    return abs(sum(ring[i][0] * ring[i - 1][1] - ring[i - 1][0] * ring[i][1] for i in range(len(ring)))) / 2


def _simplify(pts, tol: float):
    """Douglas-Peucker on an open line (kept: both ends)."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay), (bx, by) = pts[i], pts[j]
        dx, dy = bx - ax, by - ay
        ln = (dx * dx + dy * dy) ** 0.5 or 1.0
        far, at = 0.0, -1
        for k in range(i + 1, j):
            d = abs(dy * (pts[k][0] - ax) - dx * (pts[k][1] - ay)) / ln
            if d > far:
                far, at = d, k
        if at >= 0 and far > tol:
            keep[at] = True
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(pts, keep) if k]


def _ring_simple(ring, tol: float):
    """A closed ring made simpler: split where it is furthest from its first point."""
    far = max(range(len(ring)), key=lambda k: (ring[k][0] - ring[0][0]) ** 2 + (ring[k][1] - ring[0][1]) ** 2)
    a = _simplify(ring[:far + 1], tol)
    b = _simplify(ring[far:] + ring[:1], tol)
    return a[:-1] + b[:-1]


def silhouette(verts, tris) -> str:
    """The SVG path (millimetres, y = -z) of a mesh seen from the front; '' when it covers nothing."""
    grid, w, h = raster(verts, tris)
    kept = [r for r in rings(grid, w, h) if _area(r) >= MIN_RING_CELLS]
    if not kept:
        return ""
    tol = 0.6
    while True:
        simple = [_ring_simple(r, tol) for r in kept]
        if sum(len(r) for r in simple) <= MAX_POINTS or tol > 8:
            break
        tol *= 1.4
    out = []
    for r in simple:
        if len(r) < 3:
            continue
        pts = [(FRAME[0] + x * CELL_MM, -(FRAME[1] + z * CELL_MM)) for x, z in r]
        out.append("M" + " ".join(f"{x} {y}" for x, y in pts) + "Z")
    return "".join(out)


# where a slot's armour must lie on the figure (mm, z up; the body: legs 0-1035, torso 900-1560, arms out to
# ±720 at 1150-1565, the head 1560-1840, a woman's a little smaller): a model elsewhere is not used
def _box(d: str) -> tuple[int, int, int, int] | None:
    nums = [int(n) for n in re.findall(r"-?\d+", d or "")]
    xs, zs = nums[0::2], [-v for v in nums[1::2]]
    return (min(xs), max(xs), min(zs), max(zs)) if xs and zs else None


PLACE = {"helmet": lambda x0, x1, z0, z1: z0 > 1300 and z1 > 1600,
         "core": lambda x0, x1, z0, z1: z0 < 1250 and z1 > 1400,
         "arms": lambda x0, x1, z0, z1: x0 < -350 and x1 > 350 and z1 > 1000,
         "legs": lambda x0, x1, z0, z1: z0 < 250 and z1 > 700}


def placed(slot: str, d: str) -> bool:
    """Does this silhouette lie where that slot's armour belongs?"""
    box = _box(d)
    test = PLACE.get(slot)
    return bool(box) and (test is None or test(*box))


def mesh_of(p4k: Path, places: list) -> tuple[list, list] | None:
    """The lightest mesh of a part with at least NEED_TRIANGLES (the heaviest if none has): verts, tris."""
    from ....scdata import read_entries
    from ....scgeom import GeometryError, _entry, mesh, triangles

    best = None
    for place in places:
        data = read_entries(p4k, [_entry(place)])[0]
        try:
            n = triangles(data)
            verts, tris, _subs = mesh(data)
        except GeometryError:
            continue
        if not tris:
            continue
        best = (verts, tris)
        if n >= NEED_TRIANGLES:
            break
    return best


class Shapes:
    """Silhouettes by model, made once and kept in cache/figure/."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        self._mem: dict[str, str] = {}

    def get(self, p4k: Path, model: str, places: list) -> str | None:
        """The path of one model (a .skin of figure.json); None when it cannot be read."""
        key = hashlib.sha1(json.dumps([RECIPE, model, places], separators=(",", ":")).encode()).hexdigest()[:16]
        if key in self._mem:
            return self._mem[key] or None
        disk = self.cache_dir / f"{key}.json"
        try:
            d = json.loads(disk.read_text(encoding="utf-8"))["d"]
        except (OSError, ValueError, KeyError, TypeError):
            got = mesh_of(p4k, places)
            d = silhouette(*got) if got else ""
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                disk.write_text(json.dumps({"model": model, "d": d}), encoding="utf-8")
            except OSError:
                pass
        self._mem[key] = d
        return d or None
