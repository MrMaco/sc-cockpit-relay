"""The fleet's files, and matching a ship to the game's own vehicle names.

cache/fleet.json, written only by the fleet page (window.py):
  {"version": 1,
   "ships": [{"id": "h3", "name": "Hornet F7C", "code": "ANVL_Hornet_F7C", "kind": "pledged",
              "custom": "", "pledge": "Standalone Ship - Hornet", "source": "hangarxplor"}],
   "answers": {"gama_hyun": "bought"},            a ship seen in the game that is not in your hangar
   "imported": {"hangarxplor": "2026-12-17T21:00:00Z"}}
cache/fleet-seen.json, written only by the plugin while the bridge runs (__init__.py):
  {"version": 1, "seen": {"gama_hyun": {"class": "GAMA_Hyun", "first": "…", "last": "…",
                          "weapons": [["TOAG_LaserRepeater_S3", 4]], "armed": "…"}},
   "listed": {"listed": 30, "total": 30, "time": "…"}}
  weapons: what the telemetry named last time in that vehicle (class names without their serial numbers), armed: when
Both hold ship names, kinds and the classes you sat in: no handle, no prices, nothing of an import file
beyond the catalogue's fields. One writer per file, so the page and the bridge never overwrite each other.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import unicodedata
from pathlib import Path

VERSION = 1
KINDS = ("pledged", "loaner", "bought", "earned", "rented", "others")
STAYS = ("pledged", "loaner")                      # what a wipe keeps
ANSWERS = KINDS + ("ignore",)          # what a ship seen in the game is: pledged too, without an import
COUNTED = ("pledged", "loaner", "bought", "earned", "rented")     # what the game lists as yours
MAX_SHIPS = 2000
TEXT = 80


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso(epoch: float) -> str:
    try:
        return dt.datetime.fromtimestamp(float(epoch), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError, OSError):
        return now_iso()


def _text(v, n: int = TEXT) -> str:
    s = "".join(" " if ch.isspace() else ch for ch in str(v if v is not None else "") if ch.isprintable() or ch.isspace())
    return " ".join(s.split())[:n]


def norm(s) -> str:
    """A name to compare: letters and digits only, without accents (Hyūn is Hyun)."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def words(s) -> tuple[str, ...]:
    """The words of a name, as norm() writes them."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return tuple(w for w in re.split(r"[^a-z0-9]+", s) if w)


def contains(text, part) -> bool:
    """The words of part stand in text, one after the other."""
    t, p = words(text), words(part)
    return bool(p) and any(t[i:i + len(p)] == p for i in range(len(t) - len(p) + 1))


def remember(records: list[dict], before: list[dict]) -> list[dict]:
    """Ships without a code from an import (HangarXPLOR's CSV: your name for a ship instead of the ship, and
    "undefined" for one it does not know) take the ship, code and your name from the same source's import
    before (the JSON file has them): the same pledge with the same name or your name for it, or else the only
    ship of that pledge. The pledge's own name says nothing about the ship: an upgraded pledge keeps the
    name of the ship it was bought for (a Mercury Star Runner in "Standalone Ship - Kruger P-72")."""
    left = list(before)
    out = []
    for r in records:
        r = dict(r)
        if not r.get("code") and left:
            same = [b for b in left if b.get("pledge") == r.get("pledge")]
            called = norm(r.get("name"))
            hit = next((b for b in same if called and called in {norm(b.get("name")), norm(b.get("custom"))}), None)
            if hit is None and len(same) == 1 and same[0]["kind"] == r.get("kind", "pledged"):
                hit = same[0]
            if hit is not None:
                r.update(name=hit["name"], code=hit.get("code") or "", custom=hit.get("custom") or r.get("custom") or "")
                left.remove(hit)
        out.append(r)
    return out


def resolve(records: list[dict], names: "Names") -> list[dict]:
    """Ships from an import without a ship code: the game's class from the name, or from a game name inside
    it (Dragonfly Star Kitten Edition). A name the game does not know stays as it is (it may be yours: the
    CSV cannot tell, and the pledge does not either, see remember)."""
    out = []
    for r in records:
        r = dict(r)
        if not r.get("code") and names.classes:
            own = names.match("", r.get("name") or "") or names.within(r.get("name") or "")
            if own:
                r["code"] = own
        out.append(r)
    return out


def same_class(seen: str, game: str) -> bool:
    """A class the telemetry sent is this game class, or a variant of it (anvl_hornet_f7c_mk2_pu)."""
    return bool(game) and (seen == game or seen.startswith(game + "_"))


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _load(path: Path) -> dict | None:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("version") == VERSION else None


# ---------------------------------------------------------------- the game's vehicle names
class Names:
    """The game's vehicles by class (global.ini vehicle_Name<class>, keys in lower case), to match a ship from
    an import to the class the telemetry sends: the same code, else one game name that is the same (its full
    name, with or without the maker, or its short name)."""

    def __init__(self, names: dict[str, str]):
        from ....ships import MAKER_WORDS, vehicle_label

        self.names = names
        self.label_of = lambda key: vehicle_label(key, names)
        self.classes = {k for k in names if not k.endswith("_short")}
        self.by_name: dict[str, set[str]] = {}
        self.by_words: dict[tuple[str, ...], set[str]] = {}          # the same names as words, for within()
        for k, v in names.items():
            base = k[:-6] if k.endswith("_short") else k
            if base in self.classes:
                first, _, rest = v.partition(" ")
                for text in (v, rest) if first.lower() in MAKER_WORDS and rest else (v,):   # "Gatac Hyūn": Hyun too
                    self.by_name.setdefault(norm(text), set()).add(base)
                    self.by_words.setdefault(words(text), set()).add(base)
        self.by_words.pop((), None)

    def full(self, key: str) -> str:
        """The game's full name for a class, without its maker (Mercury Star Runner, Pioneer)."""
        from ....ships import MAKER_WORDS

        v = self.names.get(key) or self.label_of(key)
        first, _, rest = v.partition(" ")
        return rest if first.lower() in MAKER_WORDS and rest else v

    def within(self, text: str) -> str:
        """The class whose name stands in the text word for word, the longest one; '' when none or two
        (Package - Mercury Star Runner Starter Pack: the Mercury Star Runner)."""
        got = words(text)
        best, found = 0, set()
        for i in range(len(got)):
            for j in range(len(got), i, -1):
                if j - i < best:
                    break
                classes = self.by_words.get(got[i:j])
                if classes and (j - i > 1 or len(got[i]) >= 4):          # one short word says too little
                    if j - i > best:
                        best, found = j - i, set(classes)
                    elif j - i == best:
                        found |= classes
                    break
        return next(iter(found)) if len(found) == 1 else ""

    def match(self, code: str, name: str) -> str:
        """The game's class (lower case) for a ship, or '' when nothing matches for sure."""
        c = str(code or "").strip().lower()
        if c in self.classes:
            return c
        found = self.by_name.get(norm(name)) or set()
        return next(iter(found)) if len(found) == 1 else ""


