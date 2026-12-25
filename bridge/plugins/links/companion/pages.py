"""Pages for the Razer as an import file for Companion 5.1.3 (page export, file version 12).

All dynamics live in expressions on the button layers (colour, text, height of a
fill, border), so no feedbacks. Important if you change this: in Companion
expressions `+` always adds; joining text goes with template strings
(`${...}`), and `\\n` is not converted in those. Use separate text layers instead.

The bridge's values come from the Companion module (companion-module/, connection "scb"):
$(scb:sc_speed). Only what Companion keeps itself, because buttons set it (sc_op_mode, the strips,
sc_auto_page ...: engine.COMPANION_VARIABLES), is a custom variable: $(custom:sc_op_mode).

Layout of the Razer Stream Controller in Companion (8 x 4):
  column 0     left dials (rows 0-2)
  column 1     left strip (3 cells)
  column 2-5   the 12 LCD keys (rows 0-2)
  column 6     right strip (3 cells)
  column 7     right dials (rows 0-2)
  row 3        the 8 round buttons (LED = background colour)
"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from .module import LABEL as MODULE
from ....engine import COMPANION_VARIABLES

FILE_VERSION = 12
DEFAULT_BUILD = "5.1.3+10036-stable-93ea3fa61c"
BRIDGE_URL = "http://127.0.0.1:8766"
CONN = "scbridge_http"          # id of the Generic HTTP connection in the import file
CONN_LABEL = "scbridge"

# Colours (0xRRGGBB). Transparent = 0xff000000 (Companion: top byte = transparency).
TRANSPARENT = 0xFF000000
BLACK = 0x000000
WHITE = 0xFFFFFF
OFFLINE = 0x202020
DARK = 0x1A1A1A
GREY = 0x3C3C3C
GREY_TEXT = 0x9A9A9A
GREEN = 0x1E8E3E
GREEN_LED = 0x00C000
GREEN_DIM = 0x003000
ORANGE = 0xE67E22
ORANGE_DARK = 0x402000
RED = 0xC0392B
RED_BRIGHT = 0xFF1A1A
RED_DARK = 0x500000
BLUE = 0x2471A3
BLUE_BRIGHT = 0x7FC8FF
PURPLE = 0x8E44AD
YELLOW = 0xF1C40F
WARM_WHITE = 0xFFD8A0
LED_OFF = 0x000000
LED_REST = 0x101010


def var_id(name: str) -> str:
    """Where a variable lives in Companion: the module's (scb:sc_speed) or a custom one (custom:sc_op_mode)."""
    return f"custom:{name}" if name in COMPANION_VARIABLES else f"{MODULE}:{name}"


def c(name: str) -> str:
    """Reference to a variable in an expression or a text."""
    return f"$({var_id(name)})"


class E(str):
    """Marks a value as an expression."""


def ev(value: Any) -> dict:
    if isinstance(value, E):
        return {"value": str(value), "isExpression": True}
    return {"value": value, "isExpression": False}


class Ids:
    """Fixed (reproducible) ids, so generating again gives the same files."""

    def __init__(self, seed: str):
        self.seed = seed
        self.n = 0

    def __call__(self, hint: str = "") -> str:
        self.n += 1
        h = hashlib.sha256(f"{self.seed}/{hint}/{self.n}".encode()).hexdigest()
        return "sc" + h[:19]


# ---------------------------------------------------------------- lagen
def canvas() -> dict:
    return {"id": "canvas", "name": "Canvas", "usage": "auto", "type": "canvas",
            "decoration": ev("border"), "showStatusIcons": ev("default")}


def box(ids: Ids, name: str, x=0, y=0, w=100, h=100, color: Any = BLACK, *, usage="auto",
        border_width: Any = 0, border_color: Any = 0, radius=0, enabled: Any = True, opacity: Any = 100) -> dict:
    return {
        "id": ids(name), "name": name, "usage": usage, "type": "box", "pinnedProperties": ["color"],
        "enabled": ev(enabled), "opacity": ev(opacity),
        "x": ev(x), "y": ev(y), "width": ev(w), "height": ev(h), "rotation": ev(0),
        "color": ev(color), "cornerRadius": ev(radius),
        "borderWidth": ev(border_width), "borderColor": ev(border_color), "borderPosition": ev("inside"),
    }


def text(ids: Ids, name: str, value: Any, x=0, y=0, w=100, h=100, *, color: Any = WHITE, size: Any = 100,
         halign="center", valign="center", bold=False, enabled: Any = True, usage="auto") -> dict:
    return {
        "id": ids(name), "name": name, "usage": usage, "type": "text",
        "pinnedProperties": ["text", "fontsize", "fontsizeAllowShrink", "color", "halign", "valign"],
        "enabled": ev(enabled), "opacity": ev(100),
        "x": ev(x), "y": ev(y), "width": ev(w), "height": ev(h), "rotation": ev(0),
        "text": ev(value), "color": ev(color), "halign": ev(halign), "valign": ev(valign),
        "fontsize": ev(size), "fontsizeAllowShrink": ev(True), "font": ev("companion-sans"),
        "weight": ev("bold" if bold else "normal"), "styles": ev([]), "outlineColor": ev(TRANSPARENT),
    }


def fill_bar(ids: Ids, name: str, pct_expr: str, x, w, top, bottom, color: Any, enabled: Any = True) -> dict:
    """Bar that fills from bottom to top with a percentage (0-100)."""
    span = bottom - top
    p = f"max(0, min(100, {pct_expr}))"
    return box(ids, name, x=x, y=E(f"{bottom} - {span} * {p} / 100"), w=w, h=E(f"{span} * {p} / 100"),
               color=color, enabled=enabled)


def overlay(ids: Ids, touch=True, missile=False) -> dict:
    """Top layer: red flashing border on a hit, white on touch (visual 'shake')."""
    width = f"{c('sc_hit')} == 1 ? 10"
    color = f"{c('sc_hit')} == 1 ? (blink(200) ? {RED_BRIGHT:#x} : {RED_DARK:#x})"
    if missile:
        width += f" : ({c('sc_missile_warn')} == 1 ? 8"
        color += f" : ({c('sc_missile_warn')} == 1 ? (blink(300) ? {RED_BRIGHT:#x} : {ORANGE:#x})"
    if touch:
        width += " : ($(this:active) ? 6 : 0)"
        color += f" : {WHITE:#x}"
    else:
        width += " : 0"
        color += f" : {WHITE:#x}"
    if missile:
        width += ")"
        color += ")"
    return box(ids, "Border", color=TRANSPARENT, border_width=E(width), border_color=E(color))


def offline(expr: str) -> E:
    """Grey when the bridge gets no data, otherwise the given colour expression."""
    return E(f"{c('sc_connected')} != 1 ? {OFFLINE:#x} : ({expr})")


def sys_color(sys_var: str, normal: str) -> str:
    """Fault per system: amber for a minor fault, flashing red for a major one."""
    return (f"{c(sys_var)} == 2 ? (blink(400) ? {RED:#x} : {RED_DARK:#x}) : "
            f"({c(sys_var)} == 1 ? {ORANGE:#x} : ({normal}))")


def pct_color(var: str) -> str:
    return f"{var} > 50 ? {GREEN:#x} : ({var} >= 20 ? {ORANGE:#x} : {RED:#x})"


# ---------------------------------------------------------------- actions
def http(ids: Ids, path: str) -> dict:
    return {
        "type": "action", "id": ids("http"), "definitionId": "post", "connectionId": CONN,
        "options": {
            "url": ev(f"{BRIDGE_URL}{path}"), "body": ev("{}"), "header": ev(""),
            "contenttype": ev("application/json"), "jsonResultDataVariable": ev(""),
            "result_stringify": ev(True), "statusCodeVariable": ev(""),
        },
        "upgradeIndex": -1,
    }


def key(ids: Ids, action: str) -> dict:
    return http(ids, f"/key/{action}")


def set_var(ids: Ids, name: str, value: Any) -> dict:
    return {
        "type": "action", "id": ids("setvar"), "definitionId": "custom_variable_set_value",
        "connectionId": "internal",
        "options": {"name": ev(name), "create": ev(False), "value": ev(value)},
    }


def set_page(ids: Ids, page: Any) -> dict:
    return {
        "type": "action", "id": ids("page"), "definitionId": "set_page", "connectionId": "internal",
        "options": {"surfaceId": ev("self"), "page": ev(page)},
    }


def wait(ids: Ids, ms: int) -> dict:
    return {"type": "action", "id": ids("wait"), "definitionId": "wait", "connectionId": "internal",
            "options": {"time": ev(str(ms))}}


def set_step(ids: Ids, step: int) -> dict:
    return {"type": "action", "id": ids("step"), "definitionId": "bank_current_step", "connectionId": "internal",
            "options": {"location": ev("this"), "step": ev(str(step))}}


