# Fleet (plugin `fleet`)

Your ships sorted by how you have them: pledged, loaner, bought, earned or rented in the game, or someone
else's. Pledges and loaners stay after a wipe; the rest goes. It lives on the
[fleet page](../../../../README.md#fleet-page).

- **Switch:** `plugins: {fleet: {enabled: true}}` in `config.yaml`, or the card **Fleet** under
  **Plugins** in the setup window (the bridge restarts to apply it). Off by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** for your pledges a plugin that reads a hangar export (the data kind `fleet.ship`): the plugin
  [`hangarxplor`](../../sources/hangarxplor/README.md). For how many vehicles the game lists for you
  the plugin [`gamelog`](../../sources/gamelog/README.md) (the data kind `log.vehicles`). For the loaners
  of your pledges the plugin [`loaners`](../../sources/loaners/README.md) (the data kind `fleet.loaner`). The game's
  names for the ships and which ships are in the game at all come from the game data (`global.ini` and
  `vehicles.json`, from `python -m bridge.scdata`), and so do a ship's factory loadout (`loadouts.json`)
  and its component slots with what fits them (`parts.json`), which this plugin makes there. A ship's model needs the plugin [`models`](../../processors/models/README.md).
  Without any of them the page still works: you add your ships by hand.
- **Code:** all of it is in `bridge/plugins/processors/fleet/`: `store.py` (its files and matching a
  ship to the game's names), `window.py` (the fleet page's side in the setup window; the page itself is
  `dash/fleet.*`), `loadouts.py` (the factory loadouts from the game data), `parts.py` (the component slots and
  what fits them) and `__init__.py` (what it notes
  while the bridge runs, and its part of reading the game files).

## Where the ships come from

| From | Kind | How |
| --- | --- | --- |
| a hangar export | pledged | **Pick the export file** on the page; the plugin that reads it hands over name, code, your name for the ship and the pledge |
| the ships you fly | you say: pledged, loaner, bought, earned, rented or someone else's | while the bridge runs this plugin notes every vehicle you sit in (the telemetry's class name, `GAMA_Hyun`); one that is not in your fleet is asked once on the page |
| you | any kind | **Add a ship by hand**, for anything an export does not hold |
| RSI's loaner list | loaner | **Get the loaner list** (plugin [`loaners`](../../sources/loaners/README.md), or a saved copy of the page): the ships your pledges give you to fly, under the pledge; shown, not stored as ships |

A ship from an import counts as one you flew when its code (`ANVL_Hornet_F7C`) is a vehicle class of the
game or the class the telemetry sent (HangarXPLOR's `ANVL_C8R_Pisces` is what the game sends, though its
names know only the Rescue), or else when exactly one of the game's vehicle names, or the class without
its maker (`C8R Pisces`), is the same as its name. Ships that match neither just do not get the lamp.

An import without ship codes (HangarXPLOR's CSV) is looked up when it comes in: first in the import
before from the same source (the same pledge with the same name or your name for the ship, or else the
only ship of that pledge), then the name in the game's names or a game name inside it (*Dragonfly Star
Kitten Edition*). The pledge's name is no help: an upgraded pledge keeps the name of the ship it was
bought for. The page says how many ships stayed unknown.

