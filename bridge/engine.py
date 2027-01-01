"""The bridge's core: one frame in, all Companion variables out.

Combines mapper (fields.yaml), hitdetect, quantum, ships and weapons, and derives the
LIVE values that have no field of their own (master mode, weapons empty,
caution, page choice). Does no network or I/O itself, so everything can be tested.
"""
from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .hitdetect import HitDetector, HitInput
from .mapper import MISSING, FieldMap, annunciator_level, get_path
from .quantum import LiveTravelDetector, QuantumPhase
from .ships import Ships
from .shippower import ACTIONS as PIP_ACTIONS, DESCRIPTIONS as POWER_DESCRIPTIONS, Pips, ShipPower
from .weapons import DESCRIPTIONS as WEAPON_DESCRIPTIONS, weapon_variables

log = logging.getLogger("bridge.engine")
GAP_MS = 1000                        # a stream pause of more than this much game time counts (sc_stream_gaps)

# Lamps for MASTER CAUTION, in a fixed order (hit, misl and qdrv have their own key).
CAUTION_LAMPS = [
    ("pwr", "PWR"),
    ("wpn", "WPN"),
    ("thr", "THR"),
    ("shld", "SHLD"),
    ("cool", "COOL"),
    ("radr", "RADR"),
    ("prox", "PROX"),
]

# Values of sc_op_mode from before the project was English; Companion may still hold one.
LEGACY_OP_MODES = {"geen": "none", "raket": "missile", "berging": "salvage", "mijnbouw": "mining",
                   "tanken": "refuel", "scannen": "scan"}

# Vehicles that get the GROUND page and panel view (gravlev bikes and boats drive like them: no quantum, no gear).
GROUND_TYPES = ("ground", "gravlev", "boat")

# Boarding gives a second or two without vehicle data, also in a vehicle that sends it (a Dragonfly: 2 s).
# Only after this long without it does the bridge take it that the game sends none for this vehicle.
NO_DATA_AFTER_S = 3.0
# A seat outside the list without data this long is worth a line in the log (a Pitbull took 6 s to send its data).
UNKNOWN_SEAT_S = 20.0

OP_MODE_PAGES = {"missile": "missile", "salvage": "salvage", "mining": "mining", "refuel": "refuel", "scan": "scan"}

# In which master mode a mode button on the stick does something (SCM: guns/missiles/scan/mining/salvage, NAV: quantum/flight/scan).
STICK_MODES = {"missile": ("SCM", "STEALTH"), "mining": ("SCM", "STEALTH"), "salvage": ("SCM", "STEALTH"),
               "scan": ("SCM", "STEALTH", "NAV")}

# The game's events (5.0, events.events[].type) -> sc_last_event.
EVENTS = {"GAME_EVENT_TYPE_ACTOR_ENTER_SEAT": "enter_seat", "GAME_EVENT_TYPE_ACTOR_LEAVE_SEAT": "leave_seat",
          "GAME_EVENT_TYPE_ACTOR_SPAWN": "spawn", "GAME_EVENT_TYPE_ACTOR_DEAD": "dead",
          "GAME_EVENT_TYPE_ACTOR_DOWNED": "downed", "GAME_EVENT_TYPE_ACTOR_RESPAWN": "respawn"}

SYS_LAMPS = {"pwr": "sc_sys_power", "thr": "sc_sys_engines", "wpn": "sc_sys_weapons", "shld": "sc_sys_shields"}

# Variables Companion keeps itself; the bridge reads them or only resets them.
COMPANION_VARIABLES = {
    "sc_op_mode": "none/missile/salvage/mining/refuel/scan · mode selector (the bridge resets it to 'none' on a master mode change)",
    "sc_salvage_sub": "module 1/2 (scrape/tractor) · MODULE key on page 5",
    "sc_mining_sub": "module 1/2 · MODULE key on page 6",
    "sc_caution_ack": "0/1 · MASTER CAUTION acknowledged (the bridge sets it to 0 on a new lamp)",
    "sc_auto_page": "0/1 · the Razer follows the game state (MODE switches it off, AUTO on again)",
    "sc_eject_armed": "0/1/2 · EXIT key: 0 released, 1 pressed (release = exit), 2 long press (release = eject)",
    "sc_fader_left": "0-256 · left strip (speed limiter)",
    "sc_fader_right": "0-256 · right strip (laser, tractor, beam spacing)",
}

