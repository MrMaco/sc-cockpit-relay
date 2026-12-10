"""Plugins: parts of the bridge you switch on or off (docs/plugins.md).

A plugin is a package bridge/plugins/<name>/ whose __init__.py has PLUGIN, a subclass of Plugin. It is
on or off with plugins: in config.yaml (the setup window switches it); a plugin that is off is not
created at all. The bridge (bridge/main.py) makes the plugins that are on and calls their hooks; a
plugin uses the bridge only through its Host. An error in a plugin is logged and goes no further.

    plugins:
      companion: true
      scan: true

A plugin may keep the switch it had before it was one (Plugin.switch): the panel in the home network
is still remote.enabled.

Loading a package must stay light (the setup window and --check list every plugin): heavy imports
belong in __init__ of the plugin object, start() or the hooks.
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable

log = logging.getLogger("bridge.plugins")


@dataclass
class Host:
    """What a plugin may use of the bridge."""
    cfg: dict
    engine: Any                                  # read it under lock
    lock: Any
    publish: Callable[..., None]                 # publish(values, once=False): the panel and every other plugin
    set_input: Callable[[str, Any], Any]         # an input from outside (a fader, the work mode); what it became
    dry_run: bool = False
    replay: bool = False
    demo: bool = False
    to_panel: Callable[..., None] = lambda values, once=False: None   # the panel only (bridge_recap …)
    hub: Any = None                              # the dashboard's DashHub (None: dash.enabled is off)
    layout: Callable[[], dict] | None = None     # dashboard.yaml and screens.yaml, as the panel gets them
    runner: Any = None                           # the actions of bindings/razer.yaml, and pressing them
    models: Any = None                           # the ship models (GET /dash/model)
    screens: Any = None                          # the screens arranged in the panel (bridge/screens.py)
    dash_routes: Callable[[], dict] = dict       # GET /dash/<name> the plugins answer: name -> fn(query)
    endpoints: bool = True                       # the local endpoints run (not --no-api)
    config_file: str | None = None               # --config


@dataclass
class Report:
    """For check(): one line each, as python -m bridge --check prints them."""
    ok: Callable[[str], None]
    warn: Callable[[str], None]
    bad: Callable[[str], None]


class Plugin:
    name = ""            # the key under plugins: in config.yaml, and its endpoints: /<name>/...
    title = ""           # for people: the log, --check, the setup window
    about = ""           # one sentence for the setup window
    default = True       # on when config.yaml does not say
    switch: tuple[str, str] | None = None     # another key that switches it (default: plugins.<name>)
    blocks: tuple[str, ...] = ()              # panel blocks that come with it (hidden while it is off)
    dash_paths: tuple[str, ...] = ()          # GET /dash/<path> it answers (also on the home-network panel)
    prefixes: tuple[str, ...] = ()            # its endpoints /<prefix>/... (default: its name)

    def __init__(self, host: Host) -> None:
        self.host = host

    # ---- while the bridge runs
    def start(self) -> None:
        """The bridge runs (before the telemetry comes)."""

    def stop(self) -> None:
        """The bridge stops (before its endpoints close)."""

    def values(self, values: dict, once: bool) -> None:
        """Every value the bridge publishes for everyone; once: an event, also when nothing changed."""

    def frame(self, frame: dict, now: float) -> None:
        """Every telemetry frame as it came, after the engine read it (under the bridge's lock)."""

    def tick(self, now: float) -> None:
        """About ten times a second (now: time.monotonic())."""

    def notification(self, when: float, title: str, now: float) -> None:
        """A HUD notification in Game.log (when: its time; now: the bridge's clock)."""

    def respawned(self, now: float, location: str) -> None:
        """A new loadout in Game.log after going down."""

    def status(self) -> dict:
        """Merged into GET /status."""
        return {}

    def get(self, path: str, request) -> bool:
        """GET /<name>/... on the local endpoints; request is the handler (request.reply(code, body)).
        False: not mine (the bridge answers 404)."""
        return False

    def post(self, path: str, request) -> bool:
        """POST /<name>/... on the local endpoints (request.body: what was sent)."""
        return False

    def dash_get(self, name: str, query: str) -> tuple[int, Any]:
        """GET /dash/<name> for a name in dash_paths, here and on the home-network panel."""
        return 404, {"error": "unknown path"}

    # ---- also without a running bridge
    @classmethod
    def check(cls, cfg: dict, report: Report) -> None:
        """python -m bridge --check: this plugin's section."""

    @classmethod
    def add_arguments(cls, parser) -> None:
        """Its own command-line tools (python -m bridge --...)."""

    @classmethod
    def command(cls, args, cfg: dict) -> int | None:
        """Run a tool asked for on the command line; None: none of mine."""
        return None


def known() -> dict[str, type[Plugin]]:
    """Every plugin in bridge/plugins/, by name; one that cannot load is left out with a warning."""
    found: dict[str, type[Plugin]] = {}
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if not info.ispkg:
            continue
        try:
            mod = importlib.import_module(f"{__name__}.{info.name}")
        except Exception as err:  # a plugin must not keep the bridge from starting
            log.warning("Plugin %s cannot be loaded: %s", info.name, err)
            continue
        cls = getattr(mod, "PLUGIN", None)
        if isinstance(cls, type) and issubclass(cls, Plugin) and cls.name == info.name:
            found[cls.name] = cls
        else:
            log.warning("Plugin %s has no PLUGIN named %r", info.name, info.name)
    return found


def prefixes_of(cls) -> tuple[str, ...]:
    """The first part of a plugin's endpoints: /companion/..., /blackbox, /panel/..."""
    return tuple(cls.prefixes) or (cls.name,)


def switch_of(cls: type[Plugin]) -> tuple[str, str]:
    return tuple(cls.switch) if cls.switch else ("plugins", cls.name)


def is_on(cfg: dict, name: str, default: bool = True, switch: tuple | None = None) -> bool:
    section, key = switch or ("plugins", name)
    value = (cfg.get(section) or {}).get(key)
    if value is None:
        value = default
    return value is True or str(value).strip().lower() in ("true", "on", "yes", "1")


def on(cfg: dict, cls: type[Plugin]) -> bool:
    return is_on(cfg, cls.name, cls.default, switch_of(cls))


def overrides(plugins: Iterable[Plugin], hook: str) -> list[Plugin]:
    """The plugins that do something in a hook (for the ones called for every frame or tick)."""
    return [p for p in plugins if getattr(type(p), hook) is not getattr(Plugin, hook)]


def create(host: Host, classes: dict[str, type[Plugin]] | None = None) -> list[Plugin]:
    """The plugins that are on, made; one that fails to start is left out with an error in the log."""
    out = []
    for name, cls in (known() if classes is None else classes).items():
        if not on(host.cfg, cls):
            log.info("Plugin %s: off", name)
            continue
        try:
            out.append(cls(host))
            log.info("Plugin %s: on", name)
        except Exception:
            log.exception("Plugin %s could not be made; the bridge goes on without it", name)
    return out


_failed: dict[tuple[str, str], float] = {}
FAIL_LOG_S = 60.0


def call(plugins: Iterable[Plugin], hook: str, *args) -> list:
    """Call a hook on every plugin; an error stays inside that plugin. It is logged with its traceback
    the first time, then at most once a minute (values() runs for every frame)."""
    results = []
    for p in plugins:
        try:
            results.append(getattr(p, hook)(*args))
        except Exception:
            key = (p.name, hook)
            now = time.monotonic()
            if key not in _failed:
                log.exception("Plugin %s: %s failed", p.name, hook)
                _failed[key] = now
            elif now - _failed[key] >= FAIL_LOG_S:
                log.error("Plugin %s: %s still fails", p.name, hook)
                _failed[key] = now
    return results


def routes(plugins: Iterable[Plugin]) -> dict[str, Callable[[str], tuple[int, Any]]]:
    """GET /dash/<path> of the plugins: path -> fn(query) -> (code, body); an error answers 500."""
    out = {}
    for p in plugins:
        for path in p.dash_paths:
            def route(query: str, p=p, path=path) -> tuple[int, Any]:
                try:
                    return p.dash_get(path, query)
                except Exception:
                    log.exception("Plugin %s: GET /dash/%s failed", p.name, path)
                    return 500, {"error": f"the plugin {p.name} failed; see the bridge's log"}
            out[path] = route
    return out
