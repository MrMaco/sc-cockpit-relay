# Inventory (plugin `stock`)

What you hold, filled in by you: per lot the material or item, how much, its quality and where it is. The
[crafting window](../../../../README.md#crafting-window) shows what you can make with it and what your
shopping list still needs. It lives on the [inventory page](../../../../README.md#inventory-page).

- **Switch:** `plugins: {stock: {enabled: false}}` in `config.yaml`, or the card **Inventory** under
  **Plugins** in the setup window (the bridge restarts to apply it). On by default.
- **Status:** not tried with Star Citizen 5.0 yet.
- **Needs:** nothing. The names of the materials and items in the form come from the game data
  (`crafting.json`, from the plugin [`crafting`](../crafting/README.md)); without it you type them. The box
  *From your contracts* needs what contracts do (the data kind `contract.effects`, from the plugins
  [`missions`](../missions/README.md) and [`wikelo`](../wikelo/README.md)) and the game's logs.
- **Code:** all of it is in `bridge/plugins/processors/stock/`: `store.py` (its file), `contracts.py` (*From
  your contracts*), `history.py` (*History*), `places.py` (the game's places), `window.py` (the inventory page's side in the setup window; the page itself is
  `dash/stock.*`) and `__init__.py`.
- **Game files:** when the game files are read (**Read the game files** in the setup window, or
  `python -m bridge.scdata`) it makes `cache/sc/places.json`: every star system, its stations, planets and
  moons, and the places that belong to them (cities, outposts, other places with a name), from the game's own
  star map; places that belong to the star itself (Levski) are kept with the system. The line `ST07 OK - places from the game files …` in `logs/setup.log` says how many.
- **Where a lot is:** with `places.json` every lot gets its place in the game's places: the place the page
  sends (its id, checked), or else the one station or place that has the name you typed (case and spaces left
  out), kept with its id (`place`) and the game's spelling (`where`). A name that is there more than once (Pyro
  Gateway in Nyx and in Stanton), only a planet, moon or system, or a place the game does not have gets
  **Choose a place** on the page; your list is not rewritten for it. Two lots are one when both have the same
  id, or, when one has none, by the name. `ST08` in `logs/setup.log` when the page opens says how many are
  found.
- **Choosing a place:** three lists in the form, at your home and under a line of the materials list (its
  key shows the place's path, "Nyx › Levski", or Choose a place): the system; then a station, planet or moon,
  a city of the star itself (Levski) or **In space** (the star's other places: clusters, mining bases,
  Lagrange points); then the place on that planet or moon. A station or city is the place itself. **Other
  place…** at the end of the third list takes your own text (a ship): it keeps Choose a place. A place typed
  before stays until you choose another (Now: … under the lists). Without `places.json` for the channel only
  your own text. The page gets the places once per visit (`GET /api/stock/places`, about 70 kB). The
  crafting window's Made one keeps its text box (the place you type there is found as above).
- **Read the game files** at the top of the inventory page starts the same job as in the setup window (`GD01`,
  `ST07`); then the page has the new places and `ST08` counts your lots again.
- **Gives:** the data kind `stock.lot` (what you hold), for another plugin's page; the crafting window
  asks for it. **Wants:** `contract.effects` when the page asks for it.

## Why by hand

The game does not tell what you hold. Its telemetry has no inventory at all, and `Game.log` only names a
thing when you move it (its class), without an amount or a quality. So the bridge cannot fill this in,
and nothing here reads a website. The one exception is below: what your contracts give.

## A lot

| Field | What |
| --- | --- |
| Material or item | a material is counted in SCU, an item (a part a recipe takes whole) in pieces |
| What | the material or item; the form offers the names the recipes use and the things contracts give or Wikelo asks for, anything else is kept as you typed it |
| How much | SCU (up to 100,000, to 0.0001) or whole pieces |
| Quality | 0 to 1,000, as the game shows it; empty is 0 |
| Where | chosen in three lists from the game's places (with its id), or your own text (up to 60 characters, a ship for instance); none if you like |

The same material at another quality, or in another place, is another lot. The page groups them per
material, with the total and the best quality. **Edit** changes a lot, **×** removes it. Each add, edit or ×
shows what it did and writes ST06 in `logs/setup.log`; the first change by hand while the setup window is open
copies your lots to `backups/stock/` first. Next to each
material it says in how many recipes the game uses it (from `crafting.json`); that opens the crafting
window on just those recipes.

When you tell the crafting window you made something (**Made one**), it takes what that craft used off
the lots you picked there (or the best ones) and puts what it made on, in one go; a lot that runs out goes, a
lot that has less than it takes refuses it. **Undo** (there, or at that entry of the History) puts it back
as it was, once, after a warning: only when you did not make it after all, for if you did, your lots are
right as they are. The first one while the setup window is open copies your lots to
`backups/stock/` first; each one writes ST05 in `logs/setup.log`. Up to 500 lots.

Kept in `cache/stock.json` (`stock-PTU.json` for PTU), not in git. Nothing leaves this PC: a shopping
list you share does not carry it.

## The materials list

The left of the page starts with every material the recipes use (from `crafting.json`; 29 in the game data of
December 2026), and any other material you hold. Per material a line per quality and place: three boxes
(quality, how much in SCU, where; where may stay empty) and **×** to take the line away. A material you hold
none of has one empty line; **+** adds another. A line is saved when you leave a box or press Enter (a message
at the bottom of the page, ST03 in `logs/setup.log`); the first change while the setup window is open copies
your lots to `backups/stock/` first. The head of a material says how much you hold in all and
its average quality, weighted by how much (a line of 2.5 SCU at q612 and one of 1 SCU at q900: 3.5 SCU at
q694).

Two lines of the same material, quality and place become one, as the game stacks minerals of the same quality;
the form's **Add** does the same for a material. Items (scrip, armour …) stay below, added with the form.

**Your home** (top of the page): mission rewards go there, and after a major patch you pick a home again and
the game moves all you hold there. **Only remember** keeps it; **Move everything** also gives every lot that
place, and lots that are then the same become one (your lots are copied to `backups/stock/` first). The page
remembers it in `cache/stock.json`: a new line and the form start with it as the place, and what your
contracts give goes on the lot at your home. Another home than the one you set asks first, as you pick it once
per patch in the game (**Yes, change** or **Cancel**). Each step: ST04 in `logs/setup.log`.

## History

The box **History** on the right lists every change to your lots, the newest first: when, from where (by hand:
a line or the form; from a contract, with its title; your past contracts; undone; crafted: the crafting
window's Made one; to your home) and per material or item, quality and place how much more or less there is.
Show everything, only what you changed by hand, or only what came from contracts; the search box at the top
works on it too. What changed is worked out from your lots before and after each action (`history.py`), so it
is the same however the change was made. Kept in `cache/stock-history.json` (`stock-history-PTU.json` for PTU),
not in git, at most 2000 lines (the oldest go first).

## From your contracts

`Game.log` and the logs in `logbackups/` say which contracts you completed ("Contract Complete: Ship In
Distress"), and nothing of what they paid. What a contract gives and what Wikelo asks for is in the game data:
the plugins `missions` and `wikelo` hand it over (`contract.effects`). The box on the right of the page puts
the two together (folded on the right: its head says how many contracts are counted since when; click it to
open it):

1. **Before you count anything** it shows what all the contracts in your logs gave and took together, and
   changes nothing.
2. **Count my past contracts** puts that on your lots in one go (one entry, with one **Undo**). Your lots as
   they were are copied to `backups/stock/` first (nothing when there was no list yet).
3. **From then on** a contract that is new in the logs is counted when the page opens (or comes back to the
   front), an entry each, with a message at the bottom of the page.

| Case | What happens |
| --- | --- |
| it gives items | they go on the lot of that item at your home, else on a new lot there (no quality); with no home set, on the first lot of that item, else on a new lot (no place) |
| Wikelo asks for items | they come off your lots of that item, the lowest quality first; what is not on your lots is named ("Not on your lots") |
| a group of items | a bundle you get whole (Wikelo's Snow Snipe: the rifle and 20 batteries) |
| first time only | a title that also fits a contract that gives nothing (Recco Battaglia's Ship In Distress, Moraine Data Retrieval): the first completion counts |
| not counted | the game data has more than one reward for the title (2 or 3 MG Scrip), or the game picks one of several bundles: the box says so, you add yours by hand |
| not in the game data | the title is tried again each time and counts once the game data knows it (after a patch: Read the game files) |
| a ship, a blueprint | not on your lots: a ship goes to your hangar, a blueprint to the missions page |

**Undo** takes back what that entry changed, per lot: what it added comes off that lot again (as far as the
lot still has it), what it took goes back on. What you changed by hand since stays. A trade, loot, mining,
buying and selling are not in the logs at all: change those with **Edit**.

Kept in `cache/stock-contracts.json` (`stock-contracts-PTU.json` for PTU), not in git: when you started
counting, a hash of every completion it dealt with (so none counts twice), and the entries with the titles as
the game data writes them. Nothing of the logs' own text is kept. The logs are read on the page only (once per
log while the setup window is open; the first time takes a few seconds for some hundred logs). Lines in
`logs/setup.log`: ST01 and ST02 ([log codes](../../../../docs/log-codes.md)).

## When it is off

The inventory page is not there (not in the setup window, not in the tray menu, not with `--page
stock`), and the crafting window has what it had before: no tab **What I can make** counts from lots, and
the shopping list shows no "you hold". `cache/stock.json` and `cache/stock-contracts.json` stay as they
are, for when you switch it on again; the contracts you completed meanwhile are counted then.
