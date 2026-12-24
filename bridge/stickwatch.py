"""Follow the mode buttons on the sticks, so Companion and the panel show the right page.

Star Citizen gets the button press itself as usual. The bridge reads the same press through evdev,
without taking over the stick (no grab), and sets sc_op_mode along. So Companion goes to MISSILES,
for example, when you switch missile mode on with the stick, and back to SCM on a second press.

Which buttons: everything in your bindings/sticks.yaml that has a mode action (see FOLLOW); without that
file nothing is watched (bindings/examples/ has one to start from).
The game did not report the operator mode in the telemetry before 5.0; hence this. From 5.0 it does,
and the engine takes the game's mode (Engine.stick_toggle then returns None).

  python -m bridge.stickwatch    # test: shows which stick button you press (Ctrl+C stops)
"""
from __future__ import annotations

import logging
import select
import sys
import threading
import time
from typing import Callable

from . import config

log = logging.getLogger("bridge.sticks")

# SC action -> sc_op_mode the bridge switches on/off.
FOLLOW = {
    "v_toggle_missile_mode": "missile",
    "v_toggle_mining_mode": "mining",
    "v_toggle_scan_mode": "scan",
}

BTN_JOYSTICK = 0x120

OnPress = Callable[[str, str, "str | None"], None]   # (side, input, op_mode or None)


def norm(text: str) -> str:
    return " ".join((text or "").split()).lower()


def watch_map(spec: dict) -> dict[tuple[str, str], str]:
    """(side, input) -> op_mode, for every mode action in sticks.yaml."""
    out: dict[tuple[str, str], str] = {}
    for side in (spec.get("devices") or {}):
        for inp, names in (spec.get(side) or {}).items():
            for name in names or []:
                op = FOLLOW.get(str(name).rsplit("/", 1)[-1])
                if op:
                    out[(side, str(inp))] = op
    return out


def button_order(key_codes) -> list[int]:
    """Button codes in the order the game numbers them (button1, button2, …).

    Like SDL and Wine: first the codes from BTN_JOYSTICK upwards, then the lower codes."""
    codes = sorted(set(key_codes))
    return [c for c in codes if c >= BTN_JOYSTICK] + [c for c in codes if c < BTN_JOYSTICK]


def matches(device_name: str, product: str) -> bool:
    """'Logitech Extreme 3D' matches the kernel name 'Logitech Logitech Extreme 3D'."""
    return bool(product) and norm(product) in norm(device_name)


def find_devices(sides: dict[str, str]) -> dict[str, tuple[object, list[int]]]:
    """Find the sticks among the readable /dev/input/event* devices: side -> (device, button codes)."""
    from evdev import InputDevice, ecodes, list_devices

    found: dict[str, tuple[object, list[int]]] = {}
    for path in list_devices():
        try:
            dev = InputDevice(path)
        except OSError:
            continue
        side = next((s for s, p in sides.items() if s not in found and matches(dev.name, p)), None)
        keys = dev.capabilities().get(ecodes.EV_KEY, []) if side else []
        if side and keys:
            found[side] = (dev, list(keys))
        else:
            dev.close()
    return found


