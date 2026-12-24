# Inventory (plugin `stock`)

What you hold, filled in by you: per lot the material or item, how much, its quality and where it is. The
[crafting window](../../../../README.md#crafting-window) shows what you can make with it and what your
shopping list still needs. It lives on the [inventory page](../../../../README.md#inventory-page).

- **Switch:** `plugins: {stock: {enabled: false}}` in `config.yaml`, or the card **Inventory** under
  **Plugins** in the setup window (the bridge restarts to apply it). On by default.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** nothing. The names of the materials and items in the form come from the game data
  (`crafting.json`, from the plugin [`crafting`](../crafting/README.md)); without it you type them.
- **Code:** all of it is in `bridge/plugins/processors/stock/`: `store.py` (its file), `window.py` (the
  inventory page's side in the setup window; the page itself is `dash/stock.*`) and `__init__.py`.
- **Gives:** the data kind `stock.lot` (what you hold), for another plugin's page; the crafting window
  asks for it.

## Why by hand

The game does not tell what you hold. Its telemetry has no inventory at all, and `Game.log` only names a
thing when you move it (its class), without an amount or a quality. So the bridge cannot fill this in,
and nothing here reads the game or a website.

## A lot

| Field | What |
| --- | --- |
| Material or item | a material is counted in SCU, an item (a part a recipe takes whole) in pieces |
| What | the material or item; the form offers the names the recipes use, anything else is kept as you typed it |
| How much | SCU (up to 100,000, to 0.0001) or whole pieces |
| Quality | 0 to 1,000, as the game shows it; empty is 0 |
| Where | a station or ship, if you like (up to 60 characters) |

The same material at another quality, or in another place, is another lot. The page groups them per
material, with the total and the best quality. **Edit** changes a lot, **×** removes it. Next to each
material it says in how many recipes the game uses it (from `crafting.json`); that opens the crafting
window on just those recipes.

When you tell the crafting window you made something (**Made one**), it takes what that craft used off
the lots; a lot that runs out goes. Up to 500 lots.

Kept in `cache/stock.json` (`stock-PTU.json` for PTU), not in git. Nothing leaves this PC: a shopping
list you share does not carry it.

## When it is off

The inventory page is not there (not in the setup window, not in the tray menu, not with `--page
stock`), and the crafting window has what it had before: no tab **What I can make** counts from lots, and
the shopping list shows no "you hold". `cache/stock.json` stays as it is, for when you switch it on again.