def button(layers: list, *, down=(), up=(), rotate_left=None, rotate_right=None, held: dict | None = None,
           release_after: dict | None = None, steps: list[dict] | None = None, notes="") -> dict:
    """A layered button. held = {ms: actions} while you hold it; release_after = {ms: actions} on release
    na minstens ms milliseconden."""
    rotary = rotate_left is not None or rotate_right is not None

    def step(down_, up_, held_, release_):
        sets: dict[str, list] = {"down": list(down_), "up": list(up_)}
        if rotary:
            sets["rotate_left"] = list(rotate_left or [])
            sets["rotate_right"] = list(rotate_right or [])
        run_held = []
        for ms, acts in (held_ or {}).items():
            sets[str(ms)] = list(acts)
            run_held.append(int(ms))
        for ms, acts in (release_ or {}).items():
            sets[str(ms)] = list(acts)
        return {"action_sets": sets, "options": {"runWhileHeld": sorted(run_held)}}

    if steps:
        step_map = {str(i): step(s.get("down", ()), s.get("up", ()), s.get("held"), s.get("release_after"))
                    for i, s in enumerate(steps)}
    else:
        step_map = {"0": step(down, up, held, release_after)}
    return {
        "type": "button-layered",
        "style": {"layers": [canvas()] + layers},
        "options": {"stepProgression": "auto", "stepExpression": "", "rotaryActions": rotary,
                    "canModifyStyleInApis": False, "notes": notes},
        "feedbacks": [],
        "steps": step_map,
        "localVariables": [],
    }


def round_led(ids: Ids, name: str, color_expr: str, actions: list, notes="") -> dict:
    """Round button: only an LED, which shows the background colour of the button."""
    return button([box(ids, "LED", color=offline_led(color_expr), usage="color"),
                   text(ids, "Name", name, size=40, color=GREY_TEXT)], down=actions, notes=notes)


def offline_led(expr: str) -> E:
    return E(f"{c('sc_connected')} != 1 ? {LED_OFF:#x} : ({expr})")


def round_buttons(ids: Ids, work_page: int) -> dict[int, dict]:
    decoy, noise = c("sc_cm_decoy"), c("sc_cm_noise")
    warn = c("sc_missile_warn")

    def cm(var: str, low: str) -> str:
        return (f"{warn} == 1 ? (blink(300) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : "
                f"({var} == 0 ? {LED_REST:#x} : ({c(low)} == 1 ? {ORANGE:#x} : {GREEN_LED:#x}))")

    gear, vtol = c("sc_gear"), c("sc_vtol")
    doors = c("sc_has_doors")
    return {
        0: button([box(ids, "LED", color=E(
                f"{c('sc_connected')} != 1 ? {RED:#x} : ({c('sc_auto_page')} != 1 ? 0x0050ff : "
                f"({c('sc_op_mode')} != 'none' && {c('sc_op_mode')} != '' ? {YELLOW:#x} : 0x404040))"), usage="color"),
            text(ids, "Name", "MODE", size=40, color=GREY_TEXT)],
            down=[set_var(ids, "sc_auto_page", E("0")), set_page(ids, work_page)],
            notes="Automatic off and go to the work selector (page 9); AUTO switches it on again. Blue LED = manual"),
        1: round_led(ids, "GEAR",
                     f"{gear} === '' ? {LED_OFF:#x} : ({gear} == 2 ? (blink(400) ? {ORANGE:#x} : {LED_REST:#x}) : "
                     f"({gear} == 1 ? ({c('sc_gear_warn')} == 1 ? {RED_BRIGHT:#x} : {GREEN_LED:#x}) : {LED_REST:#x}))",
                     [key(ids, "gear")]),
        2: round_led(ids, "LIGHTS", f"{c('sc_lights')} == 1 ? {WARM_WHITE:#x} : {LED_REST:#x}", [key(ids, "lights")]),
        3: round_led(ids, "DOORS",
                     f"{doors} != 1 ? {LED_OFF:#x} : ({c('sc_doors_open')} == 1 ? ({c('sc_landed')} == 1 ? "
                     f"{GREEN_LED:#x} : (blink(400) ? {ORANGE:#x} : {LED_REST:#x})) : {LED_REST:#x})",
                     [key(ids, "doors")]),
        4: round_led(ids, "LOCK",
                     f"{doors} != 1 ? {LED_OFF:#x} : ({c('sc_doors_locked')} == 1 ? {GREEN_LED:#x} : {ORANGE_DARK:#x})",
                     [key(ids, "door_lock")]),
        5: round_led(ids, "VTOL",
                     f"{vtol} === '' ? {LED_OFF:#x} : ({vtol} == 2 ? (blink(400) ? {ORANGE:#x} : {LED_REST:#x}) : "
                     f"({vtol} == 1 ? {GREEN_LED:#x} : {LED_REST:#x}))", [key(ids, "vtol")]),
        6: round_led(ids, "DECOY", cm(decoy, "sc_cm_decoy_low"), [key(ids, "decoy")]),
        7: round_led(ids, "NOISE", cm(noise, "sc_cm_noise_low"), [key(ids, "noise")]),
    }


def encoder(ids: Ids, label: str, left: list, right: list, press: list) -> dict:
    return button([text(ids, "Name", label, size=40, color=GREY_TEXT)], down=press,
                  rotate_left=left, rotate_right=right, notes=label)


# In fader/slider mode the Razer draws nothing of the button images on the strips: only the fill, in the
# background colour of the top cell. Text about the strips is therefore also on a key
# (LIM on SPD · G, PWR on LASER, RANGE on the salvage MODULE key).
# The touch strips do not reach the top (256). The bridge puts the calibrated position in sc_strip_left/right
# (all the way up = 256); the texts and colours use that, the Razer draws the fill itself.
STRIP = {"sc_fader_left": "sc_strip_left", "sc_fader_right": "sc_strip_right"}


def strip_pct(var: str) -> str:
    return f"round({c(STRIP.get(var, var))} * 100 / 256)"


def limiter_color() -> str:
    f = c("sc_strip_left")
    return (f"{c('sc_on_foot')} == 1 || {c('sc_speed_limiter')} != 1 ? {GREY:#x} : "
            f"({c('sc_at_limit')} == 1 ? (blink(300) ? {WHITE:#x} : {GREY:#x}) : "
            f"({f} < 85 ? {GREEN:#x} : ({f} <= 170 ? {BLUE:#x} : {ORANGE:#x})))")


def salvage_strip_color() -> str:
    f, tractor = c("sc_strip_right"), f"{c('sc_salvage_sub')} == 2"
    return (f"{c('sc_op_mode')} != 'salvage' ? {GREY:#x} : ({tractor} ? "
            f"({f} < 85 ? 0x9fe8ff : ({f} <= 170 ? 0x30c8f0 : 0x00a0ff)) : "
            f"({f} < 85 ? {GREEN:#x} : ({f} <= 170 ? {BLUE:#x} : {PURPLE:#x})))")


def mining_strip_color() -> str:
    f = c("sc_strip_right")
    return (f"{c('sc_op_mode')} != 'mining' ? {GREY:#x} : "
            f"({f} < 85 ? {GREEN:#x} : ({f} <= 170 ? {YELLOW:#x} : {RED:#x}))")


def speed_limiter_strip(ids: Ids) -> dict[int, dict]:
    """Left strip = speed limiter. In fader mode the top cell colours the fill."""
    f = c("sc_strip_left")
    color = offline(limiter_color())
    cells = {0: [text(ids, "Name", "SPD", y=5, h=40, bold=True), text(ids, "Sub", "LIM", y=45, h=35, size=60)],
             1: [text(ids, "Pct", E(f"`${{round({f} * 100 / 256)}}%`"), y=20, h=60)],
             2: [text(ids, "State", E(f"{c('sc_speed_limiter')} == 1 ? 'ON' : 'OFF'"), y=20, h=60, size=60)]}
    return {row: button([box(ids, "Colour", color=color, usage="color")] + layers, notes="Speed limiter (slider)")
            for row, layers in cells.items()}


def empty_strip(ids: Ids) -> dict[int, dict]:
    return {row: button([box(ids, "Colour", color=DARK, usage="color")], notes="Right strip: free on this page")
            for row in range(3)}


# ---------------------------------------------------------------- reusable keys
def simple_key(ids: Ids, label: str, action: str | None, sub: str = "", *, color: Any = 0x2A2A2A,
               extra: list | None = None, greyed: str | None = None, active: str | None = None,
               hold: bool = False, notes="") -> dict:
    """Normal key: name (+ line below), tap = action. greyed/active are expressions.
    hold=True: the key in the game stays pressed while you hold the Razer key."""
    bg = f"{color:#x}" if isinstance(color, int) else str(color)
    if active:
        bg = f"{active} ? {YELLOW:#x} : ({bg})"
    if greyed:
        bg = f"{greyed} ? {OFFLINE:#x} : ({bg})"
    txt = WHITE if not active else E(f"{active} ? {BLACK:#x} : {WHITE:#x}")
    if greyed:
        txt = E(f"{greyed} ? {GREY:#x} : ({active + ' ? ' + f'{BLACK:#x} : {WHITE:#x}' if active else f'{WHITE:#x}'})")
    layers = [box(ids, "Background", usage="color", color=offline(bg))]
    if sub:
        layers += [text(ids, "Name", label, y=12, h=42, bold=True, color=txt),
                   text(ids, "Sub", sub, y=56, h=30, size=60, color=txt)]
    else:
        layers.append(text(ids, "Name", label, y=20, h=60, bold=True, color=txt))
    layers.append(overlay(ids))
    if hold and action:
        return button(layers, down=[http(ids, f"/key/{action}/down")] + list(extra or []),
                      up=[http(ids, f"/key/{action}/up")], notes=notes or label)
    down = ([key(ids, action)] if action else []) + list(extra or [])
    return button(layers, down=down, notes=notes or label)


