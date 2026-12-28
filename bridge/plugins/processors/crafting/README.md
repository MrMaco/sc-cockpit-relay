# Crafting helper (plugin `crafting`)

Every crafting recipe from your own game files, and a shopping list: how much of each material the items
you want to craft need, and the quality to look for in every slot. It lives in the
[crafting window](../../../../README.md#crafting-window), and on the panel in the block **blueprint**
(see [On the panel](#on-the-panel)).

- **Switch:** `plugins: {crafting: {enabled: false}}` in `config.yaml`, or the card **Crafting helper**
  under **Plugins** in the setup window (the bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** the game data (`crafting.json`, from `python -m bridge.scdata` or **Read the game files** in
  the setup window). For the tab **What I can make** and what you hold on the list: what you hold (the data
  kind `stock.lot`, from the plugin [`stock`](../stock/README.md)) and the blueprints you have
  (`blueprints.owned`, from the plugin [`missions`](../missions/README.md)). Without them the rest works.
- **Code:** all of it is in `bridge/plugins/processors/crafting/`: `data.py` (its part of
  `python -m bridge.scdata`: `crafting.json`), `shop.py` (the shopping list and the quality per slot),
  `share.py` (sharing your list as a code or a file, and the lists others gave you), `make.py` (what you
  can make with what you hold), `window.py` (the
  crafting window's side in the setup window; the page itself is `dash/crafting.*`), `panel.py` (the
  panel's side: `GET /dash/recipe`; the block is `dash/mod-blueprint.js`) and `__init__.py`.

## What the game files hold

A recipe (a `CraftingBlueprintRecord`) makes one item. It has two to four slots (frame, regulator,
insulative liner …), each with one cost: a material in SCU (`CraftingCost_Resource`: Titanium, Copper,
Aslarite …) or a number of items (`CraftingCost_Item`), and a minimum quality. Per slot the recipe also
says which stats of the item the quality of that material moves, and how:

- **a line:** the stat is multiplied, for example from ×0.8 at quality 0 to ×1.2 at 1,000;
- **steps:** a whole number is added at set qualities, for example a power plant's pips (one less below
  400, one more from 900).

Outside the qualities a curve covers, the stat stays as it is. In 5.0 that is 1,720 recipes with 29
materials (4.10 had 1,633 with 26, and empty research and optional costs).

## What quality does per slot

A stat only changes when the item has it: armour protection needs the item's armour, temperature and
radiation its clothing part. All 29 backpacks lack both, so although nine of their recipes list armour
stats, the quality of their materials does nothing. The data says per slot:

- **effect:** none, a line or steps (only stats the item has count);
- **0-point:** the lowest quality from which none of its stats is below normal any more: mostly 500,
  0 where quality only adds, 400 for the small power plants, 572 to 750 for some lopsided curves (0.85
  at quality 0 but only 1.1 at 1,000). A stat that two slots change counts with both at the same quality:
  their factors multiplied and their steps added, because how the game adds them up is not in the files.
  An energy pistol's cabling alone is normal from 625; with its regulator, from 556;
- **best:** per stat the lowest quality at which it is at its most: 1,000 for a line, the start of the top
  step for steps. Every power plant has all its pips from 900, so 1,000 buys nothing there;
- **odd:** a curve that runs against the way that stat usually goes (three light armour panels start at
  ×9.0 where the others start at ×0.85: likely a typo in the game data). It has no 0-point.

Which way is better for a stat is the way most of its curves go as the quality rises: up for damage,
down for recoil and quantum fuel use.

## Finding recipes

The window's recipe list searches on name, kind and category, with two filters beside it:

- **Material:** every material and item a recipe takes, with in how many recipes ("Copper (143)"). Pick
  one and the list shows only the recipes that take it, each with how much over all its slots and the
  highest minimum quality ("Copper 0.3 SCU 500+"). The inventory page (plugin `stock`) links here per
  material: `/crafting?material=m:Copper` (an item: `i:<its class>`).
- **Only my blueprints:** with the plugin `missions` on, only the blueprints you have; those are marked
  in the list either way.

## The shopping list

Per slot one quality to look for:

| The slot | Quality on the list |
| --- | --- |
| quality does nothing | 0 (any), or the recipe's minimum |
| it changes a stat you ticked (important) | your quality: the item's own, else the one for its kind, else the general one (1,000 until you change it); no more than where its ticked stats are at their most (900 for a power plant's pips); never below the minimum |
| any other | its 0-point, never below the minimum; without a clear 0-point 500, marked *check in the game* |

What counts as important are ticks per stat, per kind of item, in the window's tab **What matters**.
These start on: damage and fire rate for FPS weapons; damage for ship weapons and mining lasers (the game
calls their power damage too); damage protection for armour and clothing; temperature for undersuits;
power for power plants; cooling for coolers; shield strength for shields; speed for quantum drives; aim
assist distance for radars; pulling force for tractor beams and salvage heads; scraping speed and
efficiency for salvage modifiers. Each item on the list can tick its own on top of that.

Your quality for important slots can be set in three places, the first that is set counts: per item on
the list, per kind of item (**What matters**: 900 for power plants, 800 for armour …) and in general
(1,000 until you change it). An empty field takes the one below it.

The list adds it up per material and quality ("Copper: 0.6 SCU at 1,000+, 0.2 SCU any") and per item a
recipe needs, with the craft time. A recipe that asks for fewer slots than it has (three Aztalan legs:
two of their three) is marked; the list counts all its slots.

Kept in `cache/crafting-list.json` (`crafting-list-PTU.json` for PTU), not in git: the items and how many,
your qualities (general, per kind, per item), the ticks you changed per kind and per item. **Clear the list**
copies it to `backups/crafting/` first. Every change shows a short message on the page and writes a line in
`logs/setup.log`: CR01 the list, CR02 What matters, CR03 sharing ([docs/log-codes.md](../../../../docs/log-codes.md)).

## What I can make

The window's tab **What I can make** puts your blueprints (from the plugin `missions`; without it, or with
**Every recipe** ticked, every recipe) against what you hold (from the plugin `stock`):

- **×3**: you can make it three times from your lots (at most ×99), with the quality one craft gets per
  slot. The best lots go into one craft; the count takes the lowest lots that are good enough, so better
  material is not spent where worse will do.
- **—**: what is missing for one craft, per material or item: how much more at the quality the slot asks
  (its minimum), and how much you hold below that.
- **Recipe** opens it in the tab Recipe; **Made one** opens a box: per slot the lot it takes, **Best
  (automatic)** (the best lots, as above) or one lot of yours that holds all of it, so it matches what you put
  in the fabricator, with the quality that slot gets; and **Put 1 … in your inventory** with its place
  (where the lots you picked lie, else your home) and a quality only when you type one (the game is not known
  to show one number for a crafted item). **Made one** there takes it all off your lots and puts the item on,
  in one go; a lot that has less than it takes (it changed since) refuses it, with nothing changed. A lot
  that runs out goes. (The fabricator keeps what it makes in its own cargo grid, and in your hangar it uses
  your local inventory: CIG's Crafting Gameplay Guide.) The last one you made in the window can be undone
  there (**Undo**, after a warning: only when you did not make it after all); every one in the History of the
  inventory page too.

A slot takes its material from lots of that material at its minimum quality or better, from more than one
lot when needed. What the game really does with mixed lots is not in its files; this is a plan, not a
promise.

With the plugin `stock` on, the shopping list shows per quality whether what you hold covers it, or how
much is short (the highest quality first, so one lot is not counted twice). A list you share never carries
what you hold.

## Sharing your list

Someone else can look for your materials. **Share** on the shopping list makes a share code: one line of
text (`SCCR1.` and then the list, compressed) that you paste into Discord or a message, or a small file
`crafting-list-<name>.json` for a long list. The relay sends nothing itself: no server, no link to the
outside, and you choose who gets it.

What is in it: the name you type for the list, the game version, the items and how many, and per material
(or item a recipe needs) how much at which quality, already worked out with your ticks and qualities. So
it shows the same on a PC with another game version or other settings. Never your handle (unless you type
it in the name), your stock or your settings as such.

On the other side, the tab **From others** takes the code (or the file) and shows the list read-only,
apart from your own, with a box per material and quality to mark what they found. What someone else sends
is checked and cut to size on the way in (at most 20 lists, 200 items and 200 lines each, names of at most
80 characters; a code may not unpack to more than 300 kB) and only ever shown as text. Kept in
`cache/crafting-shared.json`, not in git, until they remove it.

## On the panel

Tap a blueprint in the missions search (plugin [`missions`](../missions/README.md)) and the block
**blueprint** shows it in full, here and on the other screens (`share=1` → `sc_bp_pick`, to the panel
only): type and tap on the phone, read it on the TV. It is on the screen *Missions*, next to what the
search found; put it on any screen with `blueprint` in `dashboard.yaml` or in the panel's edit mode. On a
narrow screen (a phone, one column) the block comes into view when you tap.

- **What it is:** the kind, size and grade, the craft time, whether it is yours (from the plugin
  `missions`) and whether it is on your shopping list.
- **Materials:** per slot the material or item, how much, and the quality to look for (as in the crafting
  window: your own quality for the stats you ticked, else the 0-point; a slot in bold has a stat you
  ticked); then the materials added up, and when the game asks for fewer slots than the recipe has, how many.
- **What quality changes:** per stat the item really has, the change with all its slots at the same
  quality, at 0, 500 and 1,000: green is better than normal, amber worse (`−36 %` recoil is better). Hover
  a stat for its slots and its 0-point. A stat that runs the wrong way in the game data is dimmed.
- **From missions:** the missions that give it, best chance first (from the plugin `missions`; without it
  this part stays away).

The missions search also shows under every blueprint the materials its recipe takes ("Taranite 0.06 ·
Iron 0.03 SCU · Hadanite 1 piece"). Both ask `GET /dash/recipe` (`panel.py`), also on the home-network
panel: `?bp=BP_CRAFT_…` for one recipe in full (`&share=1`: every panel shows it), `?bps=a,b,c` for the
materials of a few. It reads `crafting.json` and the crafting window's list and writes nothing.

The block shows what quality does, not the item's own numbers (its damage, its protection): those are not
in `crafting.json` yet.

## Later

The helper sending back what they found, to take off your list; where a material comes in good quality,
and the item's own numbers in the block **blueprint**.

## When it is off

None of it runs: `python -m bridge.scdata` makes no `crafting.json`, the setup window has no Crafting
page (the tray no Crafting item), the panel has no block **blueprint** and the missions search shows no
materials (tapping a blueprint there only opens its row). The inventory page (plugin `stock`) still
works, without names for the materials. `cache/crafting-list.json` and `cache/crafting-shared.json` stay as they
are, for when you switch it on again.
