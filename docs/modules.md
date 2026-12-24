# Plan: blocks as modules you arrange yourself

Goal: everyone decides what their panel shows and where, without editing code. They pick blocks,
put them in columns and set their size in the panel itself, and new blocks can be added as a pair
of files without touching `index.html` or `dash.js`.

Not all of this is needed now. This file records the direction, so that new work fits it.

## Where it stands

- The panel is built from **blocks** (`data-block` in `dash/index.html`, names in
  `bridge/dash.py` `BLOCKS`). A **screen** puts blocks in columns, per view (on foot / in a vehicle),
  with column widths. Screens are defined in `dashboard.yaml`; each device picks one (menu or
  `?screen=`).
- **Every block is a module** (step 2 is done). `index.html` holds per view only the block's empty
  place; the module fills it with its own markup. `dash.js` is the shell; `dash/modules.js` is the
  registry; `dash/panel.js` is the shared kit (numbers in the panel's language, big numbers, tapes,
  lights, facts) that the shell and the modules use.
- A block's styles are in `dash/mod-<name>.css`; what several blocks use (`.lbl`, `.tapes`/`.tape`,
  `.facts`, `.dot`, `.hint`) stays in `dash.css`. The move changed nothing on screen: the screenshots of
  every screen, both views, seven looks, two widths, on a TV and without flexbox gap, are the same
  before and after.

## What a module is

| Part | Where | Note |
| --- | --- | --- |
| name | `bridge/dash.py` `BLOCKS` | the block name screens use; title text `block.<name>` |
| place | `<section data-block="<name>">` in `index.html` | empty, one per view; the module fills it |
| code | `dash/mod-<name>.js` | `PanelModules.register({name, mount, update, …})`, see `dash/modules.js` |
| styles | `dash/mod-<name>.css` | only if it needs more than the shared kit; loads after `dash.css`, before the themes |
| texts | `dash/lang-*.json` | keys `<name>.*`, in every language |
| data | bridge variables (`sc_*`) | what it reads; new ones get a description (`engine.py` / `bridge/plugins/links/companion/variables.py`) |
| actions | `bindings/razer.yaml` | what its keys send (`ctx.press(action)`), the same as Companion and the Razer |

Rules a module keeps:
- it only works inside its own block, and uses its own attribute and class names (`data-sys` belongs to
  `power` and `systems`, `.pips` to `arms`; a new module picks a prefix, as `pips` uses `pd-`);
- styles for the block's frame (title bar, folding) go through `.blk[data-holds="<name>"]`, which the
  shell sets on the frame;
- when one module fails, it must not stop the panel (`dash.js` catches its errors);
- it follows the theme (variables such as `--engrave`, `--on`, `--nav`), the language and
  view-only devices (`ctx.readonly`);
- it has no design copied from another app.

## The modules

Every block is a module. `index.html` keeps per view only the block's outer element (its `data-block`,
class and label), empty; the module fills it. Shared pieces stay shared: the small building blocks
(numbers, tapes, lights, lamps, facts) in `dash/panel.js`, and the styles that several blocks use
(`.facts`, `.tape`, `.dot`) in `dash.css`.

