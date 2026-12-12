"""A vehicle's own animations from the game files, as poses for the panel's ship model.

Star Citizen moves parts of a ship's hull like the bones of a skeleton: the nodes of its .cga (wings
that fold up when you land, landing gear doors, whole hull sections, VTOL thrusters) turn and slide.
Which animations go with what is in the vehicle's Mannequin database: an .adb (CryXmlB) that the game
database names (SAnimationControllerParams.AnimationDatabase). Its fragment group Landing_Gear with
FragTags Deploy holds the animations that play when the gear goes out, the group VTOL those of VTOL.
The .chrparams next to the .cga turns an animation's name into its file: a .caf of its own, or an
entry of a .dba (an animation database, $TracksDatabase).

Both are #ivo files (the chunk table of bridge/scgeom.py):

  .caf  chunk 0xA9496CB5: "#caf", u16 node count, u16 0xFFFF, u32 size, then a CRC32 of the node name
        per node, then per node a record of 24 bytes: rotation (u16 keys, u16 format, u32 times,
        u32 values) and position (the same); the offsets count from the start of the record.
  .dba  chunk 0x194FBC50: u32 size, "#dba", then per animation u16 node count, u16 0xAA55, u32 size,
        the CRC32s and the records as in a .caf, and 4 bytes; the names of the animations, in the
        same order, are in chunk 0xF7351608.

Values: a rotation (format 0x82..) is a quaternion in 48 bits: three components of 15 bits (from
-1/sqrt 2 to 1/sqrt 2) and in the top two bits which component, the largest, was left out. A
position is three floats (0xC0..), or three 16-bit steps (0xC1.., 0xC2..) after a header of six
floats: the step size and the offset per axis, where an axis with the largest float as its step does
not move and has no steps. Only the first and the last key count here: the pose before and after.

Nothing of this is documented: it was worked out from the files themselves (December 2026), and it is
checked against the hull: the first key of an animation is the pose of the .cga, or its last is.
"""
from __future__ import annotations

import logging
import math
import re
import struct
import zlib
from typing import Callable

log = logging.getLogger("bridge.scanim")

CH_CAF = 0xA9496CB5
CH_DBA = 0x194FBC50
CH_DBA_NAMES = 0xF7351608
EPS = 1e-3               # a node that moves less than this (radians, metres) does not count
POSES = ("gear", "vtol")


class AnimError(Exception):
    pass


# ---------------------------------------------------------------- the files
def _chunks(data: bytes) -> list[tuple[int, int, int]]:
    from .scgeom import GeometryError, chunks

    try:
        return chunks(data)
    except GeometryError as err:
        raise AnimError(str(err)) from err


def _tracks(data: bytes, hashes_at: int, count: int) -> list[tuple[int, tuple, tuple]]:
    """(node hash, (keys, format, values at), (keys, format, values at)) per node."""
    if count > 5000 or hashes_at + 28 * count > len(data):
        raise AnimError("unexpected track table")
    hashes = struct.unpack_from(f"<{count}I", data, hashes_at)
    table = hashes_at + 4 * count
    out = []
    for i in range(count):
        r = table + 24 * i
        rc, rf, _rt, rv, pc, pf, _pt, pv = struct.unpack_from("<HHIIHHII", data, r)
        out.append((hashes[i], (rc, rf, r + rv), (pc, pf, r + pv)))
    return out


def caf(data: bytes) -> list[tuple[int, tuple, tuple]]:
    """The tracks of a .caf."""
    for kind, start, _end in _chunks(data):
        if kind == CH_CAF:
            if data[start:start + 4] != b"#caf":
                raise AnimError("no #caf block")
            count = struct.unpack_from("<H", data, start + 4)[0]
            return _tracks(data, start + 12, count)
    raise AnimError("no animation in this .caf")


def dba(data: bytes) -> dict[str, list[tuple[int, tuple, tuple]]]:
    """The animations of a .dba by their file name (animations/…/name.caf, lower case)."""
    found = {kind: (start, end) for kind, start, end in _chunks(data)}
    if CH_DBA not in found or CH_DBA_NAMES not in found:
        raise AnimError("not an animation database")
    start, end = found[CH_DBA]
    if data[start + 4:start + 8] != b"#dba":
        raise AnimError("no #dba block")
    ns, ne = found[CH_DBA_NAMES]
    names = [m.group().decode().lower() for m in re.finditer(rb"animations/[\w/.\-]+?\.caf", data[ns:ne], re.I)]
    out = {}
    pos = start + 8
    for name in names:
        if pos + 8 > end:
            raise AnimError("animation database ends early")
        count, mark = struct.unpack_from("<HH", data, pos)
        if mark != 0xAA55:
            raise AnimError(f"unexpected animation header at {pos:#x}")
        out[name] = _tracks(data, pos + 8, count)
        pos += 12 + 28 * count
    return out


