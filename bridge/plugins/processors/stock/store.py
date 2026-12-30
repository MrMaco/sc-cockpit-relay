"""What you hold, as you fill it in on the inventory page: cache/stock.json (cache/stock-PTU.json for PTU).

The game does not tell it: its telemetry has no inventory, and Game.log only names a thing when you move it,
without an amount or a quality. So every lot is yours to keep up:

    {"version": 1, "home": "Orison", "home_place": "Stanton2_Orison",
     "lots": [{"id": "…", "kind": "material", "what": "Copper", "name": "Copper", "amount": 0.4, "quality": 640,
               "where": "Orison", "place": "Stanton2_Orison", "t": "2026-12-20T10:00:00Z"}]}

kind is "material" (amount in SCU, what = the material's id in crafting.json) or "item" (amount in pieces,
what = the item's class in crafting.json, or the name you typed). Several lots of one material are normal:
the same copper in two qualities, or in two places. where is the place's name as you typed it or as the game
writes it; place its id in the game's places (places.py, cache/sc/places.json; "" when it was not found there).
Two lots are in the same place when both ids are the same, or, when one has no id, by the name.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

VERSION = 1
KINDS = ("material", "item")
MAX_LOTS = 500
TEXT = 80
MAX_SCU = 100_000.0
MAX_PIECES = 100_000
KEPT = ("kind", "what", "name", "quality", "where", "place")       # what a change keeps of its lot (undo)


def store_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/stock.json", channel)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _text(v, n: int = TEXT) -> str:
    s = "".join(ch for ch in str(v or "") if ch.isprintable())
    return " ".join(s.split())[:n]


def fold(text) -> str:
    """How a name is compared: case, quotes and spaces left out (as the Wikelo page compares them)."""
    s = re.sub(r"[\"“”„']", "", str(text or ""))
    return re.sub(r"\s+", " ", s).strip().lower()


def names_of(thing: dict) -> set[str]:
    """The names a lot can have for a thing a contract gives or asks ({name, cls}): its name, its class, and a
    commodity's own name (res:Copper is Copper)."""
    cls = str(thing.get("cls") or "")
    return {k for k in (fold(thing.get("name")), fold(cls), fold(cls[4:]) if cls.startswith("res:") else "") if k}


def lot(body: dict) -> dict:
    """One lot as the page sends it, checked: ValueError says what is wrong."""
    kind = str(body.get("kind") or "material")
    if kind not in KINDS:
        raise ValueError("Material or item.")
    what = _text(body.get("what"))
    name = _text(body.get("name")) or what
    if not what:
        raise ValueError("Which material or item?")
    try:
        amount = float(body.get("amount"))
    except (TypeError, ValueError):
        raise ValueError("How much?") from None
    if not 0 < amount <= (MAX_SCU if kind == "material" else MAX_PIECES):
        raise ValueError("How much?")
    if kind == "item":
        amount = float(int(round(amount))) or 1.0
    try:
        quality = int(round(float(body.get("quality") if body.get("quality") not in (None, "") else 0)))
    except (TypeError, ValueError):
        raise ValueError("A quality from 0 to 1000.") from None
    if not 0 <= quality <= 1000:
        raise ValueError("A quality from 0 to 1000.")
    return {"kind": kind, "what": what, "name": name, "amount": round(amount, 4), "quality": quality,
            "where": _text(body.get("where"), 60), "place": _text(body.get("place"), 60)}


