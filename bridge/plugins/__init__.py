"""Plugins: parts of the bridge you switch on or off (docs/plugins.md).

The core of the bridge reads the telemetry, presses keys (keyboard, virtual joystick, game actions, the
local endpoints /key/<action>) and serves the panel on this PC (bridge/dash.py); everything else is a
plugin. A plugin can add to the panel: a block (Plugin.blocks) and an answer at /dash/<name>
(Plugin.dash_paths). A plugin is a package
bridge/plugins/<kind folder>/<name>/ whose __init__.py has PLUGIN, a subclass of Plugin; the folder says its
kind (KINDS: sources read something outside the relay, processors work things out, links send things out,
tools stand on their own). It is on or off with plugins:
in config.yaml (the setup window switches it); a plugin that is off is not created at all, and neither
is one that needs another (Plugin.requires) that is off. The bridge (bridge/main.py) makes the plugins
and calls their hooks; a plugin uses the bridge only through its Host, and another plugin through
host.plugin(name), and the data of another plugin through the data kinds it offers and wants (catalogue.py:
Plugin.offers, Plugin.wants, self.offer(), on_data()). An error in a plugin is logged and goes no further.

    plugins:
      companion: true
      scan: true

A plugin may keep the switch it had before it was one (Plugin.switch): the panel in the home network
is still remote.enabled.

Plugins of your own go in private/plugins/, laid out as this folder (links/<name>/ and so on). It is not in
git; the bridge finds them when the folder is there and runs the same without it. Such a plugin brings its
settings along (Plugin.own_settings), because the core knows nothing of it.

Loading a package must stay light (the setup window and --check list every plugin): heavy imports
belong in __init__ of the plugin object, start() or the hooks.
"""
from __future__ import annotations

import importlib
import logging
import os
import pkgutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

log = logging.getLogger("bridge.plugins")


def _private() -> Path | None:
    """private/plugins/ in the project folder, when it is there. SCCR_PRIVATE: another folder, or 0 for none."""
    other = os.environ.get("SCCR_PRIVATE", "").strip()
    if other == "0":
        return None
    folder = Path(other) if other else Path(__file__).resolve().parents[2] / "private" / "plugins"
    return folder if folder.is_dir() else None


PRIVATE = _private()
if PRIVATE:
    __path__.append(str(PRIVATE))                # a module next to the kind folders there (private/plugins/x.py)


def private_folder(kind_folder: str) -> list[str]:
    """The same kind folder in private/plugins/: each kind folder here looks there too."""
    return [str(PRIVATE / kind_folder)] if PRIVATE and (PRIVATE / kind_folder).is_dir() else []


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
    runner: Any = None                           # the actions of bindings/razer.yaml, and pressing them
    can_game: Callable[[], Any] = lambda: None   # can the game run an action itself (5.0)? None: not known
    clock: Callable[[], float] = time.time       # the bridge's time (a replay's own)
    source: Callable[[], Any] = lambda: None     # where the frames come from (the demo's loop time)
    plugin: Callable[[str], Any] = lambda name: None    # another plugin that is on, or None (set by create)
    emit: Callable[..., None] = lambda hook, *args: None  # call a hook on every plugin that has it
    dashboard: Any = None                        # the panel (bridge/dash.py: Dashboard): hub, layout(), screens
    dash_routes: Callable[[], dict] = dict       # GET /dash/<name> the plugins answer: name -> fn(query)
    dash_off: Callable[[], set] = set            # GET /dash/<name> of plugins that are off
    endpoints: bool = True                       # the local endpoints run (not --no-api)
    config_file: str | None = None               # --config
    identity: Callable[[], dict] = dict          # {'handle', 'source'} or {}: who you are, only in memory (bridge/privacy.py)
    offer: Callable[[str, str, Any], None] = lambda source, kind, records: None   # catalogue.Bus.offer
    ask: Callable[[str], list] = lambda kind: []                                   # catalogue.Bus.ask
    tell_identity: Callable[[str, str], None] = lambda handle, source: None   # a source says who you are


@dataclass
class GameData:
    """What python -m bridge.scdata gives a plugin's game_data(): one channel's game files, read already."""
    dc: Any                                      # the game database Data/Game2.dcb (bridge/datacore.py: DataCore)
    labels: dict                                 # global.ini: key (lower case) -> English text
    read: Callable[[str], Any]                   # read("Objects/…"): a file under Data/ in Data.p4k, or None
    out_dir: Path                                # cache/sc (cache/sc-PTU …): where its files go, not in git
    build: str = ""                              # the game's version, e.g. 4.10.2
    entry: Callable[[str], Any] = lambda path: None   # entry("Objects/…"): where that file is in Data.p4k (scdata.Entry)
    p4k_size: int = 0                            # Data.p4k's size, to see later that it changed
    db: Any = None                               # the run's reader of dc for every part (bridge/gamedb.py: GameDB):
    #                                              what more than one part reads is read once; None: make your own


