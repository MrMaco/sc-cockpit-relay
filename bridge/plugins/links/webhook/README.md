# Webhook (plugin `webhook`)

Chosen moments to an address of yours: your org's site, a bot, or a Discord channel's webhook.

- **Switch:** `plugins: {webhook: {enabled: true}}` in `config.yaml`, or the card **Webhook** under
  **Plugins** in the setup window (the bridge restarts to apply it). **Off by default**: it sends to the
  internet.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** an address (`url`).
- **Code:** `bridge/plugins/links/webhook/`; what may go with it is `bridge/plugins/share.py`.

## Set it up

Put the address in the card (a Discord channel: *Edit Channel › Integrations › Webhooks › Copy Webhook
URL*), choose the moments and what goes with them, and switch the card on. **Send a test** sends one
message now, also while the bridge is stopped.

```yaml
plugins:
  webhook:
    enabled: true
    url: 'https://discord.com/api/webhooks/…'
    events: [dead, downed, contract_done]
    share: [ship]
```

The address is a secret, like a password: whoever has it can post in your channel. It is never written
to the log, the setup window does not show it again once saved (only that one is set), and
`python -m bridge.config --migrate` prints it hidden.

## Moments

`dead`, `downed`, `respawn`, `spawn`, `enter_seat`, `leave_seat` (the game's events, 5.0),
`contract_done` (the tracked contract's last objective) and `qt_arrived` (a quantum jump that ended).
With each go the items of `share:`, the same as the [Discord status](../discord/README.md#what-goes-out);
your handle never does.

A Discord address gets a plain message ("**You died** · Gatac Hyūn"). Any other address gets JSON:

```json
{"app": "sc-cockpit-relay", "event": "dead", "text": "You died", "time": "2026-12-11T21:14:03+0100", "ship": "Gatac Hyūn"}
```

What cannot be sent waits in memory (at most 50) and is tried again after 5 s, 30 s and 2 minutes; an
address that refuses (400, 401, 403, 404, 410) is not asked again for that moment.

## When it is off

Nothing is sent.
