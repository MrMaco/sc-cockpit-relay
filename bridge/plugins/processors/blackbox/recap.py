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

Texts are messages (bridge/i18n.py): the recap carries the English text (for the log, deaths.jsonl
and older panels) and, under "msg" and per timeline row under "m", the message the panel translates.
"""
from __future__ import annotations

import json
import logging
import time
from collections import deque
from pathlib import Path
from typing import Any

from ....i18n import Message, msg, render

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
IN_GAME = "GAME_STATE_IN_GAME"      # game.state (5.0); FRONT_END is the menu, LOADING the loading screen
# Game.log notifications that matter around a death (title before the colon)
NOTICES = {"Incapacitated": "incapacitated", "Partial Paralysis": "partial_paralysis",
           "Player Temperature": "temperature", "Hunger & Thirst": "hunger_thirst",
           "Standby, Local Emergency Services Are En Route": "emergency"}
COLLISION = "collision.note"        # bridge/collision.py: a bump, collision or crash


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


def frame_health(frame: dict, values: dict) -> float | None:
    """Your health in this frame, or None when there is no character to judge. 5.0 keeps sending frames in the
    menu and while loading, without the actor block: a missing number is 0 there, which looked like going
    down (24-12-2026, black box: game.state FRONT_END / LOADING; 3 menu frames still carry the actor). So:
    only while game.state says IN_GAME; without game.state (4.x), a frame without an actor has no character.
    No frame at all: the published value."""
    game = frame.get("game")
    state = game.get("state") if isinstance(game, dict) else None
    if state is not None and state != IN_GAME:
        return None
    if frame.get("actor"):
        return vital(frame, "health")
    if frame:
        return None
    return _num(values.get("sc_health"))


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
        self.notes: deque[tuple[float, Message, str]] = deque()          # (t, message, kind)
        self.state = "alive"            # alive | down | dead
        self.recap: dict | None = None
        self._last_sample = -1e9
        self._prev: dict[str, Any] = {}
        self._health: float | None = None
        self._down_at: float | None = None

    # -------------------------------------------------- input
    def note(self, now: float, m: Message | str, kind: str = "") -> None:
        """Something for the timeline: a message (bridge/i18n.py), or plain text that stays as it is."""
        self.notes.append((now, msg("text", text=m) if isinstance(m, str) else m, kind))

    def _noted(self, key: str, since: float) -> list[tuple[float, Message]]:
        return [(t, m) for t, m, _k in self.notes if t >= since and m.get("k") == key]

    def notice(self, now: float, title: str) -> dict | None:
        """A Game.log notification (already checked to be recent). 'Incapacitated' means you went down."""
        key = NOTICES.get(title.strip())
        if not key:
            return None
        self.note(now, msg(f"recap.notice.{key}"), "warning" if title.startswith("Incap") else "caution")
        if title.startswith("Incap") and self.state == "alive":
            return self._trigger(now, "down")
        return None

    def feed(self, now: float, values: dict, frame: dict | None = None) -> dict | None:
        """One frame. Returns the recap when it is new or changed (went down, died, respawned)."""
        frame = frame or {}
        events = {e.get("type") for e in ((frame.get("events") or {}).get("events") or []) if isinstance(e, dict)}
        health = frame_health(frame, values)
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
            out = self._back(now, msg("recap.after.revived"), "down")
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
        return self._back(now, msg("recap.after.respawned_at", place=where) if where else msg("recap.after.respawned"), "dead")

    # -------------------------------------------------- what changed (for the timeline)
    def _watch(self, now: float, v: dict, health: float | None) -> None:
        p = self._prev

        def rose(key: str) -> bool:
            return _on(v.get(key)) and not _on(p.get(key))

        if rose("sc_hit"):
            self.note(now, msg("recap.note.shield_hit"), "caution")
        if rose("sc_hit_hull"):
            self.note(now, msg("recap.note.hull_hit"), "warning")
        if rose("sc_missile_warn"):
            self.note(now, msg("recap.note.missile"), "warning")
        if "sc_seated" in v and _on(v.get("sc_seated")) != _on(p.get("sc_seated")) and "sc_seated" in p:
            ship = str(v.get("sc_ship_label") or v.get("sc_ship_name") or v.get("sc_ship") or p.get("sc_ship") or "")
            if not _on(v.get("sc_seated")):
                self.note(now, msg("recap.note.seat_out"))
            else:
                self.note(now, msg("recap.note.seat_in", ship=ship) if ship else msg("recap.note.seat_in_any"))
        if ("sc_pwr_main" in v and "sc_pwr_main" in p and _on(v.get("sc_seated")) and _on(p.get("sc_seated"))
                and _on(v.get("sc_pwr_main")) != _on(p.get("sc_pwr_main"))):
            on = _on(v.get("sc_pwr_main"))
            self.note(now, msg("recap.note.power_on" if on else "recap.note.power_off"), "" if on else "warning")
        if "sc_helmet" in v and "sc_helmet" in p and _on(v.get("sc_helmet")) != _on(p.get("sc_helmet")):
            self.note(now, msg("recap.note.helmet_on" if _on(v.get("sc_helmet")) else "recap.note.helmet_off"))
        if "sc_breathable" in v and "sc_breathable" in p and _on(v.get("sc_breathable")) != _on(p.get("sc_breathable")):
            air = _on(v.get("sc_breathable"))
            self.note(now, msg("recap.note.air_yes" if air else "recap.note.air_no"), "" if air else "caution")
        for key, what in (("sc_rad_level", "rad"), ("sc_drugs_level", "drugs")):
            new, old = _num(v.get(key)) or 0, _num(p.get(key)) or 0
            if new > old:
                self.note(now, msg(f"recap.note.{what}_{'danger' if new >= 2 else 'rising'}"),
                          "warning" if new >= 2 else "caution")
        if (_num(v.get("sc_hull_state")) or 0) >= 2 > (_num(p.get("sc_hull_state")) or 0):
            self.note(now, msg("recap.note.hull_critical"), "warning")
        if v.get("sc_location") and p.get("sc_location") and place(v["sc_location"]) != place(p["sc_location"]):
            self.note(now, msg("recap.note.now_at", place=place(v["sc_location"])))
        old_h = self._health
        if health is not None and old_h is not None:
            for mark in (50, 25):
                if health < mark <= old_h:
                    self.note(now, msg("recap.note.health_below", mark=mark), "warning" if mark == 25 else "caution")
        self._prev = {**p, **{k: v.get(k) for k in v}}

    # -------------------------------------------------- going down
    def _trigger(self, now: float, kind: str) -> dict | None:
        if self.state == "down" and kind == "dead" and self.recap is not None:
            self.state = "dead"
            self.recap["kind"] = "dead"
            took = now - (self._down_at or now)
            self.note(now, msg("recap.note.died_after", s=int(took)) if took >= 1 else msg("recap.note.died"), "warning")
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
            "kind": kind, "at": int(time.time() * 1000), "cause": render(cause), "detail": render(detail),
            "where": place(last.get("sc_location")), "vehicle": ship if _on(last.get("sc_seated")) else "",
            "stats": [[render(k), render(v)] for k, v in extra], "timeline": self._timeline(now), "after": "",
            "msg": {"cause": cause, "detail": detail, "stats": extra, "after": None},
        }
        log.warning("%s: %s. %s", "Died" if kind == "dead" else "Went down", self.recap["cause"], self.recap["detail"])
        self._save()
        return self.recap

    def _back(self, now: float, m: Message, kind: str) -> dict | None:
        self.state = "alive"
        if self.recap is None:
            return None
        self.recap["after"] = render(m)
        self.recap.setdefault("msg", {})["after"] = m
        log.info("%s", self.recap["after"])
        self._save()
        return self.recap

    def _timeline(self, now: float) -> list[dict]:
        rows = [{"dt": round(t - now, 1), "text": render(m), "m": m, "level": kind}
                for t, m, kind in self.notes if now - t <= 60]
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

    def _cause(self, now: float) -> tuple[Message, Message, list[list[Message]]]:
        """The most likely cause, a sentence about it and a few numbers, as messages (bridge/i18n.py)."""
        hs = self._health_series(now - self.window)
        stats: list[list[Message]] = []

        def stat(label: str, value: Message) -> list[Message]:
            return [msg(f"recap.stat.{label}"), value]

        if hs:
            peak_t, peak = max(((t, h) for t, h in hs if h > 0), key=lambda x: (x[1], x[0]), default=(now, 0.0))
            stats.append(stat("health", msg("recap.val.health_drop", peak=round(peak), s=round(max(0.0, now - peak_t)))
                              if peak else msg("text", text="0")))
        recent = now - 30
        hits = len(self._noted("recap.note.shield_hit", now - HITS_S))
        hull_hits = len(self._noted("recap.note.hull_hit", now - HITS_S))
        lamp = any((_num(v) or 0) >= 1 for _t, v in self._series("sc_hit_lamp", now - LAMP_S))
        power_off = [t for t, _m in self._noted("recap.note.power_off", now - HITS_S)]
        seated = any(_on(v) for t, v in self._series("sc_seated", now - 5))
        if seated:
            last = self.hist[-1][2] if self.hist else {}
            name = str(last.get("sc_ship_label") or last.get("sc_ship_name") or last.get("sc_ship") or "").replace("_", " ")
            ship: Message | str = name or msg("recap.your_ship")
            hull = [(_num(v)) for _t, v in self._series("sc_hull_pct", now - 15) if _num(v) is not None]
            crit = any((_num(v) or 0) >= 2 for _t, v in self._series("sc_hull_state", now - 15))
            if hits or hull_hits:
                stats.append(stat("hits", msg("recap.val.hits", shield=hits, hull=hull_hits, s=round(HITS_S))))
            if lamp:
                stats.append(stat("hit_lamp", msg("recap.val.lit_at_end")))
            before = round(now - power_off[-1]) if power_off else 0
            if power_off:
                stats.append(stat("power", msg("recap.val.power_out", s=before)))
            if hull:
                stats.append(stat("hull", msg("recap.val.hull_drop", top=round(max(hull)), low=round(min(hull)))))
            hits_seen = hits or hull_hits or lamp
            crash = [m for t, m in self._noted(COLLISION, now - 6)]
            if crash and not hits_seen:
                return msg("recap.cause.crash"), msg("recap.detail.crash_hit", ship=ship, what=crash[-1]["p"]["line"]), stats
            if (hull and min(hull) <= 5) or crit:
                return (msg("recap.cause.destroyed"),
                        msg("recap.detail.destroyed_fire" if hits_seen else "recap.detail.destroyed", ship=ship), stats)
            speeds = [(t, abs(_num(v) or 0)) for t, v in self._series("sc_speed", now - 4)]
            if speeds:
                top = max(s for _t, s in speeds)
                end = speeds[-1][1]
                if top >= 40 and end <= 5 and not hits_seen:
                    stats.append(stat("speed", msg("recap.val.speed_drop", top=round(top), end=round(end))))
                    return msg("recap.cause.crash"), msg("recap.detail.crash_speed", ship=ship, top=round(top)), stats
            if hits_seen:
                return (msg("recap.cause.combat"), msg("recap.detail.combat_power", ship=ship, s=before) if power_off
                        else msg("recap.detail.combat", ship=ship), stats)
            return (msg("recap.cause.in_ship"), msg("recap.detail.in_ship_power", ship=ship, s=before) if power_off
                    else msg("recap.detail.in_ship", ship=ship), stats)

        def any_recent(key: str, test) -> list:
            return [(t, v) for t, v in self._series(key, recent) if test(v)]

        no_air = any_recent("sc_breathable", lambda v: v is not None and not _on(v))
        if no_air:
            helmet_off = [t for t, v in self._series("sc_helmet", recent) if v is not None and not _on(v)]
            o2_out = [t for t, v in self._series("sc_o2", recent) if _num(v) is not None and _num(v) <= 0]
            if helmet_off:
                return (msg("recap.cause.suffocated"), msg("recap.detail.no_air_helmet"),
                        stats + [stat("air", msg("recap.val.none")), stat("helmet", msg("recap.val.off"))])
            if o2_out:
                return (msg("recap.cause.suffocated"), msg("recap.detail.no_air_o2"),
                        stats + [stat("air", msg("recap.val.none")), stat("oxygen", msg("recap.val.pct", pct=0))])
        rad = any_recent("sc_rad_level", lambda v: (_num(v) or 0) >= 2)
        if rad:
            top = max((_num(v) or 0) for _t, v in self._series("sc_radiation", recent))
            return (msg("recap.cause.radiation"), msg("recap.detail.radiation", rem=top),
                    stats + [stat("radiation", msg("recap.val.rem", rem=top))])
        drugs = any_recent("sc_drugs_level", lambda v: (_num(v) or 0) >= 2)
        if drugs:
            top = max((_num(v) or 0) for _t, v in self._series("sc_drugs", recent))
            return (msg("recap.cause.overdose"), msg("recap.detail.overdose", pct=round(top)),
                    stats + [stat("drugs", msg("recap.val.pct", pct=round(top)))])
        temps = [_num(v) for _t, v in self._series("sc_suit_temp", recent) if _num(v) is not None]
        if temps and min(temps) < 33:
            return (msg("recap.cause.hypothermia"), msg("recap.detail.cold", temp=min(temps)),
                    stats + [stat("body", msg("recap.val.temp", temp=min(temps)))])
        if temps and max(temps) > 41:
            return (msg("recap.cause.heatstroke"), msg("recap.detail.hot", temp=max(temps)),
                    stats + [stat("body", msg("recap.val.temp", temp=max(temps)))])
        for key, what in (("sc_thirst", "thirst"), ("sc_hunger", "hunger")):
            if any_recent(key, lambda v: _num(v) is not None and _num(v) <= 0):
                return msg(f"recap.cause.{what}"), msg(f"recap.detail.{what}"), stats
        if len(hs) >= 2 and hs[-1][1] <= 5:          # only when the health itself ran out
            before = [h for t, h in hs if now - 1.2 <= t]
            start = max(before) if before else hs[-1][1]
            if start >= 40:
                return msg("recap.cause.sudden"), msg("recap.detail.sudden", start=round(start)), stats
            if hs[0][1] > 0:
                return msg("recap.cause.ran_out"), msg("recap.detail.ran_out"), stats
        return msg("recap.cause.unknown"), msg("recap.detail.unknown"), stats
