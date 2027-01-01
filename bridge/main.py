"""Start the bridge. The core: the telemetry (or --replay / --demo) read into values, pressing keys
(keyboard, virtual joystick, game actions, the local endpoints /key/<action>) and the panel on this PC
(bridge/dash.py, /dash/). Everything else is a plugin (bridge/plugins/, docs/plugins.md): Companion,
Game.log, the black box, the ship models …

Examples (in the project folder, venv active):
    python -m bridge --check                       # check everything, start nothing
    python -m bridge --demo --dry-run              # fake data, only log
    python -m bridge --replay capture.jsonl --dry-run --speed 0
    python -m bridge                               # normal (also how the systemd service runs it)
"""
from __future__ import annotations

import argparse
import gzip
import json
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import __version__, config, gamefiles, plugins
from .engine import BRIDGE_VARIABLES, COMPANION_VARIABLES, ENGINE_VARIABLES, Engine
from .mapper import FieldMap
from .ships import Ships, load_vehicle_names

log = logging.getLogger("bridge")

# Variables whose every change goes to the log with --replay.
WATCH = ("sc_connected", "sc_seated", "sc_on_foot", "sc_ship", "sc_master_mode", "sc_page", "sc_qt_phase",
         "sc_hit", "sc_missile_warn", "sc_gear", "sc_lights", "sc_doors_open", "sc_cm_decoy", "sc_cm_noise",
         "sc_caution_text", "sc_weapons_low", "sc_boost_engaged", "sc_booting", "sc_sys_engines")


