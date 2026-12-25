"""Test run without the game and without Companion: go through all automatic states and work modes.

What really takes part:
  - the bridge's engine (with sc.desc, so the LIVE derivations such as master mode from qdrv/shields),
  - the generated Companion pages and page trigger (the same actions as in the import file),
  - bindings/razer.yaml with the ActionRunner (including the AUTO choice: GUNS or QUANTUM).

What is simulated here:
  - Companion: custom variables, the page trigger (only when sc_auto_page = 1), pressing buttons
    and the expressions on the buttons (a small evaluator for the expressions the pages use),
  - the game: frames on foot, in SCM, NAV or a turret,
  - the keyboard and the joystick: nothing is really sent, only which action it became is remembered.

Run: python -m bridge --sim-auto   (shows per step what happened and OK or ERROR)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from . import config
from .engine import COMPANION_VARIABLES
from .keyboard import ActionRunner, Action, FakeKeyboard, load_actions
from .joystick import FakeJoystick

try:
    from .plugins.links.companion.module import LABEL as MODULE
    from .plugins.links.companion.variables import COMPANION_DEFAULTS
except ModuleNotFoundError:                      # without the plugin companion: nothing to simulate (main())
    MODULE, COMPANION_DEFAULTS = None, {}

A = "ANNUNCIATOR_STATE_"
POLLED = ("sc_fader_left", "sc_fader_right", "sc_op_mode", "sc_salvage_sub", "sc_mining_sub")


# ---------------------------------------------------------------- expressions (subset of Companion)
class ExprError(ValueError):
    pass


_TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<var>\$\([a-z]+:[^)]+\))
  | (?P<num>0x[0-9a-fA-F]+|\d+(?:\.\d+)?)
  | (?P<str>'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")
  | (?P<tmpl>`(?:[^`\\]|\\.)*`)
  | (?P<op>===|!==|==|!=|<=|>=|&&|\|\||[-+*/%<>!?:(),])
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
""", re.VERBOSE)


