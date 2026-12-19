"""--demo: fake frames in the same format as the real telemetry.

This lets you build and test the Companion pages without the game running.
One loop takes 120 seconds and repeats:

  0-8 s    on foot (gear: helmet off into a hand at 3 s, rifle drawn at 5.5 s, both back at 7.5 s)
  8-14 s   boarding and power-up (shields briefly faulted, no alarm)
 14-17 s   take-off, gear retracts
 17-40 s   SCM combat: hits, hull damage, missile warning, decoys, boost,
           weapons reloading, caution (COOL, PROX); low FPS and server FPS (top bar warning)
 40-70 s   NAV: spooling, ready, quantum jump, arrival, qdrv problem
 70-90 s   SCM: lights, doors, speed limiter at the limit, landing
 90-100 s  EVA without air and without a helmet: health runs out at 97 s (death recap)
100-120 s  a ground vehicle (Tumbril Cyclone): GROUND page and panel view, a collision at 115 s
"""
from __future__ import annotations

import math
import threading
import time
from typing import Callable

PERIOD = 120.0
FPS = 15

A = "ANNUNCIATOR_STATE_"
D = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_"


def _between(t: float, a: float, b: float) -> bool:
    return a <= t < b


def _ramp(t: float, a: float, b: float, v0: float, v1: float) -> float:
    if t <= a:
        return v0
    if t >= b:
        return v1
    return v0 + (v1 - v0) * (t - a) / (b - a)


def _actor(t: float, seated: bool, eva: bool = False) -> dict:
    actor = {
        "vitals": {
            "health": {"current": 100.0, "max": 100.0},
            "oxygen": {"current": 1.0, "max": 1.0},
            "body_temperature": {"current": 36.6, "max": 100.0},
            "heart_rate": 70.0 + 20 * _between(t, 17, 40),
            "hunger": {"current": 88.0, "max": 100.0},
            "thirst": {"current": 74.0, "max": 100.0},
        },
        "state": {
            "locomotion": "ACTOR_LOCOMOTION_STATE_" + ("SEATED" if seated else "EVA" if eva else "ON_FOOT"),
        },
        "environment": {"external_temperature": 21.0, "breathable_atmosphere": not eva},
    }
    # 5.0: location and tracked contract
    actor["state"]["location"] = {
        "hierarchy": [{"display_name": "Stanton"}, {"display_name": "Hurston"},
                      {"display_name": "Lorville" if t < 14 or t >= 85 else "Hurston orbit"}],
        "jurisdiction": {"display_name": "Hurston Dynamics"},
        "armistice_zone": t < 12,
    }
    step = 1 if t < 6 else 2 if t < 40 else 3
    goal = ["Go to <EM4>Teasa Spaceport</EM4>, hangar 04",
            "Pick up <EM4>3 boxes of medical supplies</EM4> (0/3)",
            "Fly to <EM4>Everus Harbor</EM4>",
            "Deliver the boxes to <EM4>Everus Harbor</EM4>, cargo deck"][step]
    actor["state"]["tracked_contract"] = {"revision": 1, "details": {
        "title": "DEMO: medical supplies to Everus Harbor", "giver_name": "Covalex Shipping",
        "current_objective": {"text": goal},
        "objectives_completed": step, "objectives_total": 4,
        "ends_at_unix_ms": int(time.time() * 1000) + int((PERIOD - t) * 1000) + 600_000,
    }}
    if seated:
        actor["state"]["crew_role"] = "ACTOR_CREW_ROLE_PILOT"
        actor["state"]["seat_name"] = "DEMO_Pilot_Seat"
    if eva:
        del actor["vitals"]["oxygen"]  # no air = field missing (as the game does)
        health = _ramp(t, 91, 97, 100, 0)            # no helmet in vacuum: the death recap says why
        if health > 0:
            actor["vitals"]["health"]["current"] = health
        else:
            del actor["vitals"]["health"]["current"]  # proto3 leaves a 0 out
    return actor


