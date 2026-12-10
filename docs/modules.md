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

## Steps

1. **Module interface.** *Done:* `modules.js`, `ctx` (`t`, `press`, `readonly`), the `pips` module.
2. **Move existing blocks to modules**, one at a time and without visual changes. Start with the
   simple ones (`body`, `fuel`, `facts`, `lamps`), then `arms`, `systems` and `power`, then the big ones
   (`shields`, `model`, `scan`, `switches`, `readouts`, `gear`, `contract`). Each move gets tests, like
   the blocks have now.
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
