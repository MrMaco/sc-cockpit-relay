# Key binding backups (plugin `keybinds`)

When the game (or you) changes `actionmaps.xml`, the file with your Star Citizen key bindings, this
plugin puts a copy in `backups/keybinds/<CHANNEL>/`. So a patch or a reset in the game that wipes
your bindings can be undone in the keybinds window.

- **Switch:** `plugins: {keybinds: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** nothing.
- **Code:** `bridge/plugins/tools/keybinds/`; reading, comparing and storing the bindings is
  `bridge/keybinds.py`, which the keybinds window uses too.

The game writes `actionmaps.xml` when you change a binding or quit. The plugin looks for a change
every 15 seconds, in every channel that is installed (LIVE, PTU, …); the newest 30 automatic copies
per channel stay. Not with `--replay` or `--demo`.

## The keybinds window

```sh
.venv/bin/python -m bridge.setup --page keybinds
```

Also under **Keybinds…** in the tray icon's menu, the **Keybinds** button of the setup window and
**SC Cockpit Relay keybinds** in the Start menu on Windows. The window is part of the setup tool, so
it works without the bridge and without this plugin:

- **Back-ups on the left, as a timeline:** the automatic ones of this plugin, and **Make backup** for
  one with a name of your choice; named backups stay until you delete them. Before every restore,
  copy or change the window first saves the file as it was. The older `actionmaps.xml.backup-…` files
  of `bindings.py` are listed too (read-only).
- **Bindings:** what the game uses now, per action and device (keyboard, mouse, each stick, gamepad):
  your own binding, the game's default (grey) or cleared on purpose. Search by action or key, show only
  your own, switch device columns off. Two actions of one group on the same input, with one of them
  your own, are marked: the game then does only one of the two.
- **Differences:** a backup against now, or LIVE against PTU, binding by binding.
- **Restore** a backup, **Copy to PTU** (or back), and **change single bindings**: click a cell,
  press the key or mouse button (or pick a stick button), and save. Nothing is written until you save.

Writing only happens while Star Citizen and the RSI Launcher are closed (the game would write its own
copy over it), always with a backup first, and stick bindings only change after you tick a box that
says so. Names of actions and groups, and the defaults, come from the extracted default profile
(`python -m bridge.scdata`, see
[Default profile from the game](../../../../README.md#default-profile-from-the-game-datap4k)); without it
the window shows only your own bindings by their internal name.

## Log lines

Every action of the keybinds window leaves a line with a code in `logs/setup.log`, also when it is refused
([log codes](../../../../docs/log-codes.md)): **KB01** for the backups (made, note saved, deleted; never the text
of a note), **KB02** for what writes `actionmaps.xml` (a backup put back, copied to another channel, bindings
changed: how many per device, whether you confirmed the sticks, the first actions, and the backup made first;
FAIL when the game or the launcher runs). **KB03** in `logs/bridge.log` when the plugin keeps a copy of a
change the game (or you, by hand) made, with how many older automatic copies it removed.

## Files

`backups/keybinds/<CHANNEL>/` (not in git): the automatic copies and the ones you named.

## When it is off

No automatic copies. The keybinds window still works, with **Make backup** for a copy by hand.