# ---------------------------------------------------------------- gear (normally from Game.log)
_GEAR_SPAWN = [
    ("body_01_noMagicPocket", "Body_ItemPort"), ("demo_undersuit_01", "Armor_Undersuit"),
    ("demo_heavy_core_01", "Armor_Torso"), ("demo_heavy_arms_01", "Armor_Arms"),
    ("demo_heavy_legs_01", "Armor_Legs"), ("demo_heavy_helmet_01", "Armor_Helmet"),
    ("demo_combat_backpack_01", "backpack"), ("demo_pistol_energy_01", "wep_sidearm"),
    ("demo_rifle_energy_01", "wep_stocked_2"), ("demo_rifle_energy_01_mag", "magazine_attach"),
    ("crlf_consumable_healing_01", "medPen_attach_1"), ("crlf_consumable_healing_01", "medPen_attach_2"),
    ("crlf_consumable_adrenaline_01", "oxyPen_attach_1"), ("demo_gren_frag_01", "grenade_attach_1"),
    ("demo_gren_frag_01", "grenade_attach_2"), ("demo_rifle_energy_01_mag", "magazine_attach_1"),
    ("demo_rifle_energy_01_mag", "magazine_attach_2"), ("demo_rifle_energy_01_mag", "magazine_attach_3"),
    ("grin_multitool_01", "utility_attach_1"),
]
# The demo ship's guns (without global.ini the panel shows the class made readable: "Laser Repeater").
DEMO_WEAPONS = ("KLWE_LaserRepeater_S3", "KLWE_LaserRepeater_S3", "BEHR_LaserCannon_S2", "BEHR_LaserCannon_S2")

_GEAR_IDS = {"demo_heavy_helmet_01": 9006, "demo_rifle_energy_01": 9009}
_GEAR_STEPS = [
    (3.0, [("demo_heavy_helmet_01", "weapon_attach_hand_left")]),
    (5.5, [("demo_rifle_energy_01", "weapon_attach_hand_right")]),
    (7.5, [("demo_rifle_energy_01", "wep_stocked_2"), ("demo_heavy_helmet_01", "Armor_Helmet")]),
]


def _gear_line(cls: str, port: str, item: int) -> str:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    return (f"<{stamp}> [Notice] <AttachmentReceived> Player[Demo] Attachment[{cls}_{item}, {cls}, {item}] "
            f"Status[persistent] Port[{port}] Elapsed[0.0] [Team_CoreGameplayFeatures][Inventory]")


def gear_lines(t_from: float, t_to: float) -> list[str]:
    """Game.log lines the demo 'writes' between two moments of the loop (spawn, helmet off and on, rifle)."""
    t_from, t_to = t_from % PERIOD, t_to % PERIOD
    if t_to < t_from:                                 # the loop started again
        t_from = -1.0
    lines = []
    if t_from < 0 <= t_to:
        lines += [_gear_line(cls, port, _GEAR_IDS.get(cls, 9100 + i)) for i, (cls, port) in enumerate(_GEAR_SPAWN)]
    for at, moves in _GEAR_STEPS:
        if t_from < at <= t_to:
            lines += [_gear_line(cls, port, _GEAR_IDS[cls]) for cls, port in moves]
    return lines


def frame_at(t: float) -> dict:
    """Frame at time t (0-100 s) of the demo loop."""
    frame = _frame_at(t % PERIOD)
    lt = t % PERIOD
    fps = 18.0 + (lt % 3) if 22 <= lt < 34 else 55.0 + 5 * ((t % 7) / 7)     # a heavy fight: low FPS
    server = 7.0 if 26 <= lt < 36 else 24.0                                  # and a busy server
    frame["game"] = {"state": "GAME_STATE_IN_GAME", "debug": {    # 5.0: performance (warning in the top bar)
        "fps": fps, "network": {"ping_ms": 38.0}, "server": {"fps": server},
        "vram": {"used_mb": 9800.0 + 30 * lt, "budget_mb": 14000.0}, "shard_name": "DEMO-EUW-1"}}
    return frame


def _ground_frame(t: float) -> dict:
    """A Tumbril Cyclone: drive off, a bump in the road (hit), a rock at 115 s (collision), stop."""
    speed = _ramp(t, 101, 106, 0, 24) if t < 112 else _ramp(t, 112, 114.9, 24, 18) if t < 115 else _ramp(t, 115, 119, 4, 0)
    g = 42.0 if 115 <= t < 115.08 else 1.0                       # the G meter spikes on a collision
    ann = {k: A + "NOMINAL" for k in ("pwr", "wpn", "thr", "hit")}
    ann["cool"] = A + "OFF"
    if _between(t, 108, 108.4):
        ann["hit"] = A + "MAJOR_ON"
    vstate = {
        "name": "DEMO_Cyclone_000001", "class_name": "TMBL_Cyclone", "manufacturer": "Tumbril",
        "type": "VEHICLE_TYPE_GROUND",
        "annunciators": ann,
        "flight": {"instruments": {"speed": speed, "g_meter": {"current": g, "max": 4.0},
                                   "hydrogen_fuel": 0.62 - (t - 100) * 0.002,
                                   "boost": {"reserves": 1.0 if t < 109 else _ramp(t, 109, 111, 1.0, 0.4)}}},
        "power": {"powerplants": True, "engines": True, "weapons": False, "coolers": True},
        "health": 0.93 if t < 108.4 else 0.81,
    }
    if t >= 103:
        vstate["lights_enabled"] = True
    frame = {"vehicle": {"state": vstate}, "actor": _actor(t, seated=True)}
    if 100 <= t < 100.1:
        frame["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"}]}
    return frame


