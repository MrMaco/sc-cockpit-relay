# Log codes

Some log lines start with a code: two letters for the part, two digits, then `OK` or `FAIL`, a dash and what
happened. The code says where the line comes from, so a FAIL can be traced to its place in the code.

```
2026-12-24 12:30:01,123 INFO    bridge.loaners: LN01 OK - loaner list fetched: 312 ships (help centre API)
2026-12-24 12:41:17,456 WARNING bridge.engine: GV01 FAIL - ground vehicle GRIN_ROC: no vehicle data from the game (seat name only)
```

`OK` lines are INFO, `FAIL` lines WARNING. The bridge writes to `logs/bridge.log`, the setup window to
`logs/setup.log` (only warnings, errors and these lines). Some codes come only with the plugin
[`checks`](../bridge/plugins/processors/checks/README.md) on (a test set-up); the others are written for
everyone. Never in a line: your handle, the ship's own name, a password, an address or a code.

| Code | Written by | Log | For | OK | FAIL |
| --- | --- | --- | --- | --- | --- |
| LN01 | plugin `loaners` (`bridge/plugins/sources/loaners/__init__.py`, `fetch`) | `logs/setup.log` | everyone with `loaners` on | the loaner list came: how many ships, from the help centre API or its page | neither way gave it: why, per way |
| LN02 | plugin `fleet` (`bridge/plugins/processors/fleet/window.py`, `loaner_check`) | `logs/setup.log` | only with `checks` on | the list is saved: how many of your pledges get a loaner | none of your pledges is on the list |
| FL01 | plugin `fleet` (`bridge/plugins/processors/fleet/__init__.py`, `_compare`) | `logs/bridge.log` | everyone with `fleet` on | the guns the telemetry names in the vehicle you sit in (the same for 10 s, not in a turret) are not the factory fit: how many seen, how many not from the factory; the first time in a run and when they change. Nothing for the factory fit (fewer than the factory's counts as the factory fit: a turret's guns are not named) | nothing to compare with: no `cache/sc/loadouts.json` (Read the game files) or none for that vehicle; once per vehicle while the bridge runs |
| FL02 | plugin `fleet` (`bridge/plugins/processors/fleet/window.py`, `_log_window`) | `logs/setup.log` | everyone with `fleet` on | the Model window of the fleet page was opened: where the model came from, the date of the factory loadouts, when the weapons were last seen | the same line when there was no model (and why) or no factory loadout |
| FL03 | plugin `fleet` (`bridge/plugins/processors/fleet/window.py`, `save_fit`) | `logs/setup.log` | everyone with `fleet` on | **Save** under *Your parts* in the Model window: the ship's total (from the chosen power plants, or your MFD's), each system's least/most, the power plants' names, how many slots are not the factory part; `cache/power-fit.json` written (the old one to `backups/power-fit/`) | not saved, with why: a part that does not fit its slot, a total that is not a whole number, no `parts.json` (Read the game files) |
| FG01 | plugin `figure` (`bridge/plugins/processors/figure/__init__.py`, `_zones`) | `logs/bridge.log` | everyone with `figure` on | the lit zones of the body status changed (helmet on, in hand, off or none; core, arms, legs, undersuit, backpack lit or empty), once the log knows your gear. Zone names only | (none) |
| FG02 | plugin `figure` (`tick`) | `logs/bridge.log` | everyone with `figure` on | once while the bridge runs, after 20 s on foot without a break: which of health, oxygen, temperature, radiation and intoxication came | the same line when health, oxygen or temperature did not come |
| FG03 | plugin `figure` (`_make`) | `logs/bridge.log` | everyone with `figure` on | the shapes of the body status were made again (at the start and when the armour you wear changes): how many body parts and which armour came from the game files, how long it took | no `cache/sc/figure.json` (Read the game files), no Data.p4k, Data.p4k changed since, or a part that could not be read: which (the block draws its own shape for it) |
| GL01 | plugin `gamelog` (`check_gear`; `bridge/loadout.py`, `_pockets`) | `logs/bridge.log` | everyone with `gamelog` on | a core or legs went on or came off (not right after a spawn): its pockets (core: throwables, magazines; legs: pens, tools) are counted again from what Game.log names from then on, and how many it dropped | (none) |
| GL02 | plugin `gamelog` (`check_gear`; `bridge/loadout.py`, `_change_suit`) | `logs/bridge.log` | everyone with `gamelog` on | gear taken off without a line in Game.log: another undersuit or flight suit, or none, takes off all else you wear but your hands and what came in the same second (`GL02 OK - gear: undersuit changed: core, arms, legs, backpack and 6 pocket items taken off`; "nothing else was on" when there was nothing), or the backpack with a core taken off (which cores carry one: `cache/sc/gear.json` from Read the game files) | (none) |
| GS01 | core (`bridge/engine.py`, `_log_game_state`) | `logs/bridge.log` | everyone | the game state changed: menu, loading or in game (game.state, 5.0) | (none) |
| GS02 | core (`bridge/engine.py`, `_follow_game`) | `logs/bridge.log` | everyone | out of the game (menu, loading, or no frame for `telemetry.no_data_s`, 3 s): what was open ended and the Razer page went to on foot; once each time | (none) |
| GV01 | core (`bridge/engine.py`, `_log_ground`) | `logs/bridge.log` | everyone | in a ground vehicle, the game sends its data | 3 s seated with only the seat name |
| GV02 | plugin `checks` | `logs/bridge.log` | only with `checks` on | the first speed above 0 | you left without a speed |
| GV03 | plugin `checks` | `logs/bridge.log` | only with `checks` on | you left: which parts of its data came | (none) |
| PW01 | core (`bridge/shippower.py`, `Pips._log_press`) | `logs/bridge.log` | everyone | a pip key from the panel, Companion or the Razer (up, down, max, min, RESET) changed the estimate: the ship, the system before and after, the segments in use before and after, and the total; RESET also when it was at the base already. It says what the bridge counted, not what the game did (the game does not send its pips) | nothing changed, and why: already at its most or least, no segment free, the ship has no such system, or no ship with known power |
| PW02 | core (`bridge/shippower.py`, `Pips.board`) | `logs/bridge.log` | everyone | you board a ship whose power is known: its segments, where the pips start and why (your fit, your start, as you left this ship, or the base) | (none) |
| SE01 | core (`bridge/engine.py`, `_note_unknown_seat`) | `logs/bridge.log` | everyone | (none) | 20 s seated without vehicle data in a seat that is not on the list of ground vehicles (`ships.yaml`); once per vehicle while the bridge runs |
| TU01 | core (`bridge/engine.py`, `_log_turret`) | `logs/bridge.log` | everyone | in a turret, the game sends its turret block | 3 s in a turret with only the gunner role |
| TU02 | plugin `checks` | `logs/bridge.log` | only with `checks` on | light amplification went on or off | (none) |
| TU03 | plugin `checks` | `logs/bridge.log` | only with `checks` on | you left the turret: whether light amplification was seen on | (none) |
| WK01 | plugin `wikelo` (`bridge/plugins/processors/wikelo/window.py`, `state`) | `logs/setup.log` | everyone with `wikelo` on | the Wikelo page was opened: the channel, how many contracts, how many you track, how many things on the shopping list you still need; how many of the game's logs were read now (of how many), how many Wikelo notifications are kept and how many are new; whether what you hold comes from the inventory page (how many lots) or that plugin is off; the items his own contracts give (Polaris Bit, Wikelo Favor: the page shows where to get them) | the page opened without `wikelo.json` (Read the game files) |
| WK02 | plugin `wikelo` (`window.py`, `change`; `__init__.py`, `on_data`) | `logs/setup.log`; `logs/bridge.log` | everyone with `wikelo` on | the tracker changed on the page: added, removed or cleared, which contract, how many tracked now (setup.log); or `Game.log` says you accepted, completed, failed, withdrew or abandoned one of Wikelo's contracts, and whether it is on your tracker (bridge.log, while the bridge runs) | the contract is not in `wikelo.json` (read the game files again), or the tracker is full (60) |

A new code gets a row here; a test (`tests/test_checks.py`) fails when the code and this table differ.
