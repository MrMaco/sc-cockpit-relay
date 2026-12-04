"""Reader for Star Citizen's game database (DataCore, Data/Game2.dcb in Data.p4k), read-only.

The file holds the definitions of thousands of structures and 100,000+ records: ships, items,
mineable rocks and where they spawn. bridge/scdata.py takes it from Data.p4k and uses this module
to pull out what the bridge needs (the scan signatures: bridge/signatures.py).

Layout (version 6 to 8; 8 since 4.x):
  header       30 × int32: version, counts of every table and value array, two text sizes
  structs      16 bytes each: name, parent, property count, first property, node type
  properties   12 bytes each: name, struct (for class/pointer types), data type, conversion
  enums         8 bytes each
  data mappings 8 bytes each: instance count and struct, in the order the instances follow
  records      36 bytes (32 before version 8): name, file, tag, struct, id, instance
  value arrays int8 ... reference, enum options: what arrays point into
  text         two tables: values and file names, then the names of structs and properties
  instances    per data mapping, back to back

A record is an instance of a struct; references between records go by their 16-byte id.
"""
from __future__ import annotations

import struct
from functools import lru_cache
from typing import Any

T_BOOL, T_I8, T_I16, T_I32, T_I64, T_U8, T_U16, T_U32, T_U64 = 1, 2, 3, 4, 5, 6, 7, 8, 9
T_STR, T_F32, T_F64, T_LOC, T_GUID, T_ENUM, T_CLASS = 0xA, 0xB, 0xC, 0xD, 0xE, 0xF, 0x10
T_STRONG, T_WEAK, T_REF = 0x110, 0x210, 0x310

INLINE = {T_BOOL: 1, T_I8: 1, T_I16: 2, T_I32: 4, T_I64: 8, T_U8: 1, T_U16: 2, T_U32: 4, T_U64: 8,
          T_STR: 4, T_F32: 4, T_F64: 8, T_LOC: 4, T_GUID: 16, T_ENUM: 4, T_STRONG: 8, T_WEAK: 8, T_REF: 20}
FMT = {T_BOOL: "<?", T_I8: "<b", T_I16: "<h", T_I32: "<i", T_I64: "<q", T_U8: "<B", T_U16: "<H", T_U32: "<I",
       T_U64: "<Q", T_F32: "<f", T_F64: "<d"}
# value arrays, in the order they follow the records: (name, element size)
ARRAYS = (("i8", 1), ("i16", 2), ("i32", 4), ("i64", 8), ("u8", 1), ("u16", 2), ("u32", 4), ("u64", 8),
          ("bool", 1), ("f32", 4), ("f64", 8), ("guid", 16), ("str", 4), ("loc", 4), ("enum", 4),
          ("strong", 8), ("weak", 8), ("ref", 20), ("enumopt", 4))
# the header counts them in another order
HEADER_ORDER = ("bool", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "f32", "f64", "guid", "str", "loc",
                "enum", "strong", "weak", "ref", "enumopt")
ARRAY_OF = {T_BOOL: "bool", T_I8: "i8", T_I16: "i16", T_I32: "i32", T_I64: "i64", T_U8: "u8", T_U16: "u16",
            T_U32: "u32", T_U64: "u64", T_STR: "str", T_F32: "f32", T_F64: "f64", T_LOC: "loc", T_GUID: "guid",
            T_ENUM: "enum", T_STRONG: "strong", T_WEAK: "weak", T_REF: "ref"}
NO_REF = "0" * 32


class DataCoreError(Exception):
    pass


