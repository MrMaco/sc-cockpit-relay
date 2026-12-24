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
| GS01 | core (`bridge/engine.py`, `_log_game_state`) | `logs/bridge.log` | everyone | the game state changed: menu, loading or in game (game.state, 5.0) | (none) |
| GS02 | core (`bridge/engine.py`, `_follow_game`) | `logs/bridge.log` | everyone | out of the game (menu, loading, or no frame for `telemetry.no_data_s`, 3 s): what was open ended and the Razer page went to on foot; once each time | (none) |
| GV01 | core (`bridge/engine.py`, `_log_ground`) | `logs/bridge.log` | everyone | in a ground vehicle, the game sends its data | 3 s seated with only the seat name |
| GV02 | plugin `checks` | `logs/bridge.log` | only with `checks` on | the first speed above 0 | you left without a speed |
| GV03 | plugin `checks` | `logs/bridge.log` | only with `checks` on | you left: which parts of its data came | (none) |
| SE01 | core (`bridge/engine.py`, `_note_unknown_seat`) | `logs/bridge.log` | everyone | (none) | 20 s seated without vehicle data in a seat that is not on the list of ground vehicles (`ships.yaml`); once per vehicle while the bridge runs |
| TU01 | core (`bridge/engine.py`, `_log_turret`) | `logs/bridge.log` | everyone | in a turret, the game sends its turret block | 3 s in a turret with only the gunner role |
| TU02 | plugin `checks` | `logs/bridge.log` | only with `checks` on | light amplification went on or off | (none) |
| TU03 | plugin `checks` | `logs/bridge.log` | only with `checks` on | you left the turret: whether light amplification was seen on | (none) |

A new code gets a row here; a test (`tests/test_checks.py`) fails when the code and this table differ.
