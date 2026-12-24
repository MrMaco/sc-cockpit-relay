"""Plugin "figure": the panel's block "Body status" (on foot).

A silhouette that lights up with the gear you wear (helmet, core, arms, legs, backpack and undersuit: the
gear_* values from Game.log, which the plugin gamelog reads), its outline in the colour of your health, and
next to it health, oxygen, body temperature, radiation and intoxication (the telemetry). The game sends one
health for the whole body (actor.vitals.health), nothing per arm or leg: the outline is that one value.
The block itself is dash/mod-figure.js; this plugin brings it to the panel (Plugin.blocks) and writes two
log lines (docs/log-codes.md):

  FG01  the lit zones changed (zone names only, never an item's name)
  FG02  once per run, after FG02_S on foot: which of the values came; FAIL without health, oxygen or
        temperature

Off: no block on any screen and no lines. On by default.
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.figure")
ZONES = ("core", "arms", "legs", "undersuit", "backpack")          # the helmet has its own states
VITALS = (("health", "sc_health"), ("oxygen", "sc_o2"), ("temperature", "sc_suit_temp"),
          ("radiation", "sc_radiation"), ("intoxication", "sc_drugs"))
NEEDED = ("health", "oxygen", "temperature")
FG02_S = 20.0
HELMET = {"on": "helmet on", "hand": "helmet in hand", "off": "helmet off", "none": "no helmet"}


def helmet_state(sc_helmet, log_state: str) -> str:
    """on, hand, off or none: the same rule as the gear block (dash/mod-gear.js): sc_helmet says on or not,
    the log where it is when it is not on."""
    log_state = log_state if log_state in HELMET else ""
    if sc_helmet is None or sc_helmet == "":
        return log_state or "none"
    if str(sc_helmet) == "1":
        return "on"
    return log_state if log_state in ("hand", "none") else "off"


def zones_text(gear: dict, sc_helmet) -> str:
    """The lit zones as FG01 says them: 'helmet on, core, arms, legs, undersuit; empty: backpack'."""
    lit = [z for z in ZONES if gear.get(f"gear_{z}")]
    empty = [z for z in ZONES if not gear.get(f"gear_{z}")]
    text = ", ".join([HELMET[helmet_state(sc_helmet, str(gear.get("gear_helmet_state") or ""))], *lit])
    return text + (f"; empty: {', '.join(empty)}" if empty else "")


class Figure(Plugin):
    name = "figure"
    title = "Body status"
    about = ("The panel's block Body status: a figure that lights up with the gear you wear, its outline in the "
             "colour of your health, with oxygen, temperature, radiation and intoxication.")
    blocks = ("figure",)

    def __init__(self, host) -> None:
        super().__init__(host)
        self.logging = not (host.replay or host.demo)
        self._gear: dict = {}
        self._helmet = None                  # sc_helmet as the core sends it
        self._said = ""                      # the zones FG01 said last
        self._seen: set[str] = set()         # the values that came in this run
        self._foot = False
        self._foot_since: float | None = None
        self._fg02 = False

    def panel(self, values: dict, once: bool) -> None:
        """The gear from Game.log (plugin gamelog sends it to the panel only)."""
        gear = {k: v for k, v in values.items() if k.startswith("gear_")}
        if gear:
            self._gear.update(gear)
            self._zones()

    def values(self, values: dict, once: bool) -> None:
        """The helmet (sc_helmet), on foot or not, and which of the values came."""
        if "sc_helmet" in values:
            self._helmet = values.get("sc_helmet")
            self._zones()
        if "sc_on_foot" in values:
            self._foot = str(values.get("sc_on_foot")) == "1"
        for name, key in VITALS:
            if values.get(key) not in (None, ""):
                self._seen.add(name)

    def tick(self, now: float) -> None:
        """FG02: once per run, after FG02_S on foot without a break."""
        if self._fg02 or not self.logging:
            return
        if not self._foot:
            self._foot_since = None
            return
        if self._foot_since is None:
            self._foot_since = now
        if now - self._foot_since < FG02_S:
            return
        self._fg02 = True
        came = [n for n, _k in VITALS if n in self._seen]
        missing = [n for n, _k in VITALS if n not in self._seen]
        text = f"came: {', '.join(came) or 'none'}" + (f"; not yet: {', '.join(missing)}" if missing else "")
        if any(n in missing for n in NEEDED):
            log.warning("FG02 FAIL - body status values after %d s on foot: %s", FG02_S, text)
        else:
            log.info("FG02 OK - body status values after %d s on foot: %s", FG02_S, text)

    def _zones(self) -> None:
        """FG01 when the lit zones changed, once the log knows your gear."""
        if not self.logging or str(self._gear.get("gear_known")) != "1":
            return
        text = zones_text(self._gear, self._helmet)
        if text != self._said:
            self._said = text
            log.info("FG01 OK - body status: %s", text)


PLUGIN = Figure
