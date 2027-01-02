# Body status (plugin `figure`)

The panel's block *Body status*, on foot: a figure that lights up with the gear you wear, its outline in
the colour of your health, and next to it your health, oxygen, body temperature, radiation and
intoxication.

- **Switch:** `plugins: {figure: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window
  (the bridge restarts to apply it). On by default.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** for the gear the plugin [`gamelog`](../../sources/gamelog/README.md) (it reads Game.log and
  offers what you wear by class, `log.gear`); without it the figure stays grey and only the values show.
  For the shapes from the game: **Read the game files** once after every patch (`cache/sc/figure.json`).
  The values come from the telemetry.
- **Code:** `bridge/plugins/processors/figure/`: `__init__.py` (the plugin, `/dash/figure`, the log lines)
  and `shapes.py` (figure.json and the silhouettes); the block is `dash/mod-figure.js` and
  `dash/mod-figure.css`.

## What it shows

| Part | From | Note |
| --- | --- | --- |
| helmet | `sc_helmet`, `gear_helmet_state` | lit when it is on your head, amber in your hand, an outline when it is off; blinks red when it is not on and there is no air (the same rule as the gear block) |
| core, arms, legs, backpack | `gear_core`, `gear_arms`, `gear_legs`, `gear_backpack` | lit when that slot holds something (Game.log) |
| undersuit | `gear_undersuit` | the body under the armour is filled when you wear one |
| outline | `sc_health`, `sc_health_max` | amber below 50 %, red below 25 % (the same as the big numbers). The game sends one health for the whole body, nothing per arm or leg |
| probably injured | `sc_health_max` | a line under the values when the top of your health is under 100: `Probably injured: your maximum health is 86 (−14 %)`. An injury lowers that top, more with each injury (RSI's medical guide; 95 and 86 seen in the black box files); the game sends no limb or tier, in the telemetry or in Game.log (tried 02-01-2027). Health itself counts against 100, here and in the big numbers, so an injury shows as less health (as on Companion) |
| health, oxygen, temperature | `sc_health`, `sc_o2`, `sc_suit_temp` | with the colours of the big numbers (*readouts*) |
| radiation, intoxication | `sc_radiation`, `sc_drugs` | with the colours of the facts block. Radiation comes only where there is some. Intoxication did come in 5.0 (FG02, 24-12-2026), though not in 103,512 frames of older black box files: it shows — until it comes |

## The shapes from your game files

The body and the armour you wear are drawn with the game's own shapes, as silhouettes seen from the front:

- **Read the game files** writes `cache/sc/figure.json`: where in `Data.p4k` the body's parts are (torso,
  arms, legs; a man's `male_v7` and a woman's `female_v2`) and, for every armour item (core, arms, legs,
  helmet), which model it has for a man and for a woman.
- While the bridge runs, each part becomes a silhouette once: its lightest model with enough detail, seen
  from the front, its outline traced and made simpler. That goes into `cache/figure/` (not in git), so a
  part is read from `Data.p4k` only once (0.2 s for a whole figure in a test on 24-12-2026).
- When your armour changes, the shapes are made again in the background and the block fetches them
  (`GET /dash/figure?body=male`).

The game keeps the body in an A-pose (the arms half down), so the figure stands that way. Armour lies on
the body in the same space. The head and the backpack stay the block's own shapes: the game's body has no
head of its own, and the backpack's model has no place on the body yet. The undersuit is the body itself,
filled. The model an item is worn with is taken, not the one it lies loose with (a `_prop`). A part the
reader cannot make (no Read the game files yet, a patch since, a model it does not know) or whose shape does
not lie where that slot belongs (a helmet above the shoulders, a core around the chest, arms out to the
sides, legs down to the feet) is drawn with the block's own shape; FG03 says which, and why.

A man's figure is the default. A screen can show a woman's: `- {block: figure, body: female}` in
`dashboard.yaml`, or *Figure* in the panel's edit mode. The bridge does not work it out from your data.

The figure comes on the screens *All in one*,
*Instruments*, *Components and weapons* and *Ship model*, above the gear; put it elsewhere with `figure` in
`dashboard.yaml` or in the panel's edit mode.

## Log lines

[Log codes](../../../../docs/log-codes.md), in `logs/bridge.log` (not in a replay or the demo):

- **FG01** when the lit zones change: `FG01 OK - body status: helmet on, core, arms, legs, undersuit; empty:
  backpack`. Only the names of the zones, never the name of an item.
- **FG02** once while the bridge runs, after 20 seconds on foot without a break: which of the values came.
  FAIL when health, oxygen or temperature did not.
- **FG03** when the shapes were made again (at the start and when your armour changes): how many body parts
  and which armour came from the game files, and how long it took. FAIL with why not.
- **FG04** when the top of your health goes under 100 or changes there: `FG04 OK - probably injured: your
  maximum health is 86 of 100 (-14 %)`; when it is back: `FG04 OK - maximum health back to 100: no injury any
  more`. Numbers only.

## When it is off

The block is left out of every screen (here and on other screens), no shapes are made and the lines are
not written; `cache/figure/` and `cache/sc/figure.json` stay as they are. The gear
block and the values in the other blocks are not this plugin's: they stay.
