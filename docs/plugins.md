# Plan: optional parts as plugins

Goal: the core of the bridge does one job: read the game's telemetry, turn it into values, show them
on its own panel and press keys (keyboard, virtual joystick, game actions) through the local
endpoints. Everything else is a **plugin** you switch on or off. A plugin that is off runs none of its
code: no threads, no ports, no files written; the log only says it is off. The rest of the bridge
works the same with or without it.

A plugin stays in this project (`bridge/plugins/<name>/`); it is not installed separately. The base is
made so that a plugin from somewhere else could load the same way later (see *Open questions*).

## What a plugin is

| Part | Where | Note |
| --- | --- | --- |
| code | `bridge/plugins/<name>/` | a package; `__init__.py` has `PLUGIN`, a subclass of `bridge.plugins.Plugin` |
| name | `Plugin.name` | the key under `plugins:` in `config.yaml`, and the first part of its endpoints (`/<name>/…`, or `Plugin.prefixes`: `/panel/…`) |
| for people | `Plugin.title`, `Plugin.about` | the log, `--check` and the setup window |
| on or off | `plugins: {<name>: true}` in `config.yaml` | `Plugin.default` when the file does not say; a plugin can keep the switch it had (`Plugin.switch`: `remote.enabled`); the setup window switches it and restarts the bridge |
| panel | `Plugin.blocks`, `Plugin.dash_paths` | the panel blocks that come with it (on no screen while it is off: `layout.blocks_off`), and `GET /dash/<path>` it answers, here and on the home-network panel |
| settings | its own section in `config.yaml` | e.g. `companion:` (host, port, rates); stays where it was |
| tests | `tests/test_<name>*.py` | plus `tests/test_plugins.py` for the base and on/off |

What a plugin gets from the bridge (`bridge.plugins.Host`), and nothing else:

| Host | What for |
| --- | --- |
| `cfg`, `dry_run`, `replay`, `demo`, `endpoints`, `config_file` | the settings and how the bridge runs |
| `engine`, `lock` | reading what the bridge knows (under the lock) |
| `publish(values, once)` | a value for the panel and every other plugin (as a scan answer is) |
| `to_panel(values, once)` | a value for the panel only (`bridge_recap`, `bridge_collision`) |
| `set_input(name, value)` | an input from outside (a fader, the work mode); returns what it became |
| `hub`, `layout`, `runner`, `models`, `screens`, `dash_routes` | the dashboard's values, layout, actions, ship models, arranged screens and the plugins' `/dash/` paths (for the home-network panel) |

What the bridge calls (all optional):

| Hook | When |
| --- | --- |
| `start()` / `stop()` | the bridge runs / stops (before its endpoints close) |
| `values(values, once)` | every value the bridge publishes for everyone; `once` for events |
| `frame(frame, now)` | every telemetry frame as it came, after the engine read it |
| `tick(now)` | about ten times a second |
| `notification(when, title, now)` / `respawned(now, location)` | a HUD notification in Game.log / a new loadout after going down |
| `status()` | merged into `GET /status` (the tray and the setup window read it) |
| `get(path, request)` / `post(path, request)` | `GET` / `POST /<prefix>/…` on the local endpoints (127.0.0.1) |
| `dash_get(name, query)` | `GET /dash/<name>` for its `dash_paths` |
| `check(cfg, report)` | `python -m bridge --check`: its own section; also when the bridge is not running |
| `add_arguments(parser)` / `command(args, cfg)` | its own command-line tools (`--companion-all` …) |

Rules a plugin keeps:
- the core never imports a plugin (only the base, `bridge.plugins`; the setup window manages the pairing
  store of `remote` also while the bridge is stopped, and `simulate.py` tests the Companion pages); a
  plugin only uses the bridge through the host (and modules of the core that are plain libraries, such as
  `bridge.dash.DashHub`, `bridge.engine` or `bridge.signatures`);
- an error in a plugin is logged and does not stop the bridge, the telemetry or the other plugins;
- heavy imports happen in `start()` or the hooks, not when the package loads (the setup window lists
  the plugins by loading them);
- what the plugin writes goes to its own files (`cache/<name>…`, `logs/<name>…`), not into another
  part's.

