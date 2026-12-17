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

Everything else is a **plugin** (`bridge/plugins/<name>/`). A plugin that is off runs none of its
code: no threads, no ports, no files written; the log only says it is off. The core works with every
plugin off: it reads the telemetry, shows it on the panel and presses keys for the panel and for
whatever else sends `/key/<action>`.

Plugins stay in this project; they are not installed separately. Programs of their own that are not
part of the running bridge (the setup window, the tray icon, `python -m bridge.panel`, `bindings.py`,
`scdata`) are tools, not plugins.

## The plugins

| Plugin | What it does | Switch (default) | Adds to the panel | Code |
| --- | --- | --- | --- | --- |
| [`companion`](../bridge/plugins/companion/README.md) | Bitfocus Companion: values to Companion and its module, the strips and work mode back, the import files and Razer pages | `plugins.companion.enabled` (on) | | `plugins/companion/` |
| [`gamelog`](../bridge/plugins/gamelog/README.md) | Game.log: your gear and helmet, respawns and HUD notifications (to the recap), why no telemetry comes | `plugins.gamelog.enabled` (on) | block `gear` | `plugins/gamelog/`; `gamefiles.py`, `loadout.py` |
| [`blackbox`](../bridge/plugins/blackbox/README.md) | the black box (`POST /blackbox`), the death recap, collisions | `plugins.blackbox.enabled` (on) | the recap card's values | `plugins/blackbox/` |
| [`models`](../bridge/plugins/models/README.md) | the ship's own shape: your `models/` or the game's, read from `Data.p4k` | `plugins.models.enabled` (on) | block `model`, `/dash/model` | `plugins/models/`; `models.py`, `scgeom.py` (`scdata` uses them too) |
| [`scan`](../bridge/plugins/scan/README.md) | the scan signatures lookup | `plugins.scan.enabled` (on) | block `scan`, `/dash/scan` | `plugins/scan/`; `signatures.py` (`scdata` writes the file) |
| [`missions`](../bridge/plugins/missions/README.md) | what missions pay and the blueprints you have (the missions window), and what the contract you took can still give you | `plugins.missions.enabled` (on) | the blueprint line of the contract block; the setup window's page `/missions` | `plugins/missions/` (all of it: `data.py` for `scdata`, `owned.py`, `rep.py`, `window.py`, `search.py`) |
| [`remote`](../bridge/plugins/remote/README.md) | the core's panel on other screens in the home network (port 8768, pairing, starters) | `plugins.remote.enabled` (off) | | `plugins/remote/` |
| [`panelwin`](../bridge/plugins/panelwin/README.md) | the panel windows shown with the game, `POST /panel/toggle` | `plugins.panelwin.enabled` (on) | | `plugins/panelwin/`; the tool `panel.py`, `displays.py` |
| [`keybinds`](../bridge/plugins/keybinds/README.md) | a backup of `actionmaps.xml` after every change | `plugins.keybinds.enabled` (on) | | `plugins/keybinds/`; `keybinds.py` (also the keybinds window) |
| [`sticks`](../bridge/plugins/sticks/README.md) | the mode buttons on your joysticks set the work mode | `plugins.sticks.enabled` (on) | | `plugins/sticks/`; `stickwatch.py` |
| [`discord`](../bridge/plugins/discord/README.md) | your status in Discord (Rich Presence, through the Discord app on this PC) | `plugins.discord.enabled` (off) | | `plugins/discord/`; `plugins/share.py` |
| [`rsi`](../bridge/plugins/rsi/README.md) | your org and rank from your public RSI page (`sc_org` …) | `plugins.rsi.enabled` (off) | | `plugins/rsi/` |
| [`webhook`](../bridge/plugins/webhook/README.md) | chosen moments to an address of yours | `plugins.webhook.enabled` (off) | | `plugins/webhook/`; `plugins/share.py` |

No plugin needs another one: each works on the core alone (`Plugin.requires` stays for one that
would). A plugin keeps the switch it had before it was one, so a `config.yaml` from before works the
same; the others are under `plugins:`. The setup window has a card per plugin under *Plugins*: what it
is doing now, its switch (which restarts the bridge), and its own settings and buttons. Which settings a
card shows is in `bridge/settings.py` (`PLUGIN_SETTINGS`); its buttons are in `dash/setup.html`
(`#pluginBodies`).

New parts of the project come as plugins, with everything that belongs to them in their own folder:
what they make of the game files (`game_data`), their pages in the setup window (`pages`, `page_api`),
their values (`variables`) and what they do while the bridge runs. The plugin
[`missions`](../bridge/plugins/missions/README.md) is the example: its data, its window and its live part
are all in `bridge/plugins/missions/`, and none of it runs, is served or written while it is off.

Libraries that a plugin uses but tools or other plugins use too stay in `bridge/` (for example
`gamefiles.py`, which the setup window and `--check` read `Game.log` with). Older parts still have a
library there that a hook could now carry (`scgeom.py` for `models`, `signatures.py` for `scan`, which
`scdata` calls itself). The core never imports them for itself.

## What a plugin is

