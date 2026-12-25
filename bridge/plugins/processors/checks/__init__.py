"""Plugin "checks": test checks for a test set-up (off by default).

While you test something in the game, it writes what happened to the log with a code (docs/log-codes.md) and
shows a short message on the panel, so that what you saw and what the log says can be compared afterwards.

- Game state: GS01 (written by the core for everyone on every change: menu, loading, in the game), here as a
  message at the same moment. GS02 (the core): out of the game, by the menu, the loading screen or no frame
  for 3 s; then an open ride or turret ends at once (GV03, TU03 with the reason) and a message says so.
- Ground vehicle: on boarding, whether the game sends its data (as GV01 in the engine, here as a message);
  GV02 the first time a speed above 0 comes (or FAIL when you leave without one); GV03 when you leave: which
  parts of its data came at least once during the ride.
- Another seat without vehicle data, not on the list of ground vehicles: SE01 (written by the core for
  everyone, after 20 s, once per vehicle), here as a message at the same moment.
- Turret: on boarding, whether the game sends its turret block (as TU01 in the engine, here as a message);
  TU02 when light amplification goes on or off; TU03 when you leave: whether it was seen on.
- Power pips: PW01 (a pip key: what it did to the estimate) and PW02 (you board a ship: where its pips start),
  both written by the core for everyone, here as a message at the same moment.
- The loaner list on the fleet page (plugin fleet) adds LN02 and says more in its message while this is on.

The telemetry leaves out a value that is false or 0 (protobuf's MessageToDict without default values): a
speed of 0 and light amplification off look the same as nothing sent. So it watches the whole ride for a
speed, and light amplification only shows when it is on.

Never in a line or a message: your handle, the ship's own name (vehicle.state.name), an address or a code.
Off: nothing runs, nothing is written, the panel shows nothing of it.
"""
from __future__ import annotations

import logging
import threading
import time

from ... import Plugin
from ....engine import UNKNOWN_SEAT_S
from ....i18n import msg
from ....mapper import MISSING, get_path

log = logging.getLogger("bridge.checks")

NO_DATA_AFTER_S = 3.0          # as the engine: seated this long without the data before it counts as missing
# The parts of a ground vehicle's data, and where they are in a frame (fields.yaml); lights only show when on.
PARTS = (("speed", "vehicle.state.flight.instruments.speed"),
         ("heading", "vehicle.state.flight.instruments.heading"),
         ("power", "vehicle.state.power"),
         ("fuel", "vehicle.state.flight.instruments.hydrogen_fuel"),
         ("doors", "vehicle.state.doors"),
         ("lights", "vehicle.state.lights_enabled"))

# PW01, PW02: the English per kind of note (Pips.notes in bridge/shippower.py); translated as chk.pw_<kind>.
PIP_TEXTS = {
    "moved": "Pips {pip}: {before} -> {after}, in use {used}/{total} (estimate)",
    "reset": "Pips RESET: at the base, in use {used}/{total} (estimate)",
    "most": "Pips {pip}: already at its most (estimate)",
    "least": "Pips {pip}: already at its least (estimate)",
    "full": "Pips {pip}: no segment free, in use {used}/{total} (estimate)",
    "no_system": "Pips {pip}: this ship does not have it",
    "no_ship": "Pips {pip}: no ship with known power",
    "left": "{name}: {total} segments, the pips as you left this ship (estimate)",
    "new": "{name}: {total} segments, the pips at the base: a ship not known yet (estimate)",
    "base": "{name}: {total} segments, the pips at the base (estimate)"}


def _present(frame: dict, path: str) -> bool:
    """In this frame: a value, or a block with something in it."""
    value = get_path(frame, path)
    if isinstance(value, dict):
        return bool(value)
    return value is not MISSING and value is not None


