"""Derive sc_qt_phase (table "QUANTUM key: phases" for the NAV page).

0 = not available (not in NAV) · 1 = spooling · 2 = ready · 3 = problem · 4 = travelling

LIVE 4.10.3 had no spooled field and no quantum block (5.0 has both). There:
- travelling: the g-meter disappears and the speed freezes exactly (recording 3);
- spooling: estimated, the first qt_spool_estimate_s seconds after switching to NAV.
From 5.0, 'spooled' and quantum_travel.state come from the game itself.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class LiveTravelDetector:
    """Detects a quantum jump without 5.0's quantum block (4.x): no g-meter and a frozen speed."""

    still_s: float = 0.5
    min_speed: float = 1.0
    _speed: float | None = None
    _since: float | None = None

    def update(self, now: float, nav: bool, g_meter_present: bool, speed: float) -> bool:
        if not nav or g_meter_present or speed <= self.min_speed:
            self._speed = None
            self._since = None
            return False
        if self._speed is None or abs(speed - self._speed) > 1e-3:
            self._speed = speed
            self._since = now
            return False
        return now - self._since >= self.still_s


@dataclass
class QuantumPhase:
    spool_estimate_s: float = 6.0
    travel_speed: float | None = None   # optional speed threshold for "travelling"
    _nav_since: float | None = None

    def update(
        self,
        now: float,
        master_mode: str,
        qdrv_level: int,
        speed: float = 0.0,
        live_travel: bool = False,
        spooled: bool | None = None,
        qt_state: str = "",
    ) -> int:
        if master_mode != "NAV":
            self._nav_since = None
            return 0
        if self._nav_since is None:
            self._nav_since = now
        if qt_state == "TRAVELING" or live_travel or (
            self.travel_speed is not None and speed > self.travel_speed
        ):
            return 4
        if qdrv_level > 0:
            return 3
        if qt_state == "COOLDOWN":
            return 1
        if spooled is not None:
            return 2 if spooled else 1
        return 1 if now - self._nav_since < self.spool_estimate_s else 2