# ---------------------------------------------------------------- keys
def rotation(data: bytes, fmt: int, at: int, k: int) -> tuple[float, float, float, float]:
    """Key k of a rotation track: a quaternion (x, y, z, w)."""
    if fmt >> 8 != 0x82:
        raise AnimError(f"rotation format {fmt:#06x}")
    a, b, c = struct.unpack_from("<3H", data, at + 6 * k)
    v = a | (b << 16) | (c << 32)
    big = (v >> 46) & 3
    comps = [((v >> s) & 0x7FFF) / 32767.0 * math.sqrt(2) - math.sqrt(0.5) for s in (0, 15, 30)]
    comps.insert(big, math.sqrt(max(0.0, 1.0 - sum(x * x for x in comps))))
    return tuple(comps)


def position(data: bytes, fmt: int, at: int, k: int) -> tuple[float, float, float]:
    """Key k of a position track (metres, relative to the node's parent)."""
    kind = fmt >> 8
    if kind == 0xC0:
        return struct.unpack_from("<3f", data, at + 12 * k)
    if kind in (0xC1, 0xC2):
        step, off = struct.unpack_from("<3f", data, at), struct.unpack_from("<3f", data, at + 12)
        axes = [i for i in range(3) if abs(step[i]) < 1e30]          # the largest float: this axis stays
        steps = struct.unpack_from(f"<{len(axes)}H", data, at + 24 + 2 * len(axes) * k) if axes else ()
        v = list(off)
        for i, s in zip(axes, steps):
            v[i] = off[i] + s * step[i]
        return tuple(v)
    raise AnimError(f"position format {fmt:#06x}")


def ends(data: bytes, tracks, reverse: bool = False) -> dict[int, tuple]:
    """Per node hash (first rotation, first position, last rotation, last position); None where the
    animation leaves that part of the node alone. reverse: an animation played backwards."""
    out = {}
    for h, (rc, rf, rv), (pc, pf, pv) in tracks:
        try:
            q0, q1 = (rotation(data, rf, rv, 0), rotation(data, rf, rv, rc - 1)) if rc else (None, None)
            p0, p1 = (position(data, pf, pv, 0), position(data, pf, pv, pc - 1)) if pc else (None, None)
        except (AnimError, struct.error) as err:
            log.debug("track %08x: %s", h, err)
            continue
        out[h] = (q1, p1, q0, p0) if reverse else (q0, p0, q1, p1)
    return out


# ---------------------------------------------------------------- which animations
def deploy_names(adb: bytes) -> dict[str, list[tuple[str, bool]]]:
    """From a Mannequin .adb: {'gear': [(animation, played backwards)], 'vtol': [...]}: what plays when
    the landing gear goes out, and when VTOL turns on."""
    from .scdata import cryxml_to_element

    root = cryxml_to_element(adb)
    out: dict[str, list[tuple[str, bool]]] = {p: [] for p in POSES}
    for group in root.iter():
        tag = group.tag.lower()
        pose = "gear" if "landing" in tag else "vtol" if "vtol" in tag else None
        if pose is None:
            continue
        for frag in group.findall("Fragment"):
            what = (frag.get("FragTags") or "").lower()
            if pose == "gear" and "deploy" not in what and "extend" not in what:
                continue
            if pose == "vtol" and any(w in what for w in ("retract", "off", "close", "idle")):
                continue
            for anim in frag.iter("Animation"):
                name = anim.get("name") or ""
                try:
                    backwards = float(anim.get("speed") or 1) < 0
                except ValueError:
                    backwards = False
                if name and (name, backwards) not in out[pose]:
                    out[pose].append((name, backwards))
    return out


class Library:
    """The animations a .chrparams makes available: by name, from their own .caf or a .dba."""

    def __init__(self, chrparams: bytes, read: Callable[[str], bytes | None]):
        """read: a file of Data.p4k by its path under Data/ (Animations/…), or None."""
        from .scdata import cryxml_to_element

        self.read = read
        self.named: dict[str, str] = {}
        self.folders: list[str] = []
        self.databases: list[str] = []
        self._dbas: dict[str, tuple[bytes, dict]] | None = None
        folder = ""
        for el in cryxml_to_element(chrparams).iter("Animation"):
            name, path = el.get("name") or "", (el.get("path") or "").replace("\\", "/")
            if name == "#filepath":
                folder = path.strip("/")
                if folder and folder not in self.folders:
                    self.folders.append(folder)
            elif name == "$TracksDatabase":
                self.databases.append(path)
            elif name and not name.startswith(("$", "#", "*")):
                self.named[name.lower()] = f"{folder}/{path}".strip("/").lower()

    def _databases(self) -> dict[str, tuple[bytes, dict]]:
        if self._dbas is None:
            self._dbas = {}
            for path in self.databases:
                data = self.read(path)
                try:
                    self._dbas[path] = (data, dba(data)) if data else (b"", {})
                except AnimError as err:
                    log.debug("%s: %s", path, err)
        return self._dbas

    def find(self, name: str) -> tuple[bytes, list] | None:
        """(file data, tracks) of an animation by its name, or None."""
        low = name.lower()
        candidates = [self.named[low]] if low in self.named else []
        candidates += [f"{f}/{low}.caf".lower() for f in self.folders if f"{f}/{low}.caf".lower() not in candidates]
        for path in candidates:
            data = self.read(path)
            if data:
                try:
                    return data, caf(data)
                except AnimError as err:
                    log.debug("%s: %s", path, err)
            for data, anims in self._databases().values():
                if path in anims:
                    return data, anims[path]
        return None


