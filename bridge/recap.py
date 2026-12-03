"""Death recap: what happened in the last minute and a half before you went down or died, and why.

The telemetry does not say why you die, and since mid-November 2025 the game's log no longer writes
kills either. So the bridge keeps a short history of what it does see (health, oxygen, air, helmet,
radiation, drugs, temperature, hunger and thirst, the seat, the ship's hull and hits, speed) and,
when you go down or die, picks the most likely cause from that:

- in a vehicle: ship destroyed (hull to zero or critical, with the hits), a crash (a collision just
  before, bridge/collision.py, or from speed to a standstill without hits), killed in combat (hits in
  the last 30 s, or the HIT lamp still lit: it can stay lit through many hits), or else "died in your
  ship"; a power plant that went out is mentioned;
- on foot: suffocation (no air and no helmet, or the suit out of oxygen), radiation, a drug
  overdose, hypothermia or heatstroke, starvation or dehydration, sudden heavy damage (a fall, an
  explosion or gunfire) or health that ran down over time.

Going down is seen from health reaching 0 (proto3 leaves the 0 out: a health without 'current'),
the telemetry events ACTOR_DOWNED / ACTOR_DEAD when the game sends them, and the game's
"Incapacitated" notification in Game.log. A respawn (new loadout in Game.log, or the event) or health
coming back without one (a revive) closes it. Every recap also goes to logs/deaths.jsonl.
"""
from __future__ import annotations

import json
import logging
import time
from collections import deque
from pathlib import Path
from typing import Any

log = logging.getLogger("bridge.recap")

WINDOW_S = 90.0
SAMPLE_S = 0.25
FIELDS = ("sc_o2", "sc_breathable", "sc_helmet", "sc_suit_temp", "sc_radiation", "sc_rad_level", "sc_drugs",
          "sc_drugs_level", "sc_hunger", "sc_thirst", "sc_seated", "sc_ship", "sc_ship_name", "sc_ship_label", "sc_speed",
          "sc_hull_pct", "sc_hull_state", "sc_location", "sc_hit_lamp", "sc_pwr_main")
HITS_S = 30.0       # hits this long before going down count
LAMP_S = 10.0       # the HIT lamp lit this long before going down: under fire (it can stay lit for many hits)
DEAD = "GAME_EVENT_TYPE_ACTOR_DEAD"
DOWNED = "GAME_EVENT_TYPE_ACTOR_DOWNED"
RESPAWN = ("GAME_EVENT_TYPE_ACTOR_RESPAWN", "GAME_EVENT_TYPE_ACTOR_SPAWN")
# Game.log notifications that matter around a death (title before the colon)
NOTICES = {"Incapacitated": "Incapacitated", "Partial Paralysis": "Partial paralysis",
           "Player Temperature": "Body temperature warning", "Hunger & Thirst": "Hunger and thirst warning",
           "Standby, Local Emergency Services Are En Route": "Emergency services on the way"}


