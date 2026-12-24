# Stick mode buttons (plugin `sticks`)

Star Citizen 4.x did not report the operator mode (missiles, mining, scanning). When a button on
one of your joysticks switched the game to such a mode, this plugin saw the press and set the
bridge's work mode (`sc_op_mode`) along with it, so Companion's page and the panel followed. From 5.0
the game reports the mode itself and the bridge takes it from there: the presses then change nothing
(the log says so), and you can switch this plugin off.

- **Switch:** `plugins: {sticks: {enabled: true}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). Off by default: from 5.0 the game reports the mode itself.
- **Status:** no use from Star Citizen 5.0: the game reports the mode itself, so the presses change nothing. Off by default.
- **Needs:** nothing.
- **Code:** `bridge/plugins/sources/sticks/`; reading the sticks is `bridge/stickwatch.py`.
- **Platform:** Linux (through evdev). Not on Windows yet.

## How it works

The plugin reads your sticks through evdev, read-only: nothing is grabbed and nothing is sent to the
sticks, so the game still gets every button. Which button carries which action comes from
your own `bindings/sticks.yaml` (the same file `bindings.py` writes to the game; not in git, and
`bindings/examples/` has the author's layout to start from). The actions it follows are `FOLLOW` in
`bridge/stickwatch.py`: missile mode, mining mode and scan mode. In the author's example missile mode is
on the right stick (button6). Without `sticks.yaml`, or without a mode action in it, the plugin has
nothing to follow and says nothing about your sticks. Which devices belong to your setup, and which
give a notice when they are missing, is chosen in the setup window (Core › Your setup).

Press such a button in SCM and the bridge sets `sc_op_mode` along with it and Companion goes to
MISSILES; a second press goes back to SCM. On foot, in NAV or in a turret the bridge does nothing
(scan mode also counts in NAV). From 5.0 the game reports the mode itself and the bridge takes that.
Sticks that are plugged in later are found within 5 seconds (`sticks.rescan_s`). Not with `--replay`
or `--demo`.

To see which button the bridge sees: `python -m bridge.stickwatch` (press buttons, Ctrl+C stops). If
the bridge cannot see a stick, the log says so; usually it is read permission on
`/dev/input/event*`.

## When it is off

The sticks are not read. The work mode then comes from the Razer's work selector and, from 5.0, the
game.
