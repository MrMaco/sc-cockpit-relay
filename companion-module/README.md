# Companion module: SC Cockpit Relay

Brings every value of the bridge into Companion as a variable of its own connection, `$(scb:sc_speed)`.

Companion cannot make custom variables through its HTTP API. Before this module, every variable the
bridge gained in an update had to be imported by hand, and a Razer key that used one stayed empty
until then. The module asks the bridge which variables it has (`GET /companion/variables`) and follows
their values (`GET /companion/stream`, port 8766 on this PC). A new variable in a bridge update shows
up in Companion by itself as soon as the bridge has restarted.

Only what Companion keeps itself stays a custom variable, because buttons set it: `sc_op_mode`,
`sc_auto_page`, `sc_salvage_sub`, `sc_mining_sub`, `sc_caution_ack`, `sc_eject_armed`,
`sc_fader_left` and `sc_fader_right`.

## Install (once)

1. Companion → **Modules** → **Import module package** → `companion-module/sc-cockpit-relay-1.0.0.tgz`.
2. **Connections** → add **SC Cockpit Relay**. Keep the name **scb**: the Razer pages use `$(scb:...)`.
   Address `127.0.0.1`, port `8766` (the defaults).
3. The connection turns green as soon as the bridge runs. Its variables, each with its meaning, are
   under Variables → scb.
4. Make the Razer pages again and import them (see the README in the project folder,
   Companion → *All pages at once*): they now refer to the module.

`python -m bridge --check` says whether the connection is there and has the right name.

## Change the module itself

Needs Node.js 22.

```
cd companion-module
npm install
npm test            # the event-stream reader
npm run build       # makes sc-cockpit-relay-<version>.tgz
```

Raise `version` in `package.json` when you change it, then import the new package in Companion.
A new or renamed bridge variable needs no new module.
