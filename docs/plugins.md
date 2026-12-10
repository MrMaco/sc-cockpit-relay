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
| name | `Plugin.name` | the key under `plugins:` in `config.yaml`, and the first part of its endpoints (`/<name>/…`) |
| for people | `Plugin.title`, `Plugin.about` | the log, `--check` and the setup window |
| on or off | `plugins: {<name>: true}` in `config.yaml` | `Plugin.default` when the file does not say; the setup window switches it and restarts the bridge |
| settings | its own section in `config.yaml` | e.g. `companion:` (host, port, rates); stays where it was |
| tests | `tests/test_<name>*.py` | plus `tests/test_plugins.py` for the base and on/off |

What a plugin gets from the bridge (`bridge.plugins.Host`), and nothing else:

| Host | What for |
| --- | --- |
| `cfg`, `dry_run`, `replay`, `demo` | the settings and how the bridge runs |
| `engine`, `lock` | reading what the bridge knows (under the lock) |
| `publish(values, once)` | a value for the panel and every other plugin (as a scan answer is) |
| `set_input(name, value)` | an input from outside (a fader, the work mode); returns what it became |

What the bridge calls (all optional):

| Hook | When |
| --- | --- |
| `start()` / `stop()` | the bridge runs / stops (before its endpoints close) |
| `values(values, once)` | every value the bridge publishes for everyone; `once` for events |
| `status()` | merged into `GET /status` (the tray and the setup window read it) |
| `get(path, request)` | `GET /<name>/…` on the local endpoints (127.0.0.1) |
| `check(cfg, report)` | `python -m bridge --check`: its own section; also when the bridge is not running |
| `add_arguments(parser)` / `command(args, cfg)` | its own command-line tools (`--companion-all` …) |

Rules a plugin keeps:
- the core never imports a plugin; a plugin only uses the bridge through the host (and modules of the
  core that are plain libraries, such as `bridge.dash.DashHub` or `bridge.engine`);
- an error in a plugin is logged and does not stop the bridge, the telemetry or the other plugins;
- heavy imports happen in `start()` or the hooks, not when the package loads (the setup window lists
  the plugins by loading them);
- what the plugin writes goes to its own files (`cache/<name>…`, `logs/<name>…`), not into another
  part's.

## The plugins

| Plugin | What it is | Today in | What it needs from the bridge | Stays in the core |
| --- | --- | --- | --- | --- |
| `companion` | Bitfocus Companion: values to Companion (custom variables), its module (`/companion/stream`), faders and the work mode back, the import files and Razer pages | *Done:* `bridge/plugins/companion/` (`client.py`, `module.py`, `variables.py`, `pages.py`) | values, status, `get`, `check`, commands, `set_input` | `engine.COMPANION_VARIABLES` (the inputs the engine understands; the panel sets some too), the `/key/<action>` endpoints Companion presses |
| `remote` | the panel on other screens in the home network: port 8768, pairing, tablets, TVs, starters | `bridge/remote.py`, `bridge/starters.py`, `dash/pair.*`, setup window *Other screens* | its own server; the dashboard's hub, the layout, the actions, the screen store | `remote.enabled` becomes `plugins.remote` (the old key still read) |
| `blackbox` | the black box (last minute of telemetry), the death recap, collisions | `bridge/blackbox.py`, `bridge/recap.py`, `bridge/collision.py`, `POST /blackbox`, setup window *Black box* | every raw frame (a new `frame()` hook), Game.log notifications and respawns, values for the panel only (`bridge_recap`, `bridge_collision`) | hit detection (`engine.hits`, it feeds `sc_hit`); the recap card in the panel (shown when values come) |
| `panelwin` | the panel windows on the PC: one per monitor, KWin rules, shown with the game, the tray's show/hide | `bridge/panel.py`, `bridge/displays.py`, `POST /panel/*`, setup window *Panel*, the tray | a regular tick (a new `tick()` hook) | giving the game the focus back before a key (`bridge/focus.py`: keys from Companion need it too) |
| `scan` | scan signatures: the panel's scan block and its lookup | `bridge/signatures.py`, `GET /dash/scan`, `dash/mod-scan.*`, the signature part of `scdata` | `get` on a dashboard path, `publish` for the answer; a panel module that only exists while the plugin is on | `scdata` keeps writing `signatures.json` (it reads the game database anyway) |

## What the base still needs for the next plugins

- a `frame(frame, now)` hook for raw telemetry frames (`blackbox`), and a `tick(now)` hook (`panelwin`,
  the respawn check of `blackbox`);
- `publish` for the panel only (`bridge_*` values), next to `publish` for everyone;
- routes under `/dash/` and on the home-network server (`scan`), and panel modules that come with a
  plugin: the layout lists which blocks exist, so a screen with `scan` shows nothing in its place
  while the plugin is off;
- setup window sections that come with a plugin (now: a fixed section per part).

## Steps

1. **Base and Companion.** *Done:* `bridge/plugins/` (Plugin, Host, loading, on/off, errors kept
   inside), `plugins:` in `config.yaml`, the bridge publishes through one path to the panel and the
   plugins, `/status` and `--check` gather the plugins, the local endpoints pass `/<name>/…` on, the
   command-line tools come from the plugins. Companion moved into its plugin; with it off the bridge
   runs without any connection to Companion.
2. **Switching in the setup window.** *Done:* a *Plugins* section lists every plugin with a key to
   switch it on or off; the bridge restarts to apply it.
3. **`scan`**: the first plugin with a panel block (the module side of the base).
4. **`blackbox`**: frames, ticks and panel-only values.
5. **`remote`**: its own server; `remote.enabled` read as `plugins.remote`.
6. **`panelwin`**: ticks, the tray and the setup window's panel section.

Each step: tests for on and off, the bridge run with a recording (`--replay`) both ways, and the
screenshots of the panel unchanged while the plugin is on.

## Open questions

- Plugins of your own from a folder outside git (`plugins/`), loaded the same way? Then they need a
  version check against the base.
- Is the dashboard a plugin too? It has `dash.enabled` already, but the remote panel, the scan block
  and the screens depend on it.
