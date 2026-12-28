# Missions and blueprints (plugin `missions`)

What Star Citizen's missions pay, above all blueprints, and which blueprints you have: the
[missions window](../../../../README.md#missions-window) to look things up, and while you play the
panel and Companion show how many of the blueprints the contract you took can give are not yours yet,
and the chance that completing it gives you one of those.

- **Switch:** `plugins: {missions: {enabled: false}}` in `config.yaml`, or the card **Missions and
  blueprints** under **Plugins** in the setup window (the bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** the game data (`missions.json`, from `python -m bridge.scdata` or **Read the game files** in
  the setup window) and the contracts from `Game.log` (plugin [`gamelog`](../../sources/gamelog/README.md):
  it wants `log.mission`). The old logs in `logbackups/` are read by `bridge/gamefiles.py`. With 5.0
  telemetry the contract you track in the mobiGlas counts first.
- **Code:** all of it is in `bridge/plugins/processors/missions/`: `data.py` (its part of `python -m bridge.scdata`:
  `missions.json`), `owned.py` (the blueprints you have), `window.py` (the missions window's side in the
  setup window; the page itself is `dash/missions.*`), `search.py` (the panel's search block, which is
  `dash/mod-missions.js`), `rep.py` (your reputation: what you set plus what completed contracts paid)
  and `__init__.py` (the plugin while you play).
- **Gives:** the data kind `contract.effects` (what each contract gives, from `missions.json`; no ships, no
  blueprints) when a page asks for it: the box *From your contracts* on the inventory page (plugin
  [`stock`](../stock/README.md)).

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

## Reputation

A contract asks for a standing with one faction in one reputation scope (Eckhart Security's
*Contractor*, Covalex's hauling ranks …): `data.py` keeps per contract which one (`need`, its least and
highest standing) and per faction and scope the ladder (`reps` in `missions.json`: Neutral 0,
Jr. Contractor 800 …). The game sends your reputation nowhere the bridge can read (not in the
telemetry, and `Game.log` only has the service's connection lines), so you set it once per faction in
the missions window (tab **Reputation**: a standing or the exact number; `cache/reputation.json`;
for a faction you set nothing for it offers what all the completed contracts in your logs paid there).
`rep.py` adds what every contract you completed since then pays with that faction (`Contract Complete`
in the logs, the same lines the blueprints come from; a title that fits several contracts counts the
least they all pay). Failed or abandoned contracts are not counted down, so set it again when the game
shows something else.

Per contract that gives *can* (your standing is between its least and highest), *need* (with how much
more), *past* (your standing is above the highest: the game no longer offers it) or *unknown* (you set
nothing for that faction; a contract anyone can take from the start counts as *can*). The window marks
missions with it and filters on it; the panel's block too (`can: now`).

## This session

The missions window's first tab lists the contracts of this game session: `window.py` reads the
channel's `Game.log` (`gamefiles.contracts_in`: only the contract and blueprint notifications and the
`<MissionEnded>` line of a mission you accepted, by its mission id) and gives per contract its state
(open, completed, failed, withdrawn, abandoned), when it was accepted and ended, the contracts of the
game data its title fits and the blueprints that came in right after it was completed. The page adds
what it pays and the chance of a new blueprint, the same way as for the panel. `GET
/api/missions/session?channel=LIVE`; read again when `Game.log` changed.

## Items

The tab **Items** lists every item a mission gives on its own (`missions.json`: a contract's items), not
ships (`NOITEM_Vehicle`) and not a group of items ("one of": Wikelo's bundles, which the Wikelo page has):
per item in how many missions (the lines of the tab Missions) and how many one gives. `items.py` adds what the
page cannot know: how much the contracts you completed gave (`got`, from the list of completed contracts
`owned.py` keeps of `Game.log` and `logbackups/`), counted as the inventory page's box *From your contracts*
counts (a title that also fits a contract without items gives them the first time only; a title with
different rewards is not counted), and how much of it is on your lots (`held`, the data kind `stock.lot` when
the plugin `stock` is on). `GET /api/missions/items?channel=LIVE`; a line in `logs/setup.log` each time the
tab opens (MS01). Picking an item opens the tab Missions on the missions that give it, whatever the other
switches say (*Only with blueprints*, *Not yet mine*); **All missions** takes the filter off.

## Searching on the panel

The block **missions** (on the screen *Warnings and mission*, or put it on a screen of your own in the
panel's edit mode) searches the game data against the blueprints you have, here and on the panel on
other screens. Its halves can go on different screens: **missions_input** has only the search box, the
keys and the switches, **missions_result** only what it found (with what was searched above it); the
screen *Missions* has both. What you search on one screen goes to every panel (`share=1` →
`sc_missions_search`, to the panel only, not to Companion), so you type on the phone and read the
answer on another screen; a screen that only shows takes the switches of the one that searched.

- **Blueprints:** type a name ("corbel") and see which missions give it, with your chance, the giver,
  where and from what standing; with nothing typed, the blueprints you miss that you have the best
  chance of. Tap one for more missions. With the plugin [`crafting`](../crafting/README.md) on, every
  blueprint also shows the materials its recipe takes, and the one you tap shows in full in the block
  **blueprint** (materials, the quality to look for, what quality changes), here and on the other screens.
- **Missions:** the missions with the most blueprints that are not yours yet, or the ones that fit
  what you type (a title, a giver, a place, or a blueprint it gives), with the chance of a new one.

More than fit (`rows`, 5 at first): **Previous** and **Next** page through them, under the switches and
under what it found (in all three blocks). Turn a page on one screen and the others turn with it, from
whichever block you press. A new search starts at page 1 again.

A keyboard button opens keys on the screen (for a panel without a keyboard). The switches in the block
(what it searches, which ones, the kind, the star system, the standing) change it on that device only; *as the screen
says* takes the screen's again. What the screen sets comes from `dashboard.yaml` or the edit mode:

| Option | Values (the first is the default) |
| --- | --- |
| `show` | `blueprints`, `missions` |
| `list` | `missing` (not yours yet), `all`, `owned` |
| `kind` | `any`, `armor` (with undersuits and clothing), `fps` (weapons and attachments), `ship_weapon`, `component`, `mining` (with salvage), `other` |
| `system` | `any`, `here` (where you are; 5.0), `stanton`, `pyro`, `nyx` |
| `can` | `any`, `now` (only missions the reputation you set lets you take) |
| `rows` | `5`, `3`, `8`, `12`, `20` (per page) |
| `detail` | `short` (the best mission per blueprint), `full` (three, and the names per mission) |
| `filters` | `shown`, `hidden` (only the search box) |
| `keyboard` | `auto` (a button), `on` (the keys open), `off` |

For example `- {block: missions, show: missions, system: here, rows: 8, filters: hidden}` in
`dashboard.yaml`. The block asks `GET /dash/missions` (`search.py`), which takes the same names:
`?q=corbel&show=blueprints&list=missing&kind=armor&system=pyro&can=now&rows=5&page=1` (`page` from 0;
the answer has `page`, `pages` and `rows`). Every mission in the
answer has `state` (`can`, `need`, `past`, `unknown`), `need` (the standing) and, for `need`, `more`.
`?bp=BP_CRAFT_…` answers one blueprint: whether it is yours and every mission that gives it, best chance
first (for the block **blueprint**).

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

The panel's contract block shows them under the contract (with a recording from before 5.0, which has
no contract in its telemetry, the block shows the contract from `Game.log` with only this line), and lights up when a new
blueprint comes in. In Companion they are variables of the module's connection (named **scb**); a button
with the text `BP $(scb:sc_mission_bp_new)/$(scb:sc_mission_bp_all)` shows "BP 3/12", and one with
`$(scb:sc_mission_bp_chance)%` the chance.

Not known: contracts you accepted in an earlier game session (`Game.log` starts again with every game
start; with 5.0 the tracked contract is known anyway), and a contract whose title the game data does
not have (an event, a contract of a newer patch: run `scdata` again).

## When it is off

None of it runs: `python -m bridge.scdata` makes no `missions.json`, the setup window has no Missions
page (nor button), the tray no Missions item, Companion no `sc_mission` variables, the panel no missions
block (it leaves the screens) and the contract block no blueprint line. `cache/blueprints.json` and
`cache/reputation.json` stay as they are, for when you switch it on again.
