"""The blueprints you have: from Game.log, and what you tick yourself.

For every blueprint you get, Star Citizen writes a HUD notification to Game.log, right after the one for
the contract that gave it:

  <…15:54:44.851Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Complete: Intercept Vanduul Fleet: " [25] to queue. …
  <…15:54:46.179Z> [Notice] <SHUDEvent_OnNotification> Added notification "Received Blueprint: Corbel Helmet Raider Camo: " [26] to queue. …

This reads Game.log and the logs in logbackups/ of a channel's folder, only those two kinds of line (a
backed-up log it read before is not read again), and keeps per blueprint name when you got it first and
from which contract. Nothing else from the log is kept: not your handle, not who you played with.

Kept in cache/blueprints.json (cache/blueprints-PTU.json for PTU …; not in git):
  {"version": 2,
   "got":   {"Corbel Helmet Raider Camo": {"t": "2026-11-22T15:54:46Z", "from": "Intercept Vanduul Fleet"}},
   "ticks": {"BP_CRAFT_…": true},        # what you ticked yourself; false: you do not have it after all
   "done":  [["2026-11-22T15:54:44Z", "Intercept Vanduul Fleet"]],   # contracts you completed (rep.py)
   "files": {"Game Build(…).log": [size, mtime]}}
A file of version 1 keeps its blueprints and ticks; its logs are read once more for the contracts.
A blueprint is yours when you ticked it, or a log says you got it (and you did not untick it), or everyone
starts with it (data.py: defaults). The missions window (window.py) writes the file; the plugin only reads it.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path

log = logging.getLogger("bridge.missions")

VERSION = 2
NOTE = re.compile(r'^<(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)[^>]*>.*<SHUDEvent_OnNotification> Added notification "'
                  r'(Received Blueprint|Contract Complete): (.*?): "')
FROM_S = 180                 # a blueprint within this many seconds after "Contract Complete" came from it
MAX_TEXT = 120


def norm(name: str) -> str:
    """How a name is compared: "Skarnov “Raider Camo” Rifle" = skarnov raider camo rifle."""
    s = re.sub(r"[\"“”„']", "", str(name or ""))
    return re.sub(r"\s+", " ", s).strip().lower()


def _seconds(stamp: str) -> int:
    import datetime as dt

    try:
        return int(dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
    except ValueError:
        return 0


def read_log(path: Path) -> list[tuple[str, str, str]]:
    """[(time, blueprint name, contract or "")] in one log, in order."""
    return read_events(path)[0]


def read_events(path: Path) -> tuple[list[tuple[str, str, str]], list[tuple[str, str]]]:
    """One log: ([(time, blueprint name, contract or "")], [(time, contract completed)]), in order."""
    out: list[tuple[str, str, str]] = []
    done: list[tuple[str, str]] = []
    last: tuple[int, str] | None = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "Added notification" not in line:
                continue
            m = NOTE.match(line)
            if not m:
                continue
            stamp, kind, text = m.group(1), m.group(2), m.group(3).strip()[:MAX_TEXT]
            if kind == "Contract Complete":
                last = (_seconds(stamp), text)
                if text:
                    done.append((stamp + "Z", text))
            elif text:
                src = last[1] if last and 0 <= _seconds(stamp) - last[0] <= FROM_S else ""
                out.append((stamp + "Z", text, src))
    return out, done


def logs(channel_dir: Path) -> list[Path]:
    """Game.log and the logs in logbackups/ of a channel's folder, the oldest first."""
    found = []
    for sub in ("logbackups", "LogBackups"):
        d = channel_dir / sub
        if d.is_dir():
            found += [p for p in d.iterdir() if p.suffix.lower() == ".log" and p.is_file()]
            break
    found.sort(key=lambda p: p.stat().st_mtime)
    game = next((p for p in (channel_dir / "Game.log", channel_dir / "game.log") if p.is_file()), None)
    return found + ([game] if game else [])