@dataclass
class Report:
    """For check(): one line each, as python -m bridge --check prints them."""
    ok: Callable[[str], None]
    warn: Callable[[str], None]
    bad: Callable[[str], None]


class Plugin:
    name = ""            # the key under plugins: in config.yaml, and its endpoints: /<name>/...
    kind = ""            # source, processor, link or tool: set from its folder (KINDS)
    title = ""           # for people: the log, --check, the setup window
    about = ""           # one sentence for the setup window
    default = True       # on when config.yaml does not say
    outbound = False     # reaches outside this PC (another device, a service): off until you switch it on
    switch: tuple[str, str] | None = None     # another key that switches it (default: plugins.<name>)
    requires: tuple[str, ...] = ()            # other plugins it needs (made first; off when one is off)
    blocks: tuple[str, ...] = ()              # panel blocks that come with it (hidden while it is off)
    block_options: dict[str, dict[str, tuple[str, ...]]] = {}   # what a screen can set on them:
    #                                           {block: {option: (default, other values …)}} (dashboard.yaml, the edit mode)
    dash_paths: tuple[str, ...] = ()          # GET /dash/<path> it answers (also on the home-network panel)
    prefixes: tuple[str, ...] = ()            # its endpoints /<prefix>/... (default: its name)
    variables: dict[str, str] = {}            # the values it publishes: name -> what it is (Companion, --list-variables)
    offers: dict[str, int] = {}               # the data kinds it hands on (catalogue.py): kind -> version
    wants: dict[str, int] = {}                # the data kinds it takes (on_data): kind -> version
    imports: dict[str, str] = {}              # files you import through a page (a source): kind -> what file,
    #                                           e.g. {"fleet.ship": "shiplist.json from HangarXPLOR"} (read_file)
    fetches: dict[str, str] = {}              # what it gets from outside when you press a button on a page (a
    #                                           source): kind -> from where (fetch; outbound, off until you switch it on)
    provides: dict[str, str] = {}             # what it keeps that another plugin's page may read (provide):
    #                                           kind -> what, e.g. {"stock.lot": "what you hold, as you filled it in"}
    pages: dict[str, str] = {}                # pages of its own in the setup window: name -> title (/<name>,
    #                                           dash/<name>.html; also the tray menu and --page)
    page_files: tuple[str, ...] = ()          # the other files of dash/ those pages load (js, css)
    # ---- for a plugin the core does not know (private/plugins/): what config.py, settings.py and the setup
    #      window have for the ones that come with the project
    own_settings: dict[str, Any] = {}         # its settings under plugins.<name>: key -> default
    settings_help: dict[str, str] = {}        # key -> the line that explains it
    settings_labels: dict[str, str] = {}      # key -> what the window calls it (default: the key in words)
    secrets: tuple[str, ...] = ()             # keys the window never shows again (an address that is a secret)
    note: str = ""                            # a few sentences on its card in the setup window
    try_label: str = ""                       # a button on its card (try_it)

    def __init__(self, host: Host) -> None:
        self.host = host

    # ---- while the bridge runs
    def start(self) -> None:
        """The bridge runs (before the telemetry comes)."""

    def stop(self) -> None:
        """The bridge stops (before its endpoints close)."""

    def values(self, values: dict, once: bool) -> None:
        """Every value the bridge publishes for everyone; once: an event, also when nothing changed."""

    def panel(self, values: dict, once: bool) -> None:
        """Values for the panel only (bridge_recap, the gear, sc_connected at a link change …); the core's
        panel has them already."""

    def frame(self, frame: dict, now: float) -> None:
        """Every telemetry frame as it came, after the engine read it (under the bridge's lock)."""

    def tick(self, now: float) -> None:
        """About ten times a second (now: time.monotonic())."""

    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        """Records of a data kind it wants (Plugin.wants), from the plugin source, with only the fields the
        catalogue lists; [] when the source has none any more and no other source has any."""

    def offer(self, kind: str, records) -> None:
        """Hand records of a kind it offers (Plugin.offers) to the plugins that want it."""
        self.host.offer(self.name, kind, records)

    def ask(self, kind: str) -> list[dict]:
        """The records of a kind that count now (the first source in data_order that has any)."""
        return self.host.ask(kind)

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

    @classmethod
    def game_data(cls, game: GameData) -> list[str]:
        """python -m bridge.scdata, after it read the game files: write its own files to game.out_dir; a line
        per file for the summary. Only for a plugin that is on."""
        return []

    @classmethod
    def read_file(cls, kind: str, name: str, text: str) -> list[dict] | None:
        """A file you import on a page (Plugin.imports): its records of that kind, or None when it is not a
        file this plugin reads. Records of the catalogue's fields only; it keeps nothing of the file."""
        return None

    @classmethod
    def fetch(cls, kind: str) -> list[dict] | None:
        """You pressed the button on a page (Plugin.fetches): its records of that kind, fetched now; None when
        it does not fetch that kind. ValueError: why it could not (shown on the page)."""
        return None

    @classmethod
    def provide(cls, kind: str, setup, channel: str | None = None) -> list[dict] | None:
        """Another plugin's page asks what this one keeps (Plugin.provides), for a channel (None: the one the
        setup window follows); None when it has nothing of that kind (no file yet)."""
        return None

    @classmethod
    def setting_choices(cls, key: str) -> list[dict] | None:
        """The items of a list setting you pick from: [{id, label, example}]; None: a plain setting."""
        return None

    @classmethod
    def check_setting(cls, key: str, text: str) -> None:
        """Raises ValueError (with what it should be) for a value it cannot use."""

    @classmethod
    def try_it(cls, cfg: dict) -> str:
        """Its button in the setup window (try_label), also while it is off or the bridge is stopped: what
        happened, in a line. ValueError or OSError: what went wrong."""
        raise ValueError("there is nothing to try")

    @classmethod
    def page_api(cls, setup) -> Any:
        """The setup window's side of its pages, made once per window (also while the bridge is stopped): an
        object with get(path, query) and post(path, body) for /api/<name>/... (path: what comes after it).
        They answer a dict; ValueError: a 400 with its text; LookupError: a 404. None: it has no pages."""
        return None