def status_key(ids: Ids, label: str, value: Any, color: Any, *, value_color: Any = WHITE, action: str | None = None,
               notes="") -> dict:
    """Key that mainly shows a value (large), with the name small above it."""
    layers = [box(ids, "Background", usage="color", color=offline(color if isinstance(color, str) else f"{color:#x}")),
              text(ids, "Name", label, y=4, h=22, size=70, color=GREY_TEXT),
              text(ids, "Value", value, y=28, h=52, bold=True, color=value_color),
              overlay(ids, touch=action is not None)]
    return button(layers, down=[key(ids, action)] if action else [], notes=notes or label)


def toggle_key(ids: Ids, label: str, var: str, action: str, on_text="ON", off_text="OFF", notes="") -> dict:
    on = f"{c(var)} == 1"
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{on} ? {GREEN:#x} : 0x2a2a2a")),
         text(ids, "Name", label, y=10, h=40, bold=True),
         text(ids, "State", E(f"{on} ? '{on_text}' : '{off_text}'"), y=54, h=30, size=60,
              color=E(f"{on} ? {WHITE:#x} : {GREY_TEXT:#x}")),
         overlay(ids)],
        down=[key(ids, action)], notes=notes or label)


def mode_key(ids: Ids, label: str, op_mode: str, action: str, page: int, *, can: str | None = None,
             sub_reset: str | None = None, sub="MODE") -> dict:
    """Choose an industrial mode: key to the game, set sc_op_mode, go to the page."""
    extra = [set_var(ids, "sc_op_mode", op_mode)]
    if sub_reset:
        extra.append(set_var(ids, sub_reset, E("1")))  # a mode always starts on module 1
    extra.append(set_page(ids, page))
    return simple_key(ids, label, action, sub, color=0x2A3A4A, extra=extra,
                      greyed=f"{c(can)} != 1" if can else None, active=f"{c('sc_op_mode')} == '{op_mode}'",
                      notes=f"{label}: mode on and go to page {page}")


def base_page() -> E:
    """The page that belongs to the game state, without a work mode (same rules as the bridge).
    If the bridge does not know (no ship, no master mode, game off), then ON FOOT."""
    mm = c("sc_master_mode")
    return E(f"{c('sc_on_foot')} == 1 ? 1 : ({c('sc_in_turret')} == 1 ? 4 : ({mm} == 'NAV' ? 3 : "
             f"(({mm} == 'SCM' || {mm} == 'STEALTH' || {c('sc_vehicle_type')} == 'ground') ? 2 : 1)))")


def auto_key(ids: Ids) -> dict:
    """AUTO: work mode off in the game, clear sc_op_mode and let the Razer follow automatically again.
    Amber while the automatic mode is off (after the MODE button)."""
    auto = f"{c('sc_auto_page')} == 1"
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{auto} ? 0x1f3a2a : {ORANGE:#x}")),
         text(ids, "Name", "AUTO", y=12, h=42, bold=True),
         text(ids, "Sub", E(f"{auto} ? 'follows game' : 'manual'"), y=56, h=30, size=60,
              color=E(f"{auto} ? {GREY_TEXT:#x} : {WHITE:#x}")),
         overlay(ids)],
        down=[key(ids, "auto_mode"), set_var(ids, "sc_op_mode", "none"), set_var(ids, "sc_auto_page", E("1")),
              set_page(ids, base_page())],
        notes="Default operator mode of the master mode (the bridge chooses: SCM = GUNS, NAV = QUANTUM) "
              "and the Razer follows the game automatically again")


def engines_key(ids: Ids) -> dict:
    eng = f"{c('sc_pwr_engines')} == 1"
    return button(
        [box(ids, "Background", usage="color", color=offline(sys_color("sc_sys_engines", f"{eng} ? {DARK:#x} : {GREY:#x}"))),
         fill_bar(ids, "Boost", c("sc_boost_pct"), 6, 88, 40, 94, E(
             f"{c('sc_boost_engaged')} == 1 ? {BLUE_BRIGHT:#x} : ({c('sc_boost_critical')} == 1 ? {ORANGE:#x} : {BLUE:#x})"),
             enabled=E(eng)),
         box(ids, "Boost border", color=TRANSPARENT, border_width=E(
             f"{c('sc_boost_engaged')} == 1 && blink(150) ? 4 : 0"), border_color=BLUE_BRIGHT),
         text(ids, "Name", "THRUST", y=4, h=34, bold=True),
         text(ids, "State", E(f"{eng} ? `BOOST ${{{c('sc_boost_pct')}}}%` : 'OFF'"), y=55, h=30, size=50),
         overlay(ids)],
        down=[key(ids, "engines")], notes="Tap = engines on/off; fill = boost reserve")


def shield_hull_key(ids: Ids) -> dict:
    """SHD | HULL. Without shield faces (LIVE, small ships): shield left, hull right.
    With at least two faces (from 5.0, larger ships): the faces around it, hull in the middle."""
    has_s, has_h = c("sc_has_shields"), c("sc_has_hull")
    shields_on = f"{c('sc_pwr_shields')} == 1"
    sides = f"{has_s} == 1 && {c('sc_shield_back')} !== ''"
    simple = f"!({sides})"
    hull_color = (f"{c('sc_hull_state')} == 2 ? (blink(300) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : "
                  f"({pct_color(c('sc_hull_pct'))})")

    def side_bar(name, var, horizontal, fixed_pos):
        v = c(var)
        p = f"max(0, min(100, {v} === '' ? 0 : {v}))"
        color = E(f"{shields_on} ? ({pct_color(v)}) : {GREY:#x}")
        on = E(f"{sides} && {v} !== ''")
        if horizontal:   # front (top) and back (bottom): width grows from the middle
            return box(ids, name, x=E(f"50 - 22 * {p} / 100"), y=fixed_pos, w=E(f"44 * {p} / 100"), h=10,
                       color=color, enabled=on)
        return box(ids, name, x=fixed_pos, y=E(f"50 - 22 * {p} / 100"), w=10, h=E(f"44 * {p} / 100"),
                   color=color, enabled=on)

    return button(
        [box(ids, "Background", usage="color", color=offline(sys_color("sc_sys_shields", f"{DARK:#x}"))),
         # --- simple: shield left, hull right ---
         fill_bar(ids, "Shield", E(f"{has_s} == 1 ? {c('sc_shield_pct')} : ({shields_on} ? 100 : 0)"), 6, 42, 26, 94,
                  E(f"{shields_on} ? ({has_s} == 1 ? ({pct_color(c('sc_shield_pct'))}) : {BLUE:#x}) : {GREY:#x}"),
                  enabled=E(simple)),
         fill_bar(ids, "Hull", E(f"{has_h} == 1 ? {c('sc_hull_pct')} : 0"), 52, 42, 26, 94, E(hull_color),
                  enabled=E(simple)),
         text(ids, "Name", "SHLD | HULL", y=2, h=22, size=50, bold=True, enabled=E(simple)),
         text(ids, "Shield text", E(f"{shields_on} ? ({has_s} == 1 ? `${{{c('sc_shield_pct')}}}` : 'ON') : 'OFF'"),
              x=6, y=50, w=42, h=26, size=50, enabled=E(simple)),
         text(ids, "Hull text", E(f"{has_h} == 1 ? `${{{c('sc_hull_pct')}}}` : '—'"), x=52, y=50, w=42, h=26,
              size=50, enabled=E(simple)),
         # --- with faces: front/back/left/right around it, hull in the middle ---
         side_bar("Shield front", "sc_shield_front", True, 4),
         side_bar("Shield back", "sc_shield_back", True, 86),
         side_bar("Shield left", "sc_shield_left", False, 4),
         side_bar("Shield right", "sc_shield_right", False, 86),
         box(ids, "Hull frame", x=22, y=20, w=56, h=60, color=0x101010, enabled=E(sides)),
         fill_bar(ids, "Hull middle", E(f"{has_h} == 1 ? {c('sc_hull_pct')} : 0"), 22, 56, 20, 80, E(hull_color),
                  enabled=E(sides)),
         text(ids, "Hull number", E(f"{has_h} == 1 ? `${{{c('sc_hull_pct')}}}` : 'HULL'"), x=22, y=34, w=56, h=32,
              bold=True, enabled=E(sides)),
         overlay(ids)],
        down=[key(ids, "shields")],
        notes="Tap = shields on/off. With shield faces: faces around, hull in the middle; otherwise shield | hull")


def landing_key(ids: Ids) -> dict:
    """Request landing (ATC), with what you want to see while landing: landed or the altitude."""
    landed, alt, gear = c("sc_landed"), c("sc_radar_alt"), c("sc_gear")
    return button(
        [box(ids, "Background", usage="color", color=offline(
            f"{landed} == 1 ? {GREEN:#x} : ({gear} == 1 ? 0x1f3a2a : 0x2a2a2a)")),
         text(ids, "Name", "LANDING", y=8, h=36, bold=True),
         text(ids, "Info", E(f"{landed} == 1 ? 'LANDED' : ({alt} === '' ? 'request' : `${{{alt}}} m`)"),
              y=50, h=30, size=60, color=E(f"{landed} == 1 ? {WHITE:#x} : {GREY_TEXT:#x}")),
         text(ids, "Gear", E(f"{gear} == 1 ? 'GEAR ↓' : ''"), x=50, y=84, w=46, h=14, size=60,
              color=GREEN_LED, halign="right"),
         overlay(ids)],
        down=[key(ids, "landing_atc")], notes="Tap = request landing (ATC); shows altitude or 'landed'")


