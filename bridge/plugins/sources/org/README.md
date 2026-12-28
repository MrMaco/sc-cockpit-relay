# Your org (plugin `org`)

Your org and your rank in it, as you fill them in yourself, for the panel, Companion and the other links
(`sc_org`, `sc_org_name`, `sc_org_rank`). It replaces the plugin `rsi` (28-12-2026), which read them from
your public RSI page: nothing asks a website for this any more.

- **Switch:** the card **Your org** under **Plugins** in the setup window, or `plugins: {org: {enabled: true}}`
  in `config.yaml` (the bridge restarts to apply it). **Off by default.**
- **Status:** not tried with the game yet (built 28-12-2026; tested in the code).
- **Settings:** on the same card, or in `config.yaml`:

  ```yaml
  plugins:
    org:
      enabled: true
      sid: ABC          # the short name of your org (its SID), as RSI shows it
      org_name: Acme    # its name
      rank: Pilot       # your rank in it
  ```
- **Needs:** nothing.
- **Code:** `bridge/plugins/sources/org/`.
- **Data it offers** ([offers and wants](../../../../docs/plugins.md#offers-and-wants-the-data-plugins-hand-each-other)):
  `org.main` (name, SID, rank), for a plugin of your own.

## How it works

When the bridge starts, it gives what you filled in to the panel and Companion, and `org.main` to the
plugins that want it. What you fill in stays in `config.yaml` (not in git). `logs/bridge.log` says which of
the three fields are filled in, never what is in them: `OR01 OK - your org: SID, name and rank filled in`,
or `OR01 FAIL` with the empty ones ([log codes](../../../../docs/log-codes.md)).

## When it is off

`sc_org`, `sc_org_name` and `sc_org_rank` stay empty.