def _tokens(src: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m:
            raise ExprError(f"unknown character at {pos}: {src[pos:pos + 10]!r}")
        pos = m.end()
        if m.lastgroup != "ws":
            out.append((m.lastgroup, m.group()))
    out.append(("end", ""))
    return out


def _num(v: Any) -> float:
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except ValueError:
        return math.nan


def _truthy(v: Any) -> bool:
    if isinstance(v, float) and math.isnan(v):
        return False
    return bool(v)


def _loose_eq(a: Any, b: Any) -> bool:
    """JavaScript ==: '' == 0 and '1' == 1 are true."""
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    if a is None or b is None:
        return a is None and b is None
    return _num(a) == _num(b)


def _strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


def _js_str(v: Any) -> str:
    if v is None:
        return "$NA"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    return str(v)


class Expr:
    """Small evaluator for the Companion expressions the pages use."""

    FUNCS: dict[str, Callable[..., Any]] = {
        "round": lambda x: math.floor(_num(x) + 0.5),
        "blink": lambda *_: False,   # fixed state, so a test is repeatable
    }

    def __init__(self, lookup: Callable[[str], Any]):
        self.lookup = lookup

    def eval(self, src: str) -> Any:
        self.toks, self.i = _tokens(src), 0
        value = self._ternary()
        if self.toks[self.i][0] != "end":
            raise ExprError(f"onverwacht {self.toks[self.i][1]!r} in {src!r}")
        return value

    # parser
    def _peek(self) -> str:
        return self.toks[self.i][1]

    def _take(self, expected: str | None = None) -> tuple[str, str]:
        tok = self.toks[self.i]
        if expected is not None and tok[1] != expected:
            raise ExprError(f"{expected!r} expected, {tok[1]!r} found")
        self.i += 1
        return tok

    def _ternary(self) -> Any:
        cond = self._or()
        if self._peek() == "?":
            self._take("?")
            a = self._ternary()
            self._take(":")
            b = self._ternary()
            return a if _truthy(cond) else b
        return cond

    def _or(self) -> Any:
        v = self._and()
        while self._peek() == "||":
            self._take()
            r = self._and()
            v = v if _truthy(v) else r
        return v

    def _and(self) -> Any:
        v = self._eq()
        while self._peek() == "&&":
            self._take()
            r = self._eq()
            v = r if _truthy(v) else v
        return v

    def _eq(self) -> Any:
        v = self._rel()
        while self._peek() in ("==", "!=", "===", "!=="):
            op = self._take()[1]
            r = self._rel()
            v = {"==": _loose_eq(v, r), "!=": not _loose_eq(v, r),
                 "===": _strict_eq(v, r), "!==": not _strict_eq(v, r)}[op]
        return v

    def _rel(self) -> Any:
        v = self._add()
        while self._peek() in ("<", ">", "<=", ">="):
            op = self._take()[1]
            a, b = _num(v), _num(self._add())
            v = {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
        return v

    def _add(self) -> Any:
        v = self._mul()
        while self._peek() in ("+", "-"):
            op = self._take()[1]
            r = self._mul()
            v = _num(v) + _num(r) if op == "+" else _num(v) - _num(r)   # + always adds in Companion
        return v

    def _mul(self) -> Any:
        v = self._unary()
        while self._peek() in ("*", "/", "%"):
            op = self._take()[1]
            a, b = _num(v), _num(self._unary())
            v = a * b if op == "*" else (a / b if b else math.inf) if op == "/" else math.fmod(a, b)
        return v

    def _unary(self) -> Any:
        if self._peek() == "!":
            self._take()
            return not _truthy(self._unary())
        if self._peek() == "-":
            self._take()
            return -_num(self._unary())
        return self._primary()

    def _primary(self) -> Any:
        kind, text = self._take()
        if kind == "num":
            return int(text, 16) if text.lower().startswith("0x") else (float(text) if "." in text else int(text))
        if kind == "str":
            return text[1:-1]
        if kind == "var":
            return self.lookup(text[2:-1])
        if kind == "tmpl":
            return self._template(text[1:-1])
        if kind == "name":
            if text in ("true", "false"):
                return text == "true"
            if self._peek() == "(":
                self._take("(")
                args = []
                while self._peek() != ")":
                    args.append(self._ternary())
                    if self._peek() == ",":
                        self._take(",")
                self._take(")")
                if text not in self.FUNCS:
                    raise ExprError(f"unknown function {text}")
                return self.FUNCS[text](*args)
            raise ExprError(f"unknown name {text}")
        if text == "(":
            v = self._ternary()
            self._take(")")
            return v
        raise ExprError(f"onverwacht {text!r}")

    def _template(self, body: str) -> str:
        out, pos = [], 0
        while True:
            start = body.find("${", pos)
            if start < 0:
                out.append(body[pos:])
                return "".join(out)
            out.append(body[pos:start])
            depth, j = 1, start + 2
            while depth:
                depth += {"{": 1, "}": -1}.get(body[j], 0)
                j += 1
            out.append(_js_str(Expr(self.lookup).eval(body[start + 2:j - 1])))
            pos = j


# ---------------------------------------------------------------- game frames
def ship_frame(master: str = "SCM", role: str = "PILOT", speed: float = 100.0, thr: str = "NOMINAL",
               class_name: str = "GAMA_Hyun", vtype: str = "VEHICLE_TYPE_SPACESHIP") -> dict:
    """Frame as LIVE 4.10.3 sent it: master mode follows from qdrv and shield power."""
    nav = master == "NAV"
    ann = {k: A + "NOMINAL" for k in ("pwr", "wpn", "shld", "radr", "prox", "hit", "misl")}
    ann.update({"thr": A + thr, "cool": A + "OFF", "qdrv": A + ("NOMINAL" if nav else "OFF")})
    if nav:
        ann["wpn"] = A + "MINOR_ON"
    return {
        "vehicle": {"state": {
            "name": class_name + "_1", "class_name": class_name, "type": vtype,
            "annunciators": ann,
            "flight": {"state": {"gear": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED"},
                       "settings": {"ifcs_speed_limiter": {"enabled": True, "active": True},
                                    "ifcs_g_safe": {"enabled": True}},
                       "instruments": {"speed": speed, "g_meter": {"current": 1.0, "max": 6.7}}},
            "power": {"powerplants": True, "engines": True, "weapons": not nav, "shield_generators": not nav},
        }},
        "weapons": {"countermeasures": [{"type": "COUNTERMEASURE_TYPE_DECOY", "amount": 48},
                                        {"type": "COUNTERMEASURE_TYPE_NOISE", "amount": 5}]},
        "actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED", "crew_role": "ACTOR_CREW_ROLE_" + role}},
    }


def foot_frame() -> dict:
    """On foot inside (as in helmet.jsonl): air around you, oxygen full."""
    return {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"},
                      "vitals": {"health": {"current": 100.0}, "oxygen": {"current": 1.0, "max": 1.0},
                                 "pressure": 1.0},
                      "environment": {"breathable_atmosphere": True, "external_temperature": 21.0}}}