KINDS = {"sources": "source", "processors": "processor", "links": "link", "tools": "tool"}
"""The folders of bridge/plugins/ and the kind of plugin each holds (a new kind is a new folder here)."""


def known() -> dict[str, type[Plugin]]:
    """Every plugin in bridge/plugins/<kind folder>/, by name, with its kind set from the folder; one that
    cannot load is left out with a warning, and so is a second plugin of a name already found."""
    found: dict[str, type[Plugin]] = {}
    for folder, kind in KINDS.items():
        try:
            pkg = importlib.import_module(f"{__name__}.{folder}")
        except Exception as err:
            log.warning("Plugin folder %s cannot be loaded: %s", folder, err)
            continue
        for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda m: m.name):
            if not info.ispkg:
                continue
            try:
                mod = importlib.import_module(f"{pkg.__name__}.{info.name}")
            except Exception as err:  # a plugin must not keep the bridge from starting
                log.warning("Plugin %s cannot be loaded: %s", info.name, err)
                continue
            cls = getattr(mod, "PLUGIN", None)
            if not (isinstance(cls, type) and issubclass(cls, Plugin) and cls.name == info.name):
                log.warning("Plugin %s has no PLUGIN named %r", info.name, info.name)
            elif cls.name in found:
                log.warning("Plugin %s is in %s and in %s; the second is left out", info.name,
                            found[cls.name].kind, kind)
            else:
                cls.kind = kind
                found[cls.name] = cls
    return found


def own() -> dict[str, type[Plugin]]:
    """The plugins of private/plugins/ (none without that folder, and then nothing is loaded)."""
    if not PRIVATE:
        return {}
    names = {p.name for f in KINDS for d in private_folder(f) for p in Path(d).iterdir() if p.is_dir()}
    return {n: c for n, c in known().items() if n in names}


def prefixes_of(cls) -> tuple[str, ...]:
    """The first part of a plugin's endpoints: /companion/..., /blackbox, /panel/..."""
    return tuple(cls.prefixes) or (cls.name,)


def variables(cfg: dict | None = None) -> dict[str, str]:
    """The values the plugins publish (Plugin.variables), of the ones that are on (all without cfg)."""
    out: dict[str, str] = {}
    for cls in known().values():
        if cfg is None or on(cfg, cls):
            out.update(cls.variables)
    return out


def pages(cfg: dict | None = None) -> dict[str, tuple[type[Plugin], str]]:
    """The setup window's pages of the plugins (that are on, with cfg): page -> (plugin, title)."""
    return {page: (cls, title) for cls in known().values() if cfg is None or on(cfg, cls)
            for page, title in cls.pages.items()}


def importers(kind: str, cfg: dict | None = None) -> list[type[Plugin]]:
    """The plugins (that are on, with cfg) that read a file of this data kind (Plugin.imports), in plugin order."""
    return [cls for _, cls in sorted(known().items()) if kind in cls.imports and (cfg is None or on(cfg, cls))]


