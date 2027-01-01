"""Virtual keyboard (uinput) and the actions from bindings/razer.yaml.

Companion calls POST /key/<action>; the bridge looks up the action and sends the
key combination (or a button of the virtual joystick). Key names follow Star
Citizen's actionmaps.xml (e.g. 'rctrl+lalt+np_8'), so bindings.py in
phase 3b can use the same names.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Any

log = logging.getLogger("bridge.keyboard")

# SC key name -> evdev name
_NAMED = {
    "lalt": "KEY_LEFTALT", "ralt": "KEY_RIGHTALT",
    "lctrl": "KEY_LEFTCTRL", "rctrl": "KEY_RIGHTCTRL",
    "lshift": "KEY_LEFTSHIFT", "rshift": "KEY_RIGHTSHIFT",
    "space": "KEY_SPACE", "enter": "KEY_ENTER", "escape": "KEY_ESC", "tab": "KEY_TAB",
    "backspace": "KEY_BACKSPACE", "insert": "KEY_INSERT", "delete": "KEY_DELETE",
    "home": "KEY_HOME", "end": "KEY_END", "pgup": "KEY_PAGEUP", "pgdn": "KEY_PAGEDOWN",
    "up": "KEY_UP", "down": "KEY_DOWN", "left": "KEY_LEFT", "right": "KEY_RIGHT",
    "minus": "KEY_MINUS", "equals": "KEY_EQUAL", "lbracket": "KEY_LEFTBRACE", "rbracket": "KEY_RIGHTBRACE",
    "semicolon": "KEY_SEMICOLON", "apostrophe": "KEY_APOSTROPHE", "comma": "KEY_COMMA",
    "period": "KEY_DOT", "slash": "KEY_SLASH", "backslash": "KEY_BACKSLASH", "grave": "KEY_GRAVE",
    "np_add": "KEY_KPPLUS", "np_subtract": "KEY_KPMINUS", "np_multiply": "KEY_KPASTERISK",
    "np_divide": "KEY_KPSLASH", "np_period": "KEY_KPDOT", "np_enter": "KEY_KPENTER",
    "capslock": "KEY_CAPSLOCK", "scrolllock": "KEY_SCROLLLOCK", "pause": "KEY_PAUSE",
}
for _c in "abcdefghijklmnopqrstuvwxyz":
    _NAMED[_c] = f"KEY_{_c.upper()}"
for _d in "0123456789":
    _NAMED[_d] = f"KEY_{_d}"
    _NAMED[f"np_{_d}"] = f"KEY_KP{_d}"
for _n in range(1, 25):
    _NAMED[f"f{_n}"] = f"KEY_F{_n}"

MODIFIERS = {"lalt", "ralt", "lctrl", "rctrl", "lshift", "rshift"}

# Combinations the desktop catches itself or that are dangerous: never send them.
FORBIDDEN = [
    ({"ctrl", "alt"}, {f"f{n}" for n in range(1, 13)}, "Ctrl+Alt+F1-F12 switches to a terminal"),
    ({"ctrl", "alt"}, {"delete", "backspace"}, "Ctrl+Alt+Del/Backspace is a system combination"),
    ({"ctrl"}, {"f1", "f2", "f3", "f4"}, "Ctrl+F1-F4 switches desktops in KDE"),
    ({"ctrl", "alt"}, {"l", "escape", "t"}, "Ctrl+Alt+L/Esc/T is a KDE shortcut"),
]


class KeyError_(ValueError):
    pass


def parse_combo(combo: str) -> list[str]:
    """'rctrl+lalt+np_8' -> ['rctrl', 'lalt', 'np_8'] (modifiers first), with checks."""
    parts = [p.strip().lower() for p in str(combo).replace("kb1_", "").split("+") if p.strip()]
    if not parts:
        raise KeyError_("empty key combination")
    for p in parts:
        if p not in _NAMED:
            raise KeyError_(f"unknown key '{p}' in '{combo}'")
    keys = [p for p in parts if p not in MODIFIERS]
    if len(keys) > 1:
        raise KeyError_(f"more than one regular key in '{combo}'")
    mods = [p for p in parts if p in MODIFIERS]
    kinds = {m[1:] for m in mods}  # 'ctrl', 'alt', 'shift'
    for need, bad_keys, why in FORBIDDEN:
        if need <= kinds and keys and keys[0] in bad_keys:
            raise KeyError_(f"'{combo}' is not allowed: {why}")
    return mods + keys


class UInputKeyboard:
    def __init__(self, name: str):
        from evdev import UInput, ecodes as e

        self.e = e
        self.codes = {k: getattr(e, v) for k, v in _NAMED.items() if hasattr(e, v)}
        self.ui = UInput({e.EV_KEY: sorted(set(self.codes.values()))}, name=name, bustype=e.BUS_USB,
                         vendor=0x1209, product=0x0002, version=1)

    def key(self, name: str, down: bool) -> None:
        self.ui.write(self.e.EV_KEY, self.codes[name], 1 if down else 0)
        self.ui.syn()

    def close(self) -> None:
        self.ui.close()


class FakeKeyboard:
    def __init__(self, *args, **kwargs):
        self.log: list[tuple[str, bool]] = []
        self.down: set[str] = set()

    def key(self, name: str, down: bool) -> None:
        self.log.append((name, down))
        (self.down.add if down else self.down.discard)(name)

    def close(self) -> None:
        pass


def create(cfg: dict, enabled: bool = True):
    if not enabled:
        return FakeKeyboard()
    if sys.platform == "win32":                          # pragma: no cover - Windows: SendInput
        from .windows import SendInputKeyboard

        log.info("Keys go to the game through SendInput (scan codes)")
        return SendInputKeyboard()
    name = cfg["joystick"]["keyboard_name"]
    try:
        kb = UInputKeyboard(name)
        log.info("Virtual keyboard '%s' created", name)
        return kb
    except ImportError:
        log.warning("python-evdev is missing (pip install evdev): keys will not be sent")
    except OSError as err:
        log.warning("Cannot open /dev/uinput (%s): keys will not be sent", err)
    return FakeKeyboard()


@dataclass
class Action:
    name: str
    key: list[str] | None = None
    button: int | None = None
    hold_ms: int = 0
    label: str = ""
    sc_action: str = ""
    sequence: list[dict] = field(default_factory=list)
    # choose: pick another action based on the game state, e.g. {SCM: guns_mode, NAV: quantum_mode}
    choose_var: str = ""
    choose: dict[str, str] = field(default_factory=dict)
    off: bool = False   # no action in the game (bindings/razer_routes.yaml): the button does nothing


def apply_route(entry: dict, route: dict | None) -> dict:
    """Lay the route from bindings/razer_routes.yaml (made by bindings.py) over the action from razer.yaml."""
    if not route:
        return entry
    entry = dict(entry)
    if route.get("unbound"):
        entry.pop("key", None)
        entry.pop("button", None)
        entry["unbound"] = True
    elif route.get("key"):
        entry["key"] = route["key"]
        entry.pop("button", None)
    elif route.get("button") is not None:
        entry["button"] = route["button"]
        entry.pop("key", None)
    if route.get("hold_ms"):
        entry["hold_ms"] = max(int(entry.get("hold_ms", 0) or 0), int(route["hold_ms"]))
    return entry


def load_actions(data: dict, button_count: int = 56, routes: dict | None = None) -> dict[str, Action]:
    """Read bindings/razer.yaml (with the routes from bindings.py on top). Errors are reported per
    action and that action is skipped."""
    actions: dict[str, Action] = {}
    routes = (routes or {}).get("routes") or {}
    for name, entry in ((data or {}).get("actions") or {}).items():
        entry = apply_route(entry or {}, routes.get(name))
        try:
            a = Action(
                name=name,
                hold_ms=int(entry.get("hold_ms", 0) or 0),
                label=str(entry.get("label", "")),
                sc_action=str(entry.get("sc_action", "") or ""),
                sequence=list(entry.get("sequence") or []),
                off=bool(entry.get("unbound")),
            )
            if entry.get("choose"):
                ch = entry["choose"]
                if not isinstance(ch, dict) or not isinstance(ch.get("by"), str) or not isinstance(ch.get("map"), dict):
                    raise KeyError_("'choose' needs 'by' (variable) and 'map' (state: action)")
                a.choose_var = ch["by"]
                a.choose = {str(k_): str(v) for k_, v in ch["map"].items()}
            if entry.get("key"):
                a.key = parse_combo(entry["key"])
            if entry.get("button") is not None:
                b = int(entry["button"])
                if not 1 <= b <= button_count:
                    raise KeyError_(f"button {b} does not exist (1-{button_count})")
                a.button = b
            if not (a.key or a.button or a.sequence or a.choose or a.off):
                if not a.sc_action:
                    raise KeyError_("no 'key', 'button', 'sequence' or 'choose'")
                a.off = True   # no route yet: python bindings.py --apply gives it a button or key
                log.debug("Action '%s' has no route yet (run bindings.py --apply)", name)
            actions[name] = a
        except (KeyError_, ValueError, TypeError) as err:
            log.warning("bindings/razer.yaml, action '%s': %s", name, err)
    for a in actions.values():
        for step in a.sequence:
            if step.get("action") not in actions:
                log.warning("Action '%s' refers to unknown action '%s'", a.name, step.get("action"))
        for target in a.choose.values():
            if target not in actions:
                log.warning("Action '%s' refers to unknown action '%s'", a.name, target)
    return actions


def load_razer(cfg: dict, button_count: int = 56) -> dict[str, Action]:
    """razer.yaml plus razer_routes.yaml (if bindings.py --apply has made it)."""
    from . import config

    razer = config.resolve(cfg["paths"]["razer"])
    routes = config.channel_path(cfg, cfg["paths"].get("razer_routes", "bindings/razer_routes.yaml"))
    return load_actions(config.load_yaml(razer) if razer.exists() else {}, button_count,
                        config.load_yaml(routes) if routes.exists() else None)


class ActionRunner:
    """Runs actions in their own thread, so Companion gets an answer right away."""

    def __init__(self, actions: dict[str, Action], keyboard, joystick, tap_ms: int = 60,
                 modifier_gap_ms: int = 15, max_hold_s: float = 10.0):
        self.actions = actions
        self.kb = keyboard
        self.joy = joystick
        self.tap_s = tap_ms / 1000.0
        self.gap_s = modifier_gap_ms / 1000.0
        self.max_hold_s = max_hold_s
        self._lock = threading.RLock()
        self._held: dict[str, threading.Timer] = {}
        # Supplies the current values from the game (for 'choose' actions); main.py sets it.
        self.state: Callable[[], dict] = dict
        # Called when an action is sent (main.py: the engine tracks e.g. the helmet).
        self.on_trigger: Callable[[str], None] | None = None
        # Actions through the game (5.0, bridge/gameactions.py); None = always keyboard/js3.
        self.game = None
        self.refocus: Callable[[], Any] | None = None   # gives Star Citizen the focus before a key from the panel

    def has(self, name: str) -> bool:
        return name in self.actions

    # -------------------------------------------------- publiek
    def trigger(self, name: str, mode: str = "tap", hold_ms: int | None = None, wait: bool = False,
                source: str | None = None) -> None:
        """mode = tap (press + release), down or up. source = "panel" for the cockpit panel."""
        action = self.actions[name]
        if action.choose:
            value = str((self.state() or {}).get(action.choose_var, "") or "")
            target = action.choose.get(value)
            if not target or target not in self.actions:
                log.info("Action '%s': nothing to do for %s = '%s'", name, action.choose_var, value)
                return
            log.info("Action '%s': %s = '%s' -> %s", name, action.choose_var, value, target)
            self.trigger(target, mode=mode, hold_ms=hold_ms, wait=wait, source=source)
            return
        via_game = (mode == "tap" and not action.sequence and self.game is not None
                    and self.game.can(action.sc_action))
        if action.off and not via_game:
            log.info("Action '%s': no game action linked, nothing sent", name)
            return
        if self.on_trigger and mode in ("tap", "down"):
            try:
                self.on_trigger(name)
            except Exception:
                log.exception("Error while passing on action '%s'", name)
        if mode == "down":
            self._focus(action, source)
            self._press(action)
            timer = threading.Timer(self.max_hold_s, self._auto_release, args=(name,))
            timer.daemon = True
            with self._lock:
                old = self._held.pop(name, None)
                if old:
                    old.cancel()
                self._held[name] = timer
            timer.start()
            return
        if mode == "up":
            with self._lock:
                timer = self._held.pop(name, None)
            if timer:
                timer.cancel()
            self._release(action)
            return
        t = threading.Thread(target=self._tap, args=(action, hold_ms, source), name=f"action-{name}", daemon=True)
        t.start()
        if wait:
            t.join()

    def release_all(self) -> None:
        with self._lock:
            held = list(self._held.items())
            self._held.clear()
        for name, timer in held:
            timer.cancel()
            self._release(self.actions[name])

    # -------------------------------------------------- intern
    def _auto_release(self, name: str) -> None:
        log.warning("Action '%s' held too long (> %.0f s): released automatically", name, self.max_hold_s)
        with self._lock:
            self._held.pop(name, None)
        self._release(self.actions[name])

    def _focus(self, action: Action, source: str | None) -> None:
        """Keys go to the active window; from the panel that is often not the game (joystick buttons reach it anyway).
        KY01 in bridge.log for every key from a panel: which key, and what asking for the focus did (never a window
        title: that can say anything)."""
        if source != "panel" or not action.key:
            return
        key = "+".join(action.key)
        if self.refocus is None:
            log.info("KY01 OK - key %s (%s) from a panel: the focus is not asked (keys: refocus_game is off, or no "
                     "virtual keyboard); the key goes to the active window", key, action.name)
            return
        try:
            done = bool(self.refocus())
        except Exception as err:
            log.warning("KY01 FAIL - key %s (%s) from a panel: asking for the focus failed (%s); the key goes to the "
                        "active window", key, action.name, err, exc_info=True)
            return
        how = str(getattr(self.refocus, "last", "") or "")
        if done:
            log.info("KY01 OK - key %s (%s) from a panel: %s", key, action.name,
                     how or "Star Citizen asked to the front")
        else:
            log.warning("KY01 FAIL - key %s (%s) from a panel: %s; the key goes to the active window", key,
                        action.name, how or "giving Star Citizen the focus is not possible here")

    def _tap(self, action: Action, hold_ms: int | None, source: str | None = None) -> None:
        try:
            if action.sequence:
                self._sequence(action, source)
                return
            if self.game is not None and action.sc_action and self.game.can(action.sc_action):
                if self.game.trigger(action.sc_action, hold_ms if hold_ms is not None else action.hold_ms):
                    return
                if not (action.key or action.button):
                    log.info("Action '%s': the game refused and there is no key or button", action.name)
                    return
            hold = (hold_ms if hold_ms is not None else action.hold_ms) / 1000.0
            hold = min(max(hold, self.tap_s), self.max_hold_s)
            self._focus(action, source)
            self._press(action)
            time.sleep(hold)
            self._release(action)
        except Exception:
            log.exception("Error in action '%s'", action.name)

    def _sequence(self, action: Action, source: str | None = None) -> None:
        """Steps with their own delay, run at the same time (e.g. PANIC: hold decoy + noise)."""
        threads = []
        for step in action.sequence:
            sub = self.actions.get(step.get("action"))
            if sub is None or sub is action:
                continue
            delay = int(step.get("delay_ms", 0) or 0) / 1000.0
            hold = step.get("hold_ms")

            def run(sub=sub, delay=delay, hold=hold):
                if delay:
                    time.sleep(delay)
                self._tap(sub, None if hold is None else int(hold), source)

            th = threading.Thread(target=run, daemon=True)
            th.start()
            threads.append(th)
        for th in threads:
            th.join(timeout=self.max_hold_s + 1)

    def _press(self, action: Action) -> None:
        if action.key:
            for i, k in enumerate(action.key):
                self.kb.key(k, True)
                if i < len(action.key) - 1:
                    time.sleep(self.gap_s)
        if action.button:
            self.joy.button(action.button, True)

    def _release(self, action: Action) -> None:
        if action.button:
            self.joy.button(action.button, False)
        if action.key:
            for i, k in enumerate(reversed(action.key)):
                self.kb.key(k, False)
                if i < len(action.key) - 1:
                    time.sleep(self.gap_s)