class DataCore:
    def __init__(self, data: bytes):
        if len(data) < 120:
            raise DataCoreError("too short for a DataCore file")
        self.b = memoryview(data)
        h = struct.unpack_from("<30i", data, 0)
        self.version = h[1]
        if self.version not in (6, 7, 8):
            raise DataCoreError(f"DataCore version {self.version} is not supported (6 to 8)")
        n_struct, n_prop, n_enum, n_map, n_rec = h[4:9]
        counts = dict(zip(HEADER_ORDER, h[9:28]))
        text1, text2 = h[28] & 0xFFFFFFFF, h[29] & 0xFFFFFFFF
        o = 120
        self.structs = [struct.unpack_from("<iiHHI", data, o + 16 * i) for i in range(n_struct)]
        o += 16 * n_struct
        self.props = [struct.unpack_from("<iHHHH", data, o + 12 * i) for i in range(n_prop)]
        o += 12 * n_prop
        o += 8 * n_enum
        self.maps = [struct.unpack_from("<Ii", data, o + 8 * i) for i in range(n_map)]
        o += 8 * n_map
        if self.version >= 8:     # name, file, tag, struct, id, instance, size
            self.records = [struct.unpack_from("<iiii16sHH", data, o + 36 * i) for i in range(n_rec)]
            o += 36 * n_rec
        else:
            self.records = [(n, f, -1, s, g, i, z) for n, f, s, g, i, z in
                            (struct.unpack_from("<iii16sHH", data, o + 32 * i) for i in range(n_rec))]
            o += 32 * n_rec
        self.arrays: dict[str, tuple[int, int]] = {}
        for key, size in ARRAYS:
            self.arrays[key] = (o, size)
            o += counts[key] * size
        self.text1 = o
        self.text2 = o + text1
        o += text1 + text2
        self._sizes: dict[int, int] = {}
        self.blocks: dict[int, tuple[int, int]] = {}
        for count, sidx in self.maps:
            size = self.size_of(sidx)
            self.blocks[sidx] = (o, size)
            o += size * count
        if o != len(data):
            raise DataCoreError(f"layout does not add up ({o} of {len(data)} bytes): another DataCore version?")
        self.struct_index = {self.struct_name(i): i for i in range(n_struct)}
        self._by_id: dict[str, int] | None = None
        self._by_name: dict[str, int] | None = None

    # ---------------------------------------------------------------- text
    def _cstr(self, base: int, off: int) -> str:
        start = base + off
        end = start
        b = self.b
        while b[end] != 0:
            end += 1
        return bytes(b[start:end]).decode("utf-8", "replace")

    @lru_cache(maxsize=None)
    def name(self, off: int) -> str:
        """A name of a struct, property or record (the second text table)."""
        return self._cstr(self.text2, off)

    @lru_cache(maxsize=None)
    def text(self, off: int) -> str:
        """A text value or a file name (the first text table)."""
        return self._cstr(self.text1, off)

    # ---------------------------------------------------------------- structs
    def struct_name(self, sidx: int) -> str:
        return self.name(self.structs[sidx][0])

    @lru_cache(maxsize=None)
    def fields(self, sidx: int) -> tuple:
        _name, parent, count, first, _node = self.structs[sidx]
        own = tuple(self.props[first + i] for i in range(count))
        return (self.fields(parent) if parent != -1 else ()) + own

    def size_of(self, sidx: int) -> int:
        if sidx not in self._sizes:
            size = 0
            for _n, psidx, dtype, conv, _p in self.fields(sidx):
                if conv != 0:
                    size += 8
                elif dtype == T_CLASS:
                    size += self.size_of(psidx)
                else:
                    size += INLINE[dtype]
            self._sizes[sidx] = size
        return self._sizes[sidx]

    # ---------------------------------------------------------------- values
    def _at(self, key: str, idx: int) -> int:
        base, size = self.arrays[key]
        return base + idx * size

    def _value(self, dtype: int, off: int, depth: int) -> Any:
        if dtype in FMT:
            return struct.unpack_from(FMT[dtype], self.b, off)[0]
        if dtype in (T_STR, T_LOC, T_ENUM):
            return self.text(struct.unpack_from("<i", self.b, off)[0])
        if dtype == T_GUID:
            return bytes(self.b[off:off + 16]).hex()
        if dtype in (T_STRONG, T_WEAK):
            sidx, inst = struct.unpack_from("<ii", self.b, off)
            if sidx == -1:
                return None
            if dtype == T_STRONG and depth > 0:
                return self.instance(sidx, inst, depth - 1)
            return {"_ptr": self.struct_name(sidx), "_inst": inst}
        if dtype == T_REF:
            return {"_ref": bytes(self.b[off + 4:off + 20]).hex()}
        raise DataCoreError(f"unknown data type {dtype:#x}")

    def instance(self, sidx: int, inst: int, depth: int = 6) -> dict:
        base, size = self.blocks[sidx]
        return self._read(sidx, base + inst * size, depth)

    def _read(self, sidx: int, off: int, depth: int) -> dict:
        out: dict[str, Any] = {"_type": self.struct_name(sidx)}
        for name_off, psidx, dtype, conv, _p in self.fields(sidx):
            name = self.name(name_off)
            if conv != 0:
                count, first = struct.unpack_from("<ii", self.b, off)
                off += 8
                if dtype == T_CLASS:
                    out[name] = ([self.instance(psidx, first + i, depth - 1) for i in range(count)]
                                 if depth > 0 else [])
                else:
                    key = ARRAY_OF[dtype]
                    out[name] = [self._value(dtype, self._at(key, first + i), depth) for i in range(count)]
            elif dtype == T_CLASS:
                out[name] = self._read(psidx, off, depth - 1) if depth > 0 else {}
                off += self.size_of(psidx)
            else:
                out[name] = self._value(dtype, off, depth)
                off += INLINE[dtype]
        return out

    # ---------------------------------------------------------------- records
    def record(self, i: int, depth: int = 6) -> dict:
        name_off, file_off, _tag, sidx, _guid, inst, _size = self.records[i]
        d = self.instance(sidx, inst, depth)
        d["_record"] = self.name(name_off)
        d["_file"] = self.text(file_off)
        return d

    def records_of(self, struct_name: str) -> list[int]:
        sidx = self.struct_index.get(struct_name)
        return [i for i, r in enumerate(self.records) if r[3] == sidx] if sidx is not None else []

    def record_name(self, i: int) -> str:
        return self.name(self.records[i][0])

    def find(self, ref: Any, depth: int = 4) -> dict | None:
        """The record a reference ({"_ref": id}) or an id points to; None if empty or unknown."""
        rid = ref.get("_ref") if isinstance(ref, dict) else ref
        if not rid or rid == NO_REF:
            return None
        if self._by_id is None:
            self._by_id = {r[4].hex(): i for i, r in enumerate(self.records)}
        i = self._by_id.get(rid)
        return None if i is None else self.record(i, depth)

    def find_name(self, name: str, depth: int = 4) -> dict | None:
        """A record by its full name, e.g. EntityClassDefinition.MineableRock_SurfaceCommon_Iron."""
        if self._by_name is None:
            self._by_name = {self.record_name(i): i for i in range(len(self.records))}
        i = self._by_name.get(name)
        return None if i is None else self.record(i, depth)
