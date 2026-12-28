# Plugins: a small core, the rest you switch on or off

The **core** of the bridge does three things:

1. **the telemetry**: reading the game's telemetry (or a recording, or the demo) and turning it into
   values (`telemetry.py`, `schema.py`, `mapper.py`, `engine.py`, `hitdetect.py`, `quantum.py`,
   `ships.py`, `shippower.py`, `passphrase.py`);
2. **pressing keys**: the keyboard, the virtual joystick and its axes (the strips), actions through the
   game (5.0), giving the game the focus back, and the local endpoints `/key/<action>`, `/status`,
   `/actions` (`keyboard.py`, `joystick.py`, `windows.py`, `gameactions.py`, `focus.py`, `api.py`);
3. **the panel** on this PC: `/dash/` with its live values, the layout of `dashboard.yaml` and the
   screens arranged in the panel (`dash.py`: `Dashboard`, `screens.py`; the page is `dash/`, described in
   [`dash/README.md`](../dash/README.md)).

Everything else is a **plugin** (`bridge/plugins/<kind>/<name>/`). A plugin that is off runs none of its
code: no threads, no ports, no files written; the log only says it is off. The core works with every
plugin off: it reads the telemetry, shows it on the panel and presses keys for the panel and for
whatever else sends `/key/<action>`.

Plugins stay in this project; they are not installed separately. Programs of their own that are not
part of the running bridge (the setup window, the tray icon, `python -m bridge.panel`, `bindings.py`,
`scdata`) are tools, not plugins.

## The plugins