def _num(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _on(v: Any) -> bool:
    return str(v) == "1" or v is True


def place(loc: Any) -> str:
    """The last part of a location path: "Stanton › Hurston › Lorville" → "Lorville"."""
    return str(loc or "").split("›")[-1].strip()


def vital(frame: dict, name: str) -> float | None:
    """actor.vitals.<name>.current; 0 when the gauge is there but 'current' is not (proto3 drops zeros)."""
    g = ((frame.get("actor") or {}).get("vitals") or {}).get(name)
    if not isinstance(g, dict) or not g:
        return None
    if "current" not in g:
        return 0.0 if "max" in g else None
    return _num(g.get("current"))


class DeathWatch:
    def __init__(self, deaths_file: Path | None = None, window_s: float = WINDOW_S):
        self.window = window_s
        self.deaths_file = Path(deaths_file) if deaths_file else None
        self.hist: deque[tuple[float, float | None, dict]] = deque()     # (t, health, values)
        self.notes: deque[tuple[float, str, str]] = deque()              # (t, text, kind)
        self.state = "alive"            # alive | down | dead
        self.recap: dict | None = None
        self._last_sample = -1e9
        self._prev: dict[str, Any] = {}
        self._health: float | None = None
        self._down_at: float | None = None

    # -------------------------------------------------- input
    def note(self, now: float, text: str, kind: str = "") -> None:
        self.notes.append((now, text, kind))

    def notice(self, now: float, title: str) -> dict | None:
        """A Game.log notification (already checked to be recent). 'Incapacitated' means you went down."""
        text = NOTICES.get(title.strip())
        if not text:
            return None
        self.note(now, text, "warning" if title.startswith("Incap") else "caution")
        if title.startswith("Incap") and self.state == "alive":
            return self._trigger(now, "down")
        return None

    def feed(self, now: float, values: dict, frame: dict | None = None) -> dict | None:
        """One frame. Returns the recap when it is new or changed (went down, died, respawned)."""
        frame = frame or {}
        events = {e.get("type") for e in ((frame.get("events") or {}).get("events") or []) if isinstance(e, dict)}
        health = vital(frame, "health") if frame.get("actor") else _num(values.get("sc_health"))
        self._watch(now, values, health)
        if now - self._last_sample >= SAMPLE_S:
            self._last_sample = now
            self.hist.append((now, health, {k: values.get(k) for k in FIELDS}))
        while self.hist and now - self.hist[0][0] > self.window:
            self.hist.popleft()
        while self.notes and now - self.notes[0][0] > self.window:
            self.notes.popleft()

        out = None
        if DEAD in events:
            out = self._trigger(now, "dead")
        elif DOWNED in events and self.state == "alive":
            out = self._trigger(now, "down")
        elif health is not None and health <= 0 < (self._health or 0) and self.state == "alive":
            out = self._trigger(now, "down")
        elif self.state != "alive" and (events & set(RESPAWN)):
            out = self.respawned(now, str(values.get("sc_location") or ""))
        elif self.state == "down" and health is not None and health > 0 and (self._health or 0) <= 0:
            out = self._back(now, "Revived", "down")
        elif self.state == "dead" and health is not None and health > 0 and (self._health or 0) <= 0:
            out = self.respawned(now, str(values.get("sc_location") or ""))
        if health is not None:
            self._health = health
        return out

    def respawned(self, now: float, where: str = "") -> dict | None:
        """A new loadout in Game.log or the respawn event: whatever went down, you died."""
        if self.state == "alive" or self.recap is None:
            return None
        if self.recap["kind"] != "dead":
            self.recap["kind"] = "dead"
        where = place(where)
        return self._back(now, f"Respawned{' at ' + where if where else ''}", "dead")

    # -------------------------------------------------- what changed (for the timeline)
    def _watch(self, now: float, v: dict, health: float | None) -> None:
        p = self._prev

        def rose(key: str) -> bool:
            return _on(v.get(key)) and not _on(p.get(key))

        if rose("sc_hit"):
            self.note(now, "Shield hit", "caution")
        if rose("sc_hit_hull"):
            self.note(now, "Hull hit", "warning")
        if rose("sc_missile_warn"):
            self.note(now, "Missile warning", "warning")
        if "sc_seated" in v and _on(v.get("sc_seated")) != _on(p.get("sc_seated")) and "sc_seated" in p:
            ship = str(v.get("sc_ship_label") or v.get("sc_ship_name") or v.get("sc_ship") or p.get("sc_ship") or "the seat")
            self.note(now, f"Took a seat in {ship}" if _on(v.get("sc_seated")) else "Left the seat")
        if ("sc_pwr_main" in v and "sc_pwr_main" in p and _on(v.get("sc_seated")) and _on(p.get("sc_seated"))
                and _on(v.get("sc_pwr_main")) != _on(p.get("sc_pwr_main"))):
            self.note(now, "Power on" if _on(v.get("sc_pwr_main")) else "Power off", "" if _on(v.get("sc_pwr_main")) else "warning")
        if "sc_helmet" in v and "sc_helmet" in p and _on(v.get("sc_helmet")) != _on(p.get("sc_helmet")):
            self.note(now, "Helmet on" if _on(v.get("sc_helmet")) else "Helmet off")
        if "sc_breathable" in v and "sc_breathable" in p and _on(v.get("sc_breathable")) != _on(p.get("sc_breathable")):
            self.note(now, "Breathable air" if _on(v.get("sc_breathable")) else "No breathable air",
                      "" if _on(v.get("sc_breathable")) else "caution")
        for key, what in (("sc_rad_level", "Radiation"), ("sc_drugs_level", "Drugs")):
            new, old = _num(v.get(key)) or 0, _num(p.get(key)) or 0
            if new > old:
                self.note(now, f"{what} {'dangerous' if new >= 2 else 'rising'}", "warning" if new >= 2 else "caution")
        if (_num(v.get("sc_hull_state")) or 0) >= 2 > (_num(p.get("sc_hull_state")) or 0):
            self.note(now, "Hull critical", "warning")
        if v.get("sc_location") and p.get("sc_location") and place(v["sc_location"]) != place(p["sc_location"]):
            self.note(now, f"Now at {place(v['sc_location'])}")
        old_h = self._health
        if health is not None and old_h is not None:
            for mark in (50, 25):
                if health < mark <= old_h:
                    self.note(now, f"Health below {mark}", "warning" if mark == 25 else "caution")
        self._prev = {**p, **{k: v.get(k) for k in v}}

    # -------------------------------------------------- going down
    def _trigger(self, now: float, kind: str) -> dict | None:
        if self.state == "down" and kind == "dead" and self.recap is not None:
            self.state = "dead"
            self.recap["kind"] = "dead"
            took = now - (self._down_at or now)
            self.note(now, "Died" + (f" {int(took)} s after going down" if took >= 1 else ""), "warning")
            self.recap["timeline"] = self._timeline(now)
            self._save()
            return self.recap
        if self.state != "alive":
            return None                 # already down or dead: nothing new
        self.state = kind
        self._down_at = now
        cause, detail, extra = self._cause(now)
        last = self.hist[-1][2] if self.hist else {}
        ship = str(last.get("sc_ship_label") or last.get("sc_ship_name") or last.get("sc_ship") or "")
        self.recap = {
            "kind": kind, "at": int(time.time() * 1000), "cause": cause, "detail": detail,
            "where": place(last.get("sc_location")), "vehicle": ship if _on(last.get("sc_seated")) else "",
            "stats": extra, "timeline": self._timeline(now), "after": "",
        }
        log.warning("%s: %s. %s", "Died" if kind == "dead" else "Went down", cause, detail)
        self._save()
        return self.recap

    def _back(self, now: float, text: str, kind: str) -> dict | None:
        self.state = "alive"
        if self.recap is None:
            return None
        self.recap["after"] = text
        log.info("%s", text)
        self._save()
        return self.recap

    def _timeline(self, now: float) -> list[dict]:
        rows = [{"dt": round(t - now, 1), "text": text, "level": kind} for t, text, kind in self.notes if now - t <= 60]
        return rows[-10:]

    def _save(self) -> None:
        if not self.deaths_file or not self.recap:
            return
        try:
            self.deaths_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.deaths_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(self.recap, ensure_ascii=False) + "\n")
        except OSError as err:
            log.debug("deaths.jsonl not written: %s", err)

    # -------------------------------------------------- why
    def _series(self, key: str, since: float) -> list[tuple[float, Any]]:
        return [(t, vals.get(key)) for t, _h, vals in self.hist if t >= since]

    def _health_series(self, since: float) -> list[tuple[float, float]]:
        return [(t, h) for t, h, _v in self.hist if t >= since and h is not None]

    def _cause(self, now: float) -> tuple[str, str, list[list[str]]]:
        hs = self._health_series(now - self.window)
        stats: list[list[str]] = []
        if hs:
            peak_t, peak = max(((t, h) for t, h in hs if h > 0), key=lambda x: (x[1], x[0]), default=(now, 0.0))
            stats.append(["Health", f"{peak:.0f} → 0 in {max(0.0, now - peak_t):.0f} s" if peak else "0"])
        recent = now - 30
        hits = sum(1 for t, x, _k in self.notes if t >= now - HITS_S and x == "Shield hit")
        hull_hits = sum(1 for t, x, _k in self.notes if t >= now - HITS_S and x == "Hull hit")
        lamp = any((_num(v) or 0) >= 1 for _t, v in self._series("sc_hit_lamp", now - LAMP_S))
        power_off = [t for t, x, _k in self.notes if t >= now - HITS_S and x == "Power off"]
        seated = any(_on(v) for t, v in self._series("sc_seated", now - 5))
        if seated:
            last = self.hist[-1][2] if self.hist else {}
            ship = str(last.get("sc_ship_label") or last.get("sc_ship_name") or last.get("sc_ship") or "your ship").replace("_", " ")
            hull = [(_num(v)) for _t, v in self._series("sc_hull_pct", now - 15) if _num(v) is not None]
            crit = any((_num(v) or 0) >= 2 for _t, v in self._series("sc_hull_state", now - 15))
            if hits or hull_hits:
                stats.append(["Hits", f"{hits} on the shields, {hull_hits} on the hull in the last {HITS_S:.0f} s"])
            if lamp:
                stats.append(["HIT lamp", "lit at the end"])
            if power_off:
                stats.append(["Power", f"went out {now - power_off[-1]:.0f} s before"])
            if hull:
                stats.append(["Hull", f"{max(hull):.0f}% → {min(hull):.0f}%"])
            hits_seen = hits or hull_hits or lamp
            no_power = f"; the power went out {now - power_off[-1]:.0f} s before" if power_off else ""
            crash = [x for t, x, _k in self.notes if t >= now - 6 and x.startswith(("Crash:", "Collision:", "Bump:"))]
            if crash and not hits_seen:
                return "Crash", f"{ship} hit something: {crash[-1].split(': ', 1)[-1]}.", stats
            if (hull and min(hull) <= 5) or crit:
                return ("Your ship was destroyed",
                        f"{ship} lost its hull" + (" under fire." if hits_seen else "."), stats)
            speeds = [(t, abs(_num(v) or 0)) for t, v in self._series("sc_speed", now - 4)]
            if speeds:
                top = max(s for _t, s in speeds)
                end = speeds[-1][1]
                if top >= 40 and end <= 5 and not hits_seen:
                    stats.append(["Speed", f"{top:.0f} m/s → {end:.0f} m/s"])
                    return "Crash", f"{ship} went from {top:.0f} m/s to a standstill.", stats
            if hits_seen:
                return "Killed in combat", f"In {ship}, under fire{no_power}.", stats
            if power_off:
                return "Died in your ship", f"In {ship}{no_power}; the data shows no clear cause.", stats
            return "Died in your ship", f"In {ship}; the data shows no clear cause.", stats

        def any_recent(key: str, test) -> list:
            return [(t, v) for t, v in self._series(key, recent) if test(v)]

        no_air = any_recent("sc_breathable", lambda v: v is not None and not _on(v))
        if no_air:
            helmet_off = [t for t, v in self._series("sc_helmet", recent) if v is not None and not _on(v)]
            o2_out = [t for t, v in self._series("sc_o2", recent) if _num(v) is not None and _num(v) <= 0]
            if helmet_off:
                return ("Suffocated", "There was no breathable air and your helmet was not on.",
                        stats + [["Air", "none"], ["Helmet", "off"]])
            if o2_out:
                return ("Suffocated", "There was no breathable air and your suit ran out of oxygen.",
                        stats + [["Air", "none"], ["Oxygen", "0%"]])
        rad = any_recent("sc_rad_level", lambda v: (_num(v) or 0) >= 2)
        if rad:
            top = max((_num(v) or 0) for _t, v in self._series("sc_radiation", recent))
            return "Radiation poisoning", f"Radiation reached {top:.3g} REM/s.", stats + [["Radiation", f"{top:.3g} REM/s"]]
        drugs = any_recent("sc_drugs_level", lambda v: (_num(v) or 0) >= 2)
        if drugs:
            top = max((_num(v) or 0) for _t, v in self._series("sc_drugs", recent))
            return "Drug overdose", f"Your blood drug level reached {top:.0f}%.", stats + [["Drugs", f"{top:.0f}%"]]
        temps = [_num(v) for _t, v in self._series("sc_suit_temp", recent) if _num(v) is not None]
        if temps and min(temps) < 33:
            return "Hypothermia", f"Your body temperature dropped to {min(temps):.1f} °C.", stats + [["Body", f"{min(temps):.1f} °C"]]
        if temps and max(temps) > 41:
            return "Heatstroke", f"Your body temperature rose to {max(temps):.1f} °C.", stats + [["Body", f"{max(temps):.1f} °C"]]
        for key, what, why in (("sc_thirst", "Dehydration", "You had nothing left to drink."),
                               ("sc_hunger", "Starvation", "You had nothing left to eat.")):
            if any_recent(key, lambda v: _num(v) is not None and _num(v) <= 0):
                return what, why, stats
        if len(hs) >= 2 and hs[-1][1] <= 5:          # only when the health itself ran out
            before = [h for t, h in hs if now - 1.2 <= t]
            start = max(before) if before else hs[-1][1]
            if start >= 40:
                return ("Sudden heavy damage", f"Your health went from {start:.0f} to 0 within a second: "
                        "a fall, an explosion or gunfire.", stats)
            if hs[0][1] > 0:
                return ("Health ran out", "Your health ran down over time: wounds, bleeding or gunfire.", stats)
        return "Unknown cause", "The data from just before shows nothing that explains it.", stats