class StickWatcher(threading.Thread):
    def __init__(self, sides: dict[str, str], watch: dict[tuple[str, str], str], on_press: OnPress,
                 rescan_s: float = 5.0, finder=find_devices):
        super().__init__(name="sticks", daemon=True)
        self.sides = dict(sides)
        self.watch = dict(watch)
        self.on_press = on_press
        self.rescan_s = rescan_s
        self.finder = finder
        self.devices: dict[str, object] = {}
        self.order: dict[str, list[int]] = {}
        self._halt = threading.Event()
        self._reported: set[str] = set()

    def stop(self) -> None:
        self._halt.set()

    # -------------------------------------------------- buttons
    def add(self, side: str, dev, key_codes) -> None:
        self.devices[side] = dev
        self.order[side] = button_order(key_codes)
        log.info("Stick %s found: %s (%d buttons)", side, getattr(dev, "name", "?"), len(self.order[side]))

    def button(self, side: str, code: int) -> str | None:
        order = self.order.get(side) or []
        return f"button{order.index(code) + 1}" if code in order else None

    def handle(self, side: str, code: int, value: int) -> None:
        """One key event from a stick (value 1 = pressed)."""
        if value != 1:
            return
        inp = self.button(side, code)
        if inp:
            self.on_press(side, inp, self.watch.get((side, inp)))

    # -------------------------------------------------- lus
    def _scan(self) -> None:
        missing = {s: p for s, p in self.sides.items() if s not in self.devices}
        if not missing:
            return
        try:
            found = self.finder(missing)
        except Exception as err:   # no evdev, no permissions, …
            found = {}
            if "error" not in self._reported:
                if sys.platform == "win32":
                    log.info("Following the mode buttons on the sticks is not available on Windows yet")
                else:
                    log.warning("Cannot read the sticks: %s", err)
                self._reported.add("error")
        for side, (dev, codes) in found.items():
            self.add(side, dev, codes)
        for side in missing:
            if side not in self.devices and side not in self._reported:
                log.warning("Stick %s (%s) not found or not readable; the work mode does not follow its mode buttons",
                            side, self.sides[side])
                self._reported.add(side)

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                self._loop()
            except Exception:   # never stop silently: report, wait a moment and try again
                log.exception("Error while reading the sticks; trying again in %g s", self.rescan_s)
                self._halt.wait(self.rescan_s)
        for dev in self.devices.values():
            try:
                dev.close()
            except Exception:
                pass

    def _loop(self) -> None:
        last_scan = -1e9
        while not self._halt.is_set():
            now = time.monotonic()
            if len(self.devices) < len(self.sides) and now - last_scan >= self.rescan_s:
                self._scan()
                last_scan = now
            if not self.devices:
                self._halt.wait(min(1.0, self.rescan_s))
                continue
            # by file number: an evdev InputDevice cannot be a dict key
            by_fd = {dev.fileno(): side for side, dev in self.devices.items()}
            try:
                ready, _, _ = select.select(list(by_fd), [], [], 0.5)
            except (OSError, ValueError):
                ready = []
            for fd in ready:
                side = by_fd[fd]
                dev = self.devices.get(side)
                if dev is None:
                    continue
                try:
                    events = list(dev.read())
                except OSError:
                    log.warning("Stick %s is gone (unplugged?); looking for it again", side)
                    self.devices.pop(side, None)
                    self._reported.discard(side)
                    continue
                for ev in events:
                    if ev.type == 1:   # EV_KEY
                        try:
                            self.handle(side, ev.code, ev.value)
                        except Exception:
                            log.exception("Error in a stick button")


def create(cfg: dict, on_press: OnPress) -> StickWatcher | None:
    """Watcher according to sticks.yaml, or None if there are no mode buttons on the sticks."""
    if not cfg.get("sticks", {}).get("follow", False):
        return None
    path = config.resolve(cfg["paths"].get("sticks", "bindings/sticks.yaml"))
    if not path.exists():
        return None
    spec = config.load_yaml(path)
    watch = watch_map(spec)
    if not watch:
        return None
    return StickWatcher(spec.get("devices") or {}, watch, on_press, float(cfg["sticks"]["rescan_s"]))


def main(argv=None) -> int:
    """Test mode: press stick buttons and see how the bridge numbers them."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = config.load()

    def show(side, inp, op):
        extra = f"  → follows {op}" if op else ""
        print(f"{side:6} {inp}{extra}", flush=True)

    watcher = create(cfg, show)
    if watcher is None:
        path = config.resolve(cfg["paths"]["sticks"])
        if not path.exists():
            print(f"No {path.name}: copy one from bindings/examples/ and adapt it to your sticks.")
            return 1
        spec = config.load_yaml(path)
        watcher = StickWatcher(spec.get("devices") or {}, {}, show, 2.0)
    print("Press buttons on the sticks (Ctrl+C stops). Following:",
          ", ".join(f"{s} {i} = {op}" for (s, i), op in sorted(watcher.watch.items())) or "nothing", flush=True)
    watcher.start()
    try:
        while watcher.is_alive():
            watcher.join(0.5)
    except KeyboardInterrupt:
        watcher.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