Under the strip the page compares your fleet with the game: *The game lists 30 vehicles for you* comes
from `Game.log` (the line `Retrieved 30 entitlements out of 30 vehicules`). When the game lists more
than your fleet counts (all kinds except someone else's), some are missing: loaners, a referral ship or
one bought in the game that you did not fly yet.

**Only what a wipe keeps** hides the bought, earned and rented ships.

## Loaners

With the plugin [`loaners`](../../sources/loaners/README.md) on, the box *Loaners* on the page has **Get the
loaner list** (it asks RSI's support site once) and **Pick a saved copy** (that page saved from your
browser). The list is kept in `cache/fleet-loaners.json` with the date and game version RSI gave it and when
you got it. Every pledged ship on the list has its loaners right under it (a Pioneer: *Caterpillar* and
*Nomad*, each marked *Loaner*), with a note when you own that ship as well; searching for a loaner finds the
pledge it comes with. Loaners do not stack: a ship that two pledges give (a Starfarer for an Endeavor and a
Vulcan) is one loaner. It shows under the first of them by name, and under the others dimmed as *the same
one as for your Endeavor*. They count once with what the game lists for you (and not at all when you own
that ship), the line above the groups says how many your pledges give, and a ship you flew that is one of
them is asked with *Loaner* lit. Without the plugin the list you got before stays and the page shows it; there is just no button.

## A ship's model

Every ship in the game has a button **Model**. It opens a window with:

- the ship's wireframe, the same drawing as on the panel's ship block (your own model file in `models/`,
  else the game's own), which you can turn with the mouse. Only while the plugin
  [`models`](../../processors/models/README.md) is on; off, the window says so and opens nothing;
- what the game says of the ship: its kind and its size: the game's bounding box in metres, width × length ×
  height (the Cutlass Black's 26.5 × 37.5 × 11.5 is the width, length and height the
  [Star Citizen Wiki](https://starcitizen.tools/Drake_Cutlass_Black) gives);
- when you last sat in one;
- the weapons as last seen: the ones the telemetry named while you sat in the pilot's seat, with the date,
  once they stayed the same for 10 seconds (a single odd frame does not count). The telemetry names only the
  pilot's guns (with their serial, which is not kept): no missiles, countermeasures, mining or salvage heads,
  and no guns of a turret you do not sit in;
- the factory loadout: what the game fits the ship with from the factory, from the game data (weapons with
  their mount, missiles, components, mining and salvage), with size and grade. That is the standard
  loadout, not necessarily what is on your ship. The grade is the number the game keeps: 1 is what the game
  shows as grade A (the Mirage shield); the other letters are not confirmed, so the window shows the number.

**Read the game files** in the setup window makes the factory loadouts (`cache/sc/loadouts.json`), together
with the rest of the game data. A file from before 24-12-2026 (version 1) is not used: read the game files again.

Two log lines ([log codes](../../../../docs/log-codes.md)): **FL01** in `logs/bridge.log` when the guns you fly
with are not the factory's (the first time in a run and when they change; nothing when they are), and
**FL02** in `logs/setup.log` each time the Model window opens (the model, the date of the factory loadouts,
when the weapons were seen). Only the game's class names, never your handle or your ship's own name.

## Your parts

The game does not say what is in your own ship: not the telemetry, not `Game.log` (it names only what your
character carries). Under **Your parts** in the Model window you choose it, per slot: the power plant(s),
shield generators, coolers, radar, life support and quantum drive. Each slot lists its factory part first,
then every component that fits, with its power (what a power plant makes; what the others use and the least
they need to start), and **empty** for a slot you left empty or switched off. **Total as your MFD shows** is
for when the number after the slash at OUTPUT on your MFD's power screen differs from what the chosen power
plants make: a crafted power plant can make more.

Which sizes a slot takes comes from the game data where it has them (the Hyun: every slot size 2 only); most
ships keep their slots in vehicle files that are encrypted in `Data.p4k`, which this does not read, so there a
slot takes the size of its factory part (the window says *size of the factory part*). **Read the game files**
makes the slots and the components (`cache/sc/parts.json`).

**Save** writes your choice to `cache/power-fit.json` (the old file first to `backups/power-fit/` with the date
and time) and logs **FL03** in `logs/setup.log`. The bridge uses it for the power pips from the next time you
board that ship: the strip's total and each system's least and most come from your parts, and the block's
corner says *your parts* instead of *estimate* (`sc_pwr_fit` = 1; see the panel's
[power pips](../../../../dash/README.md#power-pips)). Where the pips are stays an estimate. Your choice changes
nothing in the game; when you change parts in the game, change them here too.

## Export for myfleet.gg

[myfleet.gg](https://myfleet.gg) shows a fleet in 3D in your browser (no account; what you import stays in
your browser). Its **Import fleet** reads a HangarXPLOR file, and **Export for myfleet.gg** on the fleet
page writes one: `exports/fleet-myfleet.json` in the project folder, new each time, not in git. Pick that
file at myfleet.gg. From there its own **Export for Starjump** takes your fleet on to Starjump FleetViewer.

- **What goes in:** your pledged ships always (from an import and the ones you added by hand); the boxes
  add **loaners** (the ships of that kind and the ones your pledges give that you do not own), ships
  **bought in the game** and **earned** ones (Wikelo and the like). Rented ones and other people's never.
- **Per ship:** `name`, `ship_code` (the code or the game's class, empty when not known), `ship_name`
  (your name for the ship, else its name), `pledge_name` (pledged ones), `entity_type` `ship` and
  `manufacturer_code`. myfleet.gg finds a ship by `ship_code`, else by name, and shows your name for it
  when that differs; a ship it does not have (a concept, the Greycat MXC) it leaves out and says so. The
  name goes without accents: myfleet.gg knows the Hyun, not the Hyūn (your own name stays as it is). No
  prices, dates, numbers or your handle.
- **Ships known from the game:** the bought and earned ones come from what the bridge saw in the game.
  They only go in when you tick their box (Manuel, 02-01-2027: this export is an exception to the pause on
  sharing telemetry; everything else about that pause stays).
- **Log:** `FL04 OK - fleet export for myfleet.gg: N ships (pledged …, loaner …), in exports/fleet-myfleet.json`
  in `logs/setup.log`, or `FL04 FAIL` with why.

## Not in the game yet

A ship you pledged for that is not in your game files gets *not in the game yet*: a concept, or a ship
still being built. The game's vehicle names (`global.ini`) are no help there, as they hold the names
of concepts too; the vehicles themselves are (`vehicles.json`, from the same `python -m bridge.scdata`).
A ship counts as in the game when its class, or a variant of it, is there (HangarXPLOR's
`ANVL_Hornet_F7C` is the game's `ANVL_Hornet_F7C_Mk2`), or when you flew it. Without a class to look
for (a name the game does not know, no code) or without `vehicles.json` nothing is said. Read the game
files again after a patch that brings a ship in. The vehicles the game lists for you do not count these.

## Files

| File | Written by | Holds |
| --- | --- | --- |
| `cache/fleet.json` | the fleet page | the ships (name, code, kind, your name for it, the pledge, where it came from), your answers per vehicle class, when you last imported |
| `cache/fleet-seen.json` | this plugin, while the bridge runs | the vehicle classes you sat in (first and last time), the weapons the telemetry named there as last seen (classes and how many, and when), how many vehicles the game lists for you |
| `cache/fleet-loaners.json` | the fleet page | RSI's loaner list: per row the ship and its loaners, the date and game version RSI gave it, when you got it and from which plugin |
| `cache/sc/loadouts.json` | this plugin, when the game files are read | per vehicle class the factory loadout: item names, sizes, grades and how many |
| `cache/sc/parts.json` | this plugin, when the game files are read | per vehicle class its component slots (port, type, sizes, factory part) and every component with its size, grade and power |
| `exports/fleet-myfleet.json` | the fleet page (**Export for myfleet.gg**) | your fleet as a HangarXPLOR shiplist for myfleet.gg (above) |
| `cache/power-fit.json` | the fleet page (**Save** under *Your parts*); the bridge reads it | per vehicle class the parts you chose, the total and each system's least and most from them, your MFD's total if you gave one, when it was saved |

One writer per file, so the page and the bridge never overwrite each other. Neither holds your handle,
prices or anything else of an export file, and neither goes into git. Nothing here reads your RSI
account or the RSI site.

## When it is off

The fleet page is not there (not in the setup window, not in the tray menu, not with `--page fleet`) and
the bridge notes no vehicles or weapons, and reading the game files makes no factory loadouts. The files
stay as they are.
