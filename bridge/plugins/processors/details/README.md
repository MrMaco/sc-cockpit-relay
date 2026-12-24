# More readouts (plugin `details`)

The rest of the telemetry on the panel, as five blocks built from the same parts as the others (the
warning lamps, the tapes, the facts with a light): the flight assists, the quantum drive, the
surroundings, the HUD and weapon settings, and how the game runs. Together they are the screen
*Details*; each can go on any screen with its name in `dashboard.yaml` or in the panel's edit mode.

- **Switch:** `plugins: {details: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window
  (the bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing of its own: it shows values the bridge already has (`fields.yaml`), all from Star
  Citizen 5.0. With a recording from before 5.0 a block shows what it can and leaves the rest at "—".
- **Code:** `bridge/plugins/processors/details/`; the blocks are `dash/mod-assists.js`, `mod-quantum.js`,
  `mod-surroundings.js`, `mod-settings.js` and `mod-perf.js`, with their CSS beside them.

## The blocks

| Block | What it shows | Values |
| --- | --- | --- |
| `assists` | the flight assists as lamps: COUPLED, ESP, G-SAFE, STAB, LIMIT, CRUISE, PROX, LAND, GRAV, WIND, IFCS, CMD. Lit: on and working; a ring: switched on but not working now (G-safe only works while you pull G); dark: off | `sc_coupled`, `sc_esp`, `sc_gsafe_active` … and their `…_set` |
| `quantum` | spool and calibration as tapes; the state, the destination, the distance and the arrival | `sc_qt_spool`, `sc_qt_calib`, `sc_qt_phase`, `sc_qt_dest`, `sc_qt_dist`, `sc_qt_eta` |
| `surroundings` | whether you can breathe, the temperature outside, gravity, pressure, and in a vehicle the density of the atmosphere (or vacuum) | `sc_breathable`, `sc_ext_temp`, `sc_gravity`, `sc_pressure`, `sc_atmo` |
| `settings` | HUD (advanced HUD in NAV and SCM, labels, course prediction, light amplification), weapons (precision lines, staggered fire, magnified UI, the pip style, fallback convergence, the preset), boost (G-safe off while boosting, space brake boosts, boost output) and the transformation of a ship that changes shape | `sc_hud_*`, `sc_pips_*`, `sc_weapon_preset`, `sc_boost_output`, `sc_transform` … |
| `perf` | your PC (FPS and frame time, GPU, main and render thread, video memory), the connection (ping, packet loss, data in and out) and the server (its FPS and frame times, hitches, the shard), with a light by the same limits as the top bar's warning | `sc_fps`, `sc_frame_ms`, `sc_gpu_ms`, `sc_vram_*`, `sc_ping`, `sc_packet_loss`, `sc_net_*`, `sc_server_*`, `sc_shard` |

`perf` needs the option **Game Telemetry Debug Info** in the game; without it the block says so.

## When it is off

The five blocks are left out of every screen (here and on other screens) and the screen *Details* has
nothing left to show. The values themselves stay: Companion and the other blocks still get them.
