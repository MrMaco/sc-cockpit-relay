# Test checks (plugin `checks`)

For a test set-up: while you test something in the game, it writes what happened to the log with a code and
shows a short message on the panel. Afterwards what you saw and what the log says can be compared. The codes
are in [docs/log-codes.md](../../../../docs/log-codes.md).

- **Switch:** `plugins: {checks: {enabled: true}}` in `config.yaml`, or the card **Test checks** under
  **Plugins** in the setup window (the bridge restarts to apply it). Off by default: someone who does not
  test gets no extra log lines and no messages.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing.
- **Code:** all of it is in `bridge/plugins/processors/checks/__init__.py`; the panel shows its messages with
  `checkMessage()` in `dash/dash.js`.

## What it checks

| Code | When | Log line | On the panel |
| --- | --- | --- | --- |
| GS01 | the game goes to the menu, the loading screen or into the game | written by the core for everyone (`bridge/engine.py`) | the game state |
| GS02 | out of the game: the menu, the loading screen, or no frame for 3 s (the game closed) | written by the core for everyone (`bridge/engine.py`); an open ride or turret ends at once, GV03 or TU03 with the reason | out of the game, and why |
| GV01 | you board a ground vehicle | written by the core for everyone (`bridge/engine.py`) | whether the game sends its data |
| GV02 | the first speed above 0 | `GV02 OK - ground vehicle GRIN_ROC: speed received (12 km/h)`; FAIL when you leave without one | the same |
| GV03 | you leave the ground vehicle | which parts of its data came at least once: speed, heading, power, fuel, doors, lights | the same |
| SE01 | 20 s in a seat without vehicle data that is not on the list of ground vehicles | written by the core for everyone (`bridge/engine.py`) | that seat's vehicle gets no data and is not known as a ground vehicle |
| TU01 | you are in a turret | written by the core for everyone | whether the game sends its turret block |
| TU02 | light amplification goes on or off | `TU02 OK - turret light amplification on (sent by the game)` | the same |
| TU03 | you leave the turret | whether light amplification was seen on | the same |
| PW01 | you press a pip key (panel, Companion or Razer) | written by the core for everyone (`bridge/shippower.py`): `PW01 OK - power pips GAMA_Hyun: shields up (estimate): shields 2 -> 3; in use 18 -> 19 of 21`; FAIL when nothing changed, with why | the key, before and after, and the segments in use; or why nothing changed |
| PW02 | you board a ship whose power is known | written by the core for everyone: its segments and where the pips start | its segments, and whether the pips start as you left the ship or at the base |
| LN02 | you press **Get the loaner list** on the fleet page | how many of your pledges the list gives a loaner (`logs/setup.log`) | the page's message says it too |

The lines go to `logs/bridge.log` (LN02: `logs/setup.log`, the setup window's log), with the date and time.
A message on the panel shows the code, OK or FAIL and what happened, in the panel's language.

The telemetry leaves out a value that is false or 0 (the game sends it as protobuf, which does not carry a
default value): standing still looks the same as no speed, and light amplification off the same as nothing
sent. So it watches the whole ride for a speed (drive a bit), and light amplification only shows when it is on
(switch it on once in the turret).

Never in a line or a message: your handle, the ship's own name, an address or a code.

## When it is off

Nothing of it runs: no GV02, GV03, TU02, TU03 or LN02 lines and no messages on the panel. The short lines the
core and the plugin `loaners` write for everyone (GS01, GS02, GV01, PW01, PW02, SE01, TU01, LN01) stay, and the fleet page's message is the
short one ("Loaner list: 312 ships").