def poses(adb: bytes | dict, chrparams: bytes, node_names: list[str], read: Callable[[str], bytes | None],
          only: tuple[str, ...] = POSES) -> dict:
    """{'gear': {node: [q0, p0, q1, p1]}, 'vtol': {...}}: per pose the nodes of a skeleton (the hull, or a
    part with its own: a landing leg) that move, with their local rotation and position before (0) and
    after (1); None where a node keeps its own. Rounded, for vehicles.json. A pose without moving nodes
    is left out. adb: the .adb, or its deploy_names(); only: the poses to look at."""
    by_hash = {}
    for name in node_names:
        by_hash.setdefault(zlib.crc32(name.encode()), name)
    lib = Library(chrparams, read)
    out = {}
    for pose, anims in (adb if isinstance(adb, dict) else deploy_names(adb)).items():
        if pose not in only:
            continue
        moved: dict[str, list] = {}
        for name, backwards in anims:
            found = lib.find(name)
            if found is None:
                continue
            data, tracks = found
            for h, (q0, p0, q1, p1) in ends(data, tracks, backwards).items():
                node = by_hash.get(h)
                if node is None or not _moves(q0, p0, q1, p1):
                    continue
                moved[node] = [_round(q0), _round(p0), _round(q1), _round(p1)]
        if moved:
            out[pose] = moved
    return out


def _moves(q0, p0, q1, p1) -> bool:
    if q0 is not None and q1 is not None:
        dot = abs(sum(a * b for a, b in zip(q0, q1)))
        if 2 * math.acos(min(1.0, dot)) > EPS:
            return True
    if p0 is not None and p1 is not None and math.dist(p0, p1) > EPS:
        return True
    return False


def _round(v):
    return None if v is None else [round(x, 5) for x in v]


PART_POSES = {"gear": ("gear", "legs"), "vtol": ("vtol", "main", "mav")}   # which parts move for a pose


def add_poses(vehicles: dict[str, dict], read: Callable[[str], bytes | None]) -> int:
    """Put 'poses' (nodes of the hull) and 'part_poses' ({pose: {part geometry: nodes}}: parts with a
    skeleton of their own, like landing legs) on every vehicle of bridge.scgeom.vehicles() whose
    animations move something; read: a file of Data.p4k by its path under Data/. Returns how many
    vehicles move. One vehicle or part that cannot be read is left as it is. A part drawn as a skinned
    mesh (.skin) stays as it is: only node animations are followed."""
    from .scgeom import GeometryError, node_names

    names_of: dict[str, dict] = {}
    hulls: dict[tuple, dict] = {}
    parts_done: dict[tuple[str, str], dict] = {}

    def skeleton(adb_path: str, geometry: str, only: tuple[str, ...], also: tuple[str, ...] = ()) -> dict:
        try:
            if adb_path.lower() not in names_of:
                adb = read("Animations/Mannequin/ADB/" + adb_path)
                names_of[adb_path.lower()] = deploy_names(adb) if adb else {}
            anims = names_of[adb_path.lower()]
            if also:                # what the vehicle plays by itself on landing (scgeom.landing_also)
                anims = {**anims, "gear": [*anims.get("gear", []), *((n, False) for n in also)]}
            if not any(anims.get(p) for p in only):
                return {}
            chrparams = read(geometry[:-4] + ".chrparams")
            cga = read(geometry) if chrparams else None
            return poses(anims, chrparams, node_names(cga), read, only) if cga else {}
        except (AnimError, GeometryError, struct.error, ValueError, KeyError, IndexError) as err:
            log.debug("%s: %s", geometry, err)
            return {}

    count = 0
    for v in vehicles.values():
        geometry, adb_path = v.get("geometry") or "", v.get("animations") or ""
        if not adb_path:
            continue
        if geometry.lower().endswith(".cga"):
            also = tuple(v.get("landing_also") or ())
            key = (geometry.lower(), adb_path.lower(), also)
            if key not in hulls:
                hulls[key] = skeleton(adb_path, geometry, POSES, also)
            if hulls[key]:
                v["poses"] = hulls[key]
        own: dict[str, dict] = {}
        for group, _parent, _port, g in v.get("parts") or ():
            for pose, groups in PART_POSES.items():
                if group not in groups or not g.lower().endswith(".cga"):
                    continue
                key = (g.lower(), adb_path.lower(), pose)
                if key not in parts_done:
                    parts_done[key] = skeleton(adb_path, g, (pose,)).get(pose) or {}
                if parts_done[key]:
                    own.setdefault(pose, {})[g] = parts_done[key]
        if own:
            v["part_poses"] = own
        if v.get("poses") or own:
            count += 1
    return count