| Module | Views | What it shows | Reads | Sends | Styles |
| --- | --- | --- | --- | --- | --- |
| `readouts` | foot, vehicle | the big numbers: health, oxygen (with air), body temperature, heart rate / speed (km/h on the ground), vertical speed, altitude, G-force; the glass look's speed tape, trend and G limit | `sc_health` … `sc_g`, `sc_g_max`, `sc_no_vehicle_data` | | `mod-readouts.css` |
| `body` | foot | nutrition and hydration | `sc_hunger`, `sc_thirst` | | the kit (`.tape`) |
| `gear` | foot | gear slots from the game log, the helmet and where it is | `gear_*`, `sc_helmet`, `sc_breathable` | | `mod-gear.css` |
| `facts` | foot, vehicle | radiation and drugs / quantum, destination, arrival, caution, speed limiter | `sc_rad_*`, `sc_drugs*` / `sc_qt_*`, `sc_caution_*`, `sc_speed_limiter` | | the kit (`.facts`) |
| `contract` | foot, vehicle | the tracked contract (5.0) | `sc_contract_*` | | `mod-contract.css` |
| `scan` | foot, vehicle | scan signature lookup: the number and what it is (plugin `scan`) | `GET scan` | `GET scan?set=1` | `mod-scan.css` |
| `scan_input` | foot, vehicle | only the number, the place and the keys of that lookup (shares `mod-scan.js`) | `GET scan` | `GET scan?set=1` | `mod-scan.css` |
| `scan_result` | foot, vehicle | only what the number is (shares `mod-scan.js`) | `GET scan` | | `mod-scan.css` |
| `missions` | foot, vehicle | search blueprints or missions, with nine options (plugin `missions`; `can: now` only what your reputation allows) | `GET missions`, `sc_bp_owned`, `sc_location`, `sc_missions_search` | `GET missions?share=1` | `mod-missions.css` |
| `missions_input` | foot, vehicle | only the search box, keys and switches of that search (shares `mod-missions.js`) | `GET missions` | `GET missions?share=1` | `mod-missions.css` |
| `missions_result` | foot, vehicle | only what that search found, from this screen or another (shares `mod-missions.js`) | `GET missions`, `sc_missions_search` | | `mod-missions.css` |
| `blueprint` | foot, vehicle | the blueprint tapped in the missions search, in full: materials, the quality to look for, what quality changes, the missions that give it (plugin `crafting`) | `GET recipe`, `GET missions?bp=`, `sc_bp_pick`, `sc_bp_owned` | | `mod-blueprint.css` |
| `switches` | foot, vehicle | the buttons from dashboard.yaml | the layout, button states | `/key/<action>` | `mod-switches.css` |
| `shields` | vehicle | the four shield faces, the hull in the middle (the ship from above) | `sc_shield_*`, `sc_hull_pct`, `sc_pwr_shields` | | `mod-shields.css` |
| `fuel` | vehicle | hydrogen (fuel), quantum fuel, boost | `sc_h2_pct`, `sc_qt_fuel_pct`, `sc_boost_*` | | the kit (`.tape`) |
| `arms` | vehicle | decoys, noise, weapons ready, weapons by name, weapon group | `sc_cm_*`, `sc_wpn*`, `sc_weapon_preset` | | `mod-arms.css` |
| `power` | vehicle | a light per system | `sc_pwr_*`, lamps | | `mod-power.css` |
| `systems` | vehicle | the components, each with its state | `sc_pwr_*`, lamps, `sc_qt_phase` | | `mod-systems.css` |
| `pips` | vehicle | the power distribution, horizontal or vertical | `sc_pip_*`, `sc_pwr_*` | `pwr_*` | `mod-pips.css` |
| `model` | vehicle | the wireframe with flight modes | everything model.js uses | | `mod-model.css` |
| `lamps` | vehicle | the warning lamps | `sc_sys_*`, `sc_lamp_*`, … | | `mod-lamps.css` |
| `compass` | vehicle | the heading as a tape, with N/NE/E … and, from 5.0, the quantum destination (plugin `compass`) | `sc_heading`, `sc_heading_dir`, `sc_qt_dest`, `sc_qt_dist` | | `mod-compass.css` |
| `assists` | vehicle | the flight assists as lamps: lit when working, a ring when on but waiting (plugin `details`) | `sc_coupled`, `sc_esp`, `sc_gsafe_active` … and their `…_set` | | `mod-assists.css` |
| `quantum` | vehicle | spool and calibration as tapes; state, destination, distance, arrival (plugin `details`) | `sc_qt_spool`, `sc_qt_calib`, `sc_qt_phase`, `sc_qt_dest`, `sc_qt_dist`, `sc_qt_eta` | | `mod-quantum.css` |
| `surroundings` | both | air, temperature, gravity, pressure, the atmosphere's density (plugin `details`) | `sc_breathable`, `sc_ext_temp`, `sc_gravity`, `sc_pressure`, `sc_atmo` | | |
| `settings` | vehicle | HUD, weapon and boost settings, the preset, the transformation (plugin `details`) | `sc_hud_*`, `sc_pips_*`, `sc_weapon_preset`, `sc_boost_output`, `sc_transform` … | | `mod-settings.css` |
| `perf` | both | your PC, the connection and the server (plugin `details`; needs Game Telemetry Debug Info) | `sc_fps`, `sc_frame_ms`, `sc_gpu_ms`, `sc_vram_*`, `sc_ping`, `sc_packet_loss`, `sc_net_*`, `sc_server_*`, `sc_shard` | | `mod-perf.css` |
| `figure` | foot | body status: a figure lit by the gear you wear (Game.log; the shapes from your game files through `/dash/figure`, else its own), its outline in the colour of your health; health, oxygen, temperature, radiation, drugs (plugin `figure`; option `body: male/female`) | `figure_rev`, `gear_known`, `gear_helmet_state`, `gear_core`, `gear_arms`, `gear_legs`, `gear_undersuit`, `gear_backpack`, `sc_helmet`, `sc_breathable`, `sc_health`, `sc_health_max`, `sc_o2`, `sc_suit_temp`, `sc_radiation`, `sc_rad_level`, `sc_drugs`, `sc_drugs_level` | | `mod-figure.css` |
| `party` | both | in a party or not, how many (at least), you lead, what just happened (plugin `party`) | `sc_party`, `sc_party_members`, `sc_party_here`, `sc_party_lead`, `sc_party_event` | | `mod-party.css` |