def cm_key(ids: Ids) -> dict:
    def cm_color(var: str, low: str) -> str:
        return f"{c(var)} == 0 ? {GREY_TEXT:#x} : ({c(low)} == 1 ? {ORANGE:#x} : {GREEN_LED:#x})"

    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         box(ids, "Panic border", color=TRANSPARENT, border_width=E("$(this:actions_running) ? 6 : 0"),
             border_color=WHITE),
         text(ids, "Decoy", E(f"`D ${{{c('sc_cm_decoy')}}}`"), y=4, h=42, bold=True,
              color=E(cm_color("sc_cm_decoy", "sc_cm_decoy_low"))),
         text(ids, "Noise", E(f"`N ${{{c('sc_cm_noise')}}}`"), y=50, h=42, bold=True,
              color=E(cm_color("sc_cm_noise", "sc_cm_noise_low"))),
         text(ids, "Panic", "PANIC", x=50, y=86, w=48, h=12, size=25, color=WHITE, halign="right",
              enabled=E("$(this:actions_running)")),
         overlay(ids, missile=True)],
        down=[key(ids, "panic"), wait(ids, 1000)], notes="Tap = PANIC (decoy burst + noise)")


def fuel_key(ids: Ids) -> dict:
    h2, qt = c("sc_h2_pct"), c("sc_qt_fuel_pct")

    def fuel_color(var: str, base: int) -> str:
        return f"{var} < 10 ? (blink(400) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : ({var} < 25 ? {ORANGE:#x} : {base:#x})"

    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         fill_bar(ids, "H2", h2, 8, 38, 22, 94, E(fuel_color(h2, BLUE))),
         fill_bar(ids, "QT", E(f"{qt} === '' ? 0 : {qt}"), 54, 38, 22, 94, E(fuel_color(qt, PURPLE))),
         text(ids, "H2 name", "H2", x=4, y=2, w=46, h=20, size=40, bold=True),
         text(ids, "QT name", "QT", x=50, y=2, w=46, h=20, size=40, bold=True),
         text(ids, "H2 number", c("sc_h2_pct"), x=8, y=55, w=38, h=24, size=40),
         text(ids, "QT number", E(f"{qt} === '' ? '—' : `${{{qt}}}`"), x=54, y=55, w=38, h=24, size=40),
         overlay(ids, touch=False)],
        notes="H2 left, quantum fuel right (LIVE sends no quantum fuel)")


def rad_drugs_key(ids: Ids) -> dict:
    """Radiation (REM/s) left, drugs (%) right, each half in its own colour with the limits it had on its own key: radiation
    amber when there is some and flashing red above the threshold (sc_rad_level), drugs yellow from 30% and
    flashing red from 50% (sc_drugs_level)."""
    rad, drugs = c("sc_radiation"), c("sc_drugs")
    rl, dl = c("sc_rad_level"), c("sc_drugs_level")

    def half(lv: str, warn: int) -> str:
        return f"{lv} >= 2 ? (blink(400) ? {RED:#x} : {RED_DARK:#x}) : ({lv} == 1 ? {warn:#x} : {DARK:#x})"

    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         box(ids, "RAD back", x=0, w=50, color=offline(half(rl, ORANGE))),
         box(ids, "DRUGS back", x=50, w=50, color=offline(half(dl, YELLOW))),
         box(ids, "Divider", x=49, y=10, w=2, h=80, color=GREY),
         text(ids, "RAD name", "RAD", x=2, y=3, w=46, h=20, size=40, bold=True,
              color=E(f"{rl} >= 1 ? {WHITE:#x} : {GREY_TEXT:#x}")),
         text(ids, "DRUGS name", "DRUGS", x=52, y=3, w=46, h=20, size=40, bold=True,
              color=E(f"{dl} == 1 ? {BLACK:#x} : {GREY_TEXT:#x}")),
         text(ids, "RAD number", E(f"{rad} < 10 ? `${{round({rad} * 10) / 10}}` : `${{round({rad})}}`"),
              x=2, y=26, w=46, h=44, size=70, bold=True),
         text(ids, "RAD unit", "REM/s", x=2, y=72, w=46, h=20, size=30,
              color=E(f"{rl} >= 1 ? {WHITE:#x} : {GREY_TEXT:#x}")),
         text(ids, "DRUGS number", E(f"`${{round({drugs})}}%`"), x=52, y=26, w=46, h=44, size=70, bold=True,
              color=E(f"{dl} == 1 ? {BLACK:#x} : {WHITE:#x}")),
         overlay(ids, touch=False)],
        notes="Radiation left in REM/s (amber = there is radiation, flashing red = above the threshold); "
              "drugs right in % (yellow from 30%, flashing red from 50%)")


def food_key(ids: Ids) -> dict:
    """Nutrition left, hydration right: a bar and the number each, as the game's HUD shows them (sc_hunger,
    sc_thirst); orange below 30%, flashing red below 15% (the panel's limits)."""
    food, drink = c("sc_hunger"), c("sc_thirst")

    def color(var: str, base: int) -> str:
        return (f"{var} === '' ? {base:#x} : ({var} < 15 ? (blink(400) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : "
                f"({var} < 30 ? {ORANGE:#x} : {base:#x}))")

    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         fill_bar(ids, "FOOD", E(f"{food} === '' ? 0 : {food}"), 8, 38, 22, 94, E(color(food, GREEN))),
         fill_bar(ids, "DRINK", E(f"{drink} === '' ? 0 : {drink}"), 54, 38, 22, 94, E(color(drink, BLUE))),
         text(ids, "FOOD name", "FOOD", x=2, y=2, w=48, h=20, size=40, bold=True),
         text(ids, "DRINK name", "DRINK", x=50, y=2, w=48, h=20, size=40, bold=True),
         text(ids, "FOOD number", E(f"{food} === '' ? '—' : `${{round({food})}}%`"), x=4, y=52, w=46, h=26, size=50,
              bold=True),
         text(ids, "DRINK number", E(f"{drink} === '' ? '—' : `${{round({drink})}}%`"), x=50, y=52, w=46, h=26,
              size=50, bold=True),
         overlay(ids, touch=False)],
        notes="Nutrition left, hydration right, as the game shows them (orange below 30%, flashing red below 15%)")


def missile_warn_key(ids: Ids) -> dict:
    w = c("sc_missile_warn")
    return button(
        [box(ids, "Background", usage="color", color=offline(
            f"{w} == 1 ? (blink(300) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : {DARK:#x}")),
         text(ids, "Name", "MISSILES", y=12, h=40, bold=True, color=E(f"{w} == 1 ? {WHITE:#x} : {GREY:#x}")),
         text(ids, "Sub", E(f"{w} == 1 ? 'INCOMING' : 'none'"), y=54, h=30, size=60,
              color=E(f"{w} == 1 ? {WHITE:#x} : {GREY:#x}")),
         overlay(ids, touch=False)],
        notes="Missile warning (misl lamp); status only")


def module_key(ids: Ids, sub_var: str, strip_label: str | None = None, strip_color: str | None = None) -> dict:
    """Switch MODULE: key to the game and sc_*_sub between 1 and 2; yellow on module 2.
    strip_label: also show the position of the right strip (the strips themselves show no text)."""
    m2 = f"{c(sub_var)} == 2"
    name_y, name_h = (28, 38) if strip_label else (36, 44)
    layers = [box(ids, "Background", usage="color", color=offline(f"{m2} ? {YELLOW:#x} : 0x2a3a2a")),
              text(ids, "Name", "MODULE", y=4 if strip_label else 6, h=24 if strip_label else 28, size=80,
                   color=E(f"{m2} ? {BLACK:#x} : {GREY_TEXT:#x}")),
              text(ids, "Module", E(f"{m2} ? {c('sc_module2_name')} : {c('sc_module1_name')}"), y=name_y, h=name_h,
                   bold=True, color=E(f"{m2} ? {BLACK:#x} : {WHITE:#x}"))]
    if strip_label:
        layers.append(text(ids, "Strip", E(f"`{strip_label} ${{{strip_pct('sc_fader_right')}}}%`"), x=4, y=70, w=92,
                           h=24, size=70, bold=True, color=E(f"{m2} ? {BLACK:#x} : ({strip_color})")))
    return button(
        layers + [overlay(ids)],
        down=[key(ids, "switch_mining_laser"), set_var(ids, sub_var, E(f"{m2} ? 1 : 2"))],
        notes="Switches between module 1 and 2 (names from ships.yaml)")


def laser_key(ids: Ids) -> dict:
    """LASER on/off, with the power of the right strip below it (the strip itself shows no text)."""
    return button(
        [box(ids, "Background", usage="color", color=offline("0x3a2a1a")),
         text(ids, "Name", "LASER", y=12, h=42, bold=True),
         text(ids, "Power", E(f"`PWR ${{{strip_pct('sc_fader_right')}}}%`"), y=56, h=30, size=60, bold=True,
              color=E(mining_strip_color())),
         overlay(ids)],
        down=[key(ids, "laser")], notes="Tap = mining laser on/off; PWR = position of the right strip")


