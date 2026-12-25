# Bitfocus Companion (plugin `companion`)

Every value of the bridge goes to [Bitfocus Companion](https://bitfocus.io/companion), so a Razer
Stream Controller (or any Companion surface) can show status, colours, fill levels and a flashing
border when you take a hit. What Companion's buttons set comes back: the work mode, the page choice
and the two touch strips, which the bridge puts on the virtual joystick's axes. The plugin also makes
the import files for the fifteen Razer pages.

- **Switch:** `plugins: {companion: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing.
- **Code:** `bridge/plugins/links/companion/`: `client.py` (HTTP to Companion), `module.py` (what the
  Companion module gets), `variables.py` (custom variables and their import file), `pages.py` (the
  Razer pages). The Companion module itself is in `companion-module/`.
- **Settings:** `plugins: {companion: {...}}` in `config.yaml`: host and port of Companion
  (127.0.0.1:8000); `surface`, the id of your button device (optional); how often the strips and inputs
  are read; the page numbers under `pages`, the strips under `faders`.

Developed with Companion 5.1. On Windows, close Razer Synapse or the Loupedeck software first: they
hold the Stream Controller.

## Set up Companion

- **Never choose "Full Reset & Import"**: it wipes your whole Companion configuration. Always use
  **Import Preserving Unselected**.
- **Variables: the Companion module.** The bridge's values reach Companion through its own module
  (`companion-module/`): Modules → **Import module package** →
  `companion-module/sc-cockpit-relay-1.0.0.tgz`, then Connections → add **SC Cockpit Relay** and keep
  the name **scb**. Every value is then `$(scb:sc_speed)` and so on, with its meaning in the variables
  list. A variable a bridge update adds appears by itself once the bridge restarts: nothing to import
  by hand. Only what Companion keeps itself, because buttons set it (`sc_op_mode`, `sc_auto_page`,
  the strips and a few more), stays a custom variable. `python -m bridge --check` says whether the
  connection is there under the right name. More in
  [`companion-module/README.md`](../../../../companion-module/README.md).
- **Variables without the module** (old way): `python -m bridge --companion-vars
  companion/sc_variables.companionconfig`, then Import/Export → Import → only **Custom Variables** on
  → **Import Preserving Unselected** (it replaces your custom variables; `--merge <full export>`
  keeps your own). Pages made with `--companion-all` refer to the module, though.
- **All pages at once:** put the id of your Razer in `config.yaml` under `plugins.companion.surface` (see
  Surfaces in Companion) and run
  `python -m bridge --companion-all companion/sc_razer_all_pages.companionconfig`. The file holds
  fifteen pages (1 on foot, 2 SCM, 3 NAV, 4 turret, 5 salvage, 6 mining, 7 missiles, 8 refuel,
  9 work selector, 10 scan, 11-14 emotes, 15 ground vehicles), the trigger "SC: switch pages
  automatically" and the eight custom variables Companion keeps. Add the Companion module first.
  Import it with Buttons and Triggers on → **Import Preserving Unselected**. Switch on Custom
  Variables only when `--check` says some of those eight are missing: it replaces all your custom
  variables. Note: Buttons replaces *all* existing pages. The connection `scbridge` is reused by name.
- **One page:** `python -m bridge --companion-page <name> <file>` (names: on_foot, scm, nav, turret,
  salvage, mining, missile, refuel, work, scan, emotes1-4, ground). Import → *Destination Page* → link
  `scbridge`.
- **How the buttons work:** all colours, texts and fills are expressions on the button's layers
  (no feedbacks). The red border on a hit and the white border on touch are in the top layer
  "Border". The actions use full URLs to `http://127.0.0.1:8766`, so the connection's base URL does
  not matter.
- **Setting variables:** the module gets them from the bridge as numbers and text, so expressions like
  `$(scb:sc_h2_pct) < 25` work directly. The bridge also still sets custom variables with the same
  name where they exist (`POST /api/custom-variable/<name>/value`), for buttons of your own. One that
  does not exist is the module's: while the module is connected it is not tried again. After a start,
  or when the module goes away, the bridge waits 10 seconds for it before it says (in one line) which
  custom variables are missing.
- **Buttons to the game:** add the **Generic HTTP** module with base URL `http://127.0.0.1:8766`.
  A button then gets a POST action to the core's `/key/<action>`, for example `/key/gear` (holding,
  down and up, PANIC: see [Pressing keys](../../../../README.md#pressing-keys)). The plugin
  [`panelwin`](../../tools/panelwin/README.md) adds `/panel/toggle` to show or hide the panel windows.

## The touch strips

Surfaces → your Razer → LCD strips as *Fader / slider (legacy)*, with the variables `sc_fader_left`
and `sc_fader_right`, and turn on **Invert Fader Values**. Without invert the driver measures from the
top (top 0, bottom 256) and fills top to bottom; with invert the bottom is 0 and the top 256 and it
fills bottom to top, as the colours and the joystick axes expect. The plugin reads them 20 times a
second (`companion.fader_hz`) and the core puts them on the virtual joystick: X = speed limiter,
Y = laser power (mining), Z = tractor range, RX = beam spacing (salvage). After a page switch the
right strip does not jump: the new axis follows once you touch the strip again.

The strips never reach their end positions. The bridge therefore remembers the highest and lowest
position a strip ever sent (`cache/faders.json`) and scales to that, so all the way up really is full
in the game. Sliding all the way up and down once is enough. Fixed values go in `config.yaml`
(`plugins: {companion: {faders: {left_max: 240}}}` and so on). In slider mode the Razer draws no text on the strips, only the
fill (in the colour of the top square). The value is therefore on a key: `LIM` top left on SPD · G
(speed limiter), `PWR` on LASER (mining) and `RANGE` on MODULE (salvage); those keep showing the raw
position.

## The pages

- **Switching pages automatically:** the bridge sets `sc_page` (see `pages` in `config.yaml`); the
  trigger "SC: switch pages automatically" puts the Razer on that page, but only while
  `sc_auto_page` = 1. The round MODE button turns automatic off (LED blue = manual): the Razer then
  stays where you put it, even when you change state in the game. The AUTO key (on the work, scan
  and missile pages) selects the default operator mode of the master mode you fly in (the bridge
  looks at `sc_master_mode` when pressed: SCM = GUNS, NAV = QUANTUM; on foot or in a turret it sends
  nothing) and turns automatic back on. BACK on the work selector only turns automatic back on.
- **When the Razer stays put:** Companion switches the page itself, so the bridge cannot see it. Its log
  says every page it asks for (`Razer page: nav (3), was scm (2)`) and when the automatic goes off or
  on (`Razer: automatic off (the MODE button) …`). The bridge asked and the automatic was on, but the
  Razer did not move: look at the trigger "SC: switch pages automatically" in Companion (its event is
  a change of `scb:sc_page`, its condition `$(custom:sc_auto_page) == 1`).
- **Texts on the Razer** are in English, as in the game (SHLD | HULL, JETTISON, MISSILES, caution
  with the lamp names PWR, WPN, THR, SHLD …). The pages are called ON FOOT, SCM, NAV, TURRET,
  SALVAGE, MINING, MISSILES, REFUEL, WORK, SCAN, EMOTES 1-4 and GROUND.
- **Work selector and SCAN:** the work selector sets `sc_op_mode` (salvage, mining, refuel or scan;
  missiles are on SCM). SCAN has its own page (10): ping, scan target (hold), scan angle and radius on
  the right dials, and switches to mining and salvage. The SCAN key on salvage and mining goes there
  too. How the bridge keeps the work mode: see
  [What the bridge works out](../../../../README.md#what-the-bridge-works-out).
- **GROUND (15):** in a ground vehicle, a gravlev bike or a boat (`sc_ground` = 1) the Razer goes to
  this page: power, engines, weapons, headlights, HORN (sounds while you hold it), AUTO BRAKE, doors
  and EXIT, with hull, speed in km/h (`sc_speed_kmh`), fuel and caution on the bottom row. A work
  mode (mining in a ROC, say) still gets its own page, and the mining seat of a ROC-DS goes straight
  to MINING. The horn and auto brake use the game's own keys (Space and C), so they need no
  `bindings.py --apply`.
- **Out of the game:** in the menu, on the loading screen or when the game stops sending (no frame for
  3 s: closed in a seat, say) the Razer goes back to ON FOOT, once (`GS02` in the log). With the
  automatic off (MODE) it stays where it is.
- **Emotes:** EMOTES on ON FOOT (and on WORK) goes to four emote pages (11-14) with all 40 emotes
  from the game, 10 per page. `n/4 ▶` and the right dial page through, BACK returns to the page
  that fits the game. Automatic stays on: when you board a ship, the Razer follows again.
- **FLASHLIGHT and HELMET:** the FLASHLIGHT key is green while the bridge counts the light as on
  (`sc_flashlight`); HELMET on ON FOOT is green with the helmet on and red without, and flashes when
  oxygen is low (`sc_helmet`). How the bridge knows: see
  [What the bridge works out](../../../../README.md#what-the-bridge-works-out).
- **RAD · DRUGS and FOOD · DRINK on ON FOOT:** one key holds radiation (REM/s, left: amber when there is
  some, flashing red above the threshold) and drugs (%, right: yellow from 30%, flashing red from 50%); the key
  next to it shows nutrition and hydration with a bar and the number each, as the game's HUD shows them
  (`sc_hunger`, `sc_thirst`; orange below 30%, flashing red below 15%). Make the page with
  `--companion-page on_foot companion/sc_page_on_foot.companionconfig` and import it over page 1 in Companion
  (not *Full Reset & Import*).

## Options of `python -m bridge`

These work while the plugin is off too (they only write a file):

| Option | Does |
| --- | --- |
| `--companion-all FILE` | full export: all pages, the page trigger and the custom variables Companion keeps (the rest comes from the Companion module) |
| `--companion-page NAME FILE` | import file for one page |
| `--companion-vars FILE` | import file with all variables (`--merge EXPORT` keeps your own variables) |

## Endpoints

| Endpoint | Gives |
| --- | --- |
| `GET /companion/variables` | every variable with its meaning, for the module |
| `GET /companion/stream` | the live values for the module (Server-Sent Events) |

## Troubleshooting

- **"Variable does not exist in Companion":** create it (import the variables, or add the module);
  the bridge tries again every 30 s.
- **A strip runs the wrong way:** put the axis in `joystick.invert` in `config.yaml`.
- **The module gets no values:** is the bridge running, and is this plugin on? With the plugin off
  `/companion/stream` answers 404 and says so. `python -m bridge --check` checks the connection.

## When it is off

No connection to Companion at all: no values go there and the strips and work mode do not come back.
The panel, the keys and the endpoints that Companion presses (`/key/<action>`) work as before, so a
Companion button with a Generic HTTP action still reaches the game.