# ---------------------------------------------------------------- cache/fleet.json (the page)
def fleet_path(project: Path) -> Path:
    return Path(project) / "cache" / "fleet.json"


def seen_path(project: Path) -> Path:
    return Path(project) / "cache" / "fleet-seen.json"


class FleetStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._read()

    def _read(self) -> dict:
        out = {"version": VERSION, "ships": [], "answers": {}, "imported": {}}
        d = _load(self.path)
        if d is None:
            return out
        for s in (d.get("ships") or [])[:MAX_SHIPS]:
            if isinstance(s, dict) and isinstance(s.get("id"), str) and _text(s.get("name")) and s.get("kind") in KINDS:
                out["ships"].append({"id": s["id"], "name": _text(s["name"]), "code": _text(s.get("code")),
                                     "kind": s["kind"], "custom": _text(s.get("custom")),
                                     "pledge": _text(s.get("pledge")), "source": _text(s.get("source"), 30) or "you"})
        out["answers"] = {str(k): v for k, v in (d.get("answers") or {}).items() if v in ANSWERS} \
            if isinstance(d.get("answers"), dict) else {}
        out["imported"] = {str(k): _text(v, 20) for k, v in (d.get("imported") or {}).items()} \
            if isinstance(d.get("imported"), dict) else {}
        return out

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.data))

    def _id(self, prefix: str) -> str:
        used = {s["id"] for s in self.data["ships"]}
        n = 1
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"

    def replace(self, source: str, records: list[dict]) -> int:
        """An import: the ships of that source become these (your own and the other sources' stay)."""
        with self.lock:
            kept = [s for s in self.data["ships"] if s["source"] != source]
            self.data["ships"] = kept
            prefix = (source[:1] or "x").lower()
            added = 0
            for r in records:
                if len(self.data["ships"]) >= MAX_SHIPS:
                    break
                name = _text(r.get("name"))
                if not name:
                    continue
                kind = r.get("kind") if r.get("kind") in KINDS else "pledged"
                self.data["ships"].append({"id": self._id(prefix), "name": name, "code": _text(r.get("code")),
                                           "kind": kind, "custom": _text(r.get("custom")),
                                           "pledge": _text(r.get("pledge")), "source": source})
                added += 1
            self.data["imported"][source] = now_iso()
            _save(self.path, self.data)
            return added

    def add(self, name: str, kind: str) -> dict:
        name = _text(name)
        if not name or kind not in KINDS:
            raise ValueError("A ship needs a name and a kind: " + ", ".join(KINDS) + ".")
        with self.lock:
            if len(self.data["ships"]) >= MAX_SHIPS:
                raise ValueError(f"The fleet holds at most {MAX_SHIPS} ships.")
            ship = {"id": self._id("y"), "name": name, "code": "", "kind": kind, "custom": "", "pledge": "",
                    "source": "you"}
            self.data["ships"].append(ship)
            _save(self.path, self.data)
            return dict(ship)

    def set_kind(self, sid: str, kind: str) -> None:
        if kind not in KINDS:
            raise ValueError("The kind is one of " + ", ".join(KINDS) + ".")
        with self.lock:
            ship = next((s for s in self.data["ships"] if s["id"] == sid), None)
            if ship is None:
                raise ValueError("That ship is not in your fleet.")
            ship["kind"] = kind
            _save(self.path, self.data)

    def remove(self, sid: str) -> None:
        with self.lock:
            ship = next((s for s in self.data["ships"] if s["id"] == sid), None)
            if ship is None:
                raise ValueError("That ship is not in your fleet.")
            if ship["source"] != "you":
                raise ValueError("An imported ship goes when you import again without it.")
            self.data["ships"].remove(ship)
            _save(self.path, self.data)

    def answer(self, key: str, kind: str | None) -> None:
        """A ship seen in the game: one of the kinds, or ignore; None forgets the answer."""
        key = str(key or "").strip().lower()
        if not key or len(key) > 120:
            raise ValueError("Which ship?")
        if kind is not None and kind not in ANSWERS:
            raise ValueError("The answer is one of " + ", ".join(ANSWERS) + ".")
        with self.lock:
            if kind is None:
                self.data["answers"].pop(key, None)
            else:
                self.data["answers"][key] = kind
            _save(self.path, self.data)


