# Black box and recap (plugin `blackbox`)

The game does not say why you die and does not report collisions. This plugin works both out from the
telemetry: it keeps the last minute in memory (the black box), tells a bump, a collision or a crash
from the ship's own braking, and when you go down it shows a **death recap** on the panel with the
most likely cause.

- **Switch:** `plugins: {blackbox: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing. It shows its recap and collision messages on the
  [panel](../../../../dash/README.md); respawns and the game's "Incapacitated" notice come from the plugin
  [`gamelog`](../../sources/gamelog/README.md) when that is on (it wants `log.respawn` and `log.notification`).
- **Code:** `bridge/plugins/processors/blackbox/`: `blackbox.py` (the black box), `recap.py` (the death recap),
  `collision.py` (collisions).

## Death recap

Since mid-November 2025 the game's log no longer writes kills, and the telemetry has no cause of
death. The plugin keeps the last 90 seconds of what it does see and, when you go down, picks the most
likely cause:

| Where | Causes it can tell |
| --- | --- |
| In a vehicle | ship destroyed (hull to zero or critical, with the hits), crash (a collision just before, or from speed to a standstill without hits), killed in combat (hits in the last 30 s, or the HIT lamp still lit: it can stay lit through many hits); a power plant that went out is mentioned |
| On foot | suffocated (no air without a helmet, or the suit out of oxygen), radiation poisoning, drug overdose, hypothermia, heatstroke, dehydration, starvation, sudden heavy damage (a fall, an explosion or gunfire), health that ran out over time |

It sees you go down from your health reaching 0, from the game's "Incapacitated" notice in
`Game.log` and from the death events when the game sends them. The card on the panel shows "You went
down" first; a respawn (your loadout in `Game.log` again) turns it into "You died ... Respawned at
...", and health coming back without one into "Revived". When the data shows nothing that explains
it, it says so instead of guessing. **RECAP** in the panel's top bar opens the last one again for 30
minutes. Every recap is also written to `logs/deaths.jsonl`.

## Collisions

Collisions show in the telemetry. Tuned on real crashes (03-12-2026): a collision is a **spike that
stands alone**. The speed drops in one frame while the frames before and after brake far less (into a
hangar wall 133 → 19 m/s, into an object in space 990 → 247 m/s), or the G meter jumps for one frame
(2754 G on that space crash). The ship's own braking is a smooth curve instead: switching from NAV to
SCM at 794 m/s braked up to 552 m/s² and showed 58 G, but every frame about as hard as the one before.
Spacebrake stays under 140 m/s², and speed gained (boost) never counts. From 5.0 shields or hull
dropping while the HIT lamp stays off lowers the bar. Quantum travel, a change of seat or vehicle and
gaps in the stream are left out. From 5.0 the time between frames comes from the game's own clock: the
stream delivers frames unevenly, and by the time they arrived an Anvil Arrow braking smoothly looked
like 45-215 m/s² (three false candidates on PTU, 18-12-2026).

A collision shows on the panel (a short message and the red border), goes into the log and into the
death recap ("Crash: 133 → 5 m/s"), as a bump (under 10 m/s lost), a collision (10-40 m/s) or a crash
(more).

## The black box

The black box keeps the last minute of raw telemetry in memory. On a collision, on a near miss
("maybe-collision": a spike that did not stand alone, or a G reading well above the ship's limit; at
most one per 10 seconds), and when you go down or die, it saves the 45 seconds before and the 10
seconds after to `logs/blackbox/` (the newest 200 are kept). The setup window lists the latest ones
and has **Save the last minute** for anything it missed (`POST /blackbox`, also for a Companion
button). The files can be played back with
`python -m bridge --replay "logs/blackbox/<file>.jsonl.gz" --dry-run`. A crash it missed or a false
alarm: keep that file, it is what the thresholds in `collision.py` are tuned with.

With `--replay` or `--demo` nothing is written to `logs/`, but the recap and the collisions still
work.

## Endpoint

`POST /blackbox`: save the last minute now. Answers with the file's name.

## Files

`logs/deaths.jsonl` (every recap, in English) and `logs/blackbox/` (the saved minutes), both not in
git.

## When it is off

No black box, no collision messages and no death recap: the panel's recap card stays closed and
**RECAP** has nothing to show. Hits (`sc_hit`, the red border) stay: they are part of the core.
