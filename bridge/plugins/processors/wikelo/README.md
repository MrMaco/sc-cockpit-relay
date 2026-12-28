# Wikelo collector (plugin `wikelo`)

Wikelo's collection contracts, read from your own game files: what each one asks you to bring (items, and
commodities in SCU), what it gives, and the rank with Wikelo it needs. You look a contract or an item up, track
the contracts you want, and get one shopping list for all of them, against what you hold. It lives on the
[Wikelo page](../../../../README.md#wikelo-page).

- **Switch:** `plugins: {wikelo: {enabled: false}}` in `config.yaml`, or the card **Wikelo collector** under
  **Plugins** in the setup window (the bridge restarts to apply it). On by default.
- **Status:** not tried with Star Citizen 5.0 yet. The game data was checked against starcitizen.tools for
  three contracts on 27-12-2026 (build 5.0): F8 War Mod, Turn Things to Favor and Most Special Wolf.
- **Needs:** the game data (`cache/sc/wikelo.json`, from **Read the game files** in the setup window or
  `python -m bridge.scdata`). What you hold comes from the plugin [`stock`](../stock/README.md) (the inventory
  page) when that is on; without it the shopping list counts nothing as held. The line in the bridge log while
  you play needs the plugin [`gamelog`](../../sources/gamelog/README.md).
- **Code:** all of it is in `bridge/plugins/processors/wikelo/`: `data.py` (the game data), `track.py` (your
  tracker), `window.py` (the page's side in the setup window; the page itself is `dash/wikelo.*`) and
  `__init__.py`.
- **Wants:** the data kind `log.mission` (contracts from `Game.log`, plugin `gamelog`), and `stock.lot` (what
  you hold) when the page asks for it.
- **Gives:** the data kind `contract.effects` (what each of his contracts asks and gives) when a page asks for
  it: the box *From your contracts* on the inventory page (plugin [`stock`](../stock/README.md)). A group of
  items is a bundle you get whole (Snow Snipe: the rifle and 20 batteries, as starcitizen.tools lists it);
  ships and blueprints are left out. `wikelo.json` marks the ships (`vehicle`, from the item's AttachDef type
  `NOITEM_Vehicle`); in one read before 28-12-2026 they are not marked, and then nothing of what a ship
  contract gives counts until you read the game files again.

## From the game files

In the game database (`Data/Game2.dcb`) Wikelo is the contract giver *TheCollector*. Per contract:

| What | Where in the game data |
| --- | --- |
| what it asks | the delivery in its template (`HaulingOrder_EntityClass`: an item and how many), or the list the contract sets itself (`HaulingOverride`: `HaulingOrderContent_EntityClass`); a commodity in SCU (`HaulingOrder_Resource`) |
| what it gives | its results for a completed contract: an item, one of a group of items, a blueprint, reputation with Wikelo |
| the rank | `minStanding` … `maxStanding`, on the contract or in its reputation prerequisite (Very Good Customer, Very Best Customer) |
| the kind | Wikelo's three lists: ships and vehicles, gear and weapons, favors and more |

The contracts the game marks not for release are left out. Build 5.0 has 76 of his contracts; 2 of them name a
rank. Per item it also keeps which of his contracts give it: a Wikelo Favor comes from Turn Things to Favor
(50 Carinite), and from trading scrip or Valakkar pearls.

## The page

- **Search** a contract, an item or what it gives. Tap an item's name: the page says how many contracts ask for
  it, how many give it, and which ones give it.
- **Track** puts a contract on your tracker. The **shopping list** adds up what the tracked contracts ask, with
  what you hold (from the inventory page) and what you still need; for each thing it says for which contracts
  it is.
- **Get it from:** two things he asks are given by his own contracts. A Wikelo Favor comes from Turn Things to
  Favor (50 Carinite), Trade Council Scrip for Favors? (50 Council Scrip), Trade Merc Scrip for Favors? (50 MG
  Scrip) and Trade Worm Parts for Favors? (12 Irradiated Valakkar Pearl (Grade AA)); a Polaris Bit from Want
  Polaris? (48 SCU Quantainium). On every card that asks for one, the line under it names those contracts with
  their price each; on the shopping list, what they cost for what you still need (34 Favors: 1,700 Carinite, or
  1,700 Council Scrip …). Which way you take is yours: nothing of it goes on the list by itself.
- What the game's logs say: when `Game.log` (and the logs in `logbackups/`) has *Contract Accepted* or
  *Contract Complete* with one of Wikelo's titles, the contract shows *accepted* or *completed* with the time.
  Only those notifications' own text is read, and only Wikelo's are kept: no handle, nothing of other players.
  The page reads a log once; a new or grown log is read when the page opens or comes back to the front.
- The game does not tell what you hold, so **Have** is what you filled in on the inventory page: an item by its
  name (*Wikelo Favor*, *Carinite (Pure)*), a commodity by its name in SCU (*Copper*).

Kept in `cache/wikelo-tracked.json` (`wikelo-tracked-PTU.json` for PTU), not in git: the contracts you track,
the Wikelo notifications from the logs, and which logs were read. Up to 60 tracked contracts. Nothing leaves
this PC.

## Log lines

`WK01` when the page opens and `WK02` when the tracker changes, in `logs/setup.log`; `WK02` also in
`logs/bridge.log` when `Game.log` says you accepted or completed one of Wikelo's contracts while the bridge
runs ([log codes](../../../../docs/log-codes.md)).

## When it is off

The Wikelo page is not there (not in the setup window, not in the tray menu, not with `--page wikelo`),
**Read the game files** does not write `wikelo.json`, and the bridge writes no Wikelo lines. Your
`cache/wikelo-tracked.json` stays as it is, for when you switch it on again.
