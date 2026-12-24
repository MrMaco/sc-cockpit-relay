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
  `vehicles.json`, from `python -m bridge.scdata`), and so does a ship's factory loadout (`loadouts.json`,
  which this plugin makes there). A ship's model needs the plugin [`models`](../../processors/models/README.md).
  Without any of them the page still works: you add your ships by hand.
- **Code:** all of it is in `bridge/plugins/processors/fleet/`: `store.py` (its files and matching a
  ship to the game's names), `window.py` (the fleet page's side in the setup window; the page itself is
  `dash/fleet.*`), `loadouts.py` (the factory loadouts from the game data) and `__init__.py` (what it notes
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

One writer per file, so the page and the bridge never overwrite each other. Neither holds your handle,
prices or anything else of an export file, and neither goes into git. Nothing here reads your RSI
account or the RSI site.

## When it is off

The fleet page is not there (not in the setup window, not in the tray menu, not with `--page fleet`) and
the bridge notes no vehicles or weapons, and reading the game files makes no factory loadouts. The files
stay as they are.
