"""The inventory page's History: every change to your lots, and where it came from.

Each action that changes your lots (window.py) leaves one entry: when, how and what it changed, per thing:
  how      hand (a line of the materials list, the form), contract (one counted when the page opened), past
           (Count my past contracts), undo (Undo of an entry of From your contracts), craft (the crafting
           window's Made one), uncraft (a Made one undone), home (Move everything to your home)
  title    the contract as the game data writes it (contract, undo), the recipe (craft, uncraft), or your home
  id, changes  a Made one only: its id and what it changed per lot (StockStore.craft), so it can be undone;
           undone: when it was
  n        how many contracts (past, and the undo of it)
  rows     [{kind, name, quality, where, delta}]: per material or item, quality and place how much more (+) or
           less (-) there is now
What changed is worked out from your lots before and after the action (diff), so it is the same however the
change was made.

Kept in cache/stock-history.json (stock-history-PTU.json for PTU …; not in git), at most MAX_ROWS rows: the
oldest entries go first. It holds what the page shows anyway: names from the game data, the places you type.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

VERSION = 1
MAX_ROWS = 2000
HOWS = ("hand", "contract", "past", "undo", "craft", "home", "uncraft")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def history_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/stock-history.json", channel)


def _key(r: dict) -> tuple:
    from .store import fold

    return (r["kind"], fold(r["what"]), r["quality"], fold(r["where"]))


def diff(before: list[dict], after: list[dict]) -> list[dict]:
    """What changed between two lists of lots, per material or item, quality and place: [{kind, name, quality,
    where, delta}] (the names as the lots have them), the largest change first."""
    totals: dict[tuple, dict] = {}
    for sign, lots in ((-1, before), (1, after)):
        for r in lots:
            t = totals.setdefault(_key(r), {"kind": r["kind"], "name": r["name"], "quality": r["quality"],
                                            "where": r["where"], "delta": 0.0})
            t["delta"] = round(t["delta"] + sign * float(r["amount"]), 4)
            if sign > 0:
                t["name"], t["where"] = r["name"], r["where"]
    rows = [t for t in totals.values() if abs(t["delta"]) > 0.00005]
    return sorted(rows, key=lambda t: (-abs(t["delta"]), t["name"].lower()))


class History:
    """cache/stock-history[-CHANNEL].json: the entries, the newest last."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.entries = self._load()

    def _load(self) -> list[dict]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(d, dict) or d.get("version") != VERSION:
            return []
        return [e for e in d.get("entries") or [] if isinstance(e, dict) and e.get("how") in HOWS
                and isinstance(e.get("rows"), list)]

    def add(self, how: str, rows: list[dict], title: str = "", n: int = 0, extra: dict | None = None) -> dict | None:
        """One entry for an action (nothing when it changed nothing); extra: id and changes of a Made one. Writes
        at once."""
        if how not in HOWS or not rows:
            return None
        e = {"t": _now(), "how": how, "title": str(title or "")[:200], "n": int(n or 0), "rows": rows,
             **{k: v for k, v in (extra or {}).items() if k in ("id", "changes")}}
        with self.lock:
            self.entries.append(e)
            total = sum(len(x["rows"]) for x in self.entries)
            while total > MAX_ROWS and len(self.entries) > 1:
                total -= len(self.entries.pop(0)["rows"])
            self._write()
        return e

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": VERSION, "entries": self.entries}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(self.path)

    def get(self, entry_id: str) -> dict | None:
        """The entry with this id (a Made one), or None."""
        with self.lock:
            e = next((x for x in self.entries if entry_id and x.get("id") == entry_id), None)
            return json.loads(json.dumps(e)) if e else None

    def mark_undone(self, entry_id: str) -> None:
        with self.lock:
            for x in self.entries:
                if entry_id and x.get("id") == entry_id:
                    x["undone"] = _now()
            self._write()

    def recent(self, most: int = 150) -> list[dict]:
        """The newest entries first; for a Made one whether it can be undone (can_undo), not its changes."""
        with self.lock:
            out = []
            for e in reversed(self.entries[-most:]):
                d = {k: v for k, v in e.items() if k != "changes"}
                if e.get("how") == "craft":
                    d["can_undo"] = bool(e.get("changes")) and not e.get("undone")
                out.append(d)
            return out
