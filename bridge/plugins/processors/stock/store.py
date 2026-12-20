"""What you hold, as you fill it in on the inventory page: cache/stock.json (cache/stock-PTU.json for PTU).

The game does not tell it: its telemetry has no inventory, and Game.log only names a thing when you move it,
without an amount or a quality. So every lot is yours to keep up:

    {"version": 1, "lots": [{"id": "…", "kind": "material", "what": "Copper", "name": "Copper",
                             "amount": 0.4, "quality": 640, "where": "Orison", "t": "2026-12-20T10:00:00Z"}]}

kind is "material" (amount in SCU, what = the material's id in crafting.json) or "item" (amount in pieces,
what = the item's class in crafting.json, or the name you typed). Several lots of one material are normal:
the same copper in two qualities, or in two places.
"""
from __future__ import annotations

import json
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


def store_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/stock.json", channel)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _text(v, n: int = TEXT) -> str:
    s = "".join(ch for ch in str(v or "") if ch.isprintable())
    return " ".join(s.split())[:n]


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
            "where": _text(body.get("where"), 60)}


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
        return out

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

    def use(self, used: list[dict]) -> int:
        """Take what a craft used off the lots ([{"id", "amount"}], from the crafting window); a lot that runs
        out goes. Returns how many lots changed."""
        n = 0
        with self.lock:
            by_id = {r["id"]: r for r in self.data["lots"]}
            for u in used:
                if not isinstance(u, dict):
                    continue
                r = by_id.get(str(u.get("id")))
                try:
                    amount = float(u.get("amount"))
                except (TypeError, ValueError):
                    continue
                if r is None or amount <= 0:
                    continue
                r["amount"] = round(r["amount"] - amount, 4)
                r["t"] = now_iso()
                n += 1
            self.data["lots"] = [r for r in self.data["lots"] if r["amount"] > 0.00005]
            if n:
                self._save()
        return n