def setup_logging(cfg: dict, verbose: bool) -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(fmt)
    root.addHandler(console)
    for noisy in ("httpx", "httpcore", "grpc"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    path = config.resolve(cfg["log"]["file"])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        fh.setLevel(logging.DEBUG if verbose else getattr(logging, str(cfg["log"]["level"]).upper(), logging.INFO))
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        root.addHandler(fh)
    except OSError as err:
        log.warning("Cannot log to %s: %s", path, err)


def load_schema(cfg: dict):
    path = config.channel_path(cfg, cfg["paths"]["schema"])
    if path != config.resolve(config.per_channel(cfg["paths"]["schema"], cfg["channel"])):
        log.warning("No %s for %s: using the LIVE schema (make it with python -m bridge.schema)",
                    config.per_channel(cfg["paths"]["schema"], cfg["channel"]), cfg["channel"])
    if not path.exists():
        log.warning("Schema %s not found: field paths are not checked", path)
        return None
    from .telemetry import Schema

    return Schema(path)


def power_levels(schema) -> list[str]:
    """Fields about the power distribution in this schema (empty: only on or off per system)."""
    if schema is None:
        return []
    from .schema import load_types, power_levels as find

    return find(load_types(Path(schema.path)) or {})


def game_texts(cfg: dict) -> Path:
    """The game's texts (global.ini from python -m bridge.scdata): of the channel, else those of LIVE."""
    ini = config.resolve(config.per_channel("cache/sc", cfg.get("channel"))) / "global.ini"
    return ini if ini.exists() else config.resolve("cache/sc") / "global.ini"


def build_engine(cfg: dict, schema) -> Engine:
    from .loadout import load_names

    fields = config.load_yaml(config.resolve(cfg["paths"]["fields"]))
    ships_path = config.resolve(cfg["paths"]["ships"])
    ini = game_texts(cfg)
    from . import makers

    ships = Ships(config.load_yaml(ships_path) if ships_path.exists() else {}, names=lambda: load_vehicle_names(ini),
                  makers=lambda: makers.load(ini.parent / makers.FILE))
    t = cfg["thresholds"]
    fm = FieldMap(fields, schema=schema, options={
        "g_clamp_factor": t["g_clamp_factor"],
        "g_clamp_max": t["g_clamp_max"],
        "shield_scale": cfg["shields"]["scale"],
        "shield_faces": cfg["shields"]["faces"],
    })
    from .shippower import FILE as POWER_FILE, FIT_FILE, LAST_FILE, ShipPower

    power = ShipPower(config.resolve(config.per_channel("cache/sc", cfg.get("channel"))) / POWER_FILE,
                      own=config.resolve(cfg["paths"].get("power", "power.yaml")),
                      fit=config.resolve(FIT_FILE), last=config.resolve(LAST_FILE))
    engine = Engine(fm, ships, cfg, items=lambda: load_names(ini), power=power)
    engine.plugin_variables = plugins.variables(cfg)      # the values of the plugins that are on (Plugin.variables)
    return engine


class ReplaySource(threading.Thread):
    """Plays back a recording (capture.jsonl). speed 1 = real time, 0 = as fast as possible."""

    def __init__(self, path: Path, on_frame, speed: float = 1.0, loop: bool = False):
        super().__init__(name="replay", daemon=True)
        self.path = path
        self.on_frame = on_frame
        self.speed = speed
        self.loop = loop
        self._halt = threading.Event()
        self.done = threading.Event()
        self._t0 = None
        self._wall0 = None
        self.frames = 0

    def now(self) -> float:
        if self._t0 is None:
            return 0.0
        if self.speed <= 0:
            return self._last
        return self._t0 + (time.monotonic() - self._wall0) * self.speed

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        try:
            while not self._halt.is_set():
                self._play_once()
                if not self.loop:
                    break
        finally:
            self.done.set()

    def _play_once(self) -> None:
        self._t0 = None
        opener = gzip.open if str(self.path).endswith(".gz") else open
        with opener(self.path, "rt", encoding="utf-8") as f:
            for line in f:
                if self._halt.is_set():
                    return
                line = line.strip()
                if not line:
                    continue
                frame = json.loads(line)
                t = float(frame.pop("_t", 0.0))
                if self._t0 is None:
                    self._t0, self._wall0 = t, time.monotonic()
                self._last = t
                if self.speed > 0:
                    wait = (t - self._t0) / self.speed - (time.monotonic() - self._wall0)
                    if wait > 0:
                        self._halt.wait(wait)
                self.frames += 1
                self.on_frame(frame, t)


ALREADY_RUNNING = 3   # exit code; the systemd service then does not keep restarting


def single_instance_lock(directory: str | None = None):
    """One bridge at a time: every bridge creates its own virtual joystick, and Star Citizen sees two of
    them as two devices with the same name. Returns (file, None) or (None, pid of the running bridge)."""
    import os

    from .system import runtime_dir, try_lock

    base = Path(directory) if directory else runtime_dir()
    f = open(base / "sc-bridge.lock", "a+")
    if not try_lock(f):
        try:
            f.seek(0)
            pid = f.read().strip() or "?"
        except OSError:                  # Windows: the locked byte cannot be read by others
            pid = "?"
        f.close()
        return None, pid
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    return f, None


def memory_mb() -> float | None:
    """Resident memory (RSS) of this process in MB."""
    from .system import memory_mb as mb

    return mb()


class App:
    def __init__(self, cfg: dict, args):
        self.cfg = cfg
        self.args = args
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.replay = bool(args.replay)
        self.demo = bool(args.demo)
        schema = None if self.demo else load_schema(cfg)
        self.schema = schema
        self.engine = build_engine(cfg, schema)
        levels = power_levels(schema)
        if levels:
            log.warning("This schema has power distribution fields (%s); the panel does not show them yet",
                        ", ".join(levels))
        use_uinput = not (args.no_uinput or args.dry_run)
        from . import joystick, keyboard

        self.joystick = joystick.create(cfg, enabled=use_uinput)
        self.keyboard = keyboard.create(cfg, enabled=use_uinput)
        self.router = joystick.FaderRouter(self.joystick, cfg)
        self.faders = joystick.FaderCalibration(cfg, None if args.dry_run else config.resolve("cache/faders.json"))
        actions = keyboard.load_razer(cfg, getattr(self.joystick, "button_count", 56))
        k = cfg["keys"]
        self.runner = keyboard.ActionRunner(actions, self.keyboard, self.joystick, int(k["tap_ms"]),
                                            int(k["modifier_gap_ms"]), float(k["max_hold_s"]))
        self.runner.state = self.game_state
        self.runner.on_trigger = self.on_action
        if use_uinput and k.get("refocus_game", True):
            from .focus import for_desktop

            self.runner.refocus = for_desktop(config.resolve("cache/focus-game.js"))
        self.plugins: list = []
        self._on_values: list = []
        self._on_panel: list = []
        self.game_actions = None
        # 5.0: the telemetry asks for a passphrase, which the game keeps in its profile (bridge/passphrase.py)
        from .passphrase import Passphrase

        self.passphrase = Passphrase(cfg["telemetry"].get("passphrase") or "", lambda: config.game_dir(cfg))
        # who you are: taken out of every frame before anything sees it, kept in memory (bridge/privacy.py)
        from .privacy import Identity

        self.identity = Identity(cfg)
        self._started = time.time()
        if not (self.replay or self.demo):
            from .gameactions import GameActions

            g = cfg["game_actions"]
            ga = GameActions(schema, cfg["telemetry"]["address"], bool(g["enabled"]), float(g["timeout_s"]),
                             passphrase=self.passphrase,
                             list_file=config.resolve(config.per_channel("cache/sc", cfg.get("channel"))) / "game-actions.tsv")
            if ga.enabled:
                ga.on_count = lambda n: self.to_panel({"bridge_game_actions": n})
                self.game_actions = ga
                self.runner.game = ga
                log.info("The schema knows TriggerGameAction: actions go through the game once the game offers them")
        self.api = None
        self.source = None
        self._watch: dict[str, Any] = {}
        self._t_start: float | None = None
        # the panel on this PC is part of the core (bridge/dash.py); the plugins add blocks and paths to it
        from .dash import Dashboard

        self.blocks_off: list = []
        self._dash_off: set = set()
        self._dash_routes: dict = {}
        self.dashboard = Dashboard(cfg, self.runner, can_game=lambda: self.game_actions.can if self.game_actions else None,
                                   routes=self.dash_routes, blocks_off=lambda: self.blocks_off,
                                   off=lambda: self._dash_off)
        # everything else is a plugin (bridge/plugins/, plugins: in config.yaml): Companion, the scan block,
        # Game.log, the black box and recap, the ship models, the home-network panel, the panel windows, the
        # key binding backups, the stick mode buttons
        known = plugins.known()
        self.plugin_names = [prefix for cls in known.values() for prefix in plugins.prefixes_of(cls)]
        from .plugins.catalogue import Bus

        self.bus = Bus(cfg)                     # the data kinds the plugins hand each other (offers, wants)
        self.plugins = plugins.create(plugins.Host(
            cfg=cfg, engine=self.engine, lock=self.lock, publish=self.publish, set_input=self.set_input,
            dry_run=bool(args.dry_run), replay=self.replay, demo=self.demo, to_panel=self.to_panel,
            runner=self.runner, can_game=lambda: self.game_actions.can if self.game_actions else None,
            clock=self.clock, source=lambda: self.source, emit=self.emit,
            dashboard=self.dashboard, dash_routes=self.dash_routes, dash_off=lambda: self._dash_off,
            endpoints=not args.no_api, config_file=getattr(args, "config", None),
            identity=self.identity.get, tell_identity=self.tell_identity,
            offer=self.bus.offer, ask=self.bus.ask), known)
        self.bus.attach(self.plugins)
        made = {p.name for p in self.plugins}
        off = [cls for name, cls in known.items() if name not in made]
        self.blocks_off = sorted({b for cls in off for b in cls.blocks})       # their panel blocks stay hidden
        self._dash_off = {path for cls in off for path in cls.dash_paths}
        self._dash_routes = plugins.routes(self.plugins)
        self._on_frame = plugins.overrides(self.plugins, "frame")
        self._on_tick = plugins.overrides(self.plugins, "tick")
        self._on_values = plugins.overrides(self.plugins, "values")
        self._on_panel = plugins.overrides(self.plugins, "panel")
        if not args.no_api:
            from .api import BridgeAPI

            self.api = BridgeAPI(self.runner, self.status, cfg, plugins=self.plugins, plugin_names=self.plugin_names,
                                 dashboard=self.dashboard)

    # -------------------------------------------------- time and callbacks
    def clock(self) -> float:
        if self.replay and self.source is not None:
            return self.source.now()
        return time.time()

    def on_frame(self, frame: dict, now: float) -> None:
        with self.lock:
            who = self.identity.take(frame)      # your handle out of the frame, before anything else sees it
            if self.engine.repeated(frame):      # the same frame sent twice (5.0)
                return
            up = self.engine.process(frame, now)
            if self._on_frame:                   # the black box, the recap, collisions
                plugins.call(self._on_frame, "frame", frame, now)
            self.publish(up.values)
            self.publish(up.once, once=True)
            self.publish(who)
            if self.replay:
                self._log_changes(up.values, now)

    def tell_identity(self, handle: str, source: str) -> None:
        """A plugin says who you are (gamelog: the login line of Game.log); kept in memory only."""
        with self.lock:
            self.publish(self.identity.tell(handle, source))

    def set_input(self, name: str, value: Any) -> Any:
        """An input from outside (a plugin: Companion's strips and work mode); returns what it became."""
        with self.lock:
            used = self.engine.set_input(name, self.faders.correct(name, value))
            self.router.update(self.engine.inputs)
        return used

    def on_action(self, name: str) -> None:
        with self.lock:
            values = self.engine.on_action(name)
        if values:                               # e.g. the flashlight lamp: shown right away, also without telemetry
            self.publish(values)

    def on_link(self, up: bool) -> None:
        with self.lock:
            self.engine.set_link(up, self.clock())
            self.to_panel({"sc_connected": 1 if up else 0})
        if self.game_actions is not None:
            self.game_actions.on_link(up)

    def dash_routes(self) -> dict:
        """GET /dash/<name> the plugins answer (the scan lookup, the ship models), here and on the home-network panel."""
        return getattr(self, "_dash_routes", {})

    def plugin(self, name: str):
        """A plugin that is on (for another plugin that needs it)."""
        return next((p for p in self.plugins if p.name == name), None)

    def emit(self, hook: str, *args) -> None:
        """One plugin tells the others (Game.log: a notification, a respawn -> the death recap)."""
        plugins.call(plugins.overrides(self.plugins, hook), hook, *args)

    def to_panel(self, values: dict, once: bool = False) -> None:
        """For the panel only (sc_connected at a link change, bridge_game_actions, the gear, the recap …)."""
        if not values:
            return
        self.dashboard.publish(values, once)
        if self._on_panel:
            plugins.call(self._on_panel, "panel", values, once)

    def publish(self, values: dict, once: bool = False) -> None:
        """A value for everyone: the panel and the plugins (Companion …); once: an event."""
        if not values:
            return
        self.dashboard.publish(values, once)
        if self._on_values:
            plugins.call(self._on_values, "values", values, once)

    def _log_changes(self, values: dict, now: float) -> None:
        if self._t_start is None:
            self._t_start = now
        for name in WATCH:
            if name in values and self._watch.get(name, "∅") != values[name]:
                if name in self._watch:
                    log.info("%7.1f s  %-16s %r -> %r", now - self._t_start, name, self._watch[name], values[name])
                self._watch[name] = values[name]

    def game_state(self) -> dict:
        """Last values from the game (for actions that send something different per state, like AUTO)."""
        with self.lock:
            return dict(self.engine.last)

    def status(self) -> dict:
        with self.lock:
            last = dict(self.engine.last)
            out = {
                "version": __version__,
                "channel": self.cfg["channel"],
                "connected": bool(self.engine.link_up),
                "frames": self.engine.frames,
                "hits": self.engine.hits.hits,
                "inputs": dict(self.engine.inputs),
                "game_actions": {"possible": self.game_actions is not None,
                                 "count": self.game_actions.count if self.game_actions else 0},
                "values": last,
                "plugins": [p.name for p in self.plugins],
                "data": self.bus.sources(),           # data kind -> the plugin whose records count now
                "identity": self.identity.status(),
                "started": self._started,
            }
        for extra in plugins.call(self.plugins, "status"):      # e.g. companion_reachable
            if isinstance(extra, dict):
                out.update(extra)
        return out

    # -------------------------------------------------- running
    def ticker(self) -> None:
        mem_next, mem_first = time.monotonic() + 60, None
        while not self.stop_event.wait(0.1):
            if self._on_tick:                     # Game.log, the panel windows, the key binding backups
                plugins.call(self._on_tick, "tick", time.monotonic())
            if time.monotonic() >= mem_next:      # memory in the log: after 1 minute, then every 10 minutes
                mem_next = time.monotonic() + 600
                mb = memory_mb()
                if mb:
                    mem_first = mem_first or mb
                    grow = f" (was {mem_first:.0f} MB at the start)" if mb > mem_first * 1.5 else ""
                    (log.warning if grow else log.info)("Bridge memory: %.0f MB%s", mb, grow)
            if self.replay and self.args.speed <= 0:
                continue
            with self.lock:
                up = self.engine.tick(self.clock())
                self.publish(up.values)

    def run(self) -> int:
        plugins.call(self.plugins, "start")
        if self.identity.show and self.identity.get():           # a handle from config.yaml, shown on request
            self.publish({"sc_handle": self.identity.get()["handle"]})
        if self.api:
            try:
                self.api.start()
                log.info("Panel on http://127.0.0.1:%s/dash/", self.api.port)
            except OSError as err:
                log.error("Cannot open port %s for the endpoints: %s", self.cfg["api"]["port"], err)
                self.api = None
        if self.cfg["dash"].get("enabled") is False:
            log.warning("dash.enabled is no longer used: the panel is part of the core (only on 127.0.0.1)")
        threading.Thread(target=self.ticker, name="ticker", daemon=True).start()

        if self.demo:
            from .demo import DemoSource

            log.info("Demo: fake data, 120 s loop")
            self.on_link(True)
            self.source = DemoSource(self.on_frame)
        elif self.replay:
            path = Path(self.args.replay)
            log.info("Replay of %s (speed %s)", path, self.args.speed or "maximum")
            self.on_link(True)
            self.source = ReplaySource(path, self.on_frame, self.args.speed, self.args.loop)
        else:
            if self.schema is None:
                log.error("Without sc.desc the bridge cannot read the telemetry")
                return 2
            for w in gamefiles.user_cfg_warnings(self.cfg):
                log.warning(w)
            from .telemetry import TelemetryClient

            self.source = TelemetryClient(self.schema, self.cfg["telemetry"]["address"], self.on_frame,
                                          self.on_link, float(self.cfg["telemetry"]["reconnect_s"]),
                                          passphrase=self.passphrase)
        self.source.start()

        try:
            while not self.stop_event.is_set():
                if self.replay and self.source.done.wait(0.2):
                    time.sleep(0.3)  # let the last values go out
                    break
                self.stop_event.wait(0.2)
        finally:
            self.shutdown()
        if self.replay:
            self.summary()
        return 0

    def summary(self) -> None:
        e = self.engine
        print(f"\nReplay done: {self.source.frames} frames, {e.hits.hits} hits", file=sys.stderr)
        for t, source in e.hits.events:
            print(f"  hit at {t - (self._t_start or t):6.1f} s ({source})", file=sys.stderr)

    def shutdown(self) -> None:
        self.stop_event.set()
        if self.source:
            self.source.stop()
        self.runner.release_all()
        plugins.call(self.plugins, "stop")        # Companion: sc_connected 0; the black box flushes; servers close
        self.dashboard.close()                    # the pages' streams end: they connect again to the next bridge
        if self.api:
            self.api.stop()
        self.joystick.close()
        self.keyboard.close()
        log.info("Bridge stopped")


# ------------------------------------------------------------------ helper commands
def list_variables(cfg: dict) -> int:
    engine = build_engine(cfg, load_schema(cfg))
    print("# Set by the bridge (create them in Companion under Variables → Custom Variables)")
    for name in engine.variable_names():
        desc = ENGINE_VARIABLES.get(name) or BRIDGE_VARIABLES.get(name) or engine.plugin_variables.get(name)
        if desc is None:
            entry = engine.fm.entries.get(name)
            desc = f"fields.yaml: {entry['path']}" if entry else "fields.yaml"
        print(f"{name:22} {desc}")
    print("\n# Kept by Companion itself (create these too)")
    for name, desc in COMPANION_VARIABLES.items():
        print(f"{name:22} {desc}")
    if engine.fm.unavailable:
        print("\n# Not in this schema (from 5.0)")
        for name, path in engine.fm.unavailable.items():
            print(f"{name:22} {path}")
    return 0


def check(cfg: dict) -> int:
    """Check everything without starting anything. Returns 0 if there are no errors."""
    problems = 0

    def ok(msg):
        print(f"  OK    {msg}")

    def warn(msg):
        print(f"  NOTE  {msg}")

    def bad(msg):
        nonlocal problems
        problems += 1
        print(f"  ERROR {msg}")

    print(f"SC Cockpit Relay {__version__} — check")
    print(f"config: {cfg['_file'] or 'defaults (no config.yaml)'}; channel {cfg['channel']}")
    moved = cfg.get("_moved") or []
    if moved:
        print("  -     older layout of config.yaml; it works, and python -m bridge.config --migrate shows the new one:")
        for line in moved:
            print(f"         - {line}")

    print("\nSchema and fields")
    try:
        schema = load_schema(cfg)
    except Exception as err:  # broken file
        schema = None
        bad(f"cannot read sc.desc: {err}")
    engine = None
    if schema:
        ok(f"{schema.path} loaded")
        from .gameactions import supported

        if supported(schema):
            ok("the schema knows TriggerGameAction: buttons go through the game when the game offers that")
        else:
            print("  -     no TriggerGameAction in this schema (from 5.0): buttons through keyboard/js3")
        levels = power_levels(schema)
        if levels:
            warn("power distribution in this schema, not shown on the panel yet: " + ", ".join(levels))
        else:
            print("  -     power distribution: not in this schema yet (only on or off per system)")
    routes = config.channel_path(cfg, cfg["paths"].get("razer_routes", "bindings/razer_routes.yaml"))
    print(f"  -     Razer routes: {routes.name if routes.exists() else 'not made yet (bindings.py --apply)'}")
    try:
        engine = build_engine(cfg, schema)
        ok(f"fields.yaml: {len(engine.fm.entries)} fields usable, {len(engine.fm.unavailable)} from 5.0 or unknown")
        for name, path in engine.fm.unavailable.items():
            print(f"         - {name}: {path}")
        for name, path in engine.fm.retyped.items():
            warn(f"{name}: {path} is a group of fields in this schema now; check fields.yaml")
    except Exception as err:
        bad(f"fields.yaml or ships.yaml: {err}")

    print("\nStar Citizen")
    gdir = config.game_dir(cfg)
    if gdir:
        ok(f"game folder {gdir}")
    else:
        bad(f"game folder for {cfg['channel']} not found")
    warnings = gamefiles.user_cfg_warnings(cfg)
    if warnings:
        for w in warnings:
            warn(w)
    else:
        ok("user.cfg enables the telemetry")
    major = gamefiles.build_info(gdir).get("major") if gdir else None
    if major is not None and major >= 5:
        from . import passphrase as pp

        profile = pp.profile_file(gdir)
        if profile is not None and pp.profile_attribute(profile, "GameTelemetryEnabled") in ("0", "false"):
            warn("the game's options say Game Telemetry is off (Options; it starts the local services server)")
        source = pp.Passphrase(cfg["telemetry"].get("passphrase") or "", lambda: gdir).source
        if source:
            ok(f"telemetry passphrase (5.0): from {source}")
        else:
            warn("no telemetry passphrase yet (5.0): switch Game Telemetry on in the game's options once; the "
                 "game then makes one and keeps it in its profile, where the bridge reads it")
    glog = gamefiles.game_log(cfg)
    if glog is not None and glog.exists():
        st = gamefiles.GameLog(glog).poll()
        build = f" (build {st['build']})" if st["build"] else ""
        if st["state"] == "running":
            ok(f"Game.log: the game started its telemetry service last time{build}")
        elif st["state"] == "off":
            bad(f"Game.log: this build{build} does not start the telemetry service ('No services configured'); "
                "that is on the game's side")
        else:
            warn("Game.log: no word about the telemetry service yet (game still starting?)")
    host, _, port = cfg["telemetry"]["address"].rpartition(":")
    import socket

    try:
        with socket.create_connection((host, int(port)), timeout=1):
            ok(f"telemetry listening on {cfg['telemetry']['address']} (game running)")
    except OSError:
        warn(f"nothing on {cfg['telemetry']['address']}: normal when the game is not running")

    report = plugins.Report(ok, warn, bad)
    print("\nPanel")
    try:
        from .dash import Dashboard

        Dashboard.check(cfg, report)
    except Exception as err:  # a broken dashboard.yaml or screens.yaml
        bad(f"the panel: {err}")

    # the plugins (bridge/plugins/): their own section, or that they are off
    for name, cls in plugins.known().items():
        print(f"\n{cls.title} (plugin {name})")
        if not plugins.on(cfg, cls):
            section, key = plugins.switch_of(cls)
            print(f"  -     off ({section}: {key}: false in config.yaml)")
            continue
        try:
            cls.check(cfg, report)
        except Exception as err:  # a plugin's check must not end the others
            bad(f"the check of {name} failed: {err}")

    # what the plugins hand each other (bridge/plugins/catalogue.py): a want that nothing that is on offers
    from .plugins import catalogue

    classes = plugins.known()
    print("\nData between plugins")
    lost = catalogue.missing(classes, cfg, plugins.on)
    for m in lost:
        title = classes[m["plugin"]].title
        if m["could"]:
            warn(f"{title} wants {m['kind']}: switch on " + " or ".join(classes[c].title for c in m["could"]))
        else:
            warn(f"{title} wants {m['kind']}, which no plugin offers")
    if not lost:
        ok("every plugin that is on gets the data kinds it wants")

    print("\nVirtual input")
    if sys.platform == "win32":
        from .windows import describe

        ok("keys through SendInput (Windows)")
        if describe()["vjoy"]:
            ok("vJoy installed (the touch strips as axes)")
        else:
            bad("vJoy is not installed: the touch strips cannot move axes (keys still work)")
    else:
        try:
            import evdev  # noqa: F401

            ok("python-evdev installed")
        except ImportError:
            bad("python-evdev is missing: pip install evdev")
        if os.access("/dev/uinput", os.W_OK):
            ok("/dev/uinput is writable")
        else:
            bad("/dev/uinput is not writable (needs a udev rule or the input group)")
    from . import keyboard

    razer_path = config.resolve(cfg["paths"]["razer"])
    if razer_path.exists():
        acts = keyboard.load_razer(cfg)
        ok(f"{razer_path.name}: {len(acts)} actions ({sum(1 for a in acts.values() if a.key)} keys, "
           f"{sum(1 for a in acts.values() if a.button)} joystick buttons, "
           f"{sum(1 for a in acts.values() if a.off)} without a game action)")
        routes = config.channel_path(cfg, cfg["paths"]["razer_routes"])
        if not routes.exists():
            warn("bindings/razer_routes.yaml is missing: run python bindings.py --apply (with the game closed)")
    else:
        bad(f"{razer_path} is missing")

    print(f"\n{'No errors.' if not problems else f'{problems} error(s).'}")
    return 1 if problems else 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bridge", description="Star Citizen telemetry to Companion")
    ap.add_argument("--config", help="other config file (default config.yaml)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--replay", metavar="FILE", help="play back a recording instead of the game")
    src.add_argument("--demo", action="store_true", help="fake data to build Companion pages with")
    ap.add_argument("--speed", type=float, default=1.0, help="replay speed (1 = real time, 0 = maximum)")
    ap.add_argument("--loop", action="store_true", help="keep repeating the replay")
    ap.add_argument("--dry-run", action="store_true", help="send nothing to Companion or the game, only log")
    ap.add_argument("--no-uinput", action="store_true", help="no virtual joystick and keyboard")
    ap.add_argument("--no-api", action="store_true", help="no endpoints on 127.0.0.1")
    ap.add_argument("--verbose", "-v", action="store_true", help="more detail in the log")
    ap.add_argument("--check", action="store_true", help="check everything and stop")
    ap.add_argument("--list-variables", action="store_true", help="list all variables and stop")
    ap.add_argument("--sim-auto", action="store_true",
                    help="test run without game and Companion: go through all automatic states and work modes")
    for cls in plugins.known().values():          # the plugins' own tools (--companion-all …)
        cls.add_arguments(ap)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    cfg = config.load(args.config)
    if args.check:
        logging.basicConfig(level=logging.ERROR)
        return check(cfg)
    if args.list_variables:
        logging.basicConfig(level=logging.ERROR)
        return list_variables(cfg)
    if args.sim_auto:
        logging.basicConfig(level=logging.ERROR)
        from . import simulate

        return simulate.main(cfg)
    for cls in plugins.known().values():          # a plugin's own tool, also while the plugin is off
        done = cls.command(args, cfg)
        if done is not None:
            return done
    setup_logging(cfg, args.verbose)
    lock = None
    if not args.dry_run:   # a dry run sends nothing and creates no devices: it may run next to a real one
        lock, other = single_instance_lock()
        if lock is None:
            msg = (f"A bridge is already running (pid {other}). Stop it first, for example with "
                   "'systemctl --user stop sc-bridge' of 'pkill -f \"python.*-m bridge\"'.")
            log.error(msg)
            return ALREADY_RUNNING
    log.info("SC Cockpit Relay %s started%s", __version__, " (dry run)" if args.dry_run else "")
    app = App(cfg, args)
    app.instance_lock = lock

    def stop(signum, _frame):
        log.info("Signal %s received, stopping …", signal.Signals(signum).name)
        app.stop_event.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