class Store:
    """cache/blueprints[-CHANNEL].json: the blueprints the logs say you got, and your own ticks."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("version") in (1, VERSION):
                old = d.get("version") == 1                     # no contracts yet: read every log again
                return {"version": VERSION, "got": dict(d.get("got") or {}), "ticks": dict(d.get("ticks") or {}),
                        "done": [] if old else [list(x) for x in d.get("done") or [] if len(x) == 2],
                        "files": {} if old else dict(d.get("files") or {})}
        except (OSError, ValueError):
            pass
        return {"version": VERSION, "got": {}, "ticks": {}, "done": [], "files": {}}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def scan(self, channel_dir: Path | None, save: bool = True) -> dict:
        """Read the logs that are new or changed; {"read": files read, "new": blueprints found for the first time}.
        save=False: keep what it found in memory only (the bridge; the missions window is the one that writes)."""
        read = new = 0
        if channel_dir is None:
            return {"read": 0, "new": 0}
        with self.lock:
            files = self.data["files"]
            for p in logs(Path(channel_dir)):
                try:
                    st = p.stat()
                except OSError:
                    continue
                key = p.name
                stamp = [st.st_size, int(st.st_mtime)]
                if files.get(key) == stamp:
                    continue
                try:
                    found, done = read_events(p)
                except OSError as err:
                    log.info("%s could not be read: %s", p.name, err)
                    continue
                read += 1
                for t, name, src in found:
                    old = self.data["got"].get(name)
                    if old is None:
                        new += 1
                    if old is None or t < old.get("t", "~"):
                        self.data["got"][name] = {"t": t, "from": src or (old or {}).get("from", "")}
                    elif src and not old.get("from"):
                        old["from"] = src
                have = {tuple(x) for x in self.data["done"]}
                self.data["done"] += [list(x) for x in done if tuple(x) not in have]
                files[key] = stamp
            if read:
                self.data["done"].sort()
            if read and save:
                self.save()
        return {"read": read, "new": new}

    def tick(self, blueprint: str, have) -> None:
        """Your own say: True (you have it), False (you do not, whatever the log says), None (the log decides)."""
        with self.lock:
            if have is None:
                self.data["ticks"].pop(blueprint, None)
            else:
                self.data["ticks"][blueprint] = bool(have)
            self.save()

    def owned(self, data: dict) -> dict[str, dict]:
        """{blueprint record: {"how": "log" | "tick" | "start", "t", "from"}} against missions.json."""
        by_name: dict[str, list[str]] = {}
        for rec, b in (data.get("blueprints") or {}).items():
            by_name.setdefault(norm(b.get("name")), []).append(rec)
        out: dict[str, dict] = {}
        for rec in data.get("defaults") or []:
            out[rec] = {"how": "start"}
        with self.lock:
            for name, info in self.data["got"].items():
                for rec in by_name.get(norm(name), []):
                    out[rec] = {"how": "log", "t": info.get("t", ""), "from": info.get("from", "")}
            for rec, have in self.data["ticks"].items():
                if have:
                    out[rec] = {**out.get(rec, {}), "how": "tick"}
                else:
                    out.pop(rec, None)
        return out

    def completed(self, since: str = "") -> list[tuple[str, str]]:
        """[(time, contract title)] you completed, the oldest first; since: only after that time."""
        with self.lock:
            return [(t, title) for t, title in self.data["done"] if t > since]

    def unknown(self, data: dict) -> list[str]:
        """Names the logs have that are no blueprint in missions.json (an older or newer game version)."""
        names = {norm(b.get("name")) for b in (data.get("blueprints") or {}).values()}
        with self.lock:
            return sorted(n for n in self.data["got"] if norm(n) not in names)


def store_path(project: Path, channel: str | None) -> Path:
    from ...config import per_channel

    return Path(project) / per_channel("cache/blueprints.json", channel)