def power_key(ids: Ids) -> dict:
    armed = "$(this:step) == 2"
    on = f"{c('sc_pwr_main')} == 1"
    return button(
        [box(ids, "Background", usage="color", color=offline(
            f"{armed} ? (blink(300) ? {ORANGE:#x} : {ORANGE_DARK:#x}) : ({sys_color('sc_sys_power', f'{on} ? {GREEN:#x} : {GREY:#x}')})")),
         text(ids, "Name", "POWER", y=8, h=40, bold=True),
         text(ids, "State", E(f"{armed} ? 'CONFIRM?' : ({on} ? 'ON' : 'OFF')"), y=52, h=36, size=60),
         overlay(ids)],
        steps=[{"down": [wait(ids, 3000), set_step(ids, 1)]},   # tap 1: arm, back after 3 s
               {"down": [key(ids, "power")]}],                   # tap 2: really switch
        notes="2-step: tap 1 arms, tap 2 switches power")


def weapons_key(ids: Ids) -> dict:
    total, ready = c("sc_weapons_total"), c("sc_weapons_ready")
    wpn_on = f"{c('sc_pwr_weapons')} == 1"
    bg = (f"!({wpn_on}) ? {GREY:#x} : ({c('sc_weapons_low')} == 1 ? {ORANGE:#x} : "
          f"({total} > 0 && {ready} == {total} ? {GREEN:#x} : {ORANGE:#x}))")
    layers = [box(ids, "Background", usage="color", color=offline(sys_color("sc_sys_weapons", bg))),
              text(ids, "Name", "WEAPONS", y=4, h=28, bold=True),
              text(ids, "Count", E(f"!({wpn_on}) ? 'OFF' : ({c('sc_weapons_low')} == 1 ? 'RELOAD' : "
                                    f"`${{{ready}}}/${{{total}}}`)"), y=32, h=34, size=60)]
    n = f"max(1, min(8, {total}))"
    for i in range(1, 9):
        w = c(f"sc_wpn{i}")
        layers.append(box(ids, f"Weapon {i}", x=E(f"6 + ({i} - 1) * 88 / {n}"), y=72, w=E(f"88 / {n} - 2"), h=20,
                          enabled=E(f"{w} >= 0 && {i} <= {n}"),
                          color=E(f"{w} == 2 ? {GREEN_LED:#x} : ({w} == 1 ? {YELLOW:#x} : {GREY:#x})"),
                          border_width=1, border_color=BLACK))
    layers.append(overlay(ids))
    return button(layers, down=[key(ids, "weapons")], notes="Tap = weapon power; blocks: green ready, yellow not ready")


def speed_g_key(ids: Ids) -> dict:
    g, gmax = c("sc_g"), c("sc_g_max")
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         box(ids, "G-safe border", color=TRANSPARENT, border_width=3,
             border_color=E(f"{c('sc_gsafe')} == 1 ? {GREEN:#x} : {GREY:#x}")),
         text(ids, "Speed", c("sc_speed"), y=6, h=46, bold=True),
         text(ids, "Unit", "m/s", y=48, h=16, size=40, color=GREY_TEXT),
         text(ids, "G", E(f"`G ${{{g}}}`"), y=66, h=28, size=60, color=E(
             f"{g} == '!!' ? {RED_BRIGHT:#x} : ({gmax} > 0 && {g} >= {gmax} ? {RED_BRIGHT:#x} : "
             f"({gmax} > 0 && {g} >= 0.75 * {gmax} ? {ORANGE:#x} : {WHITE:#x}))")),
         text(ids, "G-safe", "G-SAFE", x=50, y=4, w=46, h=14, size=30, color=GREEN, halign="right",
              enabled=E(f"{c('sc_gsafe')} == 1")),
         text(ids, "Limiter", E(f"`LIM ${{{strip_pct('sc_fader_left')}}}%`"), x=4, y=4, w=46, h=14, size=30,
              halign="left", color=E(limiter_color())),
         overlay(ids)],
        down=[key(ids, "gsafe")], notes="Tap = G-safe on/off; LIM = position of the left strip (speed limiter)")


def cpl_gmb_key(ids: Ids) -> dict:
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         box(ids, "Coupled", y=0, h=50, color=offline(f"{c('sc_coupled')} == 1 ? {GREEN:#x} : {ORANGE:#x}")),
         box(ids, "Gimbal", y=50, h=50, color=offline(f"{c('sc_gimbal_lock')} == 1 ? {BLUE:#x} : {GREEN:#x}")),
         text(ids, "Coupled text", E(f"{c('sc_coupled')} == 1 ? 'COUPLED' : 'DECOUPLED'"), y=5, h=40, size=50, bold=True),
         text(ids, "Gimbal text", E(f"{c('sc_gimbal_lock')} == 1 ? 'LOCKED' : 'GIMBAL'"), y=55, h=40, size=50, bold=True),
         overlay(ids, touch=False)],
        notes="Status only; controlled on the HOTAS")


def caution_key(ids: Ids) -> dict:
    lvl, ack = c("sc_caution_level"), c("sc_caution_ack")
    flash = f"{c('sc_caution_flashing')} == 1 && {ack} != 1"
    return button(
        [box(ids, "Background", usage="color", color=offline(
            f"{lvl} == 2 ? ({flash} && blink(400) ? {RED_DARK:#x} : {RED:#x}) : "
            f"({lvl} == 1 ? ({flash} && blink(400) ? {ORANGE_DARK:#x} : {ORANGE:#x}) : {DARK:#x})")),
         text(ids, "Text", c("sc_caution_text"), y=20, h=56, bold=True,
              color=E(f"{lvl} == 0 ? {GREY_TEXT:#x} : {WHITE:#x}")),
         text(ids, "Header", "CAUTION", y=2, h=16, size=30, color=GREY_TEXT),
         text(ids, "Count", c("sc_caution_count"), x=70, y=80, w=26, h=18, size=40, halign="right",
              enabled=E(f"{c('sc_caution_count')} > 1")),
         overlay(ids)],
        down=[set_var(ids, "sc_caution_ack", E("1"))], notes="Tap = acknowledge (stops the flashing)")


def exit_key(ids: Ids) -> dict:
    arm = c("sc_eject_armed")
    return button(
        [box(ids, "Background", usage="color", color=offline(
            f"{c('sc_seated')} != 1 ? {GREY:#x} : ({arm} == 2 ? (blink(250) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : "
            f"({arm} == 1 ? {ORANGE:#x} : 0x2a2a2a))")),
         text(ids, "Top", E(f"{arm} >= 1 ? 'RELEASE =' : 'EXIT'"), y=10, h=40, bold=True),
         text(ids, "Bottom", E(f"{arm} == 2 ? 'EJECT' : ({arm} == 1 ? 'EXIT' : 'hold = EJECT')"), y=52, h=34, size=60),
         overlay(ids)],
        down=[set_var(ids, "sc_eject_armed", E("1"))],
        up=[set_var(ids, "sc_eject_armed", E("0")), key(ids, "exit")],
        held={1500: [set_var(ids, "sc_eject_armed", E("2"))]},
        release_after={1501: [set_var(ids, "sc_eject_armed", E("0")), key(ids, "eject")]},
        notes="Short = exit seat, hold longer than 1.5 s and release = EJECT")


def quantum_key(ids: Ids) -> dict:
    ph, qt = c("sc_qt_phase"), c("sc_qt_fuel_pct")
    armed = "$(this:step) == 2"
    bg = (f"{ph} == 0 ? {GREY:#x} : ({ph} == 1 ? (blink(1000) ? {ORANGE:#x} : {ORANGE_DARK:#x}) : "
          f"({ph} == 2 ? ({armed} && blink(300) ? 0x0a5020 : {GREEN:#x}) : ({ph} == 3 ? (blink(300) ? {RED:#x} : {RED_DARK:#x}) : "
          f"0x123a5a)))")
    fill = f"{qt} === '' ? 0 : {qt}"
    return button(
        [box(ids, "Background", usage="color", color=offline(bg)),
         fill_bar(ids, "QT fill", E(fill), 84, 12, 6, 94,
                  E(f"{ph} == 4 && blink(150) ? {WHITE:#x} : {PURPLE:#x}"), enabled=E(f"{qt} !== ''")),
         text(ids, "Name", "QUANTUM", x=2, w=80, y=8, h=34, bold=True),
         text(ids, "Phase", E(f"{armed} ? 'TAP AGAIN' : ({ph} == 0 ? 'SCM' : ({ph} == 1 ? 'SPOOLING' : "
                              f"({ph} == 2 ? 'READY' : ({ph} == 3 ? 'PROBLEM' : 'IN TRAVEL'))))"),
              x=2, w=80, y=50, h=30, size=60),
         overlay(ids)],
        steps=[{"down": [key(ids, "quantum_spool"), wait(ids, 3000), set_step(ids, 1)]},
               {"down": [key(ids, "quantum_start")]}],
        notes="2-step: tap 1 arms quantum, tap 2 jumps (phase colour from sc_qt_phase)")


def health_key(ids: Ids, label: str, var: str, unit: str, *, warn: float, crit: float, action: str | None = None) -> dict:
    v = c(var)
    color = f"{v} < {crit} ? (blink(400) ? {RED:#x} : {RED_DARK:#x}) : ({v} < {warn} ? {ORANGE:#x} : {DARK:#x})"
    return status_key(ids, label, E(f"`${{round({v})}}{unit}`"), color, action=action, notes=label)