class StockStore:
    """cache/stock.json: your lots. Thread-safe; every change is written at once."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        out = {"version": VERSION, "lots": []}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return out
        if not isinstance(d, dict) or d.get("version") != VERSION:
            return out
        for r in d.get("lots") or []:
            if not isinstance(r, dict):
                continue
            try:
                good = lot(r)
            except ValueError:
                continue
            out["lots"].append({"id": _text(r.get("id"), 40) or uuid.uuid4().hex[:12], **good,
                                "t": _text(r.get("t"), 25)})
        out["lots"] = out["lots"][:MAX_LOTS]
        if _text(d.get("home"), 60):
            out["home"] = _text(d.get("home"), 60)
            if _text(d.get("home_place"), 60):
                out["home_place"] = _text(d.get("home_place"), 60)
        return out

    def home_of(self) -> str:
        """Your home as you set it ("" for none): where mission rewards go, the place a new lot gets."""
        with self.lock:
            return self.data.get("home", "")

    def home_place_of(self) -> str:
        """The id of your home in the game's places ("" for none, or when it was not found there)."""
        with self.lock:
            return self.data.get("home_place", "")

    def set_home(self, where: str, place: str = "") -> str:
        """Remember your home (once per patch in the game), with its id in the game's places when it has one.
        Returns it as kept."""
        where, place = _text(where, 60), _text(place, 60)
        if not where:
            raise ValueError("Which place?")
        with self.lock:
            self.data["home"] = where
            if place:
                self.data["home_place"] = place
            else:
                self.data.pop("home_place", None)
            self._save()
        return where

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def lots(self) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.data["lots"]]

    def add(self, body: dict) -> dict:
        new = {"id": uuid.uuid4().hex[:12], **lot(body), "t": now_iso()}
        with self.lock:
            if len(self.data["lots"]) >= MAX_LOTS:
                raise ValueError(f"At most {MAX_LOTS} lots.")
            self.data["lots"].append(new)
            self._save()
        return new

    @staticmethod
    def _here(a: dict, where: str, place: str) -> bool:
        """A lot at that place: the same id when both have one, else the same name."""
        if a.get("place") and place:
            return a["place"] == place
        return fold(a["where"]) == fold(where)

    @classmethod
    def _same(cls, a: dict, b: dict) -> bool:
        """Two lots the game would stack: the same material or item, quality and place."""
        return (a["kind"] == b["kind"] and fold(a["what"]) == fold(b["what"]) and a["quality"] == b["quality"]
                and cls._here(a, b["where"], b.get("place", "")))

    def put(self, body: dict) -> tuple[dict, dict | None, dict | None]:
        """A line of the materials list: a new lot (no id) or that lot changed. When another lot has the same
        material, quality and place, the two become one, as the game stacks them (the amounts added up).
        Returns (the lot as it is now, the lot as it was (None for a new one), the lot it went into when it
        merged (None when it did not))."""
        good = lot(body)
        lot_id = _text(body.get("id"), 40)
        with self.lock:
            lots = self.data["lots"]
            old = next((r for r in lots if r["id"] == lot_id), None) if lot_id else None
            if lot_id and old is None:
                raise ValueError("That lot is gone.")
            top = MAX_SCU if good["kind"] == "material" else MAX_PIECES
            into = next((r for r in lots if r is not old and self._same(r, good)), None)
            if into is not None:
                into["amount"] = round(min(top, into["amount"] + good["amount"]), 4)
                into["t"] = now_iso()
                if old is not None:
                    lots.remove(old)
                self._save()
                return dict(into), (dict(old) if old else None), dict(into)
            if old is None:
                if len(lots) >= MAX_LOTS:
                    raise ValueError(f"At most {MAX_LOTS} lots.")
                new = {"id": uuid.uuid4().hex[:12], **good, "t": now_iso()}
                lots.append(new)
                self._save()
                return dict(new), None, None
            was = dict(old)
            old.update(good, t=now_iso())
            self._save()
            return dict(old), was, None

    def home(self, where: str, place: str = "") -> tuple[int, int]:
        """Everything to your home (after a major patch the game moves it all there): every lot gets that place
        (its name, and its id in the game's places or none), and lots that are then the same (material or item,
        quality) become one. Returns (lots moved, lots that went into another)."""
        where, place = _text(where, 60), _text(place, 60)
        if not where:
            raise ValueError("Which place?")
        with self.lock:
            moved, merged, out = 0, 0, []
            for r in self.data["lots"]:
                if r["where"] != where or r.get("place", "") != place:
                    moved += 1
                r = {**r, "where": where, "place": place}
                into = next((x for x in out if self._same(x, r)), None)
                if into is None:
                    out.append(r)
                    continue
                top = MAX_SCU if r["kind"] == "material" else MAX_PIECES
                into["amount"] = round(min(top, into["amount"] + r["amount"]), 4)
                into["t"] = now_iso()
                merged += 1
            if moved or merged:
                for r in out:
                    r.setdefault("t", now_iso())
                self.data["lots"] = out
                self._save()
        return moved, merged

    def change(self, lot_id: str, body: dict) -> dict:
        with self.lock:
            for i, r in enumerate(self.data["lots"]):
                if r["id"] == lot_id:
                    self.data["lots"][i] = {"id": lot_id, **lot({**r, **body}), "t": now_iso()}
                    self._save()
                    return dict(self.data["lots"][i])
        raise ValueError("That lot is gone.")

    def remove(self, lot_id: str) -> None:
        with self.lock:
            before = len(self.data["lots"])
            self.data["lots"] = [r for r in self.data["lots"] if r["id"] != lot_id]
            if len(self.data["lots"]) == before:
                raise ValueError("That lot is gone.")
            self._save()

    def craft(self, used: list, made: dict | None = None) -> list[dict]:
        """One craft (the crafting window's Made one): what it used comes off the lots ([{"id", "amount"}]; a lot
        that runs out goes) and what it made, when given, goes on (one lot; onto the lot of the same item,
        quality and place). Refused with nothing changed when a lot is gone or has less than the craft takes.
        One write. Returns the changes per lot as apply() does, for undo(): [{id, kind, what, name, quality,
        where, place, delta}]."""
        take: dict[str, float] = {}
        for u in used if isinstance(used, list) else []:
            try:
                amount = float(u.get("amount")) if isinstance(u, dict) else 0.0
            except (TypeError, ValueError):
                amount = 0.0
            if amount > 0:
                key = _text(u.get("id"), 40)
                take[key] = round(take.get(key, 0.0) + amount, 4)
        if not take:
            raise ValueError("What was used?")
        new = lot(made) if made else None
        changes: list[dict] = []
        with self.lock:
            by_id = {r["id"]: r for r in self.data["lots"]}
            for key, amount in take.items():
                r = by_id.get(key)
                if r is None or r["amount"] < amount - 1e-6:
                    raise ValueError("A lot this craft takes from has less than it takes, or is gone: "
                                     "nothing changed. Open What I can make again.")
            if new is not None and len(self.data["lots"]) >= MAX_LOTS \
                    and not any(self._same(r, new) for r in self.data["lots"]):
                raise ValueError(f"At most {MAX_LOTS} lots.")
            for key, amount in take.items():
                r = by_id[key]
                r["amount"] = round(r["amount"] - amount, 4)
                r["t"] = now_iso()
                changes.append({"id": r["id"], **{k: r.get(k, "") for k in KEPT}, "delta": -amount})
            self.data["lots"] = [r for r in self.data["lots"] if r["amount"] > 0.00005]
            if new is not None:
                into = next((r for r in self.data["lots"] if self._same(r, new)), None)
                if into is None:
                    into = {"id": uuid.uuid4().hex[:12], **new, "amount": 0.0}
                    self.data["lots"].append(into)
                top = MAX_SCU if new["kind"] == "material" else MAX_PIECES
                into["amount"] = round(min(top, into["amount"] + new["amount"]), 4)
                into["t"] = now_iso()
                changes.append({"id": into["id"], **{k: into.get(k, "") for k in KEPT}, "delta": new["amount"]})
            self._save()
        return changes

    # ---------------------------------------------------------------- what contracts gave and took (contracts.py)
    def apply(self, gives: list[dict], asks: list[dict], home: str = "",
              home_place: str = "") -> tuple[list[dict], list[dict]]:
        """What contracts gave ([{name, cls, amount, unit}], unit scu: a material, else an item in pieces) goes on
        the lot of that thing at your home, else on a new lot at your home (no quality; the game sends mission
        rewards home; home_place: its id in the game's places); with no home on the first lot of that thing, else
        a new lot (no place). What they asked comes off the lots
        of that thing, the lowest quality first, and a lot that runs out goes. One write. Returns (the changes per
        lot: [{id, kind, what, name, quality, where, place, delta}], what was asked but not on your lots: [{name, cls,
        amount, unit}]); the changes are what undo() takes back."""
        changes: dict[str, dict] = {}
        short: list[dict] = []

        def note(r: dict, delta: float) -> None:
            c = changes.setdefault(r["id"], {"id": r["id"], **{k: r.get(k, "") for k in KEPT}, "delta": 0.0})
            c["delta"] = round(c["delta"] + delta, 4)

        with self.lock:
            lots = self.data["lots"]
            for g in gives:
                kind = "material" if g.get("unit") == "scu" else "item"
                top = MAX_SCU if kind == "material" else MAX_PIECES
                amount = _amount(g.get("amount"), kind)
                if amount <= 0:
                    continue
                keys = names_of(g)
                r = next((x for x in lots if x["kind"] == kind and (fold(x["what"]) in keys or fold(x["name"]) in keys)
                          and (not home or self._here(x, home, home_place))), None)
                if r is None:
                    if len(lots) >= MAX_LOTS:
                        short.append({**_thing(g), "amount": amount, "full": True})
                        continue
                    name = _text(g.get("name")) or _text(g.get("cls"))
                    r = {"id": uuid.uuid4().hex[:12], "kind": kind, "what": name, "name": name, "amount": 0.0,
                         "quality": 0, "where": _text(home, 60), "place": _text(home_place, 60) if home else "",
                         "t": now_iso()}
                    lots.append(r)
                add = round(min(amount, top - r["amount"]), 4)
                if add > 0:
                    r["amount"] = round(r["amount"] + add, 4)
                    r["t"] = now_iso()
                    note(r, add)
            for a in asks:
                kind = "material" if a.get("unit") == "scu" else "item"
                left = _amount(a.get("amount"), kind)
                keys = names_of(a)
                for r in sorted((x for x in lots if x["kind"] == kind and x["amount"] > 0
                                 and (fold(x["what"]) in keys or fold(x["name"]) in keys)), key=lambda x: x["quality"]):
                    if left <= 0.00005:
                        break
                    take = round(min(left, r["amount"]), 4)
                    r["amount"] = round(r["amount"] - take, 4)
                    r["t"] = now_iso()
                    left = round(left - take, 4)
                    note(r, -take)
                if left > 0.00005:
                    short.append({**_thing(a), "amount": left})
            self.data["lots"] = [r for r in lots if r["amount"] > 0.00005]
            if changes:
                self._save()
        return [c for c in changes.values() if c["delta"]], short

    def undo(self, changes: list[dict]) -> int:
        """Take back what apply() changed, as it changed it: what it added comes off that lot again (as far as the
        lot still has it: what you changed by hand since stays), what it took goes back on (on a new lot of the
        same kind when that one ran out). Returns how many lots changed."""
        n = 0
        with self.lock:
            by_id = {r["id"]: r for r in self.data["lots"]}
            for c in changes:
                try:
                    delta = float(c.get("delta"))
                except (TypeError, ValueError):
                    continue
                r = by_id.get(str(c.get("id")))
                if delta > 0 and r is not None:
                    r["amount"] = round(max(0.0, r["amount"] - delta), 4)
                elif delta < 0 and r is not None:
                    r["amount"] = round(r["amount"] - delta, 4)
                elif delta < 0 and len(self.data["lots"]) < MAX_LOTS:
                    try:
                        good = lot({**c, "amount": -delta})
                    except ValueError:
                        continue
                    r = {"id": _text(c.get("id"), 40) or uuid.uuid4().hex[:12], **good}
                    self.data["lots"].append(r)
                    by_id[r["id"]] = r
                else:
                    continue
                r["t"] = now_iso()
                n += 1
            self.data["lots"] = [r for r in self.data["lots"] if r["amount"] > 0.00005]
            if n:
                self._save()
        return n


def _amount(v, kind: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0.0
    if x != x or x <= 0:
        return 0.0
    return float(int(round(x))) if kind == "item" else round(min(x, MAX_SCU), 4)


def _thing(t: dict) -> dict:
    return {"name": _text(t.get("name")), "cls": _text(t.get("cls")), "unit": "scu" if t.get("unit") == "scu" else ""}
