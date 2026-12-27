"""The game database for everyone who reads it: one reader per Read the game files (python -m bridge.scdata).

The core opens Data.p4k, reads the game database (Data/Game2.dcb, bridge/datacore.py) and the texts
(global.ini) once; then its own parts (scan signatures, vehicle shapes, power) and every plugin that is on
(Plugin.game_data, through GameData.db) ask this reader for what they need. What more than one of them reads
is read once and kept for the rest of the run:
  - a record by its reference or an entity by its class name, with its component pointers;
  - one component of an entity, read to exactly the depth asked (a component read deeper is another answer, and
    a part that looks at all of it, a regular expression over the whole, must get the depth it asked for); kept
    only for the kinds more than one part reads (KEEP: a default loadout, the power an item makes or uses),
    so the run does not hold every component it ever read (27-12-2026: holding all of them took the peak of
    Read the game files from 2.0 to 3.0 GB; now 2.4 GB, and 16 s instead of 21);
  - an item's AttachDef, which nearly every part reads (attach()): only what they read of it (its type,
    subtype, size, grade and the key of its name), kept for every item;
  - every EntityClassDefinition once (entities(): its index, class name and component pointers), the contract
    givers (generators()) and other tables by type (records());
  - the texts of global.ini (text(), label()).
What a part makes of it stays with that part: its own file, its own rules for a name, its own walk through a
loadout. This reader knows nothing of the plugins. Nothing is written here and nothing leaves this PC.

Every answer is shared: a part must not change a dict or list it gets (copy it first).
"""
from __future__ import annotations

import re
from typing import Any

NO_REF = "00000000000000000000000000000000"
EMPTY_TEXT = re.compile(r"^(<=.*=>|@?LOC_\w+|)$", re.I)
ATTACH = "SAttachableComponentParams"
LOADOUT = "SEntityComponentDefaultLoadoutParams"
RESOURCE = "ItemResourceComponentParams"
KEEP = (LOADOUT, RESOURCE)                  # the components more than one part reads: kept for the run
ATTACH_FIELDS = ("Type", "SubType", "Size", "Grade")      # what the parts read of an AttachDef (and its name)
KEEP_TABLES = ("ContractGenerator",)        # the tables more than one part reads (missions, wikelo)


def ref(v: Any) -> str | None:
    """The id a reference ({"_ref": id}) points to; None for none or the empty one."""
    rid = v.get("_ref") if isinstance(v, dict) else None
    return rid if rid and rid != NO_REF else None


def short(record_name: Any) -> str:
    """A record's name without its type: EntityClassDefinition.GAMA_Hyun → GAMA_Hyun."""
    return str(record_name or "").split(".", 1)[-1]


def components(rec: dict | None) -> dict[str, int]:
    """An entity's components: struct name → instance."""
    return {c["_ptr"]: c["_inst"] for c in (rec or {}).get("Components") or [] if isinstance(c, dict) and "_ptr" in c}


def words(name: str) -> str:
    """volt_sniper_energy_01 → volt sniper energy 01; ShipAmbush → Ship Ambush."""
    s = re.sub(r"[_\s]+", " ", str(name or "")).strip()
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return re.sub(r"\s+", " ", s)


def text_of(key: Any, labels: dict[str, str]) -> str:
    """A text key (@Name) in global.ini; '' for none or a placeholder. A key without @ that global.ini does not
    have is the text itself."""
    if not isinstance(key, str) or not key.strip():
        return ""
    k = key.strip()
    s = labels.get(k.lstrip("@").lower(), "" if k.startswith("@") else k).strip()
    return "" if EMPTY_TEXT.match(s) else s


def _is_ptrs(v: Any) -> bool:
    """components() of an entity, not the entity's record (which has its _record and Components)."""
    return isinstance(v, dict) and "Components" not in v and "_record" not in v