def _frame_at(t: float) -> dict:
    if t < 8:
        return {"actor": _actor(t, seated=False)}
    if t >= 100:
        return _ground_frame(t)
    if t >= 90:
        frame = {"actor": _actor(t, seated=False, eva=True)}
        if 98.0 <= t < 98.2:
            frame["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_DEAD"}]}
        return frame

    nav = _between(t, 40, 70)
    landed = t < 14 or t >= 85.4
    booting = t < 12
    ann = {k: A + "NOMINAL" for k in ("pwr", "wpn", "thr", "shld", "radr", "prox", "hit", "misl")}
    ann["cool"] = A + "OFF"
    ann["qdrv"] = A + ("NOMINAL" if nav else "OFF")
    if booting:
        ann["shld"] = A + "MAJOR_ON"
        ann["wpn"] = A + "MAJOR_ON"
    hits = [20.0, 22.5, 25.0, 33.0]
    if any(_between(t, h, h + 0.4) for h in hits):
        ann["hit"] = A + "MAJOR_ON"
    if _between(t, 27, 31):
        ann["misl"] = A + "MAJOR_FLASHING"
    if _between(t, 35, 38) or nav:
        ann["wpn"] = A + "MINOR_ON"
    if _between(t, 36, 40):
        ann["cool"] = A + "MINOR_FLASHING"
    if _between(t, 38, 39):
        ann["prox"] = A + "MAJOR_ON"
    if _between(t, 62, 66):
        ann["qdrv"] = A + "MINOR_FLASHING"

    # Shields and hull (5.0 fields; missing in 4.x).
    shield = 100.0
    for h, drop in zip(hits, (12, 15, 20, 25)):
        if t >= h:
            shield -= drop
    shield = max(0.0, min(100.0, shield + max(0.0, t - 34) * 4))
    hull = 100.0 - 30 * (t >= 25) - 50 * (t >= 33)
    if t >= 70:
        hull = 85.0

    # Speed and quantum.
    if landed:
        speed = 0.0
    elif _between(t, 14, 17):
        speed = _ramp(t, 14, 17, 0, 60)
    elif _between(t, 50, 60):
        speed = 485.5  # frozen during the jump, as 4.x did
    elif _between(t, 75, 80):
        speed = 150.0  # against the speed limiter
    elif _between(t, 80, 85.4):
        speed = _ramp(t, 80, 85.4, 150, 0)
    else:
        speed = 165.0 + 45 * math.sin(t * 1.3)   # smooth: a sawtooth would look like collisions
        if t < 20:
            speed = _ramp(t, 17, 20, 60, speed)
        elif 70 <= t < 75:
            w = (t - 70) / 5
            speed = speed * (1 - w) + 150.0 * w

    if t < 14:
        gear = "DEPLOYED"
    elif t < 17.4:
        gear = "RETRACTING"
    elif t < 82:
        gear = "RETRACTED"
    elif t < 85.4:
        gear = "DEPLOYING"
    else:
        gear = "DEPLOYED"

    instruments = {
        "speed": speed,
        "hydrogen_fuel": _ramp(t, 8, 90, 0.98, 0.61) if t >= 14 else (0.0 if t < 11 else 0.98),
        "quantum_fuel": _ramp(t, 50, 60, 0.9, 0.55),
        "boost": {
            "engaged": _between(t, 32, 35),
            "output": 0.9 if _between(t, 32, 35) else 0.05,
            "reserves": _ramp(t, 32, 35, 1.0, 0.12) if t < 36 else _ramp(t, 36, 46, 0.12, 1.0),
            "critical": _between(t, 34.4, 36),
        },
        "altitude": 3.4028235e38,
        "radar_altitude": 3.4028235e38 if nav else _ramp(t, 14, 17, 2, 300),
        "vertical_speed_indicator": -4.0 if _between(t, 80, 85.4) else 0.0,
        "heading": (t * 3) % 360,
    }
    if not _between(t, 50, 60):
        g_now = 4.4 if _between(t, 32, 35) else 1.2
        instruments["g_meter"] = {"current": g_now, "max": 6.7}

    if nav:
        qt_state = "TRAVELING" if _between(t, 50, 60) else ("IDLE" if t >= 46 else "ALIGNING")
    else:
        qt_state = "OFF"

    weapons = []
    for i, cls in enumerate(DEMO_WEAPONS):
        reloading = _between(t, 35, 38) and i < 2
        weapons.append({
            "name": f"{cls}_{957435481393 + i}",
            "is_powered": not nav and t >= 11,
            "ready_to_fire": not reloading and not nav and t >= 11,
            "contained_in_preset": True,
        })
    decoys = 48 - (int(_ramp(t, 28, 30, 0, 14)) if t >= 28 else 0)
    noise = 5 - (1 if t >= 29 else 0)

    vstate = {
        "name": "DEMO_Hyun_000001",
        "class_name": "GAMA_Hyun",
        "manufacturer": "Gatac",
        "type": "VEHICLE_TYPE_SPACESHIP",
        "annunciators": ann,
        "flight": {
            "state": {"gear": D + gear, "vtol": D + "DEPLOYED"},
            "settings": {
                "ifcs_coupled": {"enabled": True, "active": not _between(t, 38, 40)},
                "ifcs_g_safe": {"enabled": True, "active": not _between(t, 32, 35)},
                "ifcs_speed_limiter": {"enabled": True, "active": True},
                "ifcs_cruise_mode": {"enabled": nav, "active": _between(t, 66, 70)},
                "ifcs_proximity_assist": {"enabled": True, "active": landed or t >= 80},
            },
            "instruments": instruments,
        },
        "power": {
            "powerplants": t >= 9,
            "engines": t >= 10,
            "weapons": t >= 11 and not nav,
            "coolers": t >= 9,
            "shield_generators": t >= 10 and not nav,
            "shield_emitters": t >= 10 and not nav,
            "life_support": t >= 9,
            "sensors": t >= 10,
        },
        "shields": {"level": shield / 100.0, "faces": [shield / 100.0, min(1.0, shield / 80.0), 1.0, 0.9]},
        "health": hull / 100.0,
        "master_mode": {
            "mode": "VEHICLE_MASTER_MODE_" + ("NAVIGATION" if nav else "SCM"),
            "spooled": nav and t >= 46,
        },
        "quantum_travel": {"state": "QUANTUM_TRAVEL_STATE_" + qt_state,
                           **({"destination": {"display_name": "Everus Harbor"},
                               "eta_seconds": max(0.0, 60.0 - t) if qt_state == "TRAVELING" else 0.0,
                               "remaining_distance_m": max(0.0, (60.0 - t) * 4.5e6) if qt_state == "TRAVELING"
                               else 4.5e7} if nav else {})},
    }
    if landed:
        vstate["flight"]["state"]["is_landed"] = True
    if _between(t, 70, 80):
        vstate["lights_enabled"] = True
    vstate["doors"] = {
        "open_state": "DOOR_OPEN_STATE_" + ("OPENED" if _between(t, 72, 76) else "CLOSED"),
        "lock_state": "DOOR_LOCK_STATE_" + ("LOCKED" if _between(t, 76, 85) else "UNLOCKED"),
    }

    frame = {
        "vehicle": {"state": vstate},
        "weapons": {
            "settings": {"gimbals_locked": _between(t, 17, 30)},
            "weapons": weapons,
            "countermeasures": [
                {"type": "COUNTERMEASURE_TYPE_DECOY", "amount": decoys},
                {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": noise},
            ],
        },
        "actor": _actor(t, seated=True),
    }
    if 8 <= t < 8.1:
        frame["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"}]}
    return frame


class DemoSource(threading.Thread):
    def __init__(self, on_frame: Callable[[dict, float], None], fps: float = FPS):
        super().__init__(name="demo", daemon=True)
        self.on_frame = on_frame
        self.dt = 1.0 / fps
        self._halt = threading.Event()
        self.start_time = time.time()

    def stop(self) -> None:
        self._halt.set()

    def loop_time(self) -> float:
        return time.time() - self.start_time

    def run(self) -> None:
        start = self.start_time = time.time()
        while not self._halt.is_set():
            now = time.time()
            self.on_frame(frame_at(now - start), now)
            self._halt.wait(self.dt)
