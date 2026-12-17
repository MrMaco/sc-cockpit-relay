# Missions and blueprints (plugin `missions`)

What Star Citizen's missions pay, above all blueprints, and which blueprints you have: the
[missions window](../../../README.md#missions-window) to look things up, and while you play the
panel and Companion show how many of the blueprints the contract you took can give are not yours yet,
and the chance that completing it gives you one of those.

- **Switch:** `plugins: {missions: {enabled: false}}` in `config.yaml`, or the card **Missions and
  blueprints** under **Plugins** in the setup window (the bridge restarts to apply it). On by default.
- **Needs:** the game data (`missions.json`, from `python -m bridge.scdata` or **Read the game files** in
  the setup window) and the contracts from `Game.log` (plugin [`gamelog`](../gamelog/README.md)). With 5.0
  telemetry the contract you track in the mobiGlas counts first.
- **Code:** all of it is in `bridge/plugins/missions/`: `data.py` (its part of `python -m bridge.scdata`:
  `missions.json`), `owned.py` (the blueprints you have), `window.py` (the missions window's side in the
  setup window; the page itself is `dash/missions.*`) and `__init__.py` (the plugin while you play).

## How it works

`Game.log` has a notification for every contract you accept ("Contract Accepted: Claim #15719: Origin
890 Jump Salvage Rights"), complete, fail or lose, and for every blueprint you get. The plugin keeps the
contracts that are still open in this game session and looks the title up in the game data: the same
title, or the one with its parts filled in (`Claim #~mission(ClaimNumber): ~mission(Ship) Salvage
Rights`). Some titles fit several contracts (a refuel request of each difficulty); then it counts the
blueprints of all of them and the best chance.

The blueprints you have are the list of the missions window (`cache/blueprints.json`, with your own
ticks) and what this game session's log says you got, so a new blueprint counts at once. The plugin only
reads that file: the missions window is the one that writes it. Logs the file does not know yet (when you
never opened the window) are read once, in memory, when the bridge starts.

The chance is the game data's: per blueprint reward a chance, and one blueprint drawn from its pool by
weight. Whether the game draws again when you already have the one it drew, the data does not say; the
plugin assumes it does not.

## What it gives

| Variable | What |
| --- | --- |
| `sc_mission` | the contract: the one you track (5.0), else the last one you accepted that is still open |
| `sc_mission_giver` | who gives it |
| `sc_mission_known` | 0/1: the game data has its title |
| `sc_mission_bp_new`, `sc_mission_bp_all` | blueprints it can give that are not yours yet, and in all |
| `sc_mission_bp_chance` | 0-100: the chance that completing it gives you one that is not yours yet |
| `sc_mission_bp_names` | the first of those new ones, then +N |
| `sc_missions_open`, `sc_missions_bp_new` | your open contracts, and the new blueprints they can give together |
| `sc_bp_last`, `sc_bp_owned`, `sc_bp_session` | the last blueprint you got, how many you have, how many this session |

The panel's contract block shows them under the contract (on 4.x, which sends no contract in its
telemetry, the block shows the contract from `Game.log` with only this line), and lights up when a new
blueprint comes in. In Companion they are variables of the module's connection (named **scb**); a button
with the text `BP $(scb:sc_mission_bp_new)/$(scb:sc_mission_bp_all)` shows "BP 3/12", and one with
`$(scb:sc_mission_bp_chance)%` the chance.

Not known: contracts you accepted in an earlier game session (`Game.log` starts again with every game
start; with 5.0 the tracked contract is known anyway), and a contract whose title the game data does
not have (an event, a contract of a newer patch: run `scdata` again).

## When it is off

None of it runs: `python -m bridge.scdata` makes no `missions.json`, the setup window has no Missions
page (nor button), the tray no Missions item, Companion no `sc_mission` variables, and the contract
block no blueprint line. `cache/blueprints.json` stays as it is, for when you switch it on again.
