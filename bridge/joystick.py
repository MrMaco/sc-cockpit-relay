"""Virtual joystick 'SC Bridge' (uinput): the Razer's touch strips as axes for the game.

Axis X  = speed limiter (left strip, always)
Axis Y  = mining laser power (right strip when sc_op_mode = mining)
Axis Z  = tractor range (right strip, salvage with the tractor module)
Axis RX = salvage beam spacing (right strip, salvage with the scraper module)

The joystick also has buttons, so SDL/Proton recognise it as a joystick; those buttons
can also be used as 'button' for actions in bindings/razer.yaml.
"""
from __future__ import annotations

import logging
import sys
import threading
from typing import Any

log = logging.getLogger("bridge.joystick")

AXES = ("x", "y", "z", "rx")
FADER_MAX = 256


def _codes():
    from evdev import ecodes as e

    axes = {"x": e.ABS_X, "y": e.ABS_Y, "z": e.ABS_Z, "rx": e.ABS_RX}
    buttons = list(range(e.BTN_TRIGGER, e.BTN_DEAD + 1))  # the 16 classic joystick buttons
    buttons += list(range(e.BTN_TRIGGER_HAPPY1, e.BTN_TRIGGER_HAPPY40 + 1))  # 40 extra
    return e, axes, buttons


class UInputJoystick:
    """Echte uinput-joystick via python-evdev."""

    def __init__(self, name: str, vendor: int, product: int, axis_max: int):
        from evdev import AbsInfo, UInput

        e, axes, buttons = _codes()
        self.e = e
        self.axis_codes = axes
        self.button_codes = buttons
        caps = {
            e.EV_KEY: buttons,
            e.EV_ABS: [(code, AbsInfo(value=0, min=0, max=axis_max, fuzz=0, flat=0, resolution=0))
                       for code in axes.values()],
        }
        self.ui = UInput(caps, name=name, vendor=vendor, product=product, version=1, bustype=e.BUS_USB)

    @property
    def button_count(self) -> int:
        return len(self.button_codes)

    def axis(self, axis: str, value: int) -> None:
        self.ui.write(self.e.EV_ABS, self.axis_codes[axis], value)
        self.ui.syn()

    def button(self, index: int, down: bool) -> None:
        self.ui.write(self.e.EV_KEY, self.button_codes[index - 1], 1 if down else 0)
        self.ui.syn()

    def close(self) -> None:
        self.ui.close()


class FakeJoystick:
    """For tests and --no-uinput: only remembers what would have been sent."""

    button_count = 56

    def __init__(self, *args, **kwargs):
        self.axes: dict[str, int] = {}
        self.buttons: dict[int, bool] = {}
        self.log: list[tuple] = []

    def axis(self, axis: str, value: int) -> None:
        self.axes[axis] = value
        self.log.append(("axis", axis, value))

    def button(self, index: int, down: bool) -> None:
        self.buttons[index] = down
        self.log.append(("button", index, down))

    def close(self) -> None:
        pass


def create(cfg: dict, enabled: bool = True):
    """Create the joystick. If uinput fails, a fake joystick with a clear message."""
    j = cfg["joystick"]
    if not enabled or not j.get("enabled", True):
        return FakeJoystick()
    if sys.platform == "win32":                          # pragma: no cover - Windows: a vJoy device
        return create_vjoy(j)
    try:
        dev = UInputJoystick(j["name"], int(j["vendor"]), int(j["product"]), int(j["axis_max"]))
        log.info("Virtual joystick '%s' created (%d buttons, axes X/Y/Z/RX)", j["name"], dev.button_count)
        return dev
    except ImportError:
        log.warning("python-evdev is missing (pip install evdev): no virtual joystick")
    except OSError as err:
        log.warning("Cannot open /dev/uinput (%s): no virtual joystick", err)
    except Exception as err:                             # evdev's UInputError: no /dev/uinput at all (module not loaded)
        if type(err).__name__ != "UInputError":
            raise
        log.warning("No /dev/uinput (%s): no virtual joystick", err)
    return FakeJoystick()


def create_vjoy(j: dict, dll=None):
    """Windows: device vjoy_device (1) of the vJoy driver; without vJoy the strips do nothing, keys still work."""
    from .windows import VJoyJoystick

    try:
        dev = VJoyJoystick(int(j.get("vjoy_device", 1)), int(j["axis_max"]), dll=dll)
        log.info("vJoy device %d as the virtual joystick (%d buttons, axes X/Y/Z/RX)", dev.id, dev.button_count)
        return dev
    except ImportError as err:
        log.warning("%s: the touch strips cannot move axes in the game. Install vJoy (see README).", err)
    except OSError as err:
        log.warning("vJoy: %s. The touch strips cannot move axes in the game.", err)
    return FakeJoystick()


