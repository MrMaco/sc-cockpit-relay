"""Your reputation: what you said it was, plus what the contracts you completed since then paid.

The game sends no reputation (not in the telemetry, not in Game.log), so you set it once per faction in the
missions window: the standing the mobiGlas shows, or the exact number. From then on every contract you
complete ("Contract Complete: <title>" in Game.log) adds what the game data says it pays with that faction
and scope, so the standing moves up by itself (shown with ≈); set it again when the mobiGlas says something
else. A contract that fails or that you abandon is not counted down. A title that fits several contracts
counts the least they pay with a faction all of them pay.

A contract needs a standing with one faction in one scope (data.py: "need", its min and max standing): you
can take it from its least standing up to its highest (above that the game no longer offers it).

Kept in cache/reputation.json (cache/reputation-PTU.json …; not in git), written by the missions window:
  {"version": 1, "set": {"FactionReputation_…|FactionReputationScope": {"rep": 2200, "t": "2026-12-17T11:30:00Z"}}}
"""
from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path

VERSION = 1
CAN, NEED, PAST, UNKNOWN = "can", "need", "past", "unknown"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/reputation.json", channel)


class RepStore:
    """cache/reputation[-CHANNEL].json: the reputation you set per faction and scope, and when."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("version") == VERSION and isinstance(d.get("set"), dict):
                return {"version": VERSION, "set": {k: v for k, v in d["set"].items()
                                                    if isinstance(v, dict) and isinstance(v.get("rep"), int)}}
        except (OSError, ValueError):
            pass
        return {"version": VERSION, "set": {}}

    def set(self, key: str, rep: int | None, when: str | None = None) -> None:
        """Your reputation with one faction and scope now; None forgets it."""
        with self.lock:
            if rep is None:
                self.data["set"].pop(key, None)
            else:
                self.data["set"][key] = {"rep": int(rep), "t": when or now_iso()}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    def values(self) -> dict:
        with self.lock:
            return {k: dict(v) for k, v in self.data["set"].items()}


def standing_at(ladder: list, rep: int) -> tuple[str, str, int | None]:
    """(the standing you have at rep, the next one, how much more for it; None at the top)."""
    have, nxt, more = "", "", None
    for name, start in ladder:
        if rep >= start:
            have = name
        else:
            nxt, more = name, start - rep
            break
    return have, nxt, more


class Reputation:
    """Where you stand with each faction now, and whether you can take a contract."""

    def __init__(self, data: dict, set_values: dict, completed: list, titles=None):
        from .data import Titles

        self.reps = data.get("reps") or {}
        self.contracts = data.get("contracts") or []
        titles = titles or Titles(self.contracts)
        gains: dict[str, int] = {}
        counted: dict[str, int] = {}
        for when, title in completed:
            for key, amount in self._pays(titles.find(title)).items():
                mine = set_values.get(key)
                if mine and when > str(mine.get("t") or ""):
                    gains[key] = gains.get(key, 0) + amount
                    counted[key] = counted.get(key, 0) + 1
        self.now: dict[str, dict] = {}
        for key, mine in set_values.items():
            rep = int(mine["rep"]) + gains.get(key, 0)
            ladder = (self.reps.get(key) or {}).get("ladder") or []
            have, nxt, more = standing_at(ladder, rep)
            self.now[key] = {"rep": rep, "set": int(mine["rep"]), "t": mine.get("t", ""), "gain": gains.get(key, 0),
                             "contracts": counted.get(key, 0), "standing": have, "next": nxt, "to_next": more}

    def _pays(self, found: list[int]) -> dict[str, int]:
        """What contracts that fit one title pay with each faction: the least, where all of them pay it."""
        out: dict[str, int] | None = None
        for i in found:
            pays: dict[str, int] = {}
            for r in self.contracts[i].get("rep") or []:
                if r.get("key"):
                    pays[r["key"]] = pays.get(r["key"], 0) + int(r.get("amount") or 0)
            out = pays if out is None else {k: min(v, pays[k]) for k, v in out.items() if k in pays}
        return {k: v for k, v in (out or {}).items() if v > 0}

    def status(self, c: dict) -> dict:
        """Can you take this contract: {"state": can / need / past / unknown, "need": the standing it needs,
        "more": how much reputation you still need, "have": your standing}."""
        mn, mx, key = c.get("min") or {}, c.get("max") or {}, c.get("need") or ""
        least = mn.get("rep") if isinstance(mn.get("rep"), int) else 0
        mine = self.now.get(key)
        if mine is None:
            # nothing set: one that anyone can take from the start counts as can
            return {"state": CAN if least <= 0 else UNKNOWN, "need": mn.get("name") or ""}
        rep = mine["rep"]
        if rep < least:
            return {"state": NEED, "need": mn.get("name") or "", "more": least - rep, "have": mine["standing"]}
        top = mx.get("rep") if isinstance(mx.get("rep"), int) else None
        if top is not None:
            ladder = (self.reps.get(key) or {}).get("ladder") or []
            above = next((start for _, start in ladder if start > top), None)
            if above is not None and rep >= above:
                return {"state": PAST, "need": mx.get("name") or "", "have": mine["standing"]}
        return {"state": CAN, "need": mn.get("name") or "", "have": mine["standing"]}


def best(states: list[dict]) -> dict:
    """One state for several contracts (a mission with variants): can if any can, else the nearest need."""
    for s in states:
        if s["state"] == CAN:
            return s
    needs = sorted((s for s in states if s["state"] == NEED), key=lambda s: s.get("more") or 0)
    if needs:
        return needs[0]
    return next((s for s in states if s["state"] == UNKNOWN), states[0] if states else {"state": CAN, "need": ""})
