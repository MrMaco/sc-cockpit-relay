"""Hit and damage logic (rules 1-6 from phase 2 of the plan).

Sources, most reliable first:
1. the ship's hit annunciator, the only source before 5.0;
2. dropping shields (only while the shields have power) and dropping hull (from 5.0).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class HitInput:
    now: float
    in_vehicle: bool
    ship: str
    quiet: bool                  # starting up: no alarm
    since_connect: float         # seconds since the first frame after connecting
    hit_lamp: int = 0            # 0/1/2
    has_shields: bool = False
    shield_pct: float = 0.0
    pwr_shields: bool = False
    has_hull: bool = False
    hull_pct: float = 0.0


@dataclass
class HitDetector:
    hit_threshold: float = 0.5
    pulse_ms: float = 600
    hull_damaged: float = 75
    hull_critical: float = 25
    ignore_after_connect_s: float = 2.0
    hits: int = 0
    hull_hits: int = 0
    events: list = field(default_factory=list)  # (time, source) for tests and logging
    _hit_until: float = -1.0
    _hull_until: float = -1.0
    _prev: HitInput | None = None
    _lamp_prev: int = 0

    def reset(self) -> None:
        self._prev = None
        self._lamp_prev = 0

    def update(self, x: HitInput) -> dict:
        prev = self._prev
        self._prev = x
        pulse = self.pulse_ms / 1000.0

        # Rule 4: do not count when leaving or boarding, in another ship, or right after connecting.
        blocked = (
            prev is None
            or not x.in_vehicle
            or not prev.in_vehicle
            or x.ship != prev.ship
            or x.since_connect < self.ignore_after_connect_s
            or x.quiet
        )

        source = None
        if not blocked:
            # Rule 6 / addition: the hit lamp comes on or gets worse.
            if x.hit_lamp > self._lamp_prev:
                source = "lamp"
            # Rule 1: shield drops within one frame while the shields have power (also in the previous frame).
            elif (x.has_shields and prev.has_shields and x.pwr_shields and prev.pwr_shields
                  and prev.shield_pct - x.shield_pct > self.hit_threshold):
                source = "shield"
            # Rule 2: hull drops.
            if x.has_hull and prev.has_hull and prev.hull_pct - x.hull_pct > 0.05:
                source = source or "hull"
                self.hull_hits += 1
                self._hull_until = max(self._hull_until, x.now + pulse)
        self._lamp_prev = x.hit_lamp if x.in_vehicle else 0

        if source:
            self.hits += 1
            self.events.append((x.now, source))
        # Rule 3: pulse; a new hit extends it. While the lamp is lit the border stays on.
        if source or (x.hit_lamp > 0 and not blocked):
            self._hit_until = max(self._hit_until, x.now + pulse)
        return self.state(x.now) | {"sc_hull_state": self.hull_state(x)}

    def state(self, now: float) -> dict:
        return {
            "sc_hit": 1 if now < self._hit_until else 0,
            "sc_hit_hull": 1 if now < self._hull_until else 0,
        }

    def hull_state(self, x: HitInput) -> int:
        """Rule 5: 2 = critical, 1 = damaged, 0 = fine (or no hull data)."""
        if not (x.in_vehicle and x.has_hull):
            return 0
        if x.hull_pct < self.hull_critical:
            return 2
        if x.hull_pct < self.hull_damaged:
            return 1
        return 0
