# Compass (plugin `compass`)

The panel's compass block: where the nose of your vehicle points, as a tape like the one at the top of
the HUD, with the heading in degrees and the direction (N, NE, E …) above its middle.

- **Switch:** `plugins: {compass: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window
  (the bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing; its block is on the [panel](../../../../dash/README.md), here and on other screens.
- **Code:** `bridge/plugins/processors/compass/__init__.py`; the block is `dash/mod-compass.js` and
  `dash/mod-compass.css`.

## What it shows

| Part | From | Note |
| --- | --- | --- |
| the heading, 000 to 359 | `sc_heading` | the telemetry's `vehicle.state.flight.instruments.heading`, on LIVE since December 2026 |
| the direction | `sc_heading_dir` | N, NE, E, SE, S, SW, W or NW |
| the tape | `sc_heading` | 120 degrees of it, a mark every 5, the directions and every 30 degrees named |
| where to, how far | `sc_qt_dest`, `sc_qt_dist` | only with a quantum destination set (Star Citizen 5.0) |

The game sends no pitch, roll, position or direction to a target. So the block cannot show a horizon or
which way to turn to reach a place: only where the nose points.

The heading is a planet's: north is the planet's north. In space, with no ground in radar range and no
air, the game keeps sending the last heading or one without meaning (seen for minutes on end), so the
bridge leaves `sc_heading` empty there (`sc_heading_on` 0) and the block says the game gives a heading
only near a planet. On foot the game sends no heading at all (not in 4.x, not in 5.0 either): there
is nothing to show there.

Put it on a screen with `compass` in `dashboard.yaml`, or add it in the panel's edit mode. It comes on
the screens *Instruments* and *Ship model*.

## When it is off

The compass block is left out of every screen (here and on other screens). The heading still goes to
Companion as `sc_heading` and `sc_heading_dir`: those are the core's.