# ---------------------------------------------------------------- fixed parts
def common(ids: Ids, controls: dict, right_strip: dict[int, dict] | None, right_knobs: list[dict | None]):
    def put(r, col, ctl):
        controls.setdefault(str(r), {})[str(col)] = ctl

    put(0, 0, encoder(ids, "TARGET", [key(ids, "target_prev")], [key(ids, "target_next")], [key(ids, "closest_hostile")]))
    put(1, 0, encoder(ids, "ZOOM", [key(ids, "zoom_out")], [key(ids, "zoom_in")], [key(ids, "zoom_reset")]))
    put(2, 0, encoder(ids, "free", [], [], []))
    for r, knob in enumerate(right_knobs):
        put(r, 7, knob if knob else encoder(ids, "free", [], [], []))
    for r, ctl in speed_limiter_strip(ids).items():
        put(r, 1, ctl)
    for r, ctl in (right_strip or empty_strip(ids)).items():
        put(r, 6, ctl)
    for col, ctl in round_buttons(ids, work_page=9).items():
        put(3, col, ctl)


def grid(keys: dict[tuple[int, int], dict]) -> dict:
    controls: dict[str, dict[str, dict]] = {}
    for (r, col), ctl in keys.items():
        controls.setdefault(str(r), {})[str(col)] = ctl
    return controls


def right_strip(ids: Ids, label: str, color_expr: str, value_expr: str, notes: str) -> dict[int, dict]:
    cells = {0: [text(ids, "Name", label, y=8, h=40, size=70, bold=True)],
             1: [text(ids, "Value", E(value_expr), y=20, h=60)],
             2: []}
    return {row: button([box(ids, "Colour", color=offline(color_expr), usage="color")] + layers, notes=notes)
            for row, layers in cells.items()}


def altitude_key(ids: Ids) -> dict:
    """ALTITUDE: radar altitude large, vertical speed below it (red when descending fast). Status only."""
    alt, vs = c("sc_radar_alt"), c("sc_vspeed")
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         text(ids, "Name", "ALTITUDE", y=4, h=22, size=70, color=GREY_TEXT),
         text(ids, "Value", E(f"{alt} === '' ? '—' : `${{{alt}}}`"), y=24, h=40, bold=True),
         text(ids, "Descent", E(f"{vs} === '' ? '' : `${{{vs}}} m/s`"), y=66, h=28, size=60, color=E(
             f"{vs} < -15 ? {RED_BRIGHT:#x} : ({vs} < -5 ? {ORANGE:#x} : {GREY_TEXT:#x})")),
         overlay(ids, touch=False)],
        notes="Altitude: radar altitude and vertical speed (status only)")


def op_mode_name() -> E:
    """sc_op_mode in the game's words (the values themselves stay internal: none, missile, ...)."""
    op = c("sc_op_mode")
    return E(f"{op} == 'missile' ? 'MISSILES' : ({op} == 'salvage' ? 'SALVAGE' : ({op} == 'mining' ? 'MINING' : "
             f"({op} == 'refuel' ? 'REFUEL' : ({op} == 'scan' ? 'SCAN' : 'NONE'))))")


def info_row(ids: Ids, third: dict) -> dict[tuple[int, int], dict]:
    """Bottom row, the same everywhere: SHD | HULL, SPD · G, H2 | QT or MISL, CAUTION."""
    return {(2, 2): shield_hull_key(ids), (2, 3): speed_g_key(ids), (2, 4): third, (2, 5): caution_key(ids)}


# ---------------------------------------------------------------- pages
def page_on_foot(ids: Ids) -> dict:
    o2, helmet = c("sc_o2"), c("sc_helmet")
    keys = {
        (0, 2): button([box(ids, "Background", usage="color", color=offline(
                    f"{o2} < 25 ? (blink(400) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : ({helmet} == 1 ? {GREEN:#x} : {RED:#x})")),
                        text(ids, "Name", "HELMET", y=10, h=40, bold=True),
                        text(ids, "O2", E(f"`O2 ${{round({o2})}}%`"), y=54, h=30, size=60),
                        overlay(ids)], down=[key(ids, "helmet")], notes="Helmet on/off: green = on, red = off, flashes on low oxygen"),
        (0, 3): toggle_key(ids, "FLASHLIGHT", "sc_flashlight", "flashlight",
                           notes="Flashlight: green = on, as the bridge counts the presses (the game does not report it)"),
        (0, 4): simple_key(ids, "VISOR", "visor_wipe", "wipe"),
        (0, 5): simple_key(ids, "mobiGlas", "mobiglas"),
        (1, 2): rad_drugs_key(ids),                  # radiation and drugs on one key (Manuel, 25-12-2026)
        (1, 3): food_key(ids),                       # nutrition and hydration, as the game's HUD shows them
        (1, 4): simple_key(ids, "HOLSTER", "holster", "weapon"),
        (1, 5): simple_key(ids, "INVENTORY", "inventory"),
        (2, 2): health_key(ids, "HEALTH", "sc_health", "%", warn=60, crit=30),
        (2, 3): health_key(ids, "OXYGEN", "sc_o2", "%", warn=40, crit=25),
        (2, 4): status_key(ids, "TEMP", E(f"`${{round({c('sc_suit_temp')})}}°`"), DARK),
        (2, 5): emotes_key(ids),
    }
    controls = grid(keys)
    common(ids, controls, None, [None, None, None])
    return controls


def page_scm(ids: Ids) -> dict:
    keys = {
        (0, 2): power_key(ids), (0, 3): engines_key(ids), (0, 4): weapons_key(ids), (0, 5): landing_key(ids),
        (1, 2): mode_key(ids, "MISSILES", "missile", "missile_mode", 7), (1, 3): cm_key(ids), (1, 4): cpl_gmb_key(ids),
        (1, 5): exit_key(ids),
        **info_row(ids, fuel_key(ids)),
    }
    controls = grid(keys)
    common(ids, controls, None, [
        encoder(ids, "SHIELD F/B", [key(ids, "shield_back")], [key(ids, "shield_front")], [key(ids, "shield_reset")]),
        encoder(ids, "SHIELD L/R", [key(ids, "shield_left")], [key(ids, "shield_right")], [key(ids, "shield_reset")]),
        encoder(ids, "MISSILES", [key(ids, "missiles_less")], [key(ids, "missiles_more")], [key(ids, "missile_type")]),
    ])
    return controls


def page_nav(ids: Ids) -> dict:
    keys = {
        (0, 2): quantum_key(ids),
        (0, 3): simple_key(ids, "PING", "radar_ping", "radar"),
        (0, 4): simple_key(ids, "STARMAP", "starmap"),
        (0, 5): simple_key(ids, "ROUTE", "clear_route", "clear"),
        (1, 2): toggle_key(ids, "CRUISE", "sc_cruise", "cruise"),
        (1, 3): toggle_key(ids, "PROX", "sc_prox", "prox_assist", notes="Proximity assist"),
        (1, 4): altitude_key(ids),
        (1, 5): mode_key(ids, "SCAN", "scan", "scan_mode", 10, sub="→ 10"),
        **info_row(ids, fuel_key(ids)),
    }
    controls = grid(keys)
    common(ids, controls, None, [
        encoder(ids, "SCAN", [key(ids, "scan_min")], [key(ids, "scan_plus")], [key(ids, "scan_reset")]), None, None])
    return controls


def ground_speed_key(ids: Ids) -> dict:
    kmh = c("sc_speed_kmh")
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         text(ids, "Name", "SPEED", y=4, h=22, size=70, color=GREY_TEXT),
         text(ids, "Value", E(f"{kmh} === '' ? '—' : `${{{kmh}}}`"), y=26, h=46, bold=True),
         text(ids, "Unit", "km/h", y=72, h=20, size=50, color=GREY_TEXT),
         overlay(ids, touch=False)],
        notes="Speed in km/h (status only)")


def ground_fuel_key(ids: Ids) -> dict:
    h2 = c("sc_h2_pct")
    color = f"{h2} < 10 ? (blink(400) ? {RED_BRIGHT:#x} : {RED_DARK:#x}) : ({h2} < 25 ? {ORANGE:#x} : {BLUE:#x})"
    return button(
        [box(ids, "Background", usage="color", color=offline(f"{DARK:#x}")),
         fill_bar(ids, "Fuel", E(f"{h2} === '' ? 0 : {h2}"), 8, 84, 24, 94, E(color)),
         text(ids, "Name", "FUEL", x=4, y=2, w=92, h=20, size=40, bold=True),
         text(ids, "Number", E(f"{h2} === '' ? '—' : `${{{h2}}}%`"), y=46, h=30, size=60),
         overlay(ids, touch=False)],
        notes="Fuel (hydrogen), if the vehicle reports it")


def page_ground(ids: Ids) -> dict:
    """Ground vehicles, gravlev bikes and boats: no quantum, gear or eject; horn and auto braking instead."""
    keys = {
        (0, 2): power_key(ids), (0, 3): engines_key(ids), (0, 4): weapons_key(ids),
        (0, 5): toggle_key(ids, "LIGHTS", "sc_lights", "lights", notes="Headlights"),
        (1, 2): simple_key(ids, "HORN", "horn", hold=True, notes="Horn: sounds while you hold the key"),
        (1, 3): simple_key(ids, "AUTO BRAKE", "auto_brake", "on idle",
                           notes="Auto braking when you let go of the throttle, on or off"),
        (1, 4): toggle_key(ids, "DOORS", "sc_doors_open", "doors", "OPEN", "CLOSED"),
        (1, 5): simple_key(ids, "EXIT", "exit", "seat"),
        (2, 2): shield_hull_key(ids), (2, 3): ground_speed_key(ids), (2, 4): ground_fuel_key(ids),
        (2, 5): caution_key(ids),
    }
    controls = grid(keys)
    common(ids, controls, None, [None, None, None])
    return controls


