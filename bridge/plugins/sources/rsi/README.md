# RSI org (plugin `rsi`)

Your main org and your rank in it, from your public citizen page on robertsspaceindustries.com, for the
panel, Companion and the other links (`sc_org`, `sc_org_name`, `sc_org_rank`).

- **Switch:** `plugins: {rsi: {enabled: true}}` in `config.yaml`, or the card **RSI org** under **Plugins**
  in the setup window (the bridge restarts to apply it). **Off by default**: it is the one part of the
  bridge that asks a website something.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** that the bridge knows your handle: from the telemetry (5.0), from `Game.log` (plugin
  [`gamelog`](../gamelog/README.md)) or `identity.handle` in `config.yaml`.
- **Code:** `bridge/plugins/sources/rsi/`.
- **Data it offers** ([offers and wants](../../../../docs/plugins.md#offers-and-wants-the-data-plugins-hand-each-other)):
  `org.main` (name, SID, rank), in memory only.

## How it works

Once per session, as soon as the bridge knows who you are, it reads
`https://robertsspaceindustries.com/citizens/<your handle>` and takes the main org from it: its SID, its
name and your rank. That stays in memory only, never in a file or the log. An org you keep hidden on your
page stays hidden. When the page cannot be read (no network, the site changed), it tries again after ten
minutes. To show the SID in your Discord status, add `org` to the `share:` of the plugin
[`discord`](../../links/discord/README.md).

## When it is off

Nothing goes to robertsspaceindustries.com, and `sc_org`, `sc_org_name` and `sc_org_rank` stay empty.