GAME_STATES: dict[str, Callable[[], dict]] = {
    "on foot": foot_frame,
    "SCM": lambda: ship_frame("SCM"),
    "NAV": lambda: ship_frame("NAV"),
    "turret": lambda: ship_frame("SCM", role="GUNNER"),
    "SCM, THR fault": lambda: ship_frame("SCM", thr="MAJOR_ON"),
    "ground vehicle": lambda: ship_frame("SCM", speed=20.0, class_name="TMBL_Cyclone", vtype="VEHICLE_TYPE_GROUND"),
}


# ---------------------------------------------------------------- Companion simulated
class RecordingRunner(ActionRunner):
    """ActionRunner that presses nothing but remembers which action (after the AUTO choice) it became."""

    def __init__(self, actions: dict[str, Action]):
        super().__init__(actions, FakeKeyboard(), FakeJoystick(), tap_ms=0, modifier_gap_ms=0, max_hold_s=1.0)
        self.sent: list[str] = []

    def _tap(self, action: Action, hold_ms: int | None, source: str | None = None) -> None:
        self.sent.append(action.name)

    def _press(self, action: Action) -> None:
        self.sent.append(action.name + " (pressed)")

    def _release(self, action: Action) -> None:
        pass


class CompanionSim:
    def __init__(self, export: dict, runner: RecordingRunner, on_change: Callable[[], None]):
        self.pages = {int(n): p for n, p in export["pages"].items()}
        self.trigger = next(iter(export["triggers"].values()))
        self.vars: dict[str, Any] = dict(COMPANION_DEFAULTS)
        self.page = 1
        self.runner = runner
        self.on_change = on_change      # the bridge reads sc_op_mode etc. again (InputPoller)
        self.step = 1

    def lookup(self, ref: str) -> Any:
        scope, _, name = ref.partition(":")
        if scope == "custom":
            return self.vars.get(name) if name in COMPANION_VARIABLES else None   # only what Companion keeps
        if scope == MODULE:                     # the Companion module: the bridge's values
            return self.vars.get(name) if name not in COMPANION_VARIABLES else None
        if scope == "this":
            return {"step": self.step, "active": False, "actions_running": False}.get(name)
        return None

    def eval(self, value: dict | Any) -> Any:
        if isinstance(value, dict) and "value" in value:
            if value.get("isExpression"):
                return Expr(self.lookup).eval(value["value"])
            value = value["value"]
        if isinstance(value, str) and "$(" in value:   # plain text: Companion fills in $(…)
            return re.sub(r"\$\(([a-z]+:[^)]+)\)", lambda m: _js_str(self.lookup(m.group(1))), value)
        return value

    # the bridge's variables, with the page trigger
    def set_from_bridge(self, values: dict) -> None:
        old_page = self.vars.get("sc_page")
        self.vars.update(values)
        if "sc_page" in values and values["sc_page"] != old_page:
            cond = self.trigger["condition"][0]
            ok = _truthy(Expr(self.lookup).eval(cond["options"]["expression"]["value"]))  # check_expression
            if cond.get("isInverted", {}).get("value"):
                ok = not ok
            if ok:
                self.page = int(_num(self.eval(self.trigger["actions"][0]["options"]["page"])))

    # buttons
    def control(self, page: int, row: int, col: int) -> dict:
        return self.pages[page]["controls"][str(row)][str(col)]

    def press(self, row: int, col: int) -> None:
        ctl = self.control(self.page, row, col)
        sets = ctl["steps"]["0"]["action_sets"]
        for name in ("down", "up"):
            for act in sets.get(name, []):
                self._run(act)

    def _run(self, act: dict) -> None:
        d, o = act["definitionId"], act["options"]
        if d == "custom_variable_set_value":
            self.vars[o["name"]["value"]] = self.eval(o["value"])
            self.on_change()
        elif d == "set_page":
            self.page = int(_num(self.eval(o["page"])))
        elif d == "post":
            path = self.eval(o["url"]).split("127.0.0.1:8766", 1)[1]
            parts = [p for p in path.split("/") if p]
            if parts[0] == "key":
                mode = parts[2] if len(parts) > 2 else "tap"
                self.runner.trigger(parts[1], mode=mode, wait=True)
        # wait, bank_current_step: no effect in the test run

    def layer(self, row: int, col: int, name: str, prop: str = "text", page: int | None = None) -> Any:
        ctl = self.control(self.page if page is None else page, row, col)
        for lay in ctl["style"]["layers"]:
            if lay.get("name") == name:
                return self.eval(lay[prop])
        raise KeyError(f"layer {name!r} not found at {row},{col}")