def page_turret(ids: Ids) -> dict:
    keys = {
        (0, 2): button([box(ids, "Background", usage="color", color=offline("0x2a2a2a")),
                        text(ids, "Name", "EXIT", y=10, h=40, bold=True),
                        text(ids, "Sub", "leave seat", y=54, h=30, size=60), overlay(ids)],
                       down=[key(ids, "exit")], notes="Exit seat (the bridge holds the key)"),
        (0, 3): simple_key(ids, "GIMBAL", "turret_gimbal", "free aim"),
        (0, 4): simple_key(ids, "TARGET", "turret_track_target", "track"),
        (0, 5): simple_key(ids, "FIRE", "turret_fire_mode", "mode"),
        # previous and next remote turret on the same row, on the outside
        (1, 2): simple_key(ids, "TURRET", "turret_prev", "◀ prev"),
        (1, 3): simple_key(ids, "RECENTER", "turret_recenter"),
        (1, 4): simple_key(ids, "GYRO", "turret_gyro", "on/off"),
        (1, 5): simple_key(ids, "TURRET", "turret_next", "next ▶"),
        # info row; Crew ping takes the place of SPD · G (the turret does not have it)
        (2, 2): shield_hull_key(ids),
        (2, 3): simple_key(ids, "PING", "crew_ping", "crew"),
        (2, 4): missile_warn_key(ids),
        (2, 5): caution_key(ids),
    }
    controls = grid(keys)
    common(ids, controls, None, [
        encoder(ids, "ZOOM", [key(ids, "zoom_out")], [key(ids, "zoom_in")], [key(ids, "zoom_reset")]),
        encoder(ids, "TARGET", [key(ids, "target_prev")], [key(ids, "target_next")], [key(ids, "closest_hostile")]),
        None])
    return controls


def page_salvage(ids: Ids) -> dict:
    keys = {
        (0, 2): mode_key(ids, "SALVAGE", "salvage", "salvage_mode", 5, can="sc_can_salvage", sub_reset="sc_salvage_sub"),
        (0, 3): module_key(ids, "sc_salvage_sub", "RANGE", salvage_strip_color()),
        (0, 4): simple_key(ids, "BEAM", "salvage_modifier", "scrape/fract./disint."),
        (0, 5): auto_key(ids),
        (1, 2): simple_key(ids, "HEAD L", "salvage_head_left", "on/off"),
        (1, 3): simple_key(ids, "HEAD R", "salvage_head_right", "on/off"),
        (1, 4): simple_key(ids, "GIMBAL", "salvage_gimbal", "heads"),
        (1, 5): mode_key(ids, "SCAN", "scan", "scan_mode", 10, sub="→ 10"),
        (2, 2): shield_hull_key(ids),
        (2, 3): speed_g_key(ids),
        (2, 4): simple_key(ids, "JETTISON", "jettison_cargo", "cargo (hold)"),
        (2, 5): mode_key(ids, "MINING", "mining", "mining_mode", 6, can="sc_can_mining", sub_reset="sc_mining_sub",
                         sub="switch ▶"),
    }
    tractor = f"{c('sc_salvage_sub')} == 2"
    strip = right_strip(ids, "RANGE", salvage_strip_color(), f"{tractor} ? 'TRACTOR' : 'BEAMS'", "Right strip: tractor range or beam spacing")
    controls = grid(keys)
    common(ids, controls, strip, [
        encoder(ids, "TRACTOR", [key(ids, "tractor_rot_min")], [key(ids, "tractor_rot_plus")], [key(ids, "tractor_rot_reset")]),
        encoder(ids, "HEAD AIM", [key(ids, "salvage_aim_min")], [key(ids, "salvage_aim_plus")],
                [key(ids, "salvage_gimbal_lock")]),
        None])
    return controls


def page_mining(ids: Ids) -> dict:
    keys = {
        (0, 2): mode_key(ids, "MINING", "mining", "mining_mode", 6, can="sc_can_mining", sub_reset="sc_mining_sub"),
        (0, 3): module_key(ids, "sc_mining_sub"),
        (0, 4): laser_key(ids),
        (0, 5): auto_key(ids),
        (1, 2): simple_key(ids, "MODULE 1", "mining_module1"),
        (1, 3): simple_key(ids, "MODULE 2", "mining_module2"),
        (1, 4): simple_key(ids, "MODULE 3", "mining_module3"),
        (1, 5): mode_key(ids, "SCAN", "scan", "scan_mode", 10, sub="→ 10"),
        (2, 2): shield_hull_key(ids),
        (2, 3): speed_g_key(ids),
        (2, 4): simple_key(ids, "JETTISON", "jettison_cargo", "cargo (hold)"),
        (2, 5): mode_key(ids, "SALVAGE", "salvage", "salvage_mode", 5, can="sc_can_salvage", sub_reset="sc_salvage_sub",
                         sub="switch ▶"),
    }
    strip = right_strip(ids, "LASER", mining_strip_color(), f"`${{{strip_pct('sc_fader_right')}}}%`",
                        "Right strip: laser power")
    controls = grid(keys)
    common(ids, controls, strip, [
        encoder(ids, "MODULE", [key(ids, "mining_module_prev")], [key(ids, "mining_module_next")],
                [key(ids, "mining_module_activate")]),
        encoder(ids, "SCAN RADIUS", [key(ids, "scan_radius_min")], [key(ids, "scan_radius_plus")], []),
        None])
    return controls


def page_missile(ids: Ids) -> dict:
    keys = {
        (0, 2): simple_key(ids, "TYPE", "missile_type", "cycle"),
        (0, 3): engines_key(ids),
        (0, 4): simple_key(ids, "SALVO", "missiles_reset", "reset"),
        (0, 5): auto_key(ids),
        (1, 2): simple_key(ids, "SALVO −", "missiles_less"),
        (1, 3): cm_key(ids),
        (1, 4): simple_key(ids, "SALVO +", "missiles_more"),
        (1, 5): simple_key(ids, "HOSTILE", "closest_hostile", "nearest"),
        **info_row(ids, missile_warn_key(ids)),
    }
    controls = grid(keys)
    common(ids, controls, None, [
        encoder(ids, "SALVO", [key(ids, "missiles_less")], [key(ids, "missiles_more")], [key(ids, "missiles_reset")]),
        encoder(ids, "TYPE", [key(ids, "missile_type")], [key(ids, "missile_type")], []),
        encoder(ids, "HOSTILE", [key(ids, "next_hostile")], [key(ids, "next_hostile")],
                [key(ids, "closest_hostile")]),
    ])
    return controls


def page_refuel(ids: Ids) -> dict:
    keys = {
        (0, 2): mode_key(ids, "REFUEL", "refuel", "refuel_mode", 8, can="sc_can_refuel"),
        (0, 3): simple_key(ids, "REQUEST", "refuel_request", "accept"),
        (0, 4): simple_key(ids, "BOOM", "refuel_hose", "out/in"),
        (0, 5): auto_key(ids),
        (1, 5): simple_key(ids, "STOP", "speed_zero", "speed 0"),
        **info_row(ids, fuel_key(ids)),
    }
    controls = grid(keys)
    common(ids, controls, None, [None, None, None])
    return controls


def page_work(ids: Ids) -> dict:
    """WORK: only the work modes. Missile is a combat mode and lives on the SCM page."""
    back = base_page()
    keys = {
        (0, 2): mode_key(ids, "SALVAGE", "salvage", "salvage_mode", 5, can="sc_can_salvage",
                         sub_reset="sc_salvage_sub", sub="→ 5"),
        (0, 3): mode_key(ids, "MINING", "mining", "mining_mode", 6, can="sc_can_mining",
                         sub_reset="sc_mining_sub", sub="→ 6"),
        (0, 4): mode_key(ids, "REFUEL", "refuel", "refuel_mode", 8, can="sc_can_refuel", sub="→ 8"),
        (0, 5): auto_key(ids),
        (1, 2): status_key(ids, "MODE", op_mode_name(), DARK, notes="Current mode"),
        (1, 3): emotes_key(ids),
        (1, 4): simple_key(ids, "BACK", None, "auto on", extra=[set_var(ids, "sc_auto_page", E("1")),
                                                               set_page(ids, back)],
                           notes="Cancel: change nothing in the game, the Razer follows automatically again"),
        (1, 5): mode_key(ids, "SCAN", "scan", "scan_mode", 10, sub="→ 10"),
        **info_row(ids, fuel_key(ids)),
    }
    controls = grid(keys)
    common(ids, controls, None, [None, None, None])
    return controls


