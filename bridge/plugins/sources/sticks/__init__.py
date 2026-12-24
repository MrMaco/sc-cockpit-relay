"""Plugin "sticks": follow the mode buttons on your joysticks.

A stick button that switches the game to mining, salvage or guns (bindings/sticks.yaml) also sets the
bridge's work mode (sc_op_mode), so Companion's page and the panel follow (bridge/stickwatch.py; read only,
nothing is sent to the sticks). Not with --replay or --demo. It keeps its switch: sticks.follow in
config.yaml.
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.sticks")


class Sticks(Plugin):
    name = "sticks"
    title = "Stick mode buttons"
    about = "The mode buttons on your joysticks (your bindings/sticks.yaml) set the work mode for Companion and the panel."
    switch = ("sticks", "follow")
    default = False          # from 5.0 the game reports the operator mode itself

    def __init__(self, host) -> None:
        super().__init__(host)
        from .... import stickwatch

        self.watch = None if (host.replay or host.demo) else stickwatch.create(host.cfg, self.on_press)

    def start(self) -> None:
        if self.watch is not None:
            self.watch.start()

    def stop(self) -> None:
        if self.watch is not None:
            self.watch.stop()

    def on_press(self, side: str, inp: str, op: str | None) -> None:
        """Mode button on a stick: the game switches itself, the bridge sets sc_op_mode along (Razer page)."""
        if not op:
            return
        with self.host.lock:
            new = self.host.engine.stick_toggle(op)
            if new is not None:
                self.host.publish({"sc_op_mode": new}, once=True)
        if new is None:
            log.info("Stick %s %s (%s): nothing changed (on foot, in a turret, another master mode, or the game "
                     "reports the mode itself: 5.0)", side, inp, op)
        else:
            log.info("Stick %s %s: sc_op_mode -> %s", side, inp, new)

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from .... import config, stickwatch

        path = config.resolve(cfg["paths"].get("sticks", "bindings/sticks.yaml"))
        if not path.exists():
            report.ok(f"no {path.name} of your own: no mode buttons to follow (bindings/examples/ has one)")
            return
        n = len(stickwatch.watch_map(config.load_yaml(path)))
        report.ok(f"{path.name}: {n} mode button(s) to follow")


PLUGIN = Sticks
