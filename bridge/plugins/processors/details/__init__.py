"""Plugin "details": the rest of the telemetry on the panel, as five blocks in the panel's own kit (the
lamps, tapes and facts the other blocks use):

  assists       the flight assists as lamps: lit when working, a ring when on but waiting
  quantum       the quantum drive: spool, calibration, state, destination, distance and arrival
  surroundings  outside: temperature, gravity, pressure, air and the atmosphere's density
  settings      HUD, weapon and boost settings, the preset and the transformation
  perf          FPS, frame times, VRAM, ping, packet loss, network and the server

It reads only values the bridge already has (fields.yaml); it adds no variables of its own and nothing
leaves this PC. They come with Star Citizen 5.0; with a recording from before 5.0 a block shows what it can.
"""
from __future__ import annotations

from ... import Plugin


class DetailsPlugin(Plugin):
    name = "details"
    title = "More readouts"
    about = ("The rest of the telemetry on the panel: flight assists, the quantum drive, the surroundings, "
             "HUD and weapon settings, and performance.")
    blocks = ("assists", "quantum", "surroundings", "settings", "perf")


PLUGIN = DetailsPlugin