# ---------------------------------------------------------------- cache/fleet-seen.json (the bridge)
class SeenStore:
    """The vehicles you sat in and how many the game lists for you; written by the plugin while the bridge runs."""

    WRITE_AGAIN_S = 3600.0

    def __init__(self, path: Path):
        self.path = Path(path)
        d = _load(self.path) or {}
        self.data = {"version": VERSION,
                     "seen": {str(k): v for k, v in (d.get("seen") or {}).items() if isinstance(v, dict)},
                     "listed": d.get("listed") if isinstance(d.get("listed"), dict) else {}}
        self._written: dict[str, float] = {}
        self._armed: dict[str, float] = {}

    def saw(self, cls: str, now: float) -> bool:
        """You sit in a vehicle of this class; True when the file was written."""
        cls = _text(cls, 120)
        key = cls.lower()
        if not key:
            return False
        entry = self.data["seen"].get(key)
        stamp = iso(now)
        if entry is None:
            self.data["seen"][key] = {"class": cls, "first": stamp, "last": stamp}
        elif now - self._written.get(key, 0.0) < self.WRITE_AGAIN_S:
            return False
        else:
            entry["last"] = stamp
        self._written[key] = now
        _save(self.path, self.data)
        return True

    def armed(self, cls: str, weapons: list[str], now: float) -> bool:
        """The weapons the telemetry names in a vehicle of this class (class names); written when they change,
        else at most once an hour. True when the file was written."""
        key = _text(cls, 120).lower()
        entry = self.data["seen"].get(key)
        if entry is None:
            return False
        rows = count_weapons(weapons)
        if not rows:
            return False
        if rows == entry.get("weapons") and now - self._armed.get(key, 0.0) < self.WRITE_AGAIN_S:
            return False
        entry["weapons"], entry["armed"] = rows, iso(now)
        self._armed[key] = now
        _save(self.path, self.data)
        return True

    def listed(self, listed: int, total: int, when: float) -> None:
        self.data["listed"] = {"listed": int(listed), "total": int(total), "time": iso(when)}
        _save(self.path, self.data)