| Part | Where | Note |
| --- | --- | --- |
| code | `bridge/plugins/<name>/` | a package; `__init__.py` has `PLUGIN`, a subclass of `bridge.plugins.Plugin`; heavy imports in `__init__` of the object or the hooks, so listing plugins stays light |
| name | `Plugin.name` | the key under `plugins:`, and the first part of its endpoints (`/<name>/…`, or `Plugin.prefixes`: `/panel/…`) |
| for people | `Plugin.title`, `Plugin.about` | the log, `--check` and the setup window |
| reaches outside this PC | `Plugin.outbound` | off by default; the first setup puts it under "Links to the outside" |
| on or off | `plugins: {<name>: {enabled: true}}` | `Plugin.default` when the file does not say; `Plugin.switch` for one that keeps its own key inside (then also in `bridge/config.py`: `SWITCHES`) |
| its settings | `plugins: {<name>: {<key>: ...}}` | inside they are the section `<name>` (`cfg["<name>"]`), unless `bridge/config.py` says otherwise (`SECTIONS`, `SPECIAL`); a line for each in `bridge/settings.py` (a test checks it) |
| needs | `Plugin.requires` | made after those; off (with a line in the log) when one of them is off |
| panel | `Plugin.blocks`, `Plugin.block_options`, `Plugin.dash_paths` | blocks of the core's panel that come with it (on no screen while it is off: `layout.blocks_off`), what a screen can set on them (`{block: {option: (default, …)}}`, also in the panel's edit mode), and `GET /dash/<path>` it answers, here and on the home-network panel |
| its values | `Plugin.variables` | name → what it is, for what it publishes: Companion's variable list and `--list-variables` (`plugins.variables(cfg)`; the engine gets them in `build_engine`) |
| setup window pages | `Plugin.pages`, `Plugin.page_files`, `page_api()` | pages of its own (`/<page>`, `dash/<page>.html`, and the files they load), a button next to *Keybinds*, a line in the tray menu and `--page <page>`; their API `/api/<name>/…` is its own code (`page_api`); while it is off none of it is there |
| game files | `game_data(game)` | its part of `python -m bridge.scdata`: it gets the game database and texts (`GameData`) and writes its own files to `game.out_dir` |
| tests | `tests/test_<name>*.py`, `tests/test_plugins.py` | `tests/pluginhost.py` makes plugins and the endpoints as the bridge does |
| for users | `bridge/plugins/<name>/README.md` | what it does, its switch, what it needs, how to use it, its endpoints and files, and what happens when it is off; the main README links it (a test checks both) |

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
| `plugin(name)`, `emit(hook, …)` | another plugin that is on (for one it `requires`); a hook on every plugin (Game.log tells the recap) |
| `dash_routes()`, `dash_off()` | the plugins' `/dash/` paths, and the paths of plugins that are off |
| `identity()`, `tell_identity(handle, source)` | who you are (`{'handle', 'source'}`), only in memory: never write it to a file or the log; `gamelog` tells it from the login line |

What the bridge calls (all optional):

| Hook | When |
| --- | --- |
| `start()` / `stop()` | the bridge runs / stops (before its endpoints close) |
| `values(values, once)` / `panel(values, once)` | every value for everyone / for the panel only (the core's panel has them already) |
| `frame(frame, now)` | every telemetry frame as it came, after the engine read it, without your handle (`bridge/privacy.py`) |
| `tick(now)` | about ten times a second |
| `notification(when, title, now)` / `respawned(now, location)` | sent by `gamelog` with `emit` |
| `mission_note(when, kind, text, mission, now)` | sent by `gamelog` with `emit`: a contract accepted or ended, a blueprint received, a new `Game.log` |
| `status()` | merged into `GET /status` (the tray and the setup window read it) |
| `get(path, request)` / `post(path, request)` | `GET` / `POST /<prefix>/…` on the local endpoints (127.0.0.1) |
| `dash_get(name, query)` | `GET /dash/<name>` for its `dash_paths` |
| `check(cfg, report)` | `python -m bridge --check`: its own section; also when the bridge is not running |
| `game_data(game)` | `python -m bridge.scdata` after it read the game files (`GameData`: `dc`, `labels`, `read`, `out_dir`, `build`); only for a plugin that is on |
| `page_api(setup)` | the setup window, once per window: an object with `get(path, query)` and `post(path, body)` for `/api/<name>/…` (ValueError: 400, LookupError: 404) |
| `add_arguments(parser)` / `command(args, cfg)` | its own command-line tools (`--companion-all` …) |

Rules a plugin keeps:
- the core never imports a plugin (only the base, `bridge.plugins`; the setup window manages the
  pairing store of `remote` also while the bridge is stopped, and `simulate.py` tests the Companion
  pages); a plugin uses the bridge through the host, another plugin through `host.plugin()` for one it
  `requires`, or `host.emit()`;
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

Each step: tests for on and off, the bridge run with a recording both ways (and with only the core),
and the screenshots of the panel unchanged.

## Open questions

- Plugins of your own from a folder outside git (`plugins/`), loaded the same way? Then they need a
  version check against the base.
- Setup window sections that come with a plugin (now: a fixed section per part, plus *Plugins*).
