"""Plugins: parts of the bridge you switch on or off (docs/plugins.md).

A plugin is a package bridge/plugins/<name>/ whose __init__.py has PLUGIN, a subclass of Plugin. It is
on or off with plugins: in config.yaml (the setup window switches it); a plugin that is off is not
created at all. The bridge (bridge/main.py) makes the plugins that are on and calls their hooks; a
plugin uses the bridge only through its Host. An error in a plugin is logged and goes no further.

    plugins:
      companion: true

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

    def __init__(self, host: Host) -> None:
        self.host = host

    # ---- while the bridge runs
    def start(self) -> None:
        """The bridge runs (before the telemetry comes)."""

    def stop(self) -> None:
        """The bridge stops (before its endpoints close)."""

    def values(self, values: dict, once: bool) -> None:
        """Every value the bridge publishes for everyone; once: an event, also when nothing changed."""

    def status(self) -> dict:
        """Merged into GET /status."""
        return {}

    def get(self, path: str, request) -> bool:
        """GET /<name>/... on the local endpoints; request is the handler (request.reply(code, body)).
        False: not mine (the bridge answers 404)."""
        return False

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


def is_on(cfg: dict, name: str, default: bool = True) -> bool:
    value = (cfg.get("plugins") or {}).get(name, default)
    return value is True or str(value).strip().lower() in ("true", "on", "yes", "1")


def create(host: Host, classes: dict[str, type[Plugin]] | None = None) -> list[Plugin]:
    """The plugins that are on, made; one that fails to start is left out with an error in the log."""
    out = []
    for name, cls in (known() if classes is None else classes).items():
        if not is_on(host.cfg, name, cls.default):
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
