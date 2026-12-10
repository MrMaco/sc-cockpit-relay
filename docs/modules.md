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
- Most blocks still have their markup in `index.html` and their code in `dash.js`. They work, but
  moving or reusing them means changing those two big files.
- **Modules** exist since the power pips: `dash/modules.js` is a small registry, and a module brings
  its own code and styles. The first one is `pips` (`dash/mod-pips.js`, `dash/mod-pips.css`).

## What a module is

| Part | Where | Note |
| --- | --- | --- |
| name | `bridge/dash.py` `BLOCKS` | the block name screens use; title text `block.<name>` |
| place | `<section data-block="<name>">` in `index.html` | empty; the module fills it |
| code | `dash/mod-<name>.js` | `PanelModules.register({name, mount, update, relabel})` |
| styles | `dash/mod-<name>.css` | its own class prefix (`pips` uses `pd-`), colours from the theme variables |
| texts | `dash/lang-*.json` | keys `<name>.*`, in every language |
| data | bridge variables (`sc_*`) | what it reads; new ones get a description (`engine.py` / `companion_vars.py`) |
| actions | `bindings/razer.yaml` | what its keys send (`ctx.press(action)`), the same as Companion and the Razer |

Rules a module keeps:
- it only works inside its own block, and uses its own attribute and class names (no `data-sys`, no
  `.pips`: those belong to other blocks);
- when one module fails, it must not stop the panel (`dash.js` catches its errors);
- it follows the theme (variables such as `--engrave`, `--on`, `--nav`), the language and
  view-only devices (`ctx.readonly`);
- it has no design copied from another app.

## The modules

Every block becomes a module. `index.html` keeps per view only the block's outer element (its
`data-block`, class and label), empty; the module fills it. Shared pieces stay shared: the small
building blocks (numbers, tapes, lights, lamps, facts) in `dash/panel.js`, and the styles that several
blocks use (`.facts`, `.tape`, `.dot`) in `dash.css`.

| Module | Views | What it shows | Reads | Sends | Comes from (dash.js) |
| --- | --- | --- | --- | --- | --- |
| `readouts` | foot, vehicle | the big numbers: health, oxygen (with air), body temperature, heart rate / speed (km/h on the ground), vertical speed, altitude, G-force; the glass look's speed tape, trend and G limit | `sc_health` … `sc_g`, `sc_g_max`, `sc_no_vehicle_data` | | renderFoot, renderVehicle, renderGlass, countTiles, part of applyNoData |
| `body` | foot | nutrition and hydration | `sc_hunger`, `sc_thirst` | | renderFoot |
| `gear` | foot | gear slots from the game log, the helmet and where it is | `gear_*`, `sc_helmet`, `sc_breathable` | | renderGear |
| `facts` | foot, vehicle | radiation and drugs / quantum, destination, arrival, caution, speed limiter | `sc_rad_*`, `sc_drugs*` / `sc_qt_*`, `sc_caution_*`, `sc_speed_limiter` | | renderFoot, renderVehicle, renderFive |
| `contract` | foot, vehicle | the tracked contract (5.0) | `sc_contract_*` | | renderContract, renderFive |
| `scan` | foot, vehicle | scan signature lookup | `GET scan` | `GET scan?set=1` | the scan section |
| `switches` | foot, vehicle | the buttons from dashboard.yaml | the layout, button states | `/key/<action>` | buildSwitches, makeSwitch, renderSwitches, press |
| `shields` | vehicle | the four shield faces, the hull in the middle (the ship from above) | `sc_shield_*`, `sc_hull_pct`, `sc_pwr_shields` | | renderDefense, planView |
| `fuel` | vehicle | hydrogen (fuel), quantum fuel, boost | `sc_h2_pct`, `sc_qt_fuel_pct`, `sc_boost_*` | | renderVehicle |
| `arms` | vehicle | decoys, noise, weapons ready, weapons by name, weapon group | `sc_cm_*`, `sc_wpn*`, `sc_weapon_preset` | | renderVehicle, renderWeapons |
| `power` | vehicle | a light per system | `sc_pwr_*`, lamps | | renderSystems (shared with `systems`) |
| `systems` | vehicle | the components, each with its state | `sc_pwr_*`, lamps, `sc_qt_phase` | | renderSystems |
| `pips` | vehicle | the power distribution, horizontal or vertical | `sc_pip_*`, `sc_pwr_*` | `pwr_*` | (already a module) |
| `model` | vehicle | the wireframe with flight modes | everything model.js uses | | ShipModel.attach / update |
| `lamps` | vehicle | the warning lamps | `sc_sys_*`, `sc_lamp_*`, … | | renderVehicle |

What stays in `dash.js` (the shell): the top strip (link, ship, seat, master mode, place, performance
warning), themes and languages, screens (composing, folding, titles), choosing the view, the stream,
toasts, the death recap and the TV remote.

What a module gets (`ctx`), besides `t`, `press` and `readonly`: `view(el)` (foot or vehicle),
`schedule()` (draw again, for clocks), `send(action, label, el)` (no view-only check: for modules that
check it themselves), `toast(text, bad)`, and the options its place on the screen has (`el.dataset`).
Optional hooks: `layout(layout, ctx)` (dashboard.yaml was loaded: the switches) and `needsData`
(the block steps aside in a ground vehicle the game sends no data for).

Block options (step 5) come along with the pips: a screen can write
`- {block: pips, orient: vertical}`. The bridge checks the option and passes it on; the panel puts it on
the block as `data-orient`. A device can switch with a key in the block; that choice is kept on the
device.

Order of work: the shared kit (`panel.js`) and the shell first, then the modules from small to large.
Every step is checked with screenshots of every screen, in both views, in six looks and two widths,
against the same screenshots from before.

## Steps

1. **Module interface.** *Done:* `modules.js`, `ctx` (`t`, `press`, `readonly`), the `pips` module.
2. **Move existing blocks to modules**, without visual changes (the table above). Each move gets
   tests, like the blocks have now.
3. **Modules found by themselves.** The bridge lists `dash/mod-*.js`, plus a folder of your own
   (`modules/`, outside git) for modules you write yourself, and the page loads what it reports. Then
   `index.html` no longer needs a place or a `<script>` per module. Only files from those folders are
   served, and only to the panel's own origin.
4. **Arranging in the panel.** An edit mode on the screen:
   - drag blocks between columns;
   - set column widths;
   - add or remove a block;
   - set separate layouts for on foot and in a vehicle;
   - reset to the default layout.
   The result is saved as a screen in `dashboard.yaml` (the bridge writes it, with a backup first), so
   every device can use it. Or, if you choose so, it is kept on that device only.
5. **Block options.** A module can declare options, for example which systems `pips` shows or a compact
   size. The screen stores them with the block:
   `- {block: pips, systems: [weapons, engines, shields]}`.
   A plain name stays valid.

## Open questions

- Should layouts be shared (in `dashboard.yaml`) or kept per device, or both?
- Is a folder for modules of your own wanted, or are the project's modules enough?
- Should arranging work on a tablet too (touch dragging), or only on the PC?