`power` and `systems` read the same list of systems (`Panel.systems(V)`), so they always agree.

What stays in `dash.js` (the shell): the top strip (link, ship, seat, master mode, place, performance
warning), themes and languages, screens (composing, folding, titles), choosing the view, the stream,
toasts, the death recap and the TV remote.

What a module gets (`ctx`, described in `dash/modules.js`), besides `t`, `press` and `readonly`: `view(el)` (foot or vehicle),
`schedule()` (draw again, for clocks), `send(action, label, el)` (no view-only check: for modules that
check it themselves), `toast(text, bad)`, and the options its place on the screen has (`el.dataset`).
Optional hooks: `layout(layout, ctx)` (dashboard.yaml was loaded: the switches), `after(V, ctx)` (after
every module's update: the readouts count what is shown), `relabel(ctx)` (the language changed) and
`needsData` (the block steps aside in a ground vehicle the game sends no data for).

A new module, in short:

1. its name in `bridge/dash.py` `BLOCKS` and the title `block.<name>` in every `dash/lang-*.json`;
2. an empty place per view in `index.html`, its `<script>` after `modules.js`, its `<link>` (if it has
   styles) after `dash.css`;
3. `mount(el, ctx)` sets the markup for `ctx.view(el)` and calls `I18N.apply(el)`; `update(V, ctx)`
   only changes what is inside `el`, with the kit from `panel.js`;
4. tests: `tests/test_dash.py` checks the wiring, `tests/test_i18n.py` the texts it uses,
   `tests/test_screens.py` that it runs on a TV from 2020 (no newer JavaScript or CSS than that).

Block options (step 5) come along with the pips: a screen can write
`- {block: pips, orient: vertical}`. The bridge checks the option and passes it on; the panel puts it on
the block as `data-orient`. A device can switch with a key in the block; that choice is kept on the
device.

Every change to the modules is checked with screenshots of every screen, in both views, in the looks
and two widths, against the same screenshots from before.

## Steps

1. **Module interface.** *Done:* `modules.js`, `ctx` (`t`, `press`, `readonly`), the `pips` module.
2. **Move existing blocks to modules**, without visual changes (the table above). *Done:* all fifteen
   blocks, the shared kit in `panel.js`, the styles per module.
3. **Modules found by themselves.** The bridge lists `dash/mod-*.js`, plus a folder of your own
   (`modules/`, outside git) for modules you write yourself, and the page loads what it reports. Then
   `index.html` no longer needs a place or a `<script>` per module. Only files from those folders are
   served, and only to the panel's own origin.
4. **Arranging in the panel.** *Done:* the edit mode (`dash/edit.js`, `dash/edit.css`) behind a key
   next to the screen menu:
   - drag blocks between columns (pointer events: mouse and touch; the arrow keys on the handle);
   - set column widths (the grip between two columns, or its arrow keys);
   - add or remove a block, add or remove a column;
   - separate layouts for on foot and in a vehicle (what you see in a view is saved for it);
   - name a screen, make a new one, delete one, set one back to `dashboard.yaml`, bring a deleted one back.
   The result is saved for every device in `screens.yaml` (`bridge/screens.py`: checked, a backup in
   `backups/screens/` first, a version so two devices do not overwrite each other unseen); the stream
   tells every panel to load the layout again. Devices that may press buttons may arrange; a TV and a
   view-only device may not. Keeping a layout on one device only was not chosen (for now).
5. **Block options.** *Started:* `pips` has `orient` (horizontal / vertical), also set in the edit mode
   under the block's name; a plugin declares the options of its blocks (`Plugin.block_options`: `missions`
   has eight, from what it searches to the keys on the screen). A module can declare options, for example which systems `pips` shows or a
   compact size. The screen stores them with the block: `- {block: pips, systems: [weapons, engines,
   shields]}`. A plain name stays valid.

## Open questions

- Is a folder for modules of your own wanted, or are the project's modules enough?
- Should a device be able to keep a layout of its own besides the shared ones?

Settled: layouts are shared by every device (`screens.yaml`, on top of `dashboard.yaml`), and arranging
works on a tablet too (touch dragging), for devices that may press buttons.