| Plugin | What it does | Switch (default) | Adds to the panel | Code |
| --- | --- | --- | --- | --- |
| [`companion`](../bridge/plugins/links/companion/README.md) | Bitfocus Companion: values to Companion and its module, the strips and work mode back, the import files and Razer pages | `plugins.companion.enabled` (on) | | `plugins/links/companion/` |
| [`gamelog`](../bridge/plugins/sources/gamelog/README.md) | Game.log: your gear and helmet, respawns and HUD notifications (to the recap), why no telemetry comes, the ship you got from a terminal (to the power pips, by its number's hash); log lines GL01, GL02 | `plugins.gamelog.enabled` (on) | block `gear`; `gear.json` from `scdata` | `plugins/sources/gamelog/` (`gear.py`); `gamefiles.py`, `loadout.py` |
| [`blackbox`](../bridge/plugins/processors/blackbox/README.md) | the black box (`POST /blackbox`), the death recap, collisions | `plugins.blackbox.enabled` (on) | the recap card's values | `plugins/processors/blackbox/` |
| [`models`](../bridge/plugins/processors/models/README.md) | the ship's own shape: your `models/` or the game's, read from `Data.p4k` | `plugins.models.enabled` (on) | block `model`, `/dash/model` | `plugins/processors/models/`; `models.py`, `scgeom.py` (`scdata` uses them too) |
| [`scan`](../bridge/plugins/processors/scan/README.md) | the scan signatures lookup | `plugins.scan.enabled` (on) | block `scan`, `/dash/scan` | `plugins/processors/scan/`; `signatures.py` (`scdata` writes the file) |
| [`compass`](../bridge/plugins/processors/compass/README.md) | the heading as a tape like the HUD's | `plugins.compass.enabled` (on) | block `compass` | `plugins/processors/compass/` |
| [`details`](../bridge/plugins/processors/details/README.md) | the rest of the telemetry on the panel: flight assists, quantum drive, surroundings, settings, performance | `plugins.details.enabled` (on) | blocks `assists`, `quantum`, `surroundings`, `settings`, `perf` | `plugins/processors/details/`; `dash/mod-assists.js` … |
| [`figure`](../bridge/plugins/processors/figure/README.md) | body status on foot: a figure lit by your gear (the body and your armour as silhouettes from your game files), its outline in the colour of your health, with the vitals; log lines FG01, FG02, FG03 | `plugins.figure.enabled` (on) | block `figure`, `/dash/figure`; wants `log.gear`; `figure.json` from `scdata` | `plugins/processors/figure/` (`shapes.py`); `dash/mod-figure.js` |
| [`party`](../bridge/plugins/processors/party/README.md) | your party in the game from `Game.log`: in one, how many, whether you lead it; no names | `plugins.party.enabled` (on) | block `party`; `sc_party*` | `plugins/processors/party/` (`state.py`); the log lines in `gamefiles.py` |
| [`missions`](../bridge/plugins/processors/missions/README.md) | what missions pay and the blueprints you have (the missions window), and what the contract you took can still give you | `plugins.missions.enabled` (on) | the blueprint line of the contract block; the setup window's page `/missions` | `plugins/processors/missions/` (all of it: `data.py` for `scdata`, `owned.py`, `rep.py`, `window.py`, `search.py`) |
| [`crafting`](../bridge/plugins/processors/crafting/README.md) | every recipe from the game files and a shopping list with the quality to look for per slot (the crafting window); the blueprint tapped in the missions search in full | `plugins.crafting.enabled` (on) | the setup window's page `/crafting`; block `blueprint`; `GET /dash/recipe` | `plugins/processors/crafting/` (all of it: `data.py` for `scdata`, `shop.py`, `share.py`, `make.py`, `window.py`, `panel.py`); `dash/mod-blueprint.js` |
| [`stock`](../bridge/plugins/processors/stock/README.md) | what you hold, filled in by you (the inventory page), for the crafting window's What I can make | `plugins.stock.enabled` (on) | the setup window's page `/stock` | `plugins/processors/stock/` (all of it: `store.py`, `window.py`) |
| [`wikelo`](../bridge/plugins/processors/wikelo/README.md) | Wikelo's collection contracts: what each asks and gives and the rank it needs, a tracker and a shopping list against what you hold (the Wikelo page); log lines WK01, WK02 | `plugins.wikelo.enabled` (on) | the setup window's page `/wikelo`; wants `log.mission`; `wikelo.json` from `scdata` | `plugins/processors/wikelo/` (all of it: `data.py` for `scdata`, `track.py`, `window.py`) |
| [`fleet`](../bridge/plugins/processors/fleet/README.md) | your ships sorted into pledged, loaner and bought or earned in the game (the fleet page); notes the vehicles you sit in | `plugins.fleet.enabled` (off) | the setup window's page `/fleet`; `loadouts.json` and `parts.json` from `scdata`; writes `cache/power-fit.json` (your parts, for the power pips) | `plugins/processors/fleet/` (all of it: `store.py`, `window.py`, `loadouts.py`, `parts.py`) |
| [`remote`](../bridge/plugins/links/remote/README.md) | the core's panel on other screens in the home network (port 8768, pairing, starters) | `plugins.remote.enabled` (off) | | `plugins/links/remote/` |
| [`panelwin`](../bridge/plugins/tools/panelwin/README.md) | the panel windows shown with the game, `POST /panel/toggle` | `plugins.panelwin.enabled` (on) | | `plugins/tools/panelwin/`; the tool `panel.py`, `displays.py` |
| [`keybinds`](../bridge/plugins/tools/keybinds/README.md) | a backup of `actionmaps.xml` after every change | `plugins.keybinds.enabled` (on) | | `plugins/tools/keybinds/`; `keybinds.py` (also the keybinds window) |
| [`sticks`](../bridge/plugins/sources/sticks/README.md) | the mode buttons on your joysticks set the work mode | `plugins.sticks.enabled` (on) | | `plugins/sources/sticks/`; `stickwatch.py` |
| [`rsi`](../bridge/plugins/sources/rsi/README.md) | your org and rank from your public RSI page (`sc_org` …) | `plugins.rsi.enabled` (off) | | `plugins/sources/rsi/` |
| [`hangarxplor`](../bridge/plugins/sources/hangarxplor/README.md) | your pledged ships from a HangarXPLOR export, imported on the fleet page (`imports`) | `plugins.hangarxplor.enabled` (off) | | `plugins/sources/hangarxplor/` |
| [`loaners`](../bridge/plugins/sources/loaners/README.md) | RSI's loaner list for the fleet page: asked when you press its button (`fetches`), or a saved copy (`imports`) | `plugins.loaners.enabled` (off) | | `plugins/sources/loaners/` |
| [`checks`](../bridge/plugins/processors/checks/README.md) | for a test set-up: log lines with a code (GV02, GV03, TU02, TU03, LN02; [log-codes.md](log-codes.md)) and messages on the panel (`bridge_check`) | `plugins.checks.enabled` (off) | | `plugins/processors/checks/` |

No plugin needs another one: each works on the core alone (`Plugin.requires` stays for one that
would). A plugin keeps the switch it had before it was one, so a `config.yaml` from before works the
same; the others are under `plugins:`. The setup window has a card per plugin under *Plugins*: what it
is doing now, its switch (which restarts the bridge), and its own settings and buttons. Which settings a
card shows is in `bridge/settings.py` (`PLUGIN_SETTINGS`); its buttons are in `dash/setup.html`
(`#pluginBodies`).

New parts of the project come as plugins, with everything that belongs to them in their own folder:
what they make of the game files (`game_data`), their pages in the setup window (`pages`, `page_api`),
their values (`variables`) and what they do while the bridge runs. The plugin
[`missions`](../bridge/plugins/processors/missions/README.md) is the example: its data, its window and its live part
are all in `bridge/plugins/processors/missions/`, and none of it runs, is served or written while it is off.

Libraries that a plugin uses but tools or other plugins use too stay in `bridge/` (for example
`gamefiles.py`, which the setup window and `--check` read `Game.log` with). Older parts still have a
library there that a hook could now carry (`scgeom.py` for `models`, `signatures.py` for `scan`, which
`scdata` calls itself). The core never imports them for itself.

## Plugins of your own

A plugin that does not belong in the public project goes in `private/plugins/`, laid out as `bridge/plugins/`
(`private/plugins/links/<name>/`). The folder is not in git; the bridge finds it when it is there and runs the
same without it. The core knows nothing of such a plugin, so it brings along what `bridge/config.py`,
`bridge/settings.py` and `dash/setup.html` hold for the others: `own_settings` (its settings under
`plugins.<name>` with their defaults), `settings_help`, `settings_labels`, `secrets`, `setting_choices()`, `check_setting()`, and
for its card a `note` and a button (`try_label`, `try_it()`). In `status()` it can give `light` and `words` for
its card. `SCCR_PRIVATE=0` leaves the folder out, as the tests do.

## Four kinds, in four folders

| Folder | Kind | What it does | Plugins |
| --- | --- | --- | --- |
| `bridge/plugins/sources/` | source | reads something outside the relay (a log, a web page, a file you pick, a device) and hands it on as a data kind; keeps nothing of its own | `gamelog`, `rsi`, `hangarxplor`, `loaners`, `sticks` |
| `bridge/plugins/processors/` | processor | works out what the panel, Companion and the links show, from the telemetry, the game data and the data kinds it wants; reads only its own cache besides | `missions`, `crafting`, `stock`, `wikelo`, `fleet`, `blackbox`, `scan`, `compass`, `details`, `figure`, `party`, `models`, `checks` |
| `bridge/plugins/links/` | link | sends things out of this PC; only what you switch on | `companion`, `remote` |
| `bridge/plugins/tools/` | tool | stands on its own | `keybinds`, `panelwin` |

The folder gives the plugin its kind (`Plugin.kind`, `plugins.KINDS`); a new kind is a new folder there.
The name stays the key under `plugins:`, so moving a plugin to another folder changes nothing in
`config.yaml`.

## Offers and wants: the data plugins hand each other

A plugin says which **data kinds** it offers (`Plugin.offers`) and which it wants (`Plugin.wants`), by
the names in [`bridge/plugins/catalogue.py`](../bridge/plugins/catalogue.py). A source hands records on
with `self.offer(kind, records)`; every plugin that is on and wants the kind gets them in
`on_data(kind, records, source)`, and can ask for the latest with `self.ask(kind)`. Plugins meet by these
names only: the same name, or no link.

| Data kind | Fields | Class | Offered by | Wanted by |
| --- | --- | --- | --- | --- |
| `log.notification` | time, title | game | `gamelog` | `blackbox` |
| `log.mission` | time, kind, text, mission | game | `gamelog` | `missions`, `wikelo` |
| `log.respawn` | time, location | game | `gamelog` | `blackbox` |
| `log.vehicles` | time, listed, total | game | `gamelog` | `fleet` |
| `log.party` | time, kind, value | game | `gamelog` | `party` |
| `log.gear` | slot, class | game | `gamelog` | `figure` |
| `org.main` | name, sid, rank | personal | `rsi` | |
| `fleet.ship` | name, code, kind, custom, pledge | personal | `hangarxplor` (a file you import) | `fleet` |
| `fleet.loaner` | ship, loaners, updated, build | game | `loaners` (a button you press, or a file you import) | `fleet` |
| `stock.lot` | id, what, kind, name, amount, quality, where | personal | `stock` (asked by a page) | `crafting`, `wikelo` |
| `blueprints.owned` | blueprint, how | personal | `missions` (asked by a page) | `crafting` |
| `contract.effects` | titles, gives, asks, random | game | `missions`, `wikelo` (asked by a page) | `stock` |

What the bus (`catalogue.Bus`) holds to:
- **fields:** only the fields the catalogue lists get through; the rest is dropped first;
- **off by default:** a kind that is not in the catalogue counts as not there;
- **order:** when several plugins offer a kind, `data_order:` in `config.yaml` says which counts first
  (`org.main: [rsi, scbridge]`); the first one with records counts, else the next; without it, the order
  of the plugins;
- **classes:** `game` (what the game says about the game); `personal` (about you: in memory, unless the
  plugin that wants it keeps it in its own cache; to a link only when that link's `share:` names the
  kind); `others` (about other players: never to a link, and no plugin stores it);
- **versions:** a want of another version than the offer does not link.

**A file you import.** A source can also read a file you pick on another plugin's page: `Plugin.imports`
says for which data kind and what file (`{"fleet.ship": "shiplist.json … from HangarXPLOR"}`), and the
class method `read_file(kind, name, text)` returns the records, or `None` when the file is not its kind.
The page hands the file to `plugins.import_file(kind, name, text, cfg)`, which tries the sources that are
on and keeps only the catalogue's fields. The file itself is not kept; what the page keeps of it is that
plugin's cache (the fleet page: `cache/fleet.json`). The setup window takes up to 4 MB on
`POST /api/<plugin>/import`, 64 KB on its other endpoints.

**Something fetched on a button press.** A source can get something from outside when you press a button
on another plugin's page: `Plugin.fetches` says for which data kind and from where
(`{"fleet.loaner": "the Loaner Ship Matrix on RSI's support site"}`), and the class method `fetch(kind)`
returns the records (a `ValueError` says why it could not). The page calls `plugins.fetch_data(kind, cfg)`,
which asks the sources that are on and keeps only the catalogue's fields. Such a source is `outbound`: off
until you switch it on, and it asks nothing by itself.

**Asked by another plugin's page.** A plugin can hand what it keeps to another plugin's page when that
page asks: `Plugin.provides` says which data kind (`{"stock.lot": "what you hold …"}`), and the class
method `provide(kind, setup, channel)` returns the records from its own cache. The page calls
`plugins.provided(kind, setup, channel)`, which asks the plugins that are on and keeps only the
catalogue's fields; it returns the plugin's name and the records, or `None` when no plugin that is on
provides it (the crafting window then counts every recipe, or shows no "you hold"). A page that wants the
records of every plugin that has them calls `plugins.provided_all(kind, setup, channel)`: `[(plugin,
records)]` in the order of the plugins (the inventory page: what contracts do, from `missions` and `wikelo`).

A want that no plugin that is on offers shows in `--check` (*Data between plugins*) with the plugins
that could; `GET /status` has `data`: per kind, the plugin whose records count now.

## What a plugin is

| Part | Where | Note |
| --- | --- | --- |
| code | `bridge/plugins/<kind>/<name>/` | a package; `__init__.py` has `PLUGIN`, a subclass of `bridge.plugins.Plugin`; heavy imports in `__init__` of the object or the hooks, so listing plugins stays light |
| name | `Plugin.name` | the key under `plugins:`, and the first part of its endpoints (`/<name>/…`, or `Plugin.prefixes`: `/panel/…`) |
| for people | `Plugin.title`, `Plugin.about` | the log, `--check` and the setup window |
| reaches outside this PC | `Plugin.outbound` | off by default; the first setup puts it under "Links to the outside" |
| on or off | `plugins: {<name>: {enabled: true}}` | `Plugin.default` when the file does not say; `Plugin.switch` for one that keeps its own key inside (then also in `bridge/config.py`: `SWITCHES`) |
| its settings | `plugins: {<name>: {<key>: ...}}` | inside they are the section `<name>` (`cfg["<name>"]`), unless `bridge/config.py` says otherwise (`SECTIONS`, `SPECIAL`); a line for each in `bridge/settings.py` (a test checks it) |
| needs | `Plugin.requires` | made after those; off (with a line in the log) when one of them is off |
| data | `Plugin.offers`, `Plugin.wants` | the data kinds it hands on and takes (above); `self.offer()`, `on_data()`, `self.ask()` |
| for another page | `Plugin.provides`, `provide()` | what it keeps, handed to another plugin's page that asks (above: *Asked by another plugin's page*) |
| files you import | `Plugin.imports`, `read_file()` | a source that reads a file you pick on another plugin's page, for a data kind (above: *A file you import*) |
| panel | `Plugin.blocks`, `Plugin.block_options`, `Plugin.dash_paths` | blocks of the core's panel that come with it (on no screen while it is off: `layout.blocks_off`), what a screen can set on them (`{block: {option: (default, …)}}`, also in the panel's edit mode), and `GET /dash/<path>` it answers, here and on the home-network panel |
| its values | `Plugin.variables` | name → what it is, for what it publishes: Companion's variable list and `--list-variables` (`plugins.variables(cfg)`; the engine gets them in `build_engine`) |
| setup window pages | `Plugin.pages`, `Plugin.page_files`, `page_api()` | pages of its own (`/<page>`, `dash/<page>.html`, and the files they load), a button next to *Keybinds*, a line in the tray menu and `--page <page>`; their API `/api/<name>/…` is its own code (`page_api`); while it is off none of it is there |
| game files | `game_data(game)` | its part of `python -m bridge.scdata`: it gets the game database and texts (`GameData`) and writes its own files to `game.out_dir`; it reads the database through `game.db` (`bridge/gamedb.py`), the one reader of the run, so what more than one part needs is read once |
| tests | `tests/test_<name>*.py`, `tests/test_plugins.py` | `tests/pluginhost.py` makes plugins and the endpoints as the bridge does |
| for users | `bridge/plugins/<kind>/<name>/README.md` | what it does, its switch, what it needs, how to use it, its endpoints and files, and what happens when it is off; the main README links it (a test checks both) |