def import_file(kind: str, name: str, text: str, cfg: dict | None = None) -> tuple[str, list[dict]]:
    """A file you import: (the plugin that read it, its records with only the catalogue's fields). ValueError
    when no plugin that is on reads it."""
    from .catalogue import KINDS as DATA, clean

    readers = importers(kind, cfg)
    if not readers:
        raise ValueError("No plugin that reads such a file is on: switch one on under Plugins.")
    for cls in readers:
        try:
            records = cls.read_file(kind, name, text)
        except Exception as err:  # noqa: BLE001  (one plugin's parser must not stop the others)
            log.warning("Plugin %s could not read %s: %s", cls.name, name, err)
            continue
        if records is not None:
            return cls.name, clean(DATA[kind], records)
    raise ValueError(f"None of {', '.join(c.title for c in readers)} reads this file.")


def fetchers(kind: str, cfg: dict | None = None) -> list[type[Plugin]]:
    """The plugins (that are on, with cfg) that fetch this data kind on a button press (Plugin.fetches)."""
    return [cls for _, cls in sorted(known().items()) if kind in cls.fetches and (cfg is None or on(cfg, cls))]


def fetch_data(kind: str, cfg: dict | None = None) -> tuple[str, list[dict]]:
    """A button pressed on a page: (the plugin that fetched, its records with only the catalogue's fields).
    ValueError when no plugin that is on fetches it, or with the last one's reason when none got it."""
    from .catalogue import KINDS as DATA, clean

    found = fetchers(kind, cfg)
    if not found:
        raise ValueError("No plugin that gets this is on: switch one on under Plugins.")
    why = ""
    for cls in found:
        try:
            records = cls.fetch(kind)
        except ValueError as err:
            why = str(err)
            continue
        except Exception as err:  # noqa: BLE001  (one plugin must not stop the others)
            log.warning("Plugin %s could not fetch %s: %s", cls.name, kind, err)
            why = f"{cls.title} failed; see the log."
            continue
        if records:
            return cls.name, clean(DATA[kind], records)
    raise ValueError(why or "Nothing came.")


def provided(kind: str, setup, channel: str | None = None) -> tuple[str, list[dict]] | None:
    """What a plugin that is on keeps of this data kind, for another plugin's page: (that plugin, its records
    with only the catalogue's fields), or None when none that is on has it."""
    from .catalogue import KINDS as DATA, clean

    cfg = setup.cfg()
    for cls in (c for _, c in sorted(known().items()) if kind in c.provides and on(cfg, c)):
        try:
            records = cls.provide(kind, setup, channel)
        except Exception as err:  # noqa: BLE001  (one plugin must not stop the page)
            log.warning("Plugin %s could not give %s: %s", cls.name, kind, err)
            continue
        if records is not None:
            return cls.name, clean(DATA[kind], records)
    return None


def provided_all(kind: str, setup, channel: str | None = None) -> list[tuple[str, list[dict]]]:
    """What every plugin that is on keeps of this data kind, for another plugin's page: [(that plugin, its
    records with only the catalogue's fields)] in the order of the plugins, without the ones that have nothing
    (provided: the first one only)."""
    from .catalogue import KINDS as DATA, clean

    cfg = setup.cfg()
    out = []
    for cls in (c for _, c in sorted(known().items()) if kind in c.provides and on(cfg, c)):
        try:
            records = cls.provide(kind, setup, channel)
        except Exception as err:  # noqa: BLE001  (one plugin must not stop the page)
            log.warning("Plugin %s could not give %s: %s", cls.name, kind, err)
            continue
        if records is not None:
            out.append((cls.name, clean(DATA[kind], records)))
    return out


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
    """The plugins that are on, made after the ones they need; one that fails to start, or needs one that
    is off, is left out with a line in the log."""
    classes = known() if classes is None else classes
    wanted = {}
    for name, cls in classes.items():
        if on(host.cfg, cls):
            wanted[name] = cls
        else:
            log.info("Plugin %s: off", name)
    made: dict[str, Plugin] = {}
    host.plugin = made.get                     # a plugin finds the ones made before it (the ones it needs)
    left = dict(wanted)
    progress = True
    while left and progress:
        progress = False
        for name, cls in list(left.items()):
            if any(r not in made for r in cls.requires):
                continue                            # later; or never, when what it needs is off or failed
            del left[name]
            progress = True
            try:
                made[name] = cls(host)
                log.info("Plugin %s: on", name)
            except Exception:
                log.exception("Plugin %s could not be made; the bridge goes on without it", name)
    for name, cls in left.items():
        missing = [r for r in cls.requires if r not in made]
        log.warning("Plugin %s: off, it needs %s", name, ", ".join(missing))
    return list(made.values())


def needs(cfg: dict, cls: type[Plugin], classes: dict[str, type[Plugin]]) -> list[str]:
    """The plugins this one needs that are off (for the setup window)."""
    return [r for r in cls.requires if r not in classes or not on(cfg, classes[r])]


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
