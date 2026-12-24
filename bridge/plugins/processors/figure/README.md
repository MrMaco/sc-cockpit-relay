# Body status (plugin `figure`)

The panel's block *Body status*, on foot: a figure that lights up with the gear you wear, its outline in
the colour of your health, and next to it your health, oxygen, body temperature, radiation and
intoxication.

- **Switch:** `plugins: {figure: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window
  (the bridge restarts to apply it). On by default.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** for the gear the plugin [`gamelog`](../../sources/gamelog/README.md) (it reads Game.log);
  without it the figure stays grey and only the values show. The values come from the telemetry.
- **Code:** `bridge/plugins/processors/figure/__init__.py` (the log lines); the block is
  `dash/mod-figure.js` and `dash/mod-figure.css`.

## What it shows

| Part | From | Note |
| --- | --- | --- |
| helmet | `sc_helmet`, `gear_helmet_state` | lit when it is on your head, amber in your hand, an outline when it is off; blinks red when it is not on and there is no air (the same rule as the gear block) |
| core, arms, legs, backpack | `gear_core`, `gear_arms`, `gear_legs`, `gear_backpack` | lit when that slot holds something (Game.log) |
| undersuit | `gear_undersuit` | the body under the armour is filled when you wear one |
| outline | `sc_health`, `sc_health_max` | amber below 50 %, red below 25 % (the same as the big numbers). The game sends one health for the whole body, nothing per arm or leg |
| health, oxygen, temperature | `sc_health`, `sc_o2`, `sc_suit_temp` | with the colours of the big numbers (*readouts*) |
| radiation, intoxication | `sc_radiation`, `sc_drugs` | with the colours of the facts block. Radiation comes only where there is some; intoxication was never seen in 5.0 so far (not in 103,512 frames of the black box, 24-12-2026): it shows — until it comes |

The figure is a drawing of its own, not one from the game. It comes on the screens *All in one*,
*Instruments*, *Components and weapons* and *Ship model*, above the gear; put it elsewhere with `figure` in
`dashboard.yaml` or in the panel's edit mode.

## Log lines

[Log codes](../../../../docs/log-codes.md), in `logs/bridge.log` (not in a replay or the demo):

- **FG01** when the lit zones change: `FG01 OK - body status: helmet on, core, arms, legs, undersuit; empty:
  backpack`. Only the names of the zones, never the name of an item.
- **FG02** once while the bridge runs, after 20 seconds on foot without a break: which of the values came.
  FAIL when health, oxygen or temperature did not.

## When it is off

The block is left out of every screen (here and on other screens) and the lines are not written. The gear
block and the values in the other blocks are not this plugin's: they stay.
