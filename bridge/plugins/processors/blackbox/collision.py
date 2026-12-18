"""Collisions in a vehicle, from the telemetry (the game does not report them itself).

What a collision looks like in the data (recorded crashes, 03-12-2026):
- the speed drops in one frame and the frames before and after brake far less: into a hangar wall
  133 -> 19 m/s (1240 m/s², the next frame 171 m/s²), into an object in space 990 -> 247 m/s
  (11 000 m/s², then 421);
- the G meter spikes for one frame: 2754 G on the space crash, 235 G seen before.

What is not a collision, however hard it brakes: the ship's own braking is a smooth curve. Switching
from NAV to SCM at 794 m/s braked at up to 552 m/s² and showed 58 G, but every frame braked about as
hard as the one before (70-120 %). Spacebrake stays under 140 m/s². Boost speeds up at 90-200 m/s²;
speed gained never counts. So a speed drop or a G spike only counts when it stands alone: the frame
before and the frame after must brake at most 40 % as hard (G: the frame after at most half).
Above 200 G it always counts: no ship brakes that hard by itself (NAV -> SCM near 1500 m/s would
reach about 130 G).

From 5.0 shields or hull dropping while the HIT lamp stays off lowers the bar for a speed drop.

What is left out: quantum travel (and a few seconds after it), a change of seat or vehicle, gaps in
the stream, and speeds above 1500 m/s.
The time between two frames: from 5.0 the game's own clock (header.game_time_unix_ms). The stream
delivers frames unevenly, so with the time they arrived a smooth braking curve looks jagged: an Anvil
Arrow braking at 70-120 m/s² showed as 45-215 m/s² (PTU 18-12-2026, three false candidates).

Each event gets a size from the speed lost around it: bump (under 10 m/s), collision (10-40 m/s) or
crash (above 40 m/s). A spike that does not stand alone, or a G reading well above the ship's limit,
is a "candidate": the black box saves those for tuning, at most one per 10 seconds.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from ....i18n import msg, render

G_SPIKE_MIN = 20.0           # G above this is suspicious ...
G_SPIKE_FACTOR = 3.0         # ... and so is 3 x the ship's own G limit
G_ALWAYS = 200.0             # no ship brakes this hard by itself
G_CANDIDATE_FACTOR = 1.6     # worth saving for a closer look
ACCEL = 150.0                # m/s²: speed lost faster than this is suspicious ...
ACCEL_DAMAGED = 90.0         # ... or this, when shields or hull dropped without the HIT lamp (5.0)
ACCEL_MIN_DV = 6.0           # ... when at least this many m/s go
ALONE = 0.4                  # the frames before and after brake at most this share of the spike
G_ALONE = 0.5                # the G meter the frame after: at most this share of the spike
MAX_SPEED = 1500.0
QUIET_AFTER_QT_S = 4.0
QUIET_AFTER_CHANGE_S = 2.0
MAX_GAP_S = 0.6
COOLDOWN_S = 1.5             # one collision, not one per frame
CANDIDATE_EVERY_S = 10.0


def _num(v: Any) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _get(d: Any, *path: str) -> Any:
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


@dataclass
class Sample:
    t: float
    speed: float
    g: float
    g_max: float
    shield: float | None
    hull: float | None
    hit: bool


def sample(frame: dict, t: float) -> Sample | None:
    st = _get(frame, "vehicle", "state")
    if not isinstance(st, dict) or not st:
        return None
    ins = _get(st, "flight", "instruments") or {}
    gm = ins.get("g_meter") if isinstance(ins.get("g_meter"), dict) else {}
    hit = str(_get(st, "annunciators", "hit") or "")
    sh = _get(st, "shields")
    return Sample(
        t=t, speed=abs(_num(ins.get("speed")) or 0.0), g=_num(gm.get("current")) or 0.0,
        g_max=_num(gm.get("max")) or 0.0,
        shield=_num(sh.get("level")) if isinstance(sh, dict) and "level" in sh else None,
        hull=_num(st.get("health")) if "health" in st else None,
        hit=hit.endswith(("_ON", "_FLASHING")),
    )


@dataclass
class Spike:
    before: Sample               # the frame before the spike
    at: Sample                   # the frame of the spike
    rate: float                  # m/s² lost
    prior: float                 # m/s² lost the frame before
    g_spike: bool
    speed_spike: bool
    damaged: bool


class CollisionDetector:
    def __init__(self):
        self.prev: Sample | None = None
        self.prev_rate = 0.0                                   # m/s² lost in the previous frame
        self.recent: deque[Sample] = deque(maxlen=40)          # about 3 s
        self.vehicle = ""
        self.quiet_until = 0.0
        self.last_event = -1e9
        self.last_candidate = -1e9
        self.count = 0
        self.spike: Spike | None = None                        # waits for the next frame

    def feed(self, frame: dict, t: float) -> dict | None:
        """One frame. Returns {'kind': 'bump'|'collision'|'crash', ...} or {'kind': 'candidate', ...} or None.
        t: when it arrived; a 5.0 frame's own game time is used instead (the docstring above)."""
        game_ms = _num(_get(frame, "header", "game_time_unix_ms"))
        if game_ms:
            t = game_ms / 1000.0
        s = sample(frame, t)
        name = str(_get(frame, "vehicle", "state", "name") or "")
        qt = str(_get(frame, "vehicle", "state", "quantum_travel", "state") or "")
        if s is None or name != self.vehicle:
            # the vehicle is gone (or another one): a spike right before that was a hit that ended it
            out = self._confirm(self.spike, t) if self.spike is not None else None
            self.spike = None
            self.prev = None
            self.prev_rate = 0.0
            self.recent.clear()
            if s is not None:
                self.vehicle = name
                self.quiet_until = t + QUIET_AFTER_CHANGE_S
                self.prev = s
                self.recent.append(s)
            return out
        if qt.endswith(("TRAVELING", "ALIGNING", "COOLDOWN")) or s.speed > MAX_SPEED:
            self.quiet_until = max(self.quiet_until, t + QUIET_AFTER_QT_S)
        prev, self.prev = self.prev, s
        prior, self.prev_rate = self.prev_rate, 0.0
        self.recent.append(s)
        if prev is None or t < self.quiet_until or not 0 < t - prev.t <= MAX_GAP_S:
            self.spike = None
            return None
        if s.g_max <= 0:
            # the instruments went away (the ship is dying): whatever spiked just before counts
            out = self._confirm(self.spike, t) if self.spike is not None else None
            self.spike = None
            return out

        dt = t - prev.t
        dv = s.speed - prev.speed
        rate = max(0.0, -dv) / max(dt, 0.03)                   # speed lost; speed gained never counts
        self.prev_rate = rate
        out = None
        pending, self.spike = self.spike, None
        if pending is not None:
            out = self._settle(pending, s, rate)

        damaged = (not s.hit and not prev.hit and (
            (s.hull is not None and prev.hull is not None and prev.hull - s.hull > 0.005)
            or (s.shield is not None and prev.shield is not None and prev.shield - s.shield > 0.03)))
        g_limit = max(G_SPIKE_MIN, G_SPIKE_FACTOR * s.g_max)
        speed_spike = -dv >= ACCEL_MIN_DV and rate >= (ACCEL_DAMAGED if damaged else ACCEL)
        g_spike = s.g > g_limit
        if speed_spike or g_spike:
            self.spike = Spike(prev, s, rate, prior, g_spike, speed_spike, damaged)
            return out
        if out is None and (s.g > G_CANDIDATE_FACTOR * s.g_max or damaged):
            out = self._candidate(prev, s, rate)
        return out

    def _settle(self, sp: Spike, now: Sample, rate: float) -> dict | None:
        """The frame after a spike: a collision when the spike stood alone, else a candidate."""
        alone = False
        if sp.speed_spike:
            drop = sp.before.speed - sp.at.speed
            kept = now.speed - sp.at.speed <= 0.5 * drop                   # no bounce back
            alone = kept and rate <= ALONE * sp.rate and sp.prior <= ALONE * sp.rate
        if sp.g_spike:
            alone = alone or sp.at.g >= G_ALWAYS or now.g <= G_ALONE * sp.at.g
        if alone:
            return self._confirm(sp, now.t)
        return self._candidate(sp.before, sp.at, sp.rate)

    def _confirm(self, sp: Spike, t: float) -> dict | None:
        if t - self.last_event < COOLDOWN_S:
            return None
        self.last_event = t
        self.count += 1
        return self._event(sp)

    def _candidate(self, prev: Sample, s: Sample, rate: float) -> dict | None:
        if s.t - self.last_candidate < CANDIDATE_EVERY_S or s.t - self.last_event < CANDIDATE_EVERY_S:
            return None
        self.last_candidate = s.t
        return {"kind": "candidate", "speed_before": round(prev.speed), "speed_after": round(s.speed),
                "accel": round(rate), "g": round(s.g, 1), "g_max": round(s.g_max, 1)}

    def _event(self, sp: Spike) -> dict:
        s = sp.at
        # speed just before (highest of the last half second) and right after the hit
        before = max((x.speed for x in self.recent if s.t - 0.6 <= x.t <= s.t), default=sp.before.speed)
        after = min((x.speed for x in self.recent if x.t >= s.t), default=s.speed)
        lost = max(before - after, 0.0)
        kind = "crash" if lost >= 40 else "collision" if lost >= 10 else "bump"
        return {
            "kind": kind, "speed_before": round(before), "speed_after": round(after), "dv": round(lost),
            "accel": round(sp.rate), "g": round(s.g, 1) if sp.g_spike else None, "damage": bool(sp.damaged),
        }


def message(ev: dict) -> dict:
    """The event as a message (bridge/i18n.py) for the panel and the death recap: 'Collision: 120 → 35 m/s (184 G)'."""
    kind = ev.get("kind") if ev.get("kind") in ("bump", "collision", "crash") else "collision"
    speeds = {"before": ev.get("speed_before", 0), "after": ev.get("speed_after", 0)}
    line = msg("collision.line_g", **speeds, g=round(ev["g"])) if ev.get("g") else msg("collision.line", **speeds)
    return msg("collision.note", kind=msg(f"collision.kind.{kind}"), line=line)


def describe(ev: dict) -> str:
    """'Collision: 120 → 35 m/s (184 G)' for the log."""
    return render(message(ev))