def page_scan(ids: Ids) -> dict:
    """SCAN: ping, scan a target and the scan angle, with what you want to see while exploring.
    Change and pin targets with the left TARGET dial (on every page)."""
    keys = {
        (0, 2): mode_key(ids, "SCAN", "scan", "scan_mode", 10),
        (0, 3): simple_key(ids, "PING", "radar_ping", "radar"),
        (0, 4): simple_key(ids, "SCAN", "scan_target", "hold", color=0x1a2a3a, hold=True,
                           notes="Scan target: the key in the game stays pressed while you hold it"),
        (0, 5): auto_key(ids),
        (1, 2): mode_key(ids, "MINING", "mining", "mining_mode", 6, can="sc_can_mining", sub_reset="sc_mining_sub",
                         sub="switch ▶"),
        (1, 3): mode_key(ids, "SALVAGE", "salvage", "salvage_mode", 5, can="sc_can_salvage",
                         sub_reset="sc_salvage_sub", sub="switch ▶"),
        (1, 4): altitude_key(ids),
        (1, 5): simple_key(ids, "STOP", "speed_zero", "speed 0"),
        **info_row(ids, fuel_key(ids)),
    }
    controls = grid(keys)
    common(ids, controls, None, [
        encoder(ids, "SCAN ANGLE", [key(ids, "scan_min")], [key(ids, "scan_plus")], [key(ids, "scan_reset")]),
        encoder(ids, "SCAN RADIUS", [key(ids, "scan_radius_min")], [key(ids, "scan_radius_plus")], []),
        None])
    return controls


# ---------------------------------------------------------------- emotes
# Order on the pages: (action in razer.yaml, text on the key). 10 per page.
EMOTES = [
    # 1: greetings and reactions
    ("emote_wave", "WAVE"), ("emote_greet", "GREET"), ("emote_salute", "SALUTE"), ("emote_bow", "BOW"),
    ("emote_agree", "AGREE"), ("emote_disagree", "DISAGREE"), ("emote_point", "POINT"), ("emote_come", "COME"),
    ("emote_wait", "WAIT"), ("emote_atease", "AT EASE"),
    # 2: party and show
    ("emote_cheer", "CHEER"), ("emote_clap", "CLAP"), ("emote_laugh", "LAUGH"), ("emote_dance", "DANCE"),
    ("emote_flex", "FLEX"), ("emote_flirt", "FLIRT"), ("emote_whistle", "WHISTLE"), ("emote_taunt", "TAUNT"),
    ("emote_gloat", "GLOAT"), ("emote_chicken", "CHICKEN"),
    # 3: stemming
    ("emote_angry", "ANGRY"), ("emote_bored", "BORED"), ("emote_cry", "CRY"), ("emote_blah", "BLAH"),
    ("emote_burp", "BURP"), ("emote_gasp", "GASP"), ("emote_smell", "SMELL"), ("emote_rude", "RUDE"),
    ("emote_threaten", "THREATEN"), ("emote_failure", "FAILURE"),
    # 4: posture and hand signals
    ("emote_sit", "SIT"), ("emote_sleep", "SLEEP"), ("emote_attention", "ATTENTION"), ("emote_launch", "LAUNCH"),
    ("emote_cs_forward", "FORWARD"), ("emote_cs_left", "LEFT"), ("emote_cs_right", "RIGHT"),
    ("emote_cs_stop", "STOP"), ("emote_cs_yes", "YES"), ("emote_cs_no", "NO"),
]
EMOTE_PAGES = [11, 12, 13, 14]
EMOTE_TITLES = ["greet", "party", "mood", "signals"]
EMOTE_COLOR = 0x2A1F3A


def emotes_key(ids: Ids) -> dict:
    """EMOTES: go to the first emote page. Automatic stays on: when you board, the Razer follows again."""
    return simple_key(ids, "EMOTES", None, "→ 11", color=EMOTE_COLOR, extra=[set_page(ids, EMOTE_PAGES[0])],
                      notes="To the emote pages (11-14)")


def page_emotes(n: int):
    """Builder of emote page n (1-4): 10 emotes, NEXT and BACK; the right dial pages through."""
    def build(ids: Ids) -> dict:
        cells = [(0, 2), (0, 3), (0, 4), (0, 5), (1, 2), (1, 3), (1, 4), (1, 5), (2, 2), (2, 3)]
        chunk = EMOTES[(n - 1) * 10:n * 10]
        keys = {cell: simple_key(ids, label, action, color=EMOTE_COLOR, notes=f"Emote {label.lower()}")
                for cell, (action, label) in zip(cells, chunk)}
        total = len(EMOTE_PAGES)
        nxt, prev = EMOTE_PAGES[n % total], EMOTE_PAGES[(n - 2) % total]
        keys[(2, 4)] = simple_key(ids, f"{n}/{total} ▶", None, EMOTE_TITLES[n % total], color=0x2A2A2A,
                                  extra=[set_page(ids, nxt)], notes=f"Next emote page ({nxt})")
        keys[(2, 5)] = simple_key(ids, "BACK", None, "auto on", extra=[set_var(ids, "sc_auto_page", E("1")),
                                                                     set_page(ids, base_page())],
                                  notes="Back to the page that belongs to the game; the Razer follows automatically again")
        controls = grid(keys)
        common(ids, controls, None, [
            encoder(ids, "EMOTES", [set_page(ids, prev)], [set_page(ids, nxt)], [set_page(ids, EMOTE_PAGES[0])]),
            None, None])
        return controls
    build.__name__ = f"page_emotes{n}"
    return build


# name -> (page name, number, builder). Numbers follow config.yaml (pages).
PAGES = {
    "on_foot": ("ON FOOT", 1, page_on_foot),
    "scm": ("SCM", 2, page_scm),
    "nav": ("NAV", 3, page_nav),
    "turret": ("TURRET", 4, page_turret),
    "salvage": ("SALVAGE", 5, page_salvage),
    "mining": ("MINING", 6, page_mining),
    "missile": ("MISSILES", 7, page_missile),
    "refuel": ("REFUEL", 8, page_refuel),
    "work": ("WORK", 9, page_work),
    "scan": ("SCAN", 10, page_scan),
    **{f"emotes{n}": (f"EMOTES {n}", EMOTE_PAGES[n - 1], page_emotes(n)) for n in range(1, 5)},
    "ground": ("GROUND", 15, page_ground),
}

GRID = {"minColumn": 0, "maxColumn": 7, "minRow": 0, "maxRow": 3}


def generic_http_instance() -> dict:
    return {
        "label": CONN_LABEL,
        "config": {"prefix": BRIDGE_URL, "proxyAddress": "", "authType": "none",
                   "rejectUnauthorized": True, "insecureHTTPParser": False},
        "secrets": {},
        "isFirstInit": False,
        "lastUpgradeIndex": -1,
        "moduleId": "generic-http",
        "enabled": True,
        "sortOrder": 0,
    }


def build_page_content(page_key: str) -> dict:
    name, _number, builder = PAGES[page_key]
    return {"name": name, "controls": builder(Ids(f"page-{page_key}")), "gridSize": dict(GRID), "pageVariables": []}


def build_page_export(page_key: str, build: str | None = None) -> dict:
    return {
        "version": FILE_VERSION,
        "type": "page",
        "companionBuild": build or DEFAULT_BUILD,
        "page": build_page_content(page_key),
        "instances": {CONN: generic_http_instance()},
        "connectionCollections": [],
        "oldPageNumber": PAGES[page_key][1],
        "imageLibrary": [],
        "imageLibraryCollections": [],
    }


def page_trigger(surface_id: str) -> dict:
    """Trigger: as soon as the bridge changes sc_page, put the Razer on that page."""
    ids = Ids("trigger-page")
    return {
        "type": "trigger",
        "options": {"name": "SC: switch pages automatically", "enabled": True, "sortOrder": 0,
                    "notes": "The bridge sets sc_page to the page that belongs to the game state. "
                             "Only when sc_auto_page = 1: after the MODE button the Razer stays put until AUTO."},
        "actions": [{
            "type": "action", "id": ids("page"), "definitionId": "set_page", "connectionId": "internal",
            "options": {"surfaceId": ev(surface_id), "page": ev(E(c("sc_page")))},
        }],
        "condition": [{
            "type": "feedback", "id": ids("cond"), "definitionId": "check_expression", "connectionId": "internal",
            "options": {"expression": ev(f"{c('sc_auto_page')} == 1")}, "isInverted": ev(False),
        }],
        "events": [{"id": ids("event"), "type": "variable_changed", "enabled": True,
                    "options": {"variableId": var_id("sc_page")}}],
        "localVariables": [],
    }


def build_full_export(surface_id: str, custom_variables: dict | None = None, build: str | None = None) -> dict:
    """All pages and the page trigger in one full export (optionally with the custom variables)."""
    pages = {str(number): build_page_content(k) for k, (_n, number, _b) in PAGES.items()}
    data = {
        "version": FILE_VERSION,
        "type": "full",
        "companionBuild": build or DEFAULT_BUILD,
        "pages": pages,
        "triggers": {"scbridge_page": page_trigger(surface_id)},
        "triggerCollections": [],
        "instances": {CONN: generic_http_instance()},
        "connectionCollections": [],
    }
    if custom_variables:
        data["custom_variables"] = custom_variables["custom_variables"]
        data["customVariablesCollections"] = custom_variables["customVariablesCollections"]
    return data


def iter_expressions(obj: Any, path: str = ""):
    """All expressions in an export (for checks)."""
    if isinstance(obj, dict):
        if obj.get("isExpression") is True and isinstance(obj.get("value"), str):
            yield path, obj["value"]
        for k, v in obj.items():
            yield from iter_expressions(v, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_expressions(v, f"{path}[{i}]")


def write(data: dict, path: str | Path) -> None:
    raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(gzip.compress(raw) if str(path).endswith(".companionconfig") else raw)