def count_weapons(weapons: list[str]) -> list[list]:
    """Weapon classes counted, sorted: [[class, how many], …]."""
    counted: dict[str, int] = {}
    for w in weapons:
        w = _text(w, 120)
        if w:
            counted[w] = counted.get(w, 0) + 1
    return sorted([w, n] for w, n in counted.items())


def read_seen(path: Path) -> dict:
    d = _load(path) or {}
    seen = {str(k): v for k, v in (d.get("seen") or {}).items() if isinstance(v, dict)}
    listed = d.get("listed") if isinstance(d.get("listed"), dict) else {}
    return {"seen": seen, "listed": listed}


# ---------------------------------------------------------------- RSI's loaner list (the plugin loaners)
def loaners_path(project: Path) -> Path:
    return Path(project) / "cache" / "fleet-loaners.json"


def write_loaners(path: Path, source: str, rows: list[dict]) -> dict:
    """The loaner list as a source plugin got it (fleet.loaner records), with when and from which plugin."""
    clean = []
    for r in rows[:400]:
        ship = _text(r.get("ship"), 120)
        loaners = [_text(x, 120) for x in (r.get("loaners") or []) if _text(x, 120)][:12]
        if ship and loaners:
            clean.append({"ship": ship, "loaners": loaners})
    first = rows[0] if rows else {}
    data = {"version": VERSION, "fetched": now_iso(), "source": _text(source), "updated": _text(first.get("updated"), 60),
            "build": _text(first.get("build"), 40), "rows": clean}
    _save(Path(path), data)
    return data


def read_loaners(path: Path) -> dict | None:
    d = _load(path)
    if not d or not isinstance(d.get("rows"), list):
        return None
    return d


def ship_words(name: str) -> tuple[str, ...]:
    """A ship's name as words to compare with the list: "w/" is "with" (Carrack w/ C8X)."""
    return words(re.sub(r"\bw\s*/\s*", "with ", str(name or ""), flags=re.IGNORECASE))


def alternatives(cell: str) -> list[tuple[str, ...]]:
    """The ship names one cell of the list stands for, as words():
      "Carrack / Carrack Expedition"    → carrack · carrack expedition
      "600i Explorer and Executive"     → 600i explorer · 600i executive (the shorter side takes the rest's start)
      "X1 (+ Velocity, Force)"          → x1 · x1 velocity · x1 force
    Other brackets ("(Concept)") are left out."""
    out: list[tuple[str, ...]] = []
    cell = re.sub(r"\bw\s*/\s*", "with ", str(cell or ""), flags=re.IGNORECASE)
    for part in cell.split("/"):
        extra: list[str] = []
        m = re.search(r"\(\s*\+\s*([^)]*)\)", part)
        if m:
            extra = [x for x in (y.strip() for y in m.group(1).split(",")) if x]
        part = re.sub(r"\([^)]*\)", " ", part)
        sides = [words(x) for x in re.split(r"\band\b|&", part)]
        sides = [x for x in sides if x]
        if not sides:
            continue
        first = sides[0]
        for side in sides:
            name = side if len(side) >= len(first) or side is first else first[:len(first) - len(side)] + side
            out.append(name)
            out += [name + words(e) for e in extra]
    return list(dict.fromkeys(out))


def loaner_row(rows: list[dict], names: list[str]) -> dict | None:
    """The row of the list for a ship you own (by any of its names): the same name first, else the longest
    one its name starts with ("Dragonfly" for "Dragonfly Star Kitten Edition")."""
    mine = [ship_words(n) for n in names if ship_words(n)]
    best, score = None, 0
    for r in rows:
        for alt in alternatives(r.get("ship", "")):
            for w in mine:
                if w == alt:
                    s = 1000 + len(alt)
                elif len(alt) < len(w) and w[:len(alt)] == alt:
                    s = len(alt)
                else:
                    continue
                if s > score:
                    best, score = r, s
    return best