# ---------------------------------------------------------------- the test run
@dataclass
class Result:
    step: str
    page: int
    expected: int
    sent: list[str]
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.page == self.expected and not self.problems


class Simulation:
    def __init__(self, cfg: dict | None = None):
        from .plugins.links.companion import pages as cp
        from .plugins.links.companion import variables as cv
        from .main import build_engine, load_schema

        self.cfg = cfg or config.load()
        self.engine = build_engine(self.cfg, load_schema(self.cfg))
        self.engine.set_link(True, 0.0)
        from .keyboard import load_razer

        self.runner = RecordingRunner(load_razer(self.cfg))
        self.runner.state = lambda: dict(self.engine.last)
        self.runner.on_trigger = self.engine.on_action
        export = cp.build_full_export("sim", cv.build_export(self.engine))
        self.cp = cp
        self.pages = cp.PAGES
        self.comp = CompanionSim(export, self.runner, self._poll)
        self.t = 100.0
        self.state = "on foot"
        self.results: list[Result] = []

    def _poll(self) -> None:
        for name in POLLED:
            self.engine.set_input(name, self.comp.vars.get(name))

    def frames(self, seconds: float = 1.0) -> None:
        for _ in range(int(seconds * 10)):
            self._poll()
            up = self.engine.process(GAME_STATES[self.state](), self.t)
            self.comp.set_from_bridge(up.values)
            self.comp.set_from_bridge(up.once)
            self.t += 0.1

    # steps
    def game(self, state: str, seconds: float = 1.5) -> None:
        self.state = state
        self.frames(seconds)

    def press(self, row: int, col: int) -> None:
        self.comp.press(row, col)
        self.frames(1.0)

    def stick(self, op: str) -> None:
        """Mode button on the stick (the game got it itself; the bridge follows, like App.on_stick)."""
        new = self.engine.stick_toggle(op)
        if new is not None:
            self.comp.set_from_bridge({"sc_op_mode": new})
        self.frames(1.0)

    def record(self, step: str, expected: int, checks: dict[str, tuple[Any, Any]] | None = None) -> Result:
        problems = [f"{name}: {got!r} (expected {want!r})"
                    for name, (got, want) in (checks or {}).items() if got != want]
        res = Result(step, self.comp.page, expected, list(self.runner.sent), problems)
        self.runner.sent.clear()
        self.results.append(res)
        return res

    def var(self, name: str) -> Any:
        return self.comp.vars.get(name)

    def led_mode(self) -> str:
        color = self.comp.layer(3, 0, "LED", "color")
        return {0x0050FF: "blue", 0x404040: "idle"}.get(color, f"{color:#08x}" if isinstance(color, int) else str(color))

    def run(self) -> list[Result]:
        P = {k: n for k, (_name, n, _b) in self.pages.items()}
        v = self.var

        self.game("on foot")
        self.record("On foot", P["on_foot"], {"sc_on_foot": (v("sc_on_foot"), 1), "auto": (v("sc_auto_page"), 1)})
        self.press(2, 5)
        self.record("ON FOOT: EMOTES → 11", P["emotes1"], {"auto": (v("sc_auto_page"), 1),
                                                          "WAVE": (self.comp.layer(0, 2, "Name"), "WAVE")})
        self.press(2, 4)
        self.record("EMOTES: 1/4 ▶ → 12", P["emotes2"])
        self.press(2, 5)
        self.record("EMOTES: BACK → ON FOOT", P["on_foot"], {"auto": (v("sc_auto_page"), 1)})
        self.game("SCM")
        self.record("Seated, SCM", P["scm"], {"master mode": (v("sc_master_mode"), "SCM")})
        self.game("NAV")
        self.record("Switch to NAV in the game", P["nav"], {"master mode": (v("sc_master_mode"), "NAV")})
        self.game("SCM")
        self.record("Back to SCM", P["scm"], {"master mode": (v("sc_master_mode"), "SCM")})
        self.game("turret")
        self.record("In a turret", P["turret"], {"sc_in_turret": (v("sc_in_turret"), 1)})
        self.game("SCM")
        self.record("Pilot again", P["scm"], {"sc_in_turret": (v("sc_in_turret"), 0)})

        # Missile through SCM, back with AUTO (SCM -> GUNS)
        self.press(1, 2)
        self.record("SCM: MISSILES → 7", P["missile"], {"sc_op_mode": (v("sc_op_mode"), "missile"),
                                                      "keys": (self.runner.sent, ["missile_mode"]),
                                                      "LED MODE": (self.led_mode(), f"{self.cp.YELLOW:#08x}")})
        self.press(0, 5)
        self.record("MISSILES: AUTO", P["scm"], {"keys": (self.runner.sent, ["guns_mode"]),
                                                 "sc_op_mode": (v("sc_op_mode"), "none")})

        # Missile mode on the right stick (button6): the game switches itself, the Razer follows
        self.stick("missile")
        self.record("Stick: missile mode on → 7", P["missile"], {"sc_op_mode": (v("sc_op_mode"), "missile"),
                                                                "keys": (self.runner.sent, [])})
        self.stick("missile")
        self.record("Stick: missile mode off → SCM", P["scm"], {"sc_op_mode": (v("sc_op_mode"), "none")})

        # Manual: MODE, salvage, module, mining, scan
        self.press(3, 0)
        self.record("Round button MODE", P["work"], {"auto": (v("sc_auto_page"), 0), "LED MODE": (self.led_mode(), "blue")})
        self.press(0, 2)
        self.record("WORK: SALVAGE → 5", P["salvage"], {"keys": (self.runner.sent, ["salvage_mode"]),
                                                        "sc_op_mode": (v("sc_op_mode"), "salvage"),
                                                        "sc_can_salvage": (v("sc_can_salvage"), 1),
                                                        "AUTO text": (self.comp.layer(0, 5, "Sub"), "manual")})
        self.press(0, 3)
        self.record("SALVAGE: MODULE (to tractor)", P["salvage"], {
            "keys": (self.runner.sent, ["switch_mining_laser"]), "sc_salvage_sub": (v("sc_salvage_sub"), 2),
            "key": (self.comp.layer(0, 3, "Module"), "Tractor")})
        self.comp.vars["sc_fader_right"] = 128
        self.frames(0.5)
        self.record("SALVAGE: right strip half", P["salvage"], {"RANGE": (self.comp.layer(0, 3, "Strip"), "RANGE 50%")})
        self.press(2, 5)
        self.record("SALVAGE: → MINING", P["mining"], {"keys": (self.runner.sent, ["mining_mode"]),
                                                       "sc_op_mode": (v("sc_op_mode"), "mining"),
                                                       "sc_mining_sub": (v("sc_mining_sub"), 1),
                                                       "PWR": (self.comp.layer(0, 4, "Power"), "PWR 50%")})
        self.press(1, 5)
        self.record("MINING: SCAN → 10", P["scan"], {"keys": (self.runner.sent, ["scan_mode"]),
                                                     "sc_op_mode": (v("sc_op_mode"), "scan")})
        self.press(0, 4)
        self.record("SCAN: SCAN hold (press and release)", P["scan"],
                    {"keys": (self.runner.sent, ["scan_target (pressed)"])})

        # To NAV in the game while automatic is off: the Razer stays put
        self.game("NAV")
        self.record("Game to NAV, automatic off", P["scan"], {"sc_op_mode": (v("sc_op_mode"), "none"),
                                                               "sc_page (bridge)": (v("sc_page"), P["nav"])})
        self.press(0, 5)
        self.record("SCAN: AUTO in NAV", P["nav"], {"keys": (self.runner.sent, ["quantum_mode"]),
                                                     "auto": (v("sc_auto_page"), 1), "LED MODE": (self.led_mode(), "idle")})

        # Scan in NAV with automatic on
        self.press(1, 5)
        self.record("NAV: SCAN → 10", P["scan"], {"keys": (self.runner.sent, ["scan_mode"]),
                                                  "sc_page (bridge)": (v("sc_page"), P["scan"])})
        self.press(0, 5)
        self.record("SCAN: AUTO in NAV", P["nav"], {"keys": (self.runner.sent, ["quantum_mode"])})
        self.stick("missile")
        self.record("Stick: missile mode in NAV does nothing", P["nav"], {"sc_op_mode": (v("sc_op_mode"), "none")})
        self.game("SCM")
        self.record("Game to SCM, automatic on", P["scm"])

        # Refuel does not exist on the Hyūn (grey), mining does; leave the seat with automatic off
        self.press(3, 0)
        refuel_bg = self.comp.layer(0, 4, "Background", "color")
        self.record("MODE: REFUEL grey on the Hyūn", P["work"], {"REFUEL grey": (refuel_bg, self.cp.OFFLINE)})
        self.press(0, 3)
        self.record("WORK: MINING → 6", P["mining"], {"sc_op_mode": (v("sc_op_mode"), "mining")})
        self.game("on foot")
        self.record("Leave the seat, automatic off", P["mining"], {"sc_op_mode": (v("sc_op_mode"), "none"),
                                                                "sc_page (bridge)": (v("sc_page"), P["on_foot"])})
        self.press(0, 5)
        self.record("MINING: AUTO on foot (sends nothing)", P["on_foot"], {"keys": (self.runner.sent, [])})
        self.press(3, 0)
        self.press(1, 4)
        self.record("MODE then BACK", P["on_foot"], {"auto": (v("sc_auto_page"), 1), "keys": (self.runner.sent, [])})

        # Board again, data on the info row
        self.comp.vars["sc_fader_left"] = 192
        self.game("SCM, THR fault")
        self.record("Boarding with a THR fault", P["scm"], {
            "CAUTION": (self.comp.layer(2, 5, "Text"), "THR"),
            "LIM": (self.comp.layer(2, 3, "Limiter"), "LIM 75%"),
            "MODE on WORK": (self.comp.layer(1, 2, "Value", page=P["work"]), "NONE")})

        # A ground vehicle: its own page, chosen by the vehicle type the game reports
        self.game("on foot")
        self.game("ground vehicle")
        self.record("In a ground vehicle → 15", P["ground"], {"sc_ground": (v("sc_ground"), 1),
                                                              "km/h": (v("sc_speed_kmh"), 72)})
        self.press(1, 2)
        self.record("GROUND: HORN (held)", P["ground"], {"keys": (self.runner.sent, ["horn (pressed)"])})
        self.game("on foot")
        self.record("Out of the ground vehicle", P["on_foot"], {"sc_ground": (v("sc_ground"), 0)})
        return self.results


def report(results: list[Result]) -> str:
    lines = [f"{'':3}{'step':44} {'page':>11}  actions"]
    for r in results:
        mark = "OK " if r.ok else "ERR"
        page = f"{r.page}" + ("" if r.page == r.expected else f" (≠{r.expected})")
        lines.append(f"{mark:4} {r.step:43} {page:>11}  {', '.join(r.sent) or '-'}")
        lines += [f"{'':6}↳ {p}" for p in r.problems]
    bad = sum(not r.ok for r in results)
    lines.append(f"\n{len(results)} steps, {bad} error" + ("" if bad == 1 else "s"))
    return "\n".join(lines)


def main(cfg: dict | None = None) -> int:
    if MODULE is None:
        print("The simulation tries the Companion pages: it needs the plugin companion, which is not here.")
        return 1
    results = Simulation(cfg).run()
    print(report(results))
    return 0 if all(r.ok for r in results) else 1
