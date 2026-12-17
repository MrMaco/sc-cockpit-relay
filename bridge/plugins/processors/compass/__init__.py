"""Plugin "compass": the panel's compass block, the heading as a tape like the HUD's.

The game sends only the heading (vehicle.state.flight.instruments.heading, the core's sc_heading 0..359 and
sc_heading_dir N/NE/…; seen on LIVE since 12-12-2026): no pitch, roll, position or bearing to a target, so
the block shows where the nose points and nothing more. From Star Citizen 5.0 the quantum destination and
how far it is (sc_qt_dest, sc_qt_dist) come under the tape. The block itself is dash/mod-compass.js; this
plugin brings it to the panel (Plugin.blocks), here and on other screens. Off: no compass block on any
screen. On by default.
"""
from __future__ import annotations

from ... import Plugin


class Compass(Plugin):
    name = "compass"
    title = "Compass"
    about = "The panel's compass block: the heading as a tape like the HUD's, with the direction (N, NE, E …)."
    blocks = ("compass",)


PLUGIN = Compass
