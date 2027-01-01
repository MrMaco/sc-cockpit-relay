# The panel

The cockpit panel: a web page with the live values, warning lamps and buttons, served by the bridge at
**http://127.0.0.1:8766/dash/**. It is part of the core: it is always there while the bridge runs, and
only on this PC (127.0.0.1). It is made to sit on a second monitor (see the plugin
[`panelwin`](../bridge/plugins/tools/panelwin/README.md)), on a tablet, phone or TV (see the plugin
[`remote`](../bridge/plugins/links/remote/README.md)) or in any browser on this PC. Without the game you can
look at it with `python -m bridge --demo --dry-run`.

- **Code:** this folder is the page (HTML, CSS, JavaScript, fonts, texts; every block a module:
  `mod-<name>.js` and its `.css`); `bridge/dash.py` serves it (the value hub, the streams, the layout
  of `dashboard.yaml`) and `bridge/screens.py` keeps the screens you arrange.
- **Plugins add to it:** a block and an answer at `/dash/<name>`. While such a plugin is off its block
  is on no screen: the scan block ([`scan`](../bridge/plugins/processors/scan/README.md)), the gear block
  ([`gamelog`](../bridge/plugins/sources/gamelog/README.md)) and the wireframe of the ship
  ([`models`](../bridge/plugins/processors/models/README.md)). The death recap card shows what the plugin
  [`blackbox`](../bridge/plugins/processors/blackbox/README.md) sends.

## What the panel shows