class GameDB:
    """One run's reader of the game database (dc: bridge.datacore.DataCore, or a stand-in with the same calls;
    labels: global.ini, keys in lower case)."""

    def __init__(self, dc, labels: dict[str, str] | None = None):
        self.dc = dc
        self.labels = labels or {}
        self._records: dict[tuple, dict | None] = {}
        self._entities: dict[str, dict | None] = {}
        self._parts: dict[tuple, Any] = {}
        self._attach: dict[Any, dict] = {}
        self._index: list[tuple[int, str, dict[str, int]]] | None = None
        self._tables: dict[tuple, list] = {}
        self.asked: dict[str, int] = {}               # what was asked how often (the run's summary, tests)

    def _count(self, what: str) -> None:
        self.asked[what] = self.asked.get(what, 0) + 1

    # ------------------------------------------------------------ texts
    def text(self, key: Any) -> str:
        return text_of(key, self.labels)

    def label(self, key: Any) -> str:
        """global.ini as it is for a key (@ and case left out); '' when it has none."""
        return self.labels.get(str(key or "").lstrip("@").lower(), "")

    # ------------------------------------------------------------ records and entities
    def record(self, r: Any, depth: int = 0) -> dict | None:
        """The record a reference (or an id) points to, read to this depth; None for none or an unknown one."""
        rid = ref(r) if isinstance(r, dict) else (r if r and r != NO_REF else None)
        if not rid:
            return None
        key = (rid, depth)
        if key not in self._records:
            self._count("record")
            self._records[key] = self.dc.find(r, depth=depth)      # as it came: a reference or an id
        return self._records[key]

    def name_of(self, r: Any) -> str:
        """A record's name without its type ('' for none)."""
        return short((self.record(r) or {}).get("_record"))

    def entity(self, name: str) -> dict | None:
        """An EntityClassDefinition by its class name (only the component pointers: depth 0)."""
        if name not in self._entities:
            self._count("entity")
            self._entities[name] = self.dc.find_name(f"EntityClassDefinition.{name}", depth=0)
        return self._entities[name]

    def entry(self, e: dict) -> tuple[str, dict | None]:
        """The item a loadout entry names: (its key, its entity): by entityClassName, else entityClassReference.
        ('', None) for an entry that names none."""
        name = str(e.get("entityClassName") or "")
        r = e.get("entityClassReference")
        key = name or str(r.get("_ref") if isinstance(r, dict) else r or "")
        if not key:
            return "", None
        return key, (self.entity(name) if name else self.record(r))

    def part(self, rec_or_ptrs: Any, struct: str, depth: int) -> dict | None:
        """One component of an entity (its record, or its components()), read to this depth; None when it has
        none of that kind. Kept for the next part only when it is of KEEP."""
        ptrs = rec_or_ptrs if _is_ptrs(rec_or_ptrs) else components(rec_or_ptrs)
        si = self.dc.struct_index
        if struct not in ptrs or struct not in si:
            return None
        self._count(struct)
        if struct not in KEEP:
            return self.dc.instance(si[struct], ptrs[struct], depth=depth)
        key = (struct, ptrs[struct], depth)
        if key not in self._parts:
            self._parts[key] = self.dc.instance(si[struct], ptrs[struct], depth=depth)
        return self._parts[key]

    def attach(self, rec_or_ptrs: Any) -> dict:
        """What the parts read of an item's AttachDef: {Type, SubType, Size, Grade, Localization: {Name}} (the
        ones it has), kept for every item; {} when it has none. Another field of it: part(…, ATTACH, depth)."""
        ptrs = rec_or_ptrs if _is_ptrs(rec_or_ptrs) else components(rec_or_ptrs)
        if ATTACH not in ptrs or ATTACH not in self.dc.struct_index:
            return {}
        inst = ptrs[ATTACH]
        if inst not in self._attach:
            self._count("attach")
            d = (self.dc.instance(self.dc.struct_index[ATTACH], inst, depth=3) or {}).get("AttachDef") or {}
            slim = {k: d[k] for k in ATTACH_FIELDS if k in d}
            if "Localization" in d:
                loc = d["Localization"]
                slim["Localization"] = {"Name": loc["Name"]} if isinstance(loc, dict) and "Name" in loc else (
                    {} if isinstance(loc, dict) else loc)
            self._attach[inst] = slim
        return self._attach[inst]

    def loadout(self, rec_or_ptrs: Any, depth: int) -> list:
        """An entity's default loadout entries ({itemPortName, entityClassName, loadout …}); [] when it has none."""
        lo = self.part(rec_or_ptrs, LOADOUT, depth)
        return list(((lo or {}).get("loadout") or {}).get("entries") or [])

    def entities(self) -> list[tuple[int, str, dict[str, int]]]:
        """Every EntityClassDefinition once: [(its index, its class name, its components())]."""
        if self._index is None:
            self._count("entities")
            self._index = []
            for i in self.dc.records_of("EntityClassDefinition"):
                rec = self.dc.record(i, depth=0)
                self._index.append((i, short(rec.get("_record") or self.dc.record_name(i)), components(rec)))
        return self._index

    def file_of(self, i: int) -> str:
        """The file of the game a record comes from (libs/foundry/records/…)."""
        return self.dc.text(self.dc.records[i][1])

    def records(self, struct: str, depth: int) -> list[tuple[str, dict]]:
        """Every record of a type, read to this depth: [(its name without its type, the record)]; kept for the
        next part only for KEEP_TABLES."""
        key = (struct, depth)
        if key in self._tables:
            return self._tables[key]
        self._count(f"records:{struct}")
        rows = []
        for i in self.dc.records_of(struct):
            rec = self.dc.record(i, depth=depth)
            rows.append((short((rec or {}).get("_record") or self.dc.record_name(i)), rec))
        if struct in KEEP_TABLES:
            self._tables[key] = rows
        return rows

    def generators(self) -> list[tuple[str, dict]]:
        """The contract givers (ContractGenerator), each read whole: [(its name, the record)]."""
        return self.records("ContractGenerator", 14)
