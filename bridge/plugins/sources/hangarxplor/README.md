# HangarXPLOR import (plugin `hangarxplor`)

Your pledged ships from a [HangarXPLOR](https://github.com/dolkensp/HangarXPLOR) export, for the
[fleet page](../../../../README.md#fleet-page). HangarXPLOR (MIT, by Peter Dolkens) is a browser extension
that lists your hangar on the RSI site; its buttons **Download JSON** and **Download CSV** save
`shiplist.json` or `shiplist.csv`. You pick that file on the fleet page and this plugin reads it there.

- **Switch:** `plugins: {hangarxplor: {enabled: true}}` in `config.yaml`, or the card **HangarXPLOR
  import** under **Plugins** in the setup window (the bridge restarts to apply it). Off by default.
- **Status:** works (17-12-2026); it reads a file, so the game's version does not matter.
- **Needs:** the plugin [`fleet`](../../processors/fleet/README.md) to have a page to import on, and the
  extension in your own browser. It reads nothing on its own: no web page, no account, only the file you pick.
- **Code:** all of it is in `bridge/plugins/sources/hangarxplor/__init__.py`.

## What it takes from the file

Per ship only the fields of the data kind `fleet.ship` ([data kinds](../../../../docs/plugins.md#offers-and-wants-the-data-plugins-hand-each-other)):

| Field | From the JSON file | From the CSV file |
| --- | --- | --- |
| name | `name`: the hangar's title without the maker | `Ship`: your name for the ship if you gave it one, else HangarXPLOR's (for a ship it does not know it writes "undefined": then *Unknown Gatac ship*, with its maker) |
| code | `ship_code` (`ANVL_Hornet_F7C`), empty for a ship HangarXPLOR does not know | none |
| kind | pledged: the RSI hangar holds pledges only | pledged |
| custom | `ship_name` when it is the name you gave the ship | none: the plugin `fleet` tells (below) |
| pledge | `pledge_name` | `Pledge` |

Prices, dates, pledge numbers, insurance and the rest of the file are left out, and the file is not kept:
the fleet page keeps only what the table lists, in `cache/fleet.json`. The JSON file matches better,
because its ship code finds the game's own name for the ship. The CSV cannot tell your name for a ship
from the ship (and the pledge's name does not help: an upgraded pledge keeps the name of the ship it
was bought for). The plugin `fleet` looks a CSV name up in the game's names, and takes a ship it does
not know from the import before when that one was the JSON file (the same pledge with your name for
the ship, or the only ship of that pledge). What stays unknown, the page counts after the import.

An import replaces the ships of an import before; the ships you added by hand and the answers for ships
you flew stay.

## When it is off

The fleet page says which plugin could read the file and offers no import. The ships of an earlier
import stay in your fleet until you import again with it on.
