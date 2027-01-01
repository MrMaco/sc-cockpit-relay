# Ship prices (UEX) (plugin `shipprices`)

Where you can buy a ship in the game for aUEC, and for how much: the **Buy ships** page of the setup window
(`/shipprices`). Per ship every shop that sells it, where that shop is (`Stanton › Hurston › Lorville`), the
price and how old that price is; a search box finds a ship or a maker.

- **Switch:** `plugins: {shipprices: {enabled: true}}` in `config.yaml`, or the card **Ship prices (UEX)** under
  **Plugins** in the setup window (the bridge restarts to apply it). Off by default: it is a part of the relay
  that asks a website something.
- **Status:** does not depend on the game; UEX answered on 01-01-2027 (308 prices for 180 ships at 7 shops).
- **Code:** `uex.py` (asking UEX, one list per ship, cache/shipprices.json), `window.py` (the page's API),
  `dash/shipprices.*` (the page).

## Where the prices come from

The game keeps the stock and prices of its shops in files it encrypts (119 of its 121 `ShopInventories` files,
trial of 01-01-2027), and the relay does not break that. So the prices come from
[UEX](https://uexcorp.space), where players keep them up. UEX's API page says "You're welcome to use the UEX API
in any project" and that its data is crowdsourced ("errors may happen"); it is not CIG's. The page says so under
the list, and shows per price the day it was last seen (in amber when it is older than 30 days).

## When it asks

Only when you press **Get the prices** on the page, once per press: three plain requests to UEX's public API
(`api.uexcorp.uk/2.0`: `vehicles`, `vehicles_purchases_prices_all`, `terminals?type=vehicle_buy`). No account,
no token, nothing about you goes with it. Nothing runs by itself, not at start and not on a schedule. The answer
stays in `cache/shipprices.json` until you press again; when UEX does not answer, the prices kept stay as they
were.

## When it is off

The setup window has no **Buy ships** key and no page; nothing asks UEX. Prices fetched before stay in
`cache/shipprices.json` and the page shows them again when you switch the plugin back on.

## Log lines

- `SH01 OK - ship prices fetched from UEX: … prices for … ships at … shops, newest …, oldest …`, or
  `SH01 FAIL - …` with why (no connection, an HTTP status: 401 or 403 would mean UEX asks for a token now).
- `SH02 OK - ship prices page opened: …` when the page opens, or "no prices yet".

See [log codes](../../../../docs/log-codes.md).