# Variables the bridge computes itself (besides everything from fields.yaml).
ENGINE_VARIABLES = {
    "sc_connected": "0/1 · telemetry is coming in",
    "sc_in_turret": "0/1 · in a turret or remote turret (turret block or gunner role)",
    "sc_master_mode": "NAV/SCM/STEALTH or empty · 5.0: from the game; LIVE: derived from qdrv and shield power",
    "sc_qt_phase": "0-4 · not available / spooling / ready / problem / travelling",
    "sc_qt_travel": "0/1 · quantum jump in progress",
    "sc_heading_on": "0/1 · the heading means something: near a planet (ground in radar range or air); in space sc_heading is empty",
    "sc_weapons_low": "0/1 · weapons empty or reloading (wpn lamp MINOR in SCM)",
    "sc_hit": "0/1 · pulse on a hit (red border)",
    "sc_hit_hull": "0/1 · pulse on a hull hit",
    "sc_hull_state": "0/1/2 · hull fine / damaged / critical",
    "sc_missile_warn": "0/1 · missile warning (misl lamp)",
    "sc_caution_text": "text · name of the active lamp (cycles every second) or OK",
    "sc_caution_count": "number · active warnings",
    "sc_caution_level": "0/1/2 · most severe warning (amber/red)",
    "sc_caution_flashing": "0/1 · the most severe warning is flashing",
    "sc_booting": "0/1 · just boarded, no alarm yet",
    "sc_last_event": "enter_seat/leave_seat/spawn/dead/downed/respawn or empty · the game's last event (5.0); sent again when it repeats",
    "sc_stream_gaps": "number · times the stream paused for more than a second of game time since the link came "
                      "(5.0: header.game_time_unix_ms)",
    "sc_has_shields": "0/1 · shield data available (from 5.0)",
    "sc_has_hull": "0/1 · hull data available (from 5.0)",
    "sc_cm_decoy_max": "count · highest number of decoys since boarding",
    "sc_cm_noise_max": "count · highest number of noise since boarding",
    "sc_cm_decoy_low": "0/1 · less than a quarter of the start left",
    "sc_cm_noise_low": "0/1 · less than a quarter of the start left",
    "sc_at_limit": "0/1 · speed is against the speed limiter",
    "sc_gear_warn": "0/1 · gear down while flying faster than landing speed",
    "sc_page": "page number that belongs to the current state (for a trigger in Companion)",
    "sc_helmet": "0/1 · helmet on (from Game.log; outside without air from the oxygen; else the HELMET key)",
    "sc_flashlight": "0/1 · flashlight on, as the bridge counts the FLASHLIGHT presses (the game only has a toggle and does not report it)",
    "sc_ground": "0/1 · seated in a ground vehicle, gravlev bike or boat (the vehicle type the game reports, else ships.yaml ground_vehicles by the seat name)",
    "sc_no_vehicle_data": "0/1 · seated for 3 s or more without vehicle data (Star Citizen 4.x sent none for wheeled ground vehicles, only the seat)",
    "sc_speed_kmh": "speed in km/h, rounded (for ground vehicles)",
    "sc_strip_left": "0-256 · left strip after calibration (all the way up = 256), for the texts on the Razer",
    "sc_strip_right": "0-256 · right strip after calibration, for the texts on the Razer",
    "sc_rad_level": "0/1/2 · radiation: none / some / above thresholds.rad_danger (REM/s)",
    "sc_drugs_level": "0/1/2 · drugs: below drugs_warn / from drugs_warn (yellow) / from drugs_danger (red), in %",
    "sc_ship_label": "text · the ship's name from the game (global.ini), e.g. Mustang Alpha",
    "sc_ship_maker": ("text · the ship's maker as a panel theme id, e.g. drake, mirai: the game's own maker of the "
                      "ship when the game files were read (the Scythe: esperia; the Aurora Mk II: rsi_classic), else "
                      "from its name (empty = unknown)"),
    "sc_ship_profile": "name of the profile from ships.yaml (empty = unknown ship)",
    "sc_can_mining": "0/1 · this ship can mine (ships.yaml)",
    "sc_can_salvage": "0/1 · this ship can salvage (ships.yaml)",
    "sc_can_refuel": "0/1 · this ship can refuel (ships.yaml)",
    "sc_module1_name": "text · name of module 1 (ships.yaml)",
    "sc_module2_name": "text · name of module 2 (ships.yaml)",
    **WEAPON_DESCRIPTIONS,
    **POWER_DESCRIPTIONS,
}

# Variables the bridge sets itself, outside the frames (the panel's scan block: bridge/signatures.py).
BRIDGE_VARIABLES = {
    "sc_scan_value": "number · the last scan signature looked up on the panel (scan block)",
    "sc_scan_text": "text · what it probably is, short: IRON ×4, ROC ×3 (? = nothing fits)",
    "sc_scan_count": "number · how many rocks or panels that signature is",
    "sc_scan_kind": "ship/roc/hand/salvage/plant · the kind of the best match",
}

# Mapper output the engine replaces or only uses internally.
INTERNAL = {"sc_in_turret_block", "sc_master_mode_game", "sc_op_mode_game"}


@dataclass
class Update:
    values: dict[str, Any] = field(default_factory=dict)
    once: dict[str, Any] = field(default_factory=dict)  # send once (reset Companion variables)

    def merge(self, other: "Update") -> "Update":
        self.values.update(other.values)
        self.once.update(other.once)
        return self