- **On foot:** the mission tracker on top, health, oxygen (with a light for breathable air), body
  temperature, heart rate, nutrition and hydration, radiation and drugs (each with a light), the
  **gear slots** (from the plugin [`gamelog`](../bridge/plugins/sources/gamelog/README.md#gear-on-foot)), and buttons for
  the suit, the mobiGlas and 16 **emotes** (wave, salute, point, cheer, dance, sit …). From 5.0 the
  game runs the emotes itself; before that they need the routes from `bindings.py --apply`.
- **Mission tracker (from 5.0):** the tracked contract with its giver, the current objective in large
  type (places in the game's emphasis are green), "Objective 2 of 4" with a bar per objective, and the
  time left (amber under 5 minutes, red under 1). A new objective lights up for a moment. Without a
  tracked contract it says so, instead of disappearing.
- **Vehicle:** one view for everything you sit in. It adapts to the vehicle type the game reports:
  - in a ship: speed, vertical speed, (radar) altitude, G-force, hydrogen, quantum fuel (from 5.0),
    boost, countermeasures, weapons, the warning lamps and the quantum state, with buttons for
    power, flight, quantum, defense and leaving;
  - in a ground vehicle, a gravlev bike or a boat (`sc_ground` = 1): speed in km/h and m/s, hull
    (from 5.0), fuel, boost and weapons; the parts that only fit a ship (altitude, G-force, quantum,
    countermeasures, gear) step aside and the Drive buttons (horn, auto brake) appear. As long as
    the game sends no data for the vehicle (wheeled ground vehicles such as the ROC, the MDC and the
    MTC, in 4.x and 5.0; gravlev bikes such as the Dragonfly did send it in 4.x, 5.0 not tried yet),
    every block that would only show
    dashes steps aside, the readouts say so, and the buttons get the room. Shields and hull only
    show in a ground vehicle once the game sends the hull (5.0).

  On a wide screen (wider than 1100 px) the Vehicle view fills the screen height: every column is as
  tall as the screen and scrolls by itself when it holds more (a shadow along the bottom edge then
  shows there is more). The gauges take what their column has left, so the digits grow, and the
  warning lamps grow up to 40 % of the screen. What has no data steps aside: altitude and vertical
  speed in space (then speed and G are left, one above the other) and quantum fuel in a recording from
  before 5.0. The top
  bar shows the ship's name as the game writes it ("Mustang Alpha", "C8R Pisces Rescue").
- **Components and weapons:** the weapons by the game's own name ("CF-337 Panther Repeater"), with
  their size (S3), how many sit side by side and their state: ready, "2 of 4 ready", not ready, no
  power, or not in the current weapon group. The **Components** block lists the power plant,
  thrusters, coolers, shields, weapons, quantum drive, radar, life support and gravity, each with
  a light and its state: off, on, caution or fault (from the system's warning lamp), reloading for
  the weapons, the shield level from 5.0 and spooling / ready / in transit for the quantum drive. A
  system the ship has never powered since you boarded (no gravity generator, a buggy without guns)
  stays out of the list. The game does not report which power plant, cooler or quantum drive is
  fitted (not in the telemetry, not in Game.log), so those show by system, not by model.
- **Auto** switches between On foot and Vehicle when you leave or take a seat. Pick a view
  yourself and Auto turns off until you tap it again.
- **Buttons** send the same actions as the Razer, through the core's `/key/<action>`, so with the same
  routes. A button lights green ("ON") when the game says something is on. EJECT and PANIC need a
  second tap within 3 seconds.
- **Death recap:** when you go down or die, a card opens over the panel with the most likely cause,
  where it happened, a few numbers and the last moments (from the plugin
  [`blackbox`](../bridge/plugins/processors/blackbox/README.md)). **RECAP** in the top bar opens it again for
  30 minutes.
- **From 5.0** the top strip also shows your location, jurisdiction, armistice zone and CrimeStat,
  and the panel shows the tracked contract, the quantum destination with ETA, shields per face and
  a warning in the top bar when performance is poor: FPS under 25, server FPS under 10, ping over
  200 ms or VRAM over 90 % full, for at least 3 seconds (red when it gets really bad: FPS under 15,
  server FPS under 5, ping over 350 ms, VRAM over 97 %). It goes away after 6 seconds of good values.

Which buttons go where is set in `dashboard.yaml`. After a change, reload the page (F5) or run
`python -m bridge.panel` again for the panel on the second monitor; the bridge does not need a
restart. A button has an `action` (name from `bindings/razer.yaml`) and optionally `label`, `state`
(the variable that lights it), `lit` (values that mean "on"), `confirm: true` and `only: ship` or
`only: ground`. Do not use `on:`, because YAML reads that as `true`.

## Screens

Every device that shows the panel picks a **screen** with the menu at the top (or with
`?screen=<id>` in the address), and keeps that choice. A screen is a set of blocks in columns,
defined under `screens:` in `dashboard.yaml`:

| Screen | Shows |
| --- | --- |
| All in one | in a vehicle: the gauges, fuel and components, then shields and hull, quantum, weapons and mission, then the buttons with the power pips; on foot: the mission, vitals, body status and gear, and buttons |
| Instruments | the compass, the big numbers, shields and hull, fuel, countermeasures and weapons, components (on foot: also the body status and the gear) |
| Components and weapons | the power distribution (pips), the components with their state, fuel, the weapons by name and the warning lamps (on foot: the body status and the gear) |
| Buttons | only the buttons, large and spread over the screen |
| Scanning | the scan block (type a scan signature, see what rock it is; plugin [`scan`](../bridge/plugins/processors/scan/README.md)) next to the gauges and fuel |
| Details | the flight assists, the quantum drive, the surroundings, the settings and how the game runs (plugin [`details`](../bridge/plugins/processors/details/README.md)) |
| Warnings and mission | the contract, quantum and caution, your party (plugin [`party`](../bridge/plugins/processors/party/README.md)) and the lamps |
| Missions | the missions search apart: what you search (with the contract), what it found, and the blueprint you tap in it in full (plugin `crafting`); put `missions_result` or `blueprint` on another device's screen to read there what you type and tap on the phone |
| Ship model | a wireframe of the vehicle with its shield faces (plugin [`models`](../bridge/plugins/processors/models/README.md)) and the compass under it, next to the shields and numbers (on foot: the body status and the gear) |

You can change these or add your own from the blocks `readouts`, `body`, `gear`, `figure`, `shields`, `fuel`,
`arms`, `systems`, `power`, `pips`, `model`, `lamps`, `facts`, `contract`, `scan`, `scan_input`, `scan_result`,
`missions`, `missions_input`, `missions_result`, `blueprint`, `compass`, `party` and `switches` (the
list is in `dashboard.yaml`). A block that belongs to a plugin that is off (`scan` and `missions` and their halves, `blueprint`, `gear`, `figure`, `model`, `compass`, `party`)
is left out of every screen. `shields` draws the four shield faces around the ship with the hull in its
middle: the ship's own model seen from above, in its pose and with its glow and exhaust (the game's or your own, from the plugin
[`models`](../bridge/plugins/processors/models/README.md)), else the outline of a ship. Until Star Citizen 5.0
sends the levels it shows the shield system's state (on, off, fault) on every side. `power` is a row of pips, one per system: lit when it has power, dark when
not, amber or red for a caution or fault. The game reports power per system as on or off, not how
many pips each system gets; `pips` keeps an estimate of those (see [Power pips](#power-pips)). Once a
build reports the distribution, the schema report and the setup window say so, the bridge logs which
fields it found, and a field that turns from on/off into a group of values is logged as a warning
instead of giving wrong values.

A screen can lay out a view differently (`foot:` or `vehicle:`, with its own `widths`): All in one
does that on foot, with the mission tracker at the top left. On a narrow screen (a phone) the columns
stack. A button group with `style: keys` shows flat keys with the name on them, like the emotes.

**Arranging a screen in the panel:** the small key with a frame and columns, next to the screen menu,
opens the edit mode (on this PC, and on a tablet or phone that may press buttons; not on a TV or a
view-only screen). An amber bar then shows what you can do:

- drag a block by its handle (mouse or touch), or move it with the arrow keys on the handle;
- **×** on a block takes it off the screen, **+ Add block** under a column puts one back;
- **Add column**, **×** on a column, and the grip between two columns sets their widths;
- the view buttons switch between on foot and in a vehicle: each keeps its own layout, and what
  you see is what is saved;
- a block with options shows them under its name (the power pips: lying or upright);
- **Name**, **New screen**, **Delete screen**, **Back to default** (for a screen of `dashboard.yaml`
  you changed) and **Bring back a screen…** (one you deleted). The panel window on the PC never gets
  typed keys (the game keeps the focus), so tapping the name there opens a keyboard on the screen;
  the key next to the name opens it on any device.

Nothing is pressed while you arrange. **Save** sends the screen to the bridge, which writes it to
`screens.yaml` next to `dashboard.yaml` (not in git; the previous file goes to `backups/screens/`
first) and every device loads it at once. `dashboard.yaml` itself is never written: a screen in
`screens.yaml` with the same id replaces that one, another id is a new screen. When two devices
arrange at the same time, the second to save is told and saves again to keep its own.

**Folding blocks:** every block has a title bar (Instruments, Fuel, Warning lamps, Mission …). Tap it
to fold the block down to that bar, tap again to open it. The other blocks move up. Each device
remembers what you folded, per view (On foot or Vehicle), also after a reload.

## Themes

Pick a look under **Theme** in the top bar (each device keeps its own), set the default for every
device in `dashboard.yaml` (`theme: overhead`), or add `?theme=<name>` to the address for one page.
Every theme covers both views.

| Theme | Look |
|---|---|
| `overhead` | grey overhead panel with engraved letters and the B612 cockpit typeface (the default) |
| `glass` | glass multifunction display: cyan line work, corner marks, keys with a lamp strip; on a wide screen a speed tape, the speed of the last 30 seconds and G against the ship's limit |
| `maker` | follows the maker of the ship you sit in: the game's own maker of the ship once the game files were read, else its name; otherwise overhead |

And one theme per ship maker, each in the spirit of that maker's cockpits. They share five base
shapes and differ in colour, typeface and small touches:

| Theme | Base | Look |
|---|---|---|
| `aegis` | tabbed | steel teal on graphite, cut corners, tabs as headings, the key's top edge shows its state |
| `anvil` | glass | mint line work on deep navy glass, like military avionics |
| `aopoa` | organic | sky blue and lime on deep green, rounded shapes with a soft glow |
| `argo` | panel | safety orange on charcoal, a work vehicle |
| `banu` | organic | flame orange and sulphur yellow on dark wine, patchwork plates |
| `cnou` | soft | white and lime on midnight blue, simple and friendly |
| `crusader` | soft | deep blue with sky-blue accents, light lettering |
| `drake` | rugged | riveted plates, hazard stripes, stencil letters, chunky keys, bulbs |
| `drake_classic` | rugged | as `drake` in green: dark green plates and keys, green titles (the game's other Drake style, S_DRAK_HUD_G), Drake's orange stripes; only by hand |
| `esperia` | organic | red and slate, Tevarin lines, gem-cut keys |
| `gatac` | organic | violet and cyan on deep purple, gem-cut keys |
| `greycat` | panel | grey work panel with sage green markings, square marks, mono digits |
| `kruger` | tabbed | cream and mint on dark green, sharp cut corners |
| `mirai` | soft | cyan and hot pink on midnight blue, slanted titles |
| `mirai_classic` | soft | as `mirai`, with the older Mirai HUD's deeper cyan and magenta (Fury, Pulse, Razor) |
| `misc` | soft | gold and teal, a work ship |
| `origin` | soft | soft blue on night blue, thin digits and round keys, the luxury look |
| `origin_2026` | soft | as `origin`, with the newer Origin HUD: pale blue on a darker night (M60) |
| `rsi` | panel | lavender and orange on dark teal, underlined titles (the newer RSI HUD, the Galaxy) |
| `rsi_classic` | panel | as `rsi`, with the older RSI HUD's softer lavender, orange and green (Aurora Mk II) |
| `tumbril` | rugged | red-orange on dark brown, a military ground vehicle |
| `vanduul` | tabbed | violet on deep purple, sharp and hostile (the Scythe, Glaive and Blade get Esperia's red) |

The three with `_classic` or `_2026` are a maker's other HUD in the game: `rsi` and `mirai` have the
colours of the newer one (the Galaxy, the Guardian), `origin` those of the older one (the 100i). `maker`
picks them from the game's own maker of the ship once the game files were read (`bridge/makers.py`).
`drake_classic` is only picked by hand: no maker in the game points to its green style, which the game
uses for the common MFD diagrams and the map display, while Drake's own screens are orange. That it is
Drake's classic MFD colour comes from a player's memory and is not confirmed from the game files; the
game's green style keeps Drake's brown background, so its dark green plates and keys are this panel's own.

Green, amber and red mean the same in every theme (on, caution, warning). The fonts are in `dash/`,
so the panel needs no internet. For `maker` the bridge sends `sc_ship_maker`; without the game's
texts it uses the maker code in the ship's class (e.g. `DRAK_Cutlass_Black` → `drake`).

## Languages

The panel speaks English, Dutch (Nederlands), German (Deutsch) and French (Français); English is the
default. Pick another under **Language** in the top bar (each device keeps its own), set the default
for every device in `dashboard.yaml` (`language: en`), or add `?lang=<code>` (`en`, `nl`, `de`, `fr`)
to the address for one page. **Auto** follows the language the game runs in once the bridge can tell,
and until then the language of the device. Numbers follow the language too (1,234.5 / 1.234,5 / 1 234,5). The tray
icon follows the same setting.

Translated: everything the panel writes itself, the button labels and group titles that come with
the project, and the death recap and collision messages (the bridge sends those as messages, so each
device shows them in its own language; the log and `logs/deaths.jsonl` stay in English). A label or
title you wrote yourself in `dashboard.yaml` stays as you wrote it. Names from the game itself (ships,
weapons, gear, places, mission texts) stay as the game sends them, and the warning lamps keep their
cockpit abbreviations (PWR, THR, SHLD …). The setup page, the pairing page and the Companion buttons
are still in English.

**Adding a language:** copy `dash/lang-en.json` to `dash/lang-<code>.json` and translate the values.
Keep the placeholders as they are: `{name}` is a value, `{name:1}` a number with one decimal,
`{name:3s}` a number with three significant digits, and keys ending in `.one` / `.other` are the
singular and plural. Then add the code to `LANGS` in `bridge/i18n.py` and to `LANGS` and `LOCALE` in
`dash/i18n.js`, and run `pytest tests/test_i18n.py`: it checks that every key is there with the same
placeholders. The German and French texts are a first version; corrections by native speakers are
welcome.

## Power pips

The `pips` block (on the screen *Components and weapons*) shows how the ship divides its power. The
strip at the top is the power plant, one cell per segment, coloured by the system that takes it, with
the count used of made. Below it, per system its pips; a mark under a cell is the least it needs.
Weapons, engines (thrusters) and shields have keys: `+` and `−` move one pip, `MAX` and `MIN` all the
way, `RESET` puts all three back. These are the game's own Power Triangle keys (F5, F6, F7: tap for
one more, Alt+tap for one less, hold for max or min; F8 resets), so nothing has to be bound; they are
also actions for Companion and the Razer (`pwr_wpn_up` … `pwr_shd_min`, `pwr_reset`). Coolers, radar,
life support, the quantum drive (in NAV) and mining or salvage tools (in SCM, in every work mode) take a
fixed share. A system the
telemetry reports without power is drawn as an outline and does not count. The block lies down or
stands upright (an option of the block in the edit mode).

How many segments the power plant makes and what each system can take comes from the game's own data
(`python -m bridge.scdata` writes it to `cache/sc/power.json`). Where the pips are is an **estimate**:
the telemetry does not report it, not in 5.0 either. The game keeps a ship's pips until you claim it; so does
the bridge: it knows a ship by its number in `Game.log` (plugin [`gamelog`](../bridge/plugins/sources/gamelog/README.md#your-ships-by-their-number),
kept only as a hash) and starts it where you left it (`cache/power-last.json`). A ship it does not know (claimed,
new, after a wipe, or none got from a terminal yet) starts at the base, where the game starts them (from the
game's data: in 5.0 each pool at a fifth, in 4.x at half; when that is more than the plant makes, the system
with the most to spare gives first). `bridge.log` says which: `(as you left this ship, 25-12 02:14)`, `(base: a
ship the bridge does not know yet)` or `(base)`. The bridge counts the pips it sends itself; `RESET` puts them at
the base, as F8 does in the game. What you change another way, in the game's power screen or with your
own keys, it does not see: `RESET` (or F8 in the game) makes it right again. If a ship starts
differently in the game than the estimate, write its start in `power.yaml` in the project folder (as the
game's power screen shows it right after boarding; not in git):

```yaml
GAMA_Hyun: {weapons: 2, engines: 2, shields: 6}    # a class, or its start for all variants
```

The power plant and the components are the factory's, unless you chose your own on the fleet page (the Model
window, *Your parts*: plugin [`fleet`](../bridge/plugins/processors/fleet/README.md#your-parts)). Then the
total and each system's least and most come from your parts (`cache/power-fit.json`), from the next time you
board that ship, and the corner of the block says *your parts* instead of *estimate*.

Once the telemetry reports the pips, the schema report says so (see [Screens](#screens)) and the
block can show the real ones.

## Endpoints

All on the bridge's local port (127.0.0.1:8766):

| Endpoint | Gives |
| --- | --- |
| `GET /dash/` | the page and its files (`dash/`) |
| `GET /dash/stream` | the live values (Server-Sent Events: a full set, then the changes) |
| `GET /dash/state?since=<n>` | the values that changed since `n`, for a browser without EventSource |
| `GET /dash/layout` | `dashboard.yaml` with `screens.yaml` over it, and the blocks of plugins that are off |
| `GET /dash/whoami` | this PC: buttons allowed |
| `GET /dash/<path>` | a path a plugin adds: `/dash/scan` (plugin `scan`), `/dash/missions` (plugin `missions`), `/dash/model?ship=<class>` (plugin `models`); while that plugin is off it says so |
| `POST /dash/screens` | a screen arranged in the panel |

Buttons are only accepted from the panel's own page: other websites get 403, and the page may not be
put in a frame by another site. Keys from the panel go to the game like keys from Companion: through
the virtual joystick, through the game itself (5.0), or through the keyboard with Star Citizen made
the active window first.

## Files

| File | What |
| --- | --- |
| `dashboard.yaml` | the screens, blocks and buttons that come with the project (yours to change) |
| `screens.yaml` | the screens you arranged in the panel (made by the bridge, not in git) |
| `dash/` | the page: `index.html`, `dash.js`, a module per block (`mod-<name>.js` and `.css`), the themes, the fonts, the texts (`lang-*.json`) |
| `power.yaml` | your own start of the power pips per ship (optional, not in git) |