class Checks(Plugin):
    name = "checks"
    title = "Test checks"
    about = ("For a test set-up: while you test, writes what happened to the log with a code and shows a short "
             "message on the panel (ground vehicles, turrets, the loaner list).")
    default = False

    def __init__(self, host) -> None:
        super().__init__(host)
        self.ride: dict | None = None        # in a ground vehicle: its class, what came, since when
        self.turret: dict | None = None      # in a turret: since when, the block, light amplification
        self.bare: tuple[str, float] = ("", 0.0)  # a seat without vehicle data, since when (as the engine)
        self.seats_told: set[str] = set()     # SE01 once per vehicle while the bridge runs, as the engine
        self.game_state = ""                  # GS01: the last game state told (menu, loading, in_game)
        self.left_seen = 0                    # GS02: the engine's count of times out of the game, as handled here
        self.pips_seen = 0                    # PW01, PW02: the last note of the engine's pips told here
        self.lock = threading.Lock()          # frame() runs with the bridge's lock, tick() without it

    # ------------------------------------------------------------------ every frame (after the engine), and the clock
    def tick(self, now: float) -> None:
        with self.lock:                       # no frames when the game is closed: the clock notices it
            self._left_game()
            self._pips()

    def frame(self, frame: dict, now: float) -> None:
        with self.lock:
            self._left_game()
            self._frame(frame, now)
            self._pips()

    def _left_game(self) -> None:
        """GS02's message, and what was open ends with the reason (the engine says when: Engine.left_game)."""
        count, why = getattr(self.host.engine, "left_game", (0, ""))
        if count == self.left_seen:
            return
        self.left_seen = count
        if self.ride is not None:
            self._left_ground(self.ride, why)
            self.ride = None
        if self.turret is not None:
            self._left_turret(why)
        self.bare = ("", 0.0)
        key = {"menu": "chk.gs_out_menu", "loading": "chk.gs_out_loading"}.get(why, "chk.gs_out_stopped")
        self._say("GS02", True, msg(key), f"Out of the game ({why}): the Razer goes to On foot")

    def _frame(self, frame: dict, now: float) -> None:
        last = self.host.engine.last
        self._game_state(str(last.get("sc_game_state") or ""))
        if getattr(self.host.engine, "out_reason", ""):
            return     # out of the game a frame can still carry the seat or turret (the first menu frame, 20:12)
        seated = bool(last.get("sc_seated"))
        self._ground(frame, now, seated and last.get("sc_ground") == 1, last)
        self._unknown_seat(frame, now, seated)
        self._turret(frame, now, last.get("sc_in_turret") == 1)

    def _pips(self) -> None:
        """PW01's and PW02's messages: what the core's estimate just wrote to the log (bridge/shippower.py)."""
        for note in getattr(getattr(self.host.engine, "pips", None), "notes", ()):
            if note["n"] <= self.pips_seen:
                continue
            self.pips_seen = note["n"]
            values = {k: v for k, v in note.items() if k not in ("n", "code", "ok", "what")}
            text = PIP_TEXTS[note["what"]].format(**values)
            self._say(note["code"], note["ok"], msg(f"chk.pw_{note['what']}", **values), text)

    def _game_state(self, state: str) -> None:
        """GS01's message: the game state changed (the same moment as the engine's line)."""
        if not state or state == self.game_state:
            return
        self.game_state = state
        if state == "menu":
            self._say("GS01", True, msg("chk.gs_menu"), "Game state: menu")
        elif state == "loading":
            self._say("GS01", True, msg("chk.gs_loading"), "Game state: loading")
        else:
            self._say("GS01", True, msg("chk.gs_in_game"), "Game state: in the game")

    def _unknown_seat(self, frame: dict, now: float, seated: bool) -> None:
        """SE01's message: seated UNKNOWN_SEAT_S without vehicle data in a seat that is not on the list of
        ground vehicles; the same moment and the same once per vehicle as the engine's line."""
        seat = get_path(frame, "actor.state.seat_name")
        seat = seat if isinstance(seat, str) else ""
        vstate = get_path(frame, "vehicle.state")
        bare = seat if seated and not (isinstance(vstate, dict) and vstate) else ""
        if bare != self.bare[0]:
            self.bare = (bare, now)
        ships = self.host.engine.ships
        if not bare or ships.ground_type(bare) or now - self.bare[1] < UNKNOWN_SEAT_S:
            return
        name = ships.vehicle_from_seat(bare)
        if name and name not in self.seats_told:
            self.seats_told.add(name)
            self._say("SE01", False, msg("chk.se_no_data", name=name),
                      f"Seat {name}: no vehicle data from the game (not a known ground vehicle)")

    def _ground(self, frame: dict, now: float, aboard: bool, last: dict) -> None:
        ride = self.ride
        if ride is not None and (not aboard or str(last.get("sc_ship") or "?") != ride["ship"]):
            self._left_ground(ride)
            self.ride = ride = None
        if not aboard:
            return
        if ride is None:
            ride = self.ride = {"ship": str(last.get("sc_ship") or "?"), "since": now, "told": "",
                                "seen": set(), "speed": False}
        vstate = get_path(frame, "vehicle.state")
        has_data = isinstance(vstate, dict) and bool(vstate)
        told = "ok" if has_data else "fail" if last.get("sc_no_vehicle_data") == 1 else ""
        if told and told != ride["told"]:
            ride["told"] = told
            if told == "ok":
                self._say("GV01", True, msg("chk.gv_data", name=ride["ship"]),
                          f"Ground vehicle {ride['ship']}: the game sends its data")
            else:
                self._say("GV01", False, msg("chk.gv_no_data", name=ride["ship"]),
                          f"Ground vehicle {ride['ship']}: the game sends no vehicle data")
        for part, path in PARTS:
            if _present(frame, path):
                ride["seen"].add(part)
        speed = get_path(frame, "vehicle.state.flight.instruments.speed")
        if not ride["speed"] and isinstance(speed, (int, float)) and abs(speed) > 0:
            ride["speed"] = True
            kmh = round(abs(float(speed)) * 3.6)
            log.info("GV02 OK - ground vehicle %s: speed received (%d km/h)", ride["ship"], kmh)
            self._say("GV02", True, msg("chk.gv_speed", name=ride["ship"], kmh=kmh),
                      f"Ground vehicle {ride['ship']}: speed received ({kmh} km/h)")

    def _left_ground(self, ride: dict, why: str = "") -> None:
        if not ride["speed"]:
            log.warning("GV02 FAIL - ground vehicle %s: no speed received while seated", ride["ship"])
            self._say("GV02", False, msg("chk.gv_no_speed", name=ride["ship"]),
                      f"Ground vehicle {ride['ship']}: no speed received while seated")
        seen = [p for p, _ in PARTS if p in ride["seen"]]
        missing = [p for p, _ in PARTS if p not in ride["seen"]]
        text = (f"left the ground vehicle {ride['ship']}{f' ({why})' if why else ''}: seen {', '.join(seen) or 'nothing'}"
                + (f"; not seen {', '.join(missing)}" if missing else ""))
        log.info("GV03 OK - %s", text)
        self._say("GV03", True, msg("chk.gv_left", name=ride["ship"]) if missing
                  else msg("chk.gv_left_all", name=ride["ship"]), text[0].upper() + text[1:], seen=seen, missing=missing)

    def _turret(self, frame: dict, now: float, inside: bool) -> None:
        tur = self.turret
        if tur is not None and not inside:
            self._left_turret()
            return
        if not inside:
            return
        if tur is None:
            tur = self.turret = {"since": now, "told": "", "amp": False, "amp_seen": False}
        block = isinstance(frame.get("turret"), dict)
        told = "ok" if block else "fail" if now - tur["since"] >= NO_DATA_AFTER_S else ""
        if told and told != tur["told"]:
            tur["told"] = told
            if told == "ok":
                self._say("TU01", True, msg("chk.tu_block"), "Turret: the game sends the turret block")
            else:
                self._say("TU01", False, msg("chk.tu_no_block"), "Turret: no turret block from the game (gunner role only)")
        amp = get_path(frame, "turret.light_amplification") is True
        if amp != tur["amp"]:
            tur["amp"] = amp
            tur["amp_seen"] = tur["amp_seen"] or amp
            if amp:
                log.info("TU02 OK - turret light amplification on (sent by the game)")
                self._say("TU02", True, msg("chk.tu_amp_on"), "Turret: light amplification on")
            else:
                log.info("TU02 OK - turret light amplification off")
                self._say("TU02", True, msg("chk.tu_amp_off"), "Turret: light amplification off")

    def _left_turret(self, why: str = "") -> None:
        seen = self.turret["amp_seen"]
        log.info("TU03 OK - left the turret%s; light amplification seen on: %s", f" ({why})" if why else "",
                 "yes" if seen else "no")
        if seen:
            self._say("TU03", True, msg("chk.tu_left_yes"), "Left the turret: light amplification was seen on")
        else:
            self._say("TU03", True, msg("chk.tu_left_no"), "Left the turret: light amplification was never seen on")
        self.turret = None

    # ------------------------------------------------------------------ the panel
    def _say(self, code: str, ok: bool, message: dict, text: str, **lists) -> None:
        """A short message on the panel (dash.js shows bridge_check like bridge_collision): the code, OK or
        FAIL, and what happened in your language (message; text is the English, for a panel without it)."""
        self.host.to_panel({"bridge_check": {"code": code, "ok": ok, "m": message, "text": text,
                                             **lists, "at": int(time.time() * 1000)}}, once=True)


PLUGIN = Checks