class Engine:
    def __init__(self, fieldmap: FieldMap, ships: Ships, cfg: dict,
                 items: Callable[[], dict[str, str]] | None = None, power: ShipPower | None = None):
        self.fm = fieldmap
        self.ships = ships
        self.plugin_variables: dict[str, str] = {}     # name -> what it is, of the plugins that are on (Plugin.variables)
        self.pips = Pips(power)             # power pips: an estimate (bridge/shippower.py)
        self._power_on: dict[str, bool | None] = {}
        self._items_fn = items             # item names from global.ini (weapon names), read when first needed
        self._items: dict[str, str] | None = None
        t = cfg["thresholds"]
        self.t = t
        self.pages = cfg["pages"]
        self.no_data_s = float(cfg["telemetry"]["no_data_s"])
        self.hits = HitDetector(
            hit_threshold=float(t["hit_threshold"]),
            pulse_ms=float(t["pulse_ms"]),
            hull_damaged=float(t["hull_damaged"]),
            hull_critical=float(t["hull_critical"]),
            ignore_after_connect_s=float(t["ignore_after_connect_s"]),
        )
        self.qt = QuantumPhase(
            spool_estimate_s=float(t["qt_spool_estimate_s"]),
            travel_speed=t.get("qt_travel_speed"),
        )
        self.travel = LiveTravelDetector(still_s=float(t["qt_travel_still_s"]))
        self.inputs: dict[str, Any] = {"sc_op_mode": "none", "sc_fader_left": 0, "sc_fader_right": 0}
        self.link_up = False
        self.connected_at: float | None = None
        self.last_frame_at: float | None = None
        self.frames = 0
        self._prev_seated = 0
        self._prev_ship = ""
        self._prev_master = ""
        self._prev_game_op = None
        self._prev_caution: set[str] = set()
        self._caution: list[tuple[int, str, str, bool]] = []
        self._seated_since: float | None = None
        self._last_event = ""               # the game's last event (5.0): enter_seat, leave_seat, spawn …
        self._game_ms: int | None = None    # header.game_time_unix_ms of the last frame, to count pauses
        self._last_seq: str | None = None   # header.sequence of the last frame, to drop one sent twice
        self._gaps = 0
        self._contract: dict | None = None  # the tracked contract's details (5.0 sends them only when they change)
        self._cm_max = {"decoy": 0, "noise": 0}
        self._speeds: deque = deque(maxlen=64)
        self._page: int | None = None
        self._helmet = 0   # after spawning the helmet is usually off
        self._flashlight = 0
        self._peak: dict[str, float] = {}   # highest radiation/drugs seen (for the log)
        self._on_since: dict[str, float] = {}
        self._bare_seat: tuple[str, float] = ("", 0.0)   # seat without vehicle data, since when
        # The short log lines with a code (docs/log-codes.md), once per state: GV01 (ground vehicle data or not),
        # TU01 (turret block or not) and since when you are in a turret.
        self._gv01: tuple[str, str] | None = None
        self._tu01: str | None = None
        self._turret_since: float | None = None
        self._game_state = ""                 # GS01: the last game state logged (menu, loading, in_game)
        self._in_game = False                 # GS02: a frame in the game since you last went out of it
        self.left_game: tuple[int, str] = (0, "")   # GS02: how often you went out of the game, and why (plugin checks)
        self.out_reason = ""                  # why you are out of the game now ('' in it); plugins read it (checks)
        self._bare_logged: set[str] = set()
        self.last: dict[str, Any] = {}

    # ------------------------------------------------------------------ input
    def on_action(self, name: str) -> dict:
        """A Razer or panel action was sent (for what the telemetry does not show). Returns values to show now."""
        if name == "helmet":
            self._helmet = 0 if self._helmet else 1
            return {"sc_helmet": self._helmet}
        if name == "flashlight":
            self._flashlight = 0 if self._flashlight else 1
            return {"sc_flashlight": self._flashlight}
        if name in PIP_ACTIONS:
            return self.pips.values(self._power_on) if self.pips.press(name, self._power_on) else {}
        return {}

    def _powered(self, mapped: dict, aboard: bool, master: str) -> dict[str, bool | None]:
        """Which systems have power (telemetry); the quantum drive in NAV, tools outside NAV: in SCM they take
        their share in every work mode, guns too (seen on the game's power screen, 25-12-2026)."""
        if not aboard:
            return {}
        main = bool(mapped.get("sc_pwr_main"))
        on: dict[str, bool | None] = {name: main and bool(mapped.get(field)) for name, field in (
            ("weapons", "sc_pwr_weapons"), ("engines", "sc_pwr_engines"), ("shields", "sc_pwr_shields"),
            ("coolers", "sc_pwr_coolers"), ("radar", "sc_pwr_sensors"), ("life", "sc_pwr_life"))}
        on["quantum"] = main and master == "NAV"
        on["tools"] = main and master != "NAV"
        return on

    def helmet_from_log(self, on: bool) -> dict:
        """Game.log saw the helmet go on or come off (bridge/loadout.py): that is what counts from now on."""
        self._helmet = 1 if on else 0
        return {"sc_helmet": self._helmet}

    def _helmet_state(self, frame: dict, mapped: dict) -> int:
        """Helmet on or off. Where there is no air, the oxygen gives it away: with a helmet the suit
        supplies oxygen (> 0), without a helmet it is missing (0) and your health drops. Inside, the oxygen
        is always full; there the last press of the HELMET key counts."""
        actor = get_path(frame, "actor")
        if isinstance(actor, dict) and actor and not mapped.get("sc_breathable"):
            try:
                self._helmet = 1 if float(mapped.get("sc_o2") or 0) > 0 else 0
            except (TypeError, ValueError):
                pass
        return self._helmet

    def _level(self, name: str, mapped: dict, danger: float, warn: float = 0.0) -> int:
        """0 = nothing (or below warn), 1 = from warn (0: anything above zero), 2 = from danger.
        A new peak goes to the log, so the thresholds can be set to real values."""
        try:
            value = float(mapped.get(name) or 0)
        except (TypeError, ValueError):
            return 0
        if value > self._peak.get(name, 0.0) * 1.2 and value > 0:
            self._peak[name] = value
            log.info("%s: new peak %g", name, value)
        if value <= 0 or value < warn:
            return 0
        return 2 if value >= danger else 1

    def set_input(self, name: str, value: Any) -> Any:
        """A value Companion keeps (sc_op_mode, faders, modules). Returns the value as the bridge uses it."""
        if name == "sc_op_mode" and str(value).strip().lower() in LEGACY_OP_MODES:
            value = LEGACY_OP_MODES[str(value).strip().lower()]
        self.inputs[name] = value
        return value

    def stick_toggle(self, op: str) -> str | None:
        """A mode button on a stick was pressed. The game got the press itself and switches: on, or on
        a second press back to the default mode (GUNS). The bridge follows that here.

        Returns the new sc_op_mode, or None if the press does nothing: on foot, in a turret,
        a master mode in which that mode does not exist, or when the game reports the mode itself (5.0)."""
        if self.fm.available("sc_op_mode_game"):
            return None
        last = self.last
        if last.get("sc_on_foot") or last.get("sc_in_turret"):
            return None
        if last.get("sc_master_mode") not in STICK_MODES.get(op, ()):
            return None
        cur = str(self.inputs.get("sc_op_mode") or "none")
        new = "none" if cur == op else op
        self.inputs["sc_op_mode"] = new
        return new

    def set_link(self, up: bool, now: float) -> None:
        if up and not self.link_up:
            self.connected_at = None  # the first frame sets the time
            self._game_ms, self._gaps, self._contract, self._last_seq = None, 0, None, None
        self.link_up = up

    # ------------------------------------------------------------------ frames
    def repeated(self, frame: dict) -> bool:
        """The same frame again: 5.0 sends about one frame in ten twice, identical, with the same
        header.sequence (PTU 18-12-2026). The bridge then skips it."""
        seq = get_path(frame, "header.sequence")
        if seq is MISSING or seq is None or str(seq) == "":
            return False
        if str(seq) == self._last_seq:
            return True
        self._last_seq = str(seq)
        return False

    def _keep_contract(self, frame: dict) -> None:
        """5.0 sends a tracked contract's details only when they change (with a new revision); the frames in
        between carry the revision alone (PTU 18-12-2026). So the last details stay until the game stops
        sending tracked_contract (nothing tracked); they go into the frame, for the mapper and the plugins."""
        tc = get_path(frame, "actor.state.tracked_contract")
        if not isinstance(tc, dict):
            self._contract = None
        elif isinstance(tc.get("details"), dict):
            self._contract = tc["details"]
        elif self._contract is not None:
            tc["details"] = self._contract

    def process(self, frame: dict, now: float) -> Update:
        self.frames += 1
        self.last_frame_at = now
        if self.connected_at is None:
            self.connected_at = now
        up = Update()
        self._keep_contract(frame)
        mapped = self.fm.map(frame)
        v: dict[str, Any] = {k: val for k, val in mapped.items() if k not in INTERNAL}
        self._log_game_state(str(v.get("sc_game_state") or ""))
        out_of_game = self._follow_game(now)
        v.setdefault("sc_has_shields", 0)  # LIVE: no shield data in the schema
        v.setdefault("sc_has_hull", 0)
        # The heading is a planet's (north is the planet's north): in space, with no ground in radar range
        # and no air, the game keeps sending the last one or one without meaning (seen in December 2026: 45
        # for minutes on end), so there it is left empty. sc_heading_on says which.
        if "sc_heading" in v:
            near = mapped.get("sc_radar_alt", "") not in ("", None) or float(mapped.get("sc_atmo", 0) or 0) > 0
            v["sc_heading_on"] = int(near)
            if not near:
                v["sc_heading"] = v["sc_heading_dir"] = ""

        vstate = get_path(frame, "vehicle.state")
        in_vehicle = isinstance(vstate, dict) and bool(vstate)
        ship_name = mapped.get("sc_ship_name", "") if in_vehicle else ""
        seated = int(mapped.get("sc_seated", 0))

        # Wheeled ground vehicles: Star Citizen sends no vehicle block for them, only the seat (4.x, and 5.0 build
        # 13486822: MTC, MDC, ROC) (GRIN_ROC_DS_Turret_Mining_..., GRIN_MDC_SCItem_SeatDashboard_Pilot_...). The list
        # in ships.yaml says which seats belong to a ground vehicle. Gravlev bikes (Dragonfly) do send their data
        # (4.x; 5.0 not tried yet).
        seat = str(mapped.get("sc_seat_name") or "")
        # Out of the game a frame can still carry the seat or the turret block (the first menu frame, 24-12-2026
        # 20:12): it counts for no seat, turret or ground vehicle line.
        bare = seat if seated and not in_vehicle and not out_of_game else ""
        if bare != self._bare_seat[0]:
            self._bare_seat = (bare, now)
        no_data = bool(bare) and now - self._bare_seat[1] >= NO_DATA_AFTER_S
        seat_class = ""
        if bare and self.ships.ground_type(seat):
            seat_class = self.ships.vehicle_from_seat(seat)
            v["sc_ship"] = seat_class
            v["sc_vehicle_type"] = self.ships.ground_type(seat)
            if no_data:
                ship_name = seat_class          # not just boarding: a vehicle the game sends nothing for
        elif in_vehicle and not v.get("sc_vehicle_type"):
            kind = self.ships.ground_type(str(v.get("sc_ship") or "")) or self.ships.ground_type(seat)
            if kind:
                v["sc_vehicle_type"] = kind
        elif no_data and now - self._bare_seat[1] >= UNKNOWN_SEAT_S:
            self._note_unknown_seat(seat)
        v["sc_no_vehicle_data"] = int(no_data)
        aboard = in_vehicle or bool(seat_class)    # in a vehicle, with or without its data
        ann = get_path(frame, "vehicle.state.annunciators")
        ann = ann if isinstance(ann, dict) else {}

        # Boarding / another ship: counters and start values again.
        events = get_path(frame, "events.events")
        kinds = [EVENTS.get(str(e.get("type")), "") for e in events if isinstance(e, dict)] if isinstance(events, list) else []
        kinds = [k for k in kinds if k]
        enter_event = "enter_seat" in kinds
        if kinds:
            self._last_event = kinds[-1]
            up.once["sc_last_event"] = kinds[-1]           # also when the same event comes again
            if "leave_seat" in kinds and not seated:
                self._seated_since = None
        v["sc_last_event"] = self._last_event
        # header.sequence counts the game's frames, and the stream sends about 20 a second, so numbers it
        # skips are normal (PTU 18-12-2026: gaps of 1 to 3). A pause shows in the game time instead.
        game_ms = get_path(frame, "header.game_time_unix_ms")
        if isinstance(game_ms, (int, str)) and str(game_ms).isdigit():
            game_ms = int(game_ms)
            if self._game_ms is not None and game_ms - self._game_ms > GAP_MS:
                self._gaps += 1
            self._game_ms = game_ms
        v["sc_stream_gaps"] = self._gaps
        ship_changed = ship_name != self._prev_ship
        if (seated and not self._prev_seated) or (ship_changed and ship_name) or enter_event:
            self._seated_since = now
        if ship_changed:
            self._cm_max = {"decoy": 0, "noise": 0}
            self.fm.reset_seen()
            if ship_name:
                log.info("Ship: %s (vehicle type: %s%s)", v.get("sc_ship") or ship_name,
                         v.get("sc_vehicle_type") or "not sent",
                         "; from the seat name, the game sends no vehicle data" if seat_class else "")
        if seated and not self._prev_seated:
            self._cm_max = {"decoy": 0, "noise": 0}

        # Power-up: no alarm in the first seconds after boarding, until the shields are normal (or off).
        quiet = bool(
            seated and in_vehicle and self._seated_since is not None
            and now - self._seated_since < float(self.t["boot_quiet_s"])
            and annunciator_level(ann.get("shld", MISSING)) > 0
        )
        v["sc_booting"] = int(quiet)

        # Master mode.
        master = ""
        if in_vehicle:
            game_mode = mapped.get("sc_master_mode_game", "") if self.fm.available("sc_master_mode_game") else ""
            if game_mode:
                master = game_mode
            else:
                qdrv = ann.get("qdrv", "ANNUNCIATOR_STATE_UNSPECIFIED")
                shields_powered = bool(get_path(frame, "vehicle.state.power.shield_generators") not in (MISSING, False, None))
                nav = qdrv not in ("ANNUNCIATOR_STATE_UNSPECIFIED", "ANNUNCIATOR_STATE_OFF") and not shields_powered
                master = "NAV" if nav else "SCM"
        v["sc_master_mode"] = master

        # Debounce lamps: a lamp only counts once it has been on for lamp_debounce_s. When the
        # shields and engines spin up they flash 0.1-0.4 s as faulted otherwise (recording 4).
        levels = {key: self._debounce(key, annunciator_level(ann.get(key, MISSING)), now)
                  for key, _ in CAUTION_LAMPS}
        # System lamps: quiet during power-up; wpn MINOR in NAV = weapons off, not a fault.
        for key, name in SYS_LAMPS.items():
            if name in v:
                v[name] = 0 if quiet else levels[key]
        if master == "NAV" and v.get("sc_sys_weapons") == 1:
            v["sc_sys_weapons"] = 0
        wpn_raw = str(ann.get("wpn", ""))
        wpn_low = master in ("SCM", "STEALTH") and "_MINOR_" in wpn_raw and not quiet
        v["sc_weapons_low"] = int(self._debounce("weapons_low", int(wpn_low), now) > 0)
        v["sc_missile_warn"] = int(annunciator_level(ann.get("misl", MISSING)) > 0)

        # Turret.
        v["sc_in_turret"] = int(bool(mapped.get("sc_in_turret_block")) or mapped.get("sc_role") == "gunner")
        if not out_of_game:
            self._log_turret(bool(v["sc_in_turret"]), bool(mapped.get("sc_in_turret_block")), now)

        # Hits.
        if ship_changed:
            self.hits.reset()
        hit = self.hits.update(HitInput(
            now=now,
            in_vehicle=in_vehicle,
            ship=ship_name,
            quiet=quiet,
            since_connect=now - self.connected_at,
            hit_lamp=annunciator_level(ann.get("hit", MISSING)),
            has_shields=bool(mapped.get("sc_has_shields", 0)),
            shield_pct=float(mapped.get("sc_shield_pct", 0) or 0),
            pwr_shields=bool(mapped.get("sc_pwr_shields", 0)),
            has_hull=bool(mapped.get("sc_has_hull", 0)),
            hull_pct=float(mapped.get("sc_hull_pct", 0) or 0),
        ))
        if len(self.hits.events) and self.hits.events[-1][0] == now:
            log.info("Hit (%s)", self.hits.events[-1][1])
        v.update(hit)

        # Quantum.
        speed_raw = get_path(frame, "vehicle.state.flight.instruments.speed")
        speed = float(speed_raw) if speed_raw is not MISSING else 0.0
        g_present = get_path(frame, "vehicle.state.flight.instruments.g_meter") is not MISSING
        live_travel = self.travel.update(now, master == "NAV", g_present, speed)
        spooled = bool(mapped.get("sc_spooled")) if self.fm.available("sc_spooled") and in_vehicle else None
        phase = self.qt.update(
            now, master, int(mapped.get("sc_qdrv_lamp", 0)), speed=speed, live_travel=live_travel,
            spooled=spooled, qt_state=str(mapped.get("sc_qt_state", "")),
        )
        v["sc_qt_phase"] = phase
        v["sc_qt_travel"] = int(phase == 4)

        # Countermeasures: highest count since boarding, and "almost out".
        frac = float(self.t["cm_low_fraction"])
        for kind in ("decoy", "noise"):
            amount = int(mapped.get(f"sc_cm_{kind}", 0) or 0)
            self._cm_max[kind] = max(self._cm_max[kind], amount)
            v[f"sc_cm_{kind}_max"] = self._cm_max[kind]
            v[f"sc_cm_{kind}_low"] = int(0 < amount < self._cm_max[kind] * frac)

        # Speed limiter: against the limit.
        v["sc_at_limit"] = self._at_limit(now, speed, in_vehicle, mapped, phase)
        gear = mapped.get("sc_gear", "")
        v["sc_gear_warn"] = int(gear == 1 and speed > float(self.t["landing_speed"]) and not mapped.get("sc_landed"))

        # Modes: the game (5.0) or the mode selector, back to 'none' on a master mode change.
        game_op = mapped.get("sc_op_mode_game") if self.fm.available("sc_op_mode_game") else None
        if game_op is not None and in_vehicle:
            if game_op != self._prev_game_op:
                up.once["sc_op_mode"] = game_op
                self.inputs["sc_op_mode"] = game_op
            self._prev_game_op = game_op
        else:
            self._prev_game_op = None               # aboard again: take the game's mode, also when it is the same one
            op = str(self.inputs.get("sc_op_mode") or "none")
            leave = self._prev_seated and not seated
            mode_switch = self._prev_master and master and master != self._prev_master
            if op not in ("", "none") and (leave or mode_switch):
                up.once["sc_op_mode"] = "none"
                self.inputs["sc_op_mode"] = "none"

        # Weapon names (the state per weapon is sc_wpnN from the mapper).
        v.update(weapon_variables(get_path(frame, "weapons.weapons") if aboard else None, self._item_names()))

        # Ship profile.
        v.update(self.ships.variables(str(v.get("sc_ship") or ""), aboard, str(self.inputs.get("sc_op_mode", ""))))

        # Power pips: where the game starts them and what the bridge moved (the telemetry does not say).
        self.pips.board(str(v.get("sc_ship") or "") if aboard else "")
        self._power_on = self._powered(mapped, aboard, master)
        v.update(self.pips.values(self._power_on))

        # Caution.
        self._caution = self._caution_list(ann, levels, quiet)
        active = {c[1] for c in self._caution}
        if active - self._prev_caution:
            up.once["sc_caution_ack"] = 0
        self._prev_caution = active

        v["sc_helmet"] = self._helmet_state(frame, mapped)
        v["sc_flashlight"] = self._flashlight
        v["sc_rad_level"] = self._level("sc_radiation", mapped, float(self.t["rad_danger"]))
        v["sc_drugs_level"] = self._level("sc_drugs", mapped, float(self.t["drugs_danger"]),
                                          warn=float(self.t["drugs_warn"]))

        # Ground vehicles: their own page and panel view.
        v["sc_ground"] = 1 if aboard and str(v.get("sc_vehicle_type") or "") in GROUND_TYPES else 0
        if not out_of_game:
            self._log_ground(v, seated, in_vehicle, no_data)
        try:
            v["sc_speed_kmh"] = round(abs(float(v.get("sc_speed"))) * 3.6)
        except (TypeError, ValueError):
            v["sc_speed_kmh"] = ""

        # Page (out of the game it stays where _follow_game put it: on foot).
        page = None if out_of_game else self._choose_page(v, aboard, master)
        if page is not None:
            self._page = page

        self._prev_seated = seated
        self._prev_ship = ship_name
        self._prev_master = master
        self.last = v
        up.values = v
        return up.merge(self.tick(now))

    def _item_names(self) -> dict[str, str]:
        if self._items is None:
            try:
                self._items = self._items_fn() if self._items_fn else {}
            except Exception as err:  # a broken global.ini must not stop the bridge
                log.warning("Item names not readable: %s", err)
                self._items = {}
        return self._items

    # ------------------------------------------------------------------ time
    def tick(self, now: float) -> Update:
        """Time-dependent values: connection, hit pulse, cycling caution text."""
        self._follow_game(now)
        v: dict[str, Any] = {}
        connected = self.link_up and self.last_frame_at is not None and now - self.last_frame_at <= self.no_data_s
        v["sc_connected"] = int(connected)
        v.update(self.hits.state(now))
        if self._caution:
            top = self._caution[0][0]
            rot = float(self.t["caution_rotate_s"]) or 1.0
            idx = int(now / rot) % len(self._caution)
            v["sc_caution_text"] = self._caution[idx][2]
            v["sc_caution_count"] = len(self._caution)
            v["sc_caution_level"] = top
            v["sc_caution_flashing"] = int(any(c[3] for c in self._caution if c[0] == top))
        else:
            v.update({"sc_caution_text": "OK", "sc_caution_count": 0, "sc_caution_level": 0, "sc_caution_flashing": 0})
        if self._page is not None:
            v["sc_page"] = self._page
        for side in ("left", "right"):   # the bridge puts the calibrated position in inputs (main.py: FaderCalibration)
            try:
                v[f"sc_strip_{side}"] = int(round(float(self.inputs.get(f"sc_fader_{side}") or 0)))
            except (TypeError, ValueError):
                v[f"sc_strip_{side}"] = 0
        return Update(values=v)

    # ------------------------------------------------------------------ helpers
    def _log_game_state(self, state: str) -> None:
        """GS01 (docs/log-codes.md): every change of game.state (5.0): the menu, the loading screen or in the
        game. Nothing when the game does not send it (4.x)."""
        if state and state != self._game_state:
            self._game_state = state
            log.info("GS01 OK - game state: %s", state.replace("_", " "))

    def _out_reason(self, now: float) -> str:
        """Why you are out of the game now ('' while you are in it): no frame for no_data_s (the game closed or
        stopped sending), or the game's menu or loading screen (game.state, 5.0)."""
        if self.last_frame_at is not None and now - self.last_frame_at > self.no_data_s:
            return "the telemetry stopped"
        if self._game_state in ("menu", "loading"):
            return self._game_state
        return ""

    def _follow_game(self, now: float) -> str:
        """GS02 (docs/log-codes.md): on the step from in the game to out of it, once, what was open ends (the
        GV01 and TU01 lines start again at the next boarding) and the Razer's page goes to on foot. Without it a
        game closed in a seat left the Razer on its page and the checks' ride open until the next start
        (24-12-2026: 14 minutes). Returns why you are out of the game, '' while you are in it."""
        reason = self.out_reason = self._out_reason(now)
        if not reason:
            if self.last_frame_at is not None:
                self._in_game = True
            return ""
        if self._in_game:
            self._in_game = False
            ended = ([f"ground vehicle {self._gv01[1]} ended"] if self._gv01 is not None else []) + \
                (["turret ended"] if self._turret_since is not None else [])
            self._gv01 = self._tu01 = self._turret_since = None
            self._bare_seat = ("", now)
            self._page = self.pages["on_foot"]
            self.left_game = (self.left_game[0] + 1, reason)
            log.info("GS02 OK - out of the game (%s): %sRazer page on foot", reason, "".join(e + "; " for e in ended))
        return reason

    def _log_ground(self, v: dict, seated: int, in_vehicle: bool, no_data: bool) -> None:
        """GV01 (docs/log-codes.md): in a ground vehicle, whether the game sends its data (4.x and 5.0 build
        13486822 send none for wheeled ones: MTC, MDC, ROC, 24-12-2026). OK when the vehicle block comes; FAIL
        once you sat 3 s with only the seat name. Once per vehicle and state; again after you leave the seat."""
        if not seated:
            self._gv01 = None
            return
        if not v.get("sc_ground"):
            return
        ship = str(v.get("sc_ship") or "?")
        state = "ok" if in_vehicle else "fail" if no_data else ""
        if not state or self._gv01 == (state, ship):
            return
        self._gv01 = (state, ship)
        if state == "ok":
            log.info("GV01 OK - ground vehicle %s: vehicle data received (vehicle type: %s)", ship,
                     v.get("sc_vehicle_type") or "not sent")
        else:
            log.warning("GV01 FAIL - ground vehicle %s: no vehicle data from the game (seat name only)", ship)

    def _log_turret(self, in_turret: bool, block: bool, now: float) -> None:
        """TU01 (docs/log-codes.md): in a turret, whether the game sends its turret block. OK when it comes;
        FAIL after 3 s with only the gunner role. Once per state; again after you leave the turret."""
        if not in_turret:
            self._tu01 = self._turret_since = None
            return
        if self._turret_since is None:
            self._turret_since = now
        state = "ok" if block else "fail" if now - self._turret_since >= NO_DATA_AFTER_S else ""
        if not state or state == self._tu01:
            return
        self._tu01 = state
        if state == "ok":
            log.info("TU01 OK - turret: turret block received")
        else:
            log.warning("TU01 FAIL - turret: no turret block from the game (gunner role only)")

    def _note_unknown_seat(self, seat: str) -> None:
        """SE01 (docs/log-codes.md): seated for a while (UNKNOWN_SEAT_S) without vehicle data in a seat that is
        not in the list: a ground vehicle the list does not know yet (boarding a ship also gives a second or
        so without data: not that). Once per vehicle while the bridge runs."""
        name = self.ships.vehicle_from_seat(seat)
        if name and name not in self._bare_logged:
            self._bare_logged.add(name)
            log.warning("SE01 FAIL - seated in %s: no vehicle data from the game, not a known ground vehicle "
                        "(if it is one, add %s* to ground_vehicles in ships.yaml)", name, name)

    def _debounce(self, key: str, level: int, now: float) -> int:
        if level <= 0:
            self._on_since.pop(key, None)
            return 0
        since = self._on_since.setdefault(key, now)
        return level if now - since >= float(self.t["lamp_debounce_s"]) else 0

    def _caution_list(self, ann: dict, levels: dict, quiet: bool) -> list[tuple[int, str, str, bool]]:
        if quiet:
            return []
        out = []
        for order, (key, label) in enumerate(CAUTION_LAMPS):
            raw = str(ann.get(key, ""))
            level = levels.get(key, 0)
            if key == "wpn" and level == 1:
                continue  # empty/reloading or NAV: already on the WEAPONS key
            if level:
                out.append((level, key, label, "FLASHING" in raw, order))
        out.sort(key=lambda c: (-c[0], c[4]))
        return [c[:4] for c in out]

    def _at_limit(self, now: float, speed: float, in_vehicle: bool, mapped: dict, phase: int) -> int:
        active = (
            in_vehicle and mapped.get("sc_speed_limiter") and not mapped.get("sc_landed")
            and phase != 4 and speed > 1.0
        )
        fader = self.inputs.get("sc_fader_left", 0)
        try:
            fader = float(fader)
        except (TypeError, ValueError):
            fader = 0.0
        if not active or fader >= 256 - float(self.t["fader_max_margin"]):
            self._speeds.clear()
            return 0
        self._speeds.append((now, speed))
        window = float(self.t["at_limit_s"])
        while self._speeds and self._speeds[0][0] < now - window - 0.5:
            self._speeds.popleft()
        recent = [s for t, s in self._speeds if t >= now - window]
        if not self._speeds or self._speeds[0][0] > now - window * 0.9 or len(recent) < 3:
            return 0
        return int(max(recent) - min(recent) <= float(self.t["at_limit_tolerance"]))

    def _choose_page(self, v: dict, in_vehicle: bool, master: str) -> int | None:
        p = self.pages
        if v.get("sc_on_foot"):
            return p["on_foot"]
        if not in_vehicle:
            return None
        if v.get("sc_ground") and "mining" in str(v.get("sc_seat_name") or "").lower():
            return p["mining"]          # the mining seat of a ROC-DS (the game calls it a turret, you a gunner)
        if v.get("sc_in_turret"):
            return p["turret"]
        op = str(self.inputs.get("sc_op_mode") or "none")
        if op in OP_MODE_PAGES:
            return p[OP_MODE_PAGES[op]]
        if v.get("sc_ground"):
            return p.get("ground", p["scm"])
        if master == "NAV":
            return p["nav"]
        if master in ("SCM", "STEALTH"):
            return p["scm"]
        return None

    # ------------------------------------------------------------------ overview
    def variable_names(self) -> list[str]:
        """All variables the bridge can set (for --list-variables and tests), with those of the plugins that
        are on (plugin_variables: bridge/main.py build_engine gives them)."""
        names = {k for k in self.fm.map({}) if k not in INTERNAL}
        return sorted(names | set(ENGINE_VARIABLES) | set(BRIDGE_VARIABLES) | set(self.plugin_variables))
