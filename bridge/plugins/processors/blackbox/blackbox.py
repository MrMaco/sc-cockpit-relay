"""Black box: the last minute of raw telemetry, saved when something happens.

The bridge keeps the frames of the last 60 seconds in memory. On a (possible) collision, when you go
down or die, or when you ask for it (the setup window, or POST /blackbox on 127.0.0.1:8766), it
writes the 45 seconds before and the 10 seconds after to logs/blackbox/<date time> <what>.jsonl.gz.

The files have the same format as capture.py, so they can be played back:
    python -m bridge --replay "logs/blackbox/2026-12-03 08-31-12 collision.jsonl.gz" --dry-run
and they are what the collision detector is tuned with. At most 200 files are kept.
"""
from __future__ import annotations

import gzip
import json
import logging
import re
import threading
import time
from collections import deque
from pathlib import Path

log = logging.getLogger("bridge.blackbox")

KEEP_S = 60.0
BEFORE_S = 45.0
AFTER_S = 10.0
MAX_FILES = 200


class BlackBox:
    def __init__(self, folder: Path, keep_s: float = KEEP_S, after_s: float = AFTER_S):
        self.folder = Path(folder)
        self.keep_s = keep_s
        self.after_s = after_s
        self.frames: deque[tuple[float, str]] = deque()       # (time, frame as JSON: small in memory)
        self.pending: list[tuple[float, str, float]] = []      # (write at, what, event time)
        self.lock = threading.Lock()
        self.saved: list[Path] = []

    def add(self, t: float, frame: dict) -> None:
        text = json.dumps(frame, separators=(",", ":"))
        with self.lock:
            self.frames.append((t, text))
            while self.frames and t - self.frames[0][0] > self.keep_s:
                self.frames.popleft()
            due = [p for p in self.pending if t >= p[0]]
            self.pending = [p for p in self.pending if t < p[0]]
        for _at, what, event_t in due:
            self._write(what, event_t)

    def mark(self, t: float, what: str) -> None:
        """Save around this moment, once the seconds after it are in too (several marks close together: one file)."""
        with self.lock:
            if any(abs(p[2] - t) < self.after_s for p in self.pending):
                return
            self.pending.append((t + self.after_s, what, t))

    def save_now(self, what: str = "manual") -> Path | None:
        """Write what is in memory right away (the button in the setup window)."""
        with self.lock:
            t = self.frames[-1][0] if self.frames else time.time()
        return self._write(what, t, after=0.0)

    def flush(self) -> None:
        """On stop: write what is still waiting."""
        with self.lock:
            due, self.pending = self.pending, []
        for _at, what, event_t in due:
            self._write(what, event_t)

    def _write(self, what: str, event_t: float, after: float | None = None) -> Path | None:
        after = self.after_s if after is None else after
        with self.lock:
            rows = [(t, f) for t, f in self.frames if event_t - BEFORE_S <= t <= event_t + after]
        if not rows:
            return None
        safe = re.sub(r"[^a-z0-9-]+", "-", what.lower()).strip("-") or "event"
        name = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(event_t)) + f" {safe}.jsonl.gz"
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / name
            with gzip.open(path, "wt", encoding="utf-8") as f:
                for t, text in rows:
                    f.write('{"_t":' + repr(float(t)) + ("," + text[1:] if len(text) > 2 else "}") + "\n")
            self.saved.append(path)
            log.info("Black box saved: %s (%d frames)", path.name, len(rows))
            self._trim()
            return path
        except OSError as err:
            log.warning("Black box not saved: %s", err)
            return None

    def _trim(self) -> None:
        files = sorted(self.folder.glob("*.jsonl.gz"))
        for old in files[:-MAX_FILES]:
            try:
                old.unlink()
            except OSError:
                pass
