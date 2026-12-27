"""Your Wikelo tracker: cache/wikelo-tracked.json (cache/wikelo-tracked-PTU.json for PTU), not in git.

    {"version": 1,
     "tracked": [{"id": "0a44dc37d50ca1eb8c5d5eccdb18ff8e", "t": "2026-12-27T14:00:00Z"}],
     "seen":    [["2026-12-27T14:05:12Z", "accepted", "F8 War Mod"]],
     "titles":  1798376000,
     "files":   {"Game Build(…).log": [size, mtime]}}

tracked: the contracts you track, by their id in wikelo.json (data.py), in the order you added them.
seen: what the game's logs (Game.log and logbackups/, read by bridge/gamefiles.py) say of Wikelo's contracts:
accepted, completed, failed, withdrawn or abandoned, with the time and the contract's title. Only the HUD
notification's own text is read, and only a notification whose title is one of Wikelo's is kept: no handle,
nothing of other players. titles: the "made" of the wikelo.json the logs were read for; a newer one (other
titles after a patch) has every log read again. files: the logs read already, so a log is read once.

The Wikelo page (window.py) is the one that writes this file; the bridge only reads it.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .data import norm

VERSION = 1
MAX_TRACKED = 60
MAX_SEEN = 2000
STATES = {"Contract Accepted": "accepted", "Contract Complete": "completed", "Contract Failed": "failed",
          "Contract Withdrawn": "withdrawn", "Contract Abandoned": "abandoned"}


def store_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/wikelo-tracked.json", channel)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def status(seen: list, title: str) -> dict:
    """What the logs say of one contract: {"state": accepted (open) | completed | failed | withdrawn |
    abandoned | "", "t": its time, "done": how often completed, "accepted": the last time accepted}."""
    key = norm(title)
    out = {"state": "", "t": "", "done": 0, "accepted": ""}
    for t, state, text in seen:
        if norm(text) != key:
            continue
        out["state"], out["t"] = state, t
        if state == "completed":
            out["done"] += 1
        elif state == "accepted":
            out["accepted"] = t
    return out


class TrackStore:
    """cache/wikelo-tracked.json. Thread-safe; every change is written at once."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _empty(self) -> dict:
        return {"version": VERSION, "tracked": [], "seen": [], "titles": 0, "files": {}}

    def _load(self) -> dict:
        out = self._empty()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return out
        if not isinstance(d, dict) or d.get("version") != VERSION:
            return out
        for r in d.get("tracked") or []:
            if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"] and len(out["tracked"]) < MAX_TRACKED:
                if r["id"] not in {x["id"] for x in out["tracked"]}:
                    out["tracked"].append({"id": r["id"][:64], "t": str(r.get("t") or "")[:25]})
        out["seen"] = [[str(a), str(b), str(c)] for a, b, c in
                       (x for x in d.get("seen") or [] if isinstance(x, list) and len(x) == 3)
                       if b in STATES.values()][-MAX_SEEN:]
        out["titles"] = d.get("titles") if isinstance(d.get("titles"), (int, float)) else 0
        out["files"] = {str(k): v for k, v in (d.get("files") or {}).items() if isinstance(v, list) and len(v) == 2}
        return out

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # ------------------------------------------------------------ the tracker
    def tracked(self) -> list[str]:
        with self.lock:
            return [r["id"] for r in self.data["tracked"]]

    def track(self, cid: str, on: bool) -> bool:
        """Track a contract (on) or stop; False when nothing changed (already so, or the tracker is full)."""
        with self.lock:
            ids = [r["id"] for r in self.data["tracked"]]
            if on:
                if cid in ids or len(ids) >= MAX_TRACKED:
                    return False
                self.data["tracked"].append({"id": cid, "t": now_iso()})
            else:
                if cid not in ids:
                    return False
                self.data["tracked"] = [r for r in self.data["tracked"] if r["id"] != cid]
            self._save()
            return True

    def clear(self) -> int:
        with self.lock:
            n = len(self.data["tracked"])
            if n:
                self.data["tracked"] = []
                self._save()
            return n

    # ------------------------------------------------------------ the game's logs
    def seen(self) -> list[list[str]]:
        with self.lock:
            return [list(x) for x in self.data["seen"]]

    def scan(self, channel_dir: Path | None, titles: set[str], made) -> dict:
        """Read the logs that are new or changed for Wikelo's contracts (titles: norm() of every title);
        {"logs": logs there, "read": read now, "new": notifications kept now}."""
        from .... import gamefiles

        if channel_dir is None or not titles:
            return {"logs": 0, "read": 0, "new": 0}
        read = new = 0
        logs = gamefiles.old_logs(Path(channel_dir))
        with self.lock:
            changed = self.data["titles"] != made
            if changed:                                       # other titles: read every log again
                self.data.update(seen=[], files={}, titles=made)
            files = self.data["files"]
            for p in logs:
                try:
                    st = p.stat()
                except OSError:
                    continue
                stamp = [st.st_size, int(st.st_mtime)]
                if files.get(p.name) == stamp:
                    continue
                try:
                    notes = gamefiles.notes_in(p, tuple(STATES))
                except OSError:
                    continue
                read += 1
                have = {tuple(x) for x in self.data["seen"]}
                for t, kind, text in notes:
                    row = (t, STATES[kind], text)
                    if norm(text) in titles and row not in have:
                        self.data["seen"].append(list(row))
                        have.add(row)
                        new += 1
                files[p.name] = stamp
                changed = True
            if read:
                self.data["seen"] = sorted(self.data["seen"])[-MAX_SEEN:]
            if changed:
                self._save()
        return {"logs": len(logs), "read": read, "new": new}