### Reading the game database: `game.db`

`python -m bridge.scdata` opens `Data.p4k`, the game database (`Game2.dcb`) and the texts (`global.ini`) once,
and its own parts (scan signatures, vehicle shapes, power) and every plugin's `game_data` read the database
through one reader, `game.db` (`bridge/gamedb.py`: `GameDB`). What more than one part needs is read once and
kept for the rest of the run:

| `game.db` | What |
| --- | --- |
| `record(ref, depth)`, `name_of(ref)` | the record a reference points to, read to that depth; its name without its type |
| `entity(class_name)`, `entry(loadout_entry)` | an entity by its class name, or the item a loadout entry names (depth 0: its component pointers) |
| `part(entity, struct, depth)`, `attach(entity)`, `loadout(entity, depth)` | one component of an entity, read to exactly that depth (kept for the run only for the kinds more than one part reads: a default loadout, an item's power); what the parts read of an item's `AttachDef` (type, subtype, size, grade, name key), kept for every item; its default loadout entries |
| `entities()` | every `EntityClassDefinition` once: its index, class name and component pointers |
| `records(struct, depth)`, `generators()` | every record of a type; the contract givers, read whole (kept: missions and wikelo both read them) |
| `text(key)`, `label(key)` | a text of `global.ini` (`@key`; '' for a placeholder), or its raw line |

What a part makes of it stays its own: its file, its rules for a name, its walk through a loadout. The reader
knows nothing of the plugins. Every answer is shared, so a part never changes what it gets. A plugin that
makes its own reader (`GameDB(game.dc, game.labels)`) works the same, only without what the others read.
Read the game files ends with `GD01` ([log codes](log-codes.md)): how long each part took. A plugin with its own `game_data` gets the key
**Read the game files** on its card in the setup window by itself (`reads_game` in `/api/plugins`); its pages can
add it at the top with `dash/gamedata.js` (`GameFiles.wire`), as crafting, missions, fleet and wikelo do. Every key
starts the same job, which reads the game files for every plugin at once.

What a plugin gets from the bridge (`bridge.plugins.Host`):

| Host | What for |
| --- | --- |
| `cfg`, `dry_run`, `replay`, `demo`, `endpoints`, `config_file` | the settings and how the bridge runs |
| `engine`, `lock`, `clock()`, `source()` | what the bridge knows (read under the lock), its time, where the frames come from |
| `dashboard` | the core's panel (`bridge/dash.py`: `Dashboard`): its `hub`, `layout()` and `screens` (the home-network panel serves them) |
| `publish(values, once)` | a value for everyone (the panel and the plugins: Companion …), as a scan answer is |
| `to_panel(values, once)` | a value for the panel only (`bridge_recap`, the gear lines) |
| `set_input(name, value)` | an input from outside (a strip, the work mode); returns what it became |
| `runner`, `can_game()` | the actions of `bindings/razer.yaml`, and whether the game runs one itself |
| `plugin(name)`, `emit(hook, …)` | another plugin that is on (for one it `requires`); a hook on every plugin that has it |
| `offer(source, kind, records)`, `ask(kind)` | the bus of data kinds; a plugin uses `self.offer(kind, records)` and `self.ask(kind)` |
| `dash_routes()`, `dash_off()` | the plugins' `/dash/` paths, and the paths of plugins that are off |
| `identity()`, `tell_identity(handle, source)` | who you are (`{'handle', 'source'}`), only in memory: never write it to a file or the log; `gamelog` tells it from the login line |

What the bridge calls (all optional):

| Hook | When |
| --- | --- |
| `start()` / `stop()` | the bridge runs / stops (before its endpoints close) |
| `values(values, once)` / `panel(values, once)` | every value for everyone / for the panel only (the core's panel has them already) |
| `frame(frame, now)` | every telemetry frame as it came, after the engine read it, without your handle (`bridge/privacy.py`) |
| `tick(now)` | about ten times a second |
| `on_data(kind, records, source)` | records of a data kind it wants (`log.notification`, `log.mission`, `log.respawn` from `gamelog` …) |
| `status()` | merged into `GET /status` (the tray and the setup window read it) |
| `get(path, request)` / `post(path, request)` | `GET` / `POST /<prefix>/…` on the local endpoints (127.0.0.1) |
| `dash_get(name, query)` | `GET /dash/<name>` for its `dash_paths` |
| `check(cfg, report)` | `python -m bridge --check`: its own section; also when the bridge is not running |
| `game_data(game)` | `python -m bridge.scdata` after it read the game files (`GameData`: `dc`, `labels`, `read`, `out_dir`, `build`, `db`); only for a plugin that is on |
| `page_api(setup)` | the setup window, once per window: an object with `get(path, query)` and `post(path, body)` for `/api/<name>/…` (ValueError: 400, LookupError: 404) |
| `add_arguments(parser)` / `command(args, cfg)` | its own command-line tools (`--companion-all` …) |

Rules a plugin keeps:
- every plugin can be off, and can be missing altogether: the core, the setup window and the other plugins go
  on without it (`tests/test_without_a_plugin.py` takes each one away in turn);
- the core never imports a plugin (only the base, `bridge.plugins`; the setup window manages the
  pairing store of `remote` also while the bridge is stopped, and `simulate.py` tests the Companion
  pages); a plugin uses the bridge through the host, another plugin's data through the data kinds it
  wants, and another plugin itself only through `host.plugin()` for one it `requires`;
- a source keeps nothing of its own, a processor reads only its own cache besides what it is given, a
  link only sends;
- an error in a plugin is logged (with its traceback once, then at most once a minute) and does not stop
  the bridge, the telemetry or the other plugins; `values`, `frame` and `tick` only go to the plugins
  that use them;
- what a plugin writes goes to its own files, not into another part's.

## Steps

1. **Base and Companion.** *Done.*
2. **Switching in the setup window.** *Done:* a card per plugin, with its settings.
3. **`scan`, `blackbox`, `remote`, `panelwin`.** *Done.*
4. **The core: telemetry and keys.** *Done:* the panel (`dash`), Game.log (`gamelog`), the key binding
   backups (`keybinds`), the stick mode buttons (`sticks`) and the volume (`audio`) became plugins; the
   core's endpoints are `/key`, `/status`, `/actions` and passing on to the plugins; plugins can need
   others (`requires`) and tell each other (`emit`).
5. **Described apart.** *Done:* the README describes the core, the tools and every plugin in short;
   each plugin has a README of its own in its folder.
6. **The panel in the core.** *Done:* the panel (`dash.py`: `Dashboard`) is part of the core, so no
   plugin needs another any more (`remote`, `scan` and `panelwin` needed it); the ship models became
   the plugin `models` (the heaviest part: reading `Data.p4k`); the gear block belongs to `gamelog`;
   the volume (`audio`) left the project: it had nothing to do with the game.

7. **Kinds and data.** *Done:* the plugins live in a folder per kind (sources, processors, links,
   tools), and hand each other data kinds through the catalogue (offers and wants) instead of hooks
   sent to everyone.

Each step: tests for on and off, the bridge run with a recording both ways (and with only the core),
and the screenshots of the panel unchanged.

## Open questions

- Plugins of your own from a folder outside git (`plugins/`), loaded the same way? Then they need a
  version check against the base.
- Setup window sections that come with a plugin (now: a fixed section per part, plus *Plugins*).
