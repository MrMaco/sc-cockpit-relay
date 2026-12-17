"""Sharing a shopping list: a code (or a file) you hand someone, so they can look for your materials.

The relay sends nothing: Share makes the code in the crafting window, you paste it into Discord or a
message, and the other side pastes it into theirs (Lists from others). What it holds:
  {"format": "sccr-list", "v": 1, "name": "Pioneer kit", "build": "4.10…", "made": "2026-12-17",
   "items": [{"name": "IonWave", "count": 2}],
   "need": [{"kind": "material", "name": "Copper", "by": [{"quality": 900, "amount": 2.0}]}]}
the name you type, the items and how many, and per material (or item a recipe needs) how much at which
quality: already worked out with your ticks and qualities, so it shows the same on a PC with another game
version or other settings. Never your handle (unless you type it in the name), your stock or your settings.
The code is that JSON, compressed (zlib) and written in base64url after "SCCR1."; the file is the JSON.

What someone gave you is kept in cache/crafting-shared.json (not in git), with what you marked as found:
  {"version": 1, "lists": [{"id": "l1", "added": "2026-12-17T20:00:00Z", …the list…, "found": ["material:Copper:900"]}]}
Everything in it came from someone else: it is checked and cut to size on the way in, and the page only
ever shows it as text.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import threading
import zlib
from pathlib import Path

FORMAT = "sccr-list"
V = 1
PREFIX = "SCCR1."
VERSION = 1
MAX_TEXT = 60_000                 # what the window takes in (a code or a file)
MAX_JSON = 300_000                # what a code may unpack to
MAX_LISTS = 20
MAX_ITEMS = 200
MAX_NEED = 200
MAX_BY = 12
NAME_LEN = 60
TEXT_LEN = 80


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(v, n: int = TEXT_LEN) -> str:
    s = "".join(ch if ch.isprintable() else " " if ch.isspace() else "" for ch in str(v if v is not None else ""))
    return " ".join(s.split())[:n]


def _num(v, hi: float) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not 0 <= v <= hi:
        return None
    return round(float(v), 4)


# ---------------------------------------------------------------- making a list to share
def make(shopping: dict, name: str, build: str = "") -> dict:
    """The list to share, from shop.shopping(): the name, items with counts, materials per quality."""
    return {"format": FORMAT, "v": V, "name": _text(name, NAME_LEN) or "Shopping list", "build": _text(build),
            "made": dt.date.today().isoformat(),
            "items": [{"name": _text(r["name"]), "count": int(r["count"])} for r in shopping.get("items") or []],
            "need": [{"kind": t["kind"], "name": _text(t["name"]),
                      "by": [{"quality": int(b["quality"]), "amount": round(float(b["amount"]), 4)} for b in t["by"]]}
                     for t in shopping.get("totals") or []]}


def encode(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii").rstrip("=")


# ---------------------------------------------------------------- reading what someone gave you
def decode(text: str) -> dict:
    """A share code or the JSON of a shared file, checked and cut to size; ValueError when it is neither."""
    bad = "That is not a share code of SC Cockpit Relay (or it was cut off)."
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise ValueError(bad)
    s = text.strip()
    if s.startswith(PREFIX):
        body = "".join(s[len(PREFIX):].split())
        try:
            packed = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
            unz = zlib.decompressobj()
            raw = unz.decompress(packed, MAX_JSON)
            if unz.unconsumed_tail or not unz.eof:
                raise ValueError
            d = json.loads(raw.decode("utf-8"))
        except (ValueError, zlib.error, UnicodeDecodeError):
            raise ValueError(bad) from None
    else:
        try:
            d = json.loads(s)
        except ValueError:
            raise ValueError(bad) from None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError(bad)
    if d.get("v") != V:
        raise ValueError("This list was made by another version of SC Cockpit Relay: update both.")
    return clean(d)


def clean(d: dict) -> dict:
    items = []
    for it in d.get("items") if isinstance(d.get("items"), list) else []:
        if len(items) >= MAX_ITEMS:
            break
        if isinstance(it, dict) and _text(it.get("name")):
            n = it.get("count")
            items.append({"name": _text(it["name"]),
                          "count": n if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 999 else 1})
    need = []
    for t in d.get("need") if isinstance(d.get("need"), list) else []:
        if len(need) >= MAX_NEED:
            break
        if not isinstance(t, dict) or not _text(t.get("name")):
            continue
        by = []
        for b in (t.get("by") or [])[:MAX_BY] if isinstance(t.get("by"), list) else []:
            q, a = (b.get("quality"), _num(b.get("amount"), 1e6)) if isinstance(b, dict) else (None, None)
            if isinstance(q, int) and not isinstance(q, bool) and 0 <= q <= 1000 and a is not None:
                by.append({"quality": q, "amount": a})
        if by:
            need.append({"kind": "item" if t.get("kind") == "item" else "material", "name": _text(t["name"]),
                         "by": sorted(by, key=lambda x: -x["quality"])})
    if not items and not need:
        raise ValueError("That list is empty.")
    return {"name": _text(d.get("name"), NAME_LEN) or "Shopping list", "build": _text(d.get("build")),
            "made": _text(d.get("made"), 10), "items": items, "need": need}


def found_key(kind: str, name: str, quality: int) -> str:
    return f"{kind}:{name}:{quality}"


# ---------------------------------------------------------------- the lists you were given
def store_path(project: Path) -> Path:
    return Path(project) / "cache" / "crafting-shared.json"


class SharedStore:
    """cache/crafting-shared.json: the lists others gave you, and what you marked as found."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        out = {"version": VERSION, "lists": []}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return out
        if not isinstance(d, dict) or d.get("version") != VERSION or not isinstance(d.get("lists"), list):
            return out
        for li in d["lists"][:MAX_LISTS]:
            if not isinstance(li, dict) or not isinstance(li.get("id"), str):
                continue
            try:
                kept = clean(li)
            except ValueError:
                continue
            keys = {found_key(t["kind"], t["name"], b["quality"]) for t in kept["need"] for b in t["by"]}
            out["lists"].append({"id": li["id"], "added": _text(li.get("added"), 20), **kept,
                                 "found": [k for k in li.get("found") or [] if isinstance(k, str) and k in keys]})
        return out

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def lists(self) -> list[dict]:
        with self.lock:
            return json.loads(json.dumps(self.data["lists"]))

    def add(self, text: str) -> dict:
        lst = decode(text)
        with self.lock:
            if len(self.data["lists"]) >= MAX_LISTS:
                raise ValueError(f"You keep at most {MAX_LISTS} lists from others: remove one first.")
            used = {li["id"] for li in self.data["lists"]}
            n = 1
            while f"l{n}" in used:
                n += 1
            entry = {"id": f"l{n}", "added": now_iso(), **lst, "found": []}
            self.data["lists"].append(entry)
            self._save()
            return json.loads(json.dumps(entry))

    def remove(self, lid: str) -> None:
        with self.lock:
            before = len(self.data["lists"])
            self.data["lists"] = [li for li in self.data["lists"] if li["id"] != lid]
            if len(self.data["lists"]) == before:
                raise ValueError("That list is not there any more.")
            self._save()

    def mark(self, lid: str, key: str, found: bool) -> None:
        with self.lock:
            li = next((x for x in self.data["lists"] if x["id"] == lid), None)
            if li is None:
                raise ValueError("That list is not there any more.")
            keys = {found_key(t["kind"], t["name"], b["quality"]) for t in li["need"] for b in t["by"]}
            if key not in keys:
                raise ValueError("That list has no such line.")
            have = [k for k in li["found"] if k != key]
            li["found"] = have + [key] if found else have
            self._save()