## The plugins

| Plugin | What it is | Today in | What it needs from the bridge | Stays in the core |
| --- | --- | --- | --- | --- |
| `companion` | Bitfocus Companion: values to Companion (custom variables), its module (`/companion/stream`), faders and the work mode back, the import files and Razer pages | `bridge/plugins/companion/` (`client.py`, `module.py`, `variables.py`, `pages.py`) | values, status, `get`, `check`, commands, `set_input` | `engine.COMPANION_VARIABLES` (the inputs the engine understands; the panel sets some too), the `/key/<action>` endpoints Companion presses |
| `scan` | scan signatures: the panel's scan block and its lookup | `bridge/plugins/scan/`, the block `dash/mod-scan.*` | `dash_get` (`/dash/scan`), `publish` for the answer, the block `scan` | `bridge/signatures.py` and `scdata` writing `signatures.json` (it reads the game database anyway) |
| `blackbox` | the black box (last minute of telemetry), the death recap, collisions | `bridge/plugins/blackbox/` (`blackbox.py`, `recap.py`, `collision.py`), `POST /blackbox`, setup window *Black box* | `frame`, `notification`, `respawned`, `to_panel` (`bridge_recap`, `bridge_collision`), `post`, `stop` (flush) | hit detection (`engine.hits`, it feeds `sc_hit`); the recap card in the panel (it shows what comes); reading Game.log |
| `remote` | the panel on other screens in the home network: port 8768, pairing, tablets, TVs, starters | `bridge/plugins/remote/` (`server.py`, `starters.py`), `dash/pair.*`, setup window *Other screens* | its own server: `hub`, `layout`, `runner`, `models`, `screens`, `dash_routes`; `status` (listening, devices that ask) | its switch stays `remote.enabled`; the setup window manages the pairing store directly |
| `panelwin` | the panel windows on the PC: shown with the game, `POST /panel/toggle` (also `show`, `hide`) | `bridge/plugins/panelwin/` | `tick` (the game starts or stops), `post` | the tool `python -m bridge.panel` (`bridge/panel.py`, `bridge/displays.py`): the tray and the setup window run it directly, also while the bridge or the plugin is off; giving the game the focus back before a key (`bridge/focus.py`) |

## What the base could still get

- setup window sections that come with a plugin (now the setup window has a fixed section per part, and
  the *Plugins* section to switch them);
- a plugin of its own panel module files (`dash/mod-scan.*` stay in `dash/`, the panel loads them always;
  the layout hides the block while the plugin is off).

## Steps

1. **Base and Companion.** *Done:* `bridge/plugins/` (Plugin, Host, loading, on/off, errors kept
   inside), `plugins:` in `config.yaml`, the bridge publishes through one path to the panel and the
   plugins, `/status` and `--check` gather the plugins, the local endpoints pass `/<name>/…` on, the
   command-line tools come from the plugins. Companion moved into its plugin; with it off the bridge
   runs without any connection to Companion.
2. **Switching in the setup window.** *Done:* a *Plugins* section lists every plugin with a key to
   switch it on or off; the bridge restarts to apply it.
3. **`scan`**. *Done:* the first plugin with a panel block: `blocks`, `dash_paths`, `layout.blocks_off`;
   while arranging a screen, a block of a plugin that is off keeps its place, marked as away, and cannot
   be added.
4. **`blackbox`**. *Done:* the hooks `frame`, `notification`, `respawned`, `post`, and `to_panel`.
5. **`remote`**. *Done:* its own server, with the dashboard's parts from the host; it keeps the switch
   `remote.enabled` (`Plugin.switch`), so nothing changes for a `config.yaml` that has it.
6. **`panelwin`**. *Done:* `tick` and `POST /panel/…` (`Plugin.prefixes`); the tool stays where the
   tray and the setup window find it.

Each step: tests for on and off, the bridge run with a recording (`--replay`) both ways, and the
screenshots of the panel unchanged while the plugin is on.

## Open questions

- Plugins of your own from a folder outside git (`plugins/`), loaded the same way? Then they need a
  version check against the base.
- Is the dashboard a plugin too? It has `dash.enabled` already, but the remote panel, the scan block
  and the screens depend on it.
