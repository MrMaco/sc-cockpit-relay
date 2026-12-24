# Discord status (plugin `discord`)

Your status in Discord (Rich Presence): your ship on the first line, what you do on the second, and how
long you have been playing. Only what you switch on goes out, and your handle never does.

- **Switch:** `plugins: {discord: {enabled: true}}` in `config.yaml`, or the card **Discord status** under
  **Plugins** in the setup window (the bridge restarts to apply it). **Off by default**: it is a link to the
  outside.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** the Discord app running on this PC, and a Discord app of your own for its Application ID.
- **Code:** `bridge/plugins/links/discord/` (`ipc.py` talks to the Discord app); what may go out is
  `bridge/plugins/share.py`.
- **Platform:** Linux (the usual app, Flatpak and Snap) and Windows.

## Set it up

1. In the [Discord Developer Portal](https://discord.com/developers/applications) make a new application.
   Its name is what your friends see on top ("Playing …"), so call it what you like, for example
   *Star Citizen*. Under **Rich Presence › Art Assets** you can upload an image; its name goes in
   `image`.
2. Copy its **Application ID** into the card (or `plugins.discord.app_id` in `config.yaml`).
3. Choose what goes out under **What goes out** and switch the card on. **Send a test** shows a test
   status for ten seconds, also while the bridge is stopped.

```yaml
plugins:
  discord:
    enabled: true
    app_id: '123456789012345678'
    share: [ship, doing, playtime]     # and location, org (from the plugin rsi)
```

## What goes out

| Item | Example | From the start |
| --- | --- | --- |
| `ship` | Gatac Hyūn | on |
| `doing` | SCM · mining · landed, Quantum to Daymar, On foot | on |
| `playtime` | the clock since the telemetry came | on |
| `location` | Area18 › Stanton (5.0) | off |
| `org` | your org's SID, from the plugin [`rsi`](../../sources/rsi/README.md) | off |

Your handle is never one of them, and it is taken out of any text that would hold it.

## How often

Only when something changed, and at most once every 15 seconds (`every_s`, not lower). A loading
screen or a short drop leaves the status as it is; when the telemetry has been gone a minute (the game
closed), the status is cleared and the bridge lets go of Discord. Discord also clears it when the bridge
stops.

## When it is off

Nothing talks to Discord. The Discord app keeps its own "Playing Star Citizen", if you have that on.