class FaderCalibration:
    """The touch strips do not reach their extremes (0 and 256). The bridge remembers the highest and
    lowest position a strip ever reported and scales that to 0..256, so 'all the way up'
    really is full in the game. Fixed values in config.yaml (faders.left_max etc.) win."""

    NAMES = {"sc_fader_left": "left", "sc_fader_right": "right"}
    LOW_ENOUGH = 64      # only use a learned minimum once the strip has really been low
    HIGH_ENOUGH = 160    # same for the maximum

    def __init__(self, cfg: dict, path=None):
        f = cfg.get("faders") or {}
        self.learn = bool(f.get("learn", True))
        self.snap = float(f.get("snap", 3))
        self.fixed = {name: (f.get(f"{side}_min"), f.get(f"{side}_max")) for name, side in self.NAMES.items()}
        self.path = path
        self.seen: dict[str, list] = {name: [None, None] for name in self.NAMES}
        self._load()

    def _load(self) -> None:
        import json

        if not self.path:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for name, side in self.NAMES.items():
            lo, hi = (data.get(side) or {}).get("min"), (data.get(side) or {}).get("max")
            self.seen[name] = [lo, hi]

    def _save(self) -> None:
        import json

        if not self.path:
            return
        data = {side: {"min": self.seen[name][0], "max": self.seen[name][1]} for name, side in self.NAMES.items()}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, indent=1), encoding="utf-8")
        except OSError as err:
            log.warning("Cannot save the strip calibration (%s): %s", self.path, err)

    def range(self, name: str) -> tuple[float, float]:
        lo_fixed, hi_fixed = self.fixed.get(name, (None, None))
        lo_seen, hi_seen = self.seen.get(name, [None, None])
        lo = lo_fixed if lo_fixed is not None else (lo_seen if lo_seen is not None and lo_seen <= self.LOW_ENOUGH else 0)
        hi = hi_fixed if hi_fixed is not None else (hi_seen if hi_seen is not None and hi_seen >= self.HIGH_ENOUGH else FADER_MAX)
        return float(lo), float(hi)

    def correct(self, name: str, raw: Any) -> Any:
        """Raw strip value -> 0..256. Other variables pass through unchanged."""
        if name not in self.NAMES:
            return raw
        try:
            v = float(raw)
        except (TypeError, ValueError):
            return raw
        if self.learn:
            lo, hi = self.seen[name]
            changed = False
            if hi is None or v > hi:
                self.seen[name][1] = v
                changed = v >= self.HIGH_ENOUGH
            if lo is None or v < lo:
                self.seen[name][0] = v
                changed = changed or v <= self.LOW_ENOUGH
            if changed:
                log.info("Strip %s: range now %g..%g", self.NAMES[name], *self.range(name))
                self._save()
        lo, hi = self.range(name)
        if hi - lo < 32:
            return v
        if v >= hi - self.snap:
            return float(FADER_MAX)
        if v <= lo + self.snap:
            return 0.0
        return round((v - lo) * FADER_MAX / (hi - lo), 1)


def _strip(value) -> float | None:
    """A strip position from Companion as a number; empty or not a number (a variable just made) = none."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class FaderRouter:
    """Sends the strip values to the right axis, without a jump after a page change."""

    def __init__(self, joystick, cfg: dict):
        self.joy = joystick
        j = cfg["joystick"]
        self.axis_max = int(j["axis_max"])
        self.invert = set(j.get("invert") or [])
        self.scrape = {str(s).lower() for s in j["salvage_sub_scrape"]}
        self.tractor = {str(s).lower() for s in j["salvage_sub_tractor"]}
        self._lock = threading.Lock()
        self._target: str | None = None
        self._baseline: float | None = None  # strip position at the last target change
        self.values: dict[str, int] = {}

    def right_target(self, op_mode: Any, salvage_sub: Any) -> str | None:
        op = str(op_mode or "").lower()
        sub = str(salvage_sub or "").lower()
        if op == "mining":
            return "y"
        if op == "salvage":
            if sub in self.tractor:
                return "z"
            return "rx"  # the scraper module is the default (module 1)
        return None

    def to_axis(self, axis: str, fader: float) -> int:
        f = max(0.0, min(float(FADER_MAX), float(fader)))
        value = int(round(f * self.axis_max / FADER_MAX))
        return self.axis_max - value if axis in self.invert else value

    def update(self, inputs: dict) -> None:
        with self._lock:
            left = _strip(inputs.get("sc_fader_left"))
            if left is not None:
                self._set("x", left)
            target = self.right_target(inputs.get("sc_op_mode"), inputs.get("sc_salvage_sub"))
            right = _strip(inputs.get("sc_fader_right"))
            if target != self._target:
                # Take over without a jump: the new axis only follows once the strip moves again.
                self._target = target
                self._baseline = None if right is None else float(right)
                return
            if target is None or right is None:
                return
            if self._baseline is not None:
                if abs(float(right) - self._baseline) < 1:
                    return
                self._baseline = None
            self._set(target, right)

    def _set(self, axis: str, fader: Any) -> None:
        try:
            value = self.to_axis(axis, float(fader))
        except (TypeError, ValueError):
            return
        if self.values.get(axis) != value:
            self.values[axis] = value
            self.joy.axis(axis, value)
