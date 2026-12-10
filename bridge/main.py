"""Start the bridge: telemetry (or --replay / --demo) -> Companion, plus the virtual input.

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
import shutil
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import __version__, config, gamefiles
from .companion import CompanionClient, InputPoller
from .dash import DashHub, load_layout
from .engine import COMPANION_VARIABLES, ENGINE_VARIABLES, Engine
from .mapper import FieldMap
from .keybinds import Watcher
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
    ships = Ships(config.load_yaml(ships_path) if ships_path.exists() else {}, names=lambda: load_vehicle_names(ini))
    t = cfg["thresholds"]
    fm = FieldMap(fields, schema=schema, options={
        "g_clamp_factor": t["g_clamp_factor"],
        "g_clamp_max": t["g_clamp_max"],
        "shield_scale": cfg["shields"]["scale"],
        "shield_faces": cfg["shields"]["faces"],
    })
    from .shippower import FILE as POWER_FILE, ShipPower

    power = ShipPower(config.resolve(config.per_channel("cache/sc", cfg.get("channel"))) / POWER_FILE,
                      own=config.resolve(cfg["paths"].get("power", "power.yaml")))
    return Engine(fm, ships, cfg, items=lambda: load_names(ini), power=power)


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
        # backups/keybinds/<CHANNEL>/: a snapshot of actionmaps.xml whenever it changed (bridge/keybinds.py)
        self.keybinds_watch = None if (self.replay or self.demo or not cfg["keybinds"]["backup"]) \
            else Watcher(cfg)
        # the panel windows come up when Star Citizen starts (panel.with_game, bridge/panel.py)
        from .panel import WithGame

        self.with_game = None if (self.replay or self.demo) else WithGame(getattr(args, "config", None))
        schema = None if self.demo else load_schema(cfg)
        self.schema = schema
        self.engine = build_engine(cfg, schema)
        levels = power_levels(schema)
        if levels:
            log.warning("This schema has power distribution fields (%s); the panel does not show them yet",
                        ", ".join(levels))
        c = cfg["companion"]
        # the Companion module (companion-module/) reads the same values from /companion/stream
        from .companion_module import ModuleClients, variables as module_variables

        self.module_hub = DashHub()
        self.module_clients = ModuleClients()
        self.module_defs = module_variables(self.engine)
        self.companion = CompanionClient(c["host"], int(c["port"]), float(c["max_rate_hz"]),
                                         float(c["timeout_s"]), dry_run=args.dry_run,
                                         hub=self.module_hub, module_active=self.module_clients.active)
        self.poller = None if args.dry_run else InputPoller(self.companion, self.on_input,
                                                            float(c["fader_hz"]), float(c["input_hz"]))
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
        self.dash = DashHub() if cfg["dash"]["enabled"] else None
        from .signatures import Signatures

        # scan signatures from the game files (python -m bridge.scdata): the panel's scan block
        self.signatures = Signatures(config.resolve(config.per_channel("cache/sc", cfg["channel"])) / "signatures.json")
        self.game_actions = None
        # 5.0: the telemetry asks for a passphrase, which the game keeps in its profile (bridge/passphrase.py)
        from .passphrase import Passphrase

        self.passphrase = Passphrase(cfg["telemetry"].get("passphrase") or "", lambda: config.game_dir(cfg))
        if not (self.replay or self.demo):
            from .gameactions import GameActions

            g = cfg["game_actions"]
            ga = GameActions(schema, cfg["telemetry"]["address"], bool(g["enabled"]), float(g["timeout_s"]),
                             passphrase=self.passphrase)
            if ga.enabled:
                ga.on_count = lambda n: self._to_dash({"bridge_game_actions": n})
                self.game_actions = ga
                self.runner.game = ga
                log.info("The schema knows TriggerGameAction: actions go through the game once the game offers them")
        # collisions (bridge/collision.py) and the black box (bridge/blackbox.py; not for demo/replay)
        from .blackbox import BlackBox
        from .collision import CollisionDetector

        self.collisions = CollisionDetector()
        self.blackbox = None if (args.replay or args.demo) else BlackBox(config.resolve("logs/blackbox"))
        self.api = None
        self.screens = None
        if not args.no_api:
            from .api import BridgeAPI

            from .models import ModelCache
            from .scgeom import GameModels

            def data_p4k():
                gdir = config.game_dir(cfg)
                return config.find_ci(gdir, "Data.p4k") if gdir else None

            # the ship's own model: a file in models/, else the game's (python -m bridge.scdata)
            game_models = GameModels(config.resolve(config.per_channel("cache/sc", cfg["channel"])) / "vehicles.json",
                                     data_p4k)
            self.models = ModelCache(config.resolve(cfg["dash"].get("models") or "models"),
                                     config.resolve("cache/models"), game=game_models)
            # screens arranged in the panel (bridge/screens.py); every panel loads the layout again after
            if self.dash is not None:
                from .screens import ScreenStore

                self.screens = ScreenStore(config.resolve(cfg["dash"].get("screens") or "screens.yaml"),
                                           config.resolve(cfg["dash"]["layout"]), config.resolve("backups/screens"),
                                           on_change=lambda v: self._to_dash({"bridge_layout": v}))
            self.api = BridgeAPI(self.runner, self.status, cfg, dash=self.dash, layout=self.dash_layout,
                                 models=self.models, blackbox=self.blackbox,
                                 module=(self.module_hub, lambda: self.module_defs, self.module_clients),
                                 scan=self.scan_lookup, screens=self.screens)
        self.remote = None
        if self.api and self.dash is not None and cfg["remote"]["enabled"]:
            from .remote import RemoteServer, RemoteStore

            self.remote = RemoteServer(cfg, self.dash, self.dash_layout, self.runner,
                                       RemoteStore(config.resolve("cache/remote.json")), models=self.models,
                                       scan=self.scan_lookup, screens=self.screens)
        self.sticks = None
        if not (self.replay or self.demo):
            from . import stickwatch

            self.sticks = stickwatch.create(cfg, self.on_stick)
        self.source = None
        self._watch: dict[str, Any] = {}
        self._t_start: float | None = None
        self.game_log = None                     # Game.log of the channel: is the telemetry service on? and the gear
        self._glog_seen: tuple | None = None
        from .loadout import Loadout, load_names

        ini = game_texts(cfg)
        self.loadout = Loadout(names=lambda: load_names(ini))
        from .recap import DeathWatch

        self.deathwatch = DeathWatch(config.resolve("logs/deaths.jsonl") if not (self.replay or self.demo) else None)
        self._spawn_seen = 0.0
        self._gear_last: dict | None = None
        self._helmet_seen: str | None = None
        self._demo_t: float | None = None
        if not (self.replay or self.demo):
            path = gamefiles.game_log(cfg)
            if path is not None:
                self.game_log = gamefiles.GameLog(path, self.loadout, self.on_notification)

    # -------------------------------------------------- time and callbacks
    def clock(self) -> float:
        if self.replay and self.source is not None:
            return self.source.now()
        return time.time()

    def on_frame(self, frame: dict, now: float) -> None:
        with self.lock:
            up = self.engine.process(frame, now)
            if self.blackbox is not None:
                self.blackbox.add(now, frame)
            self._check_collision(frame, now)
            recap = self.deathwatch.feed(now, self.engine.last, frame)
            if recap:
                self._to_dash({"bridge_recap": dict(recap)}, once=True)
                if self.blackbox is not None:
                    self.blackbox.mark(now, "died" if recap["kind"] == "dead" else "down")
            self.companion.update(up.values)
            self.companion.send_once(up.once)
            self._to_dash(up.values)
            self._to_dash(up.once, once=True)
            if self.replay:
                self._log_changes(up.values, now)

    def on_input(self, name: str, value: Any) -> None:
        with self.lock:
            used = self.engine.set_input(name, self.faders.correct(name, value))
            self.router.update(self.engine.inputs)
        if name == "sc_op_mode" and used != value:
            log.info("Companion still had %s = %r (old name); set to %r", name, value, used)
            self.companion.send_once({name: used})

    def on_action(self, name: str) -> None:
        with self.lock:
            values = self.engine.on_action(name)
        if values:                               # e.g. the flashlight lamp: shown right away, also without telemetry
            self.companion.update(values)
            self._to_dash(values)

    def on_stick(self, side: str, inp: str, op: str | None) -> None:
        """Mode button on a stick: the game switches itself, the bridge sets sc_op_mode along (Razer page)."""
        if not op:
            return
        with self.lock:
            new = self.engine.stick_toggle(op)
            if new is not None:
                self.companion.send_once({"sc_op_mode": new})
                self._to_dash({"sc_op_mode": new}, once=True)
        if new is None:
            log.info("Stick %s %s (%s): nothing changed (on foot, in a turret or another master mode)", side, inp, op)
        else:
            log.info("Stick %s %s: sc_op_mode -> %s", side, inp, new)

    def on_link(self, up: bool) -> None:
        with self.lock:
            self.engine.set_link(up, self.clock())
            self._to_dash({"sc_connected": 1 if up else 0})
        if self.game_actions is not None:
            self.game_actions.on_link(up)

    def scan_lookup(self, query: str) -> dict:
        """GET /dash/scan: what a scan signature is; with set=1 the answer also goes to Companion."""
        from urllib.parse import parse_qs

        from .signatures import reply

        with self.lock:
            last = dict(self.engine.last)
            last.setdefault("sc_op_mode", self.engine.inputs.get("sc_op_mode"))
        answer, values = reply(self.signatures, parse_qs(query), last)
        if values:
            log.info("Scan %s: %s", values["sc_scan_value"], values["sc_scan_text"])
            self.companion.update(values)
            self._to_dash(values)
        return answer

    def _to_dash(self, values: dict, once: bool = False) -> None:
        if self.dash is not None and values:
            self.dash.publish(values, once=once)

    def dash_layout(self) -> dict:
        """dashboard.yaml and screens.yaml, read again on every request (change it = reload the page)."""
        return load_layout(config.resolve(self.cfg["dash"]["layout"]), self.runner.actions,
                           self.game_actions.can if self.game_actions else None,
                           config.resolve(self.cfg["dash"].get("screens") or "screens.yaml"))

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
            return {
                "version": __version__,
                "channel": self.cfg["channel"],
                "connected": bool(self.engine.link_up),
                "frames": self.engine.frames,
                "hits": self.engine.hits.hits,
                "companion_reachable": self.companion.reachable,
                "companion_missing": [] if self.module_clients.active() else sorted(self.companion.missing),
                "companion_module": self.module_clients.count,
                "inputs": dict(self.engine.inputs),
                "game_actions": {"possible": self.game_actions is not None,
                                 "count": self.game_actions.count if self.game_actions else 0},
                "remote": {"listening": bool(self.remote and self.remote.server),
                           "port": self.remote.port if self.remote else None,
                           "asking": self._remote_asks()},
                "values": last,
            }

    def _remote_asks(self) -> list[dict]:
        """Screens in the home network that wait to be allowed (for the tray icon's message)."""
        if not self.remote:
            return []
        try:
            return [{"name": a["name"], "code": a["code"]} for a in self.remote.store.asks()]
        except (OSError, KeyError):
            return []

    def _check_collision(self, frame: dict, now: float) -> None:
        """A collision in a vehicle: to the log, the panel and the death recap; the black box keeps it."""
        from .collision import describe, message as collision_message

        ev = self.collisions.feed(frame, now)
        if not ev:
            return
        if ev["kind"] == "candidate":
            log.info("Possibly a collision (kept in the black box for tuning): %s",
                     ", ".join(f"{k} {v}" for k, v in ev.items() if k != "kind"))
            if self.blackbox is not None:
                self.blackbox.mark(now, "maybe-collision")
            return
        text = describe(ev)
        log.warning("%s", text)
        self.deathwatch.note(now, collision_message(ev), "caution" if ev["kind"] == "bump" else "warning")
        self._to_dash({"bridge_collision": {**ev, "text": text, "m": collision_message(ev),
                                            "at": int(time.time() * 1000)}}, once=True)
        if self.blackbox is not None:
            self.blackbox.mark(now, ev["kind"])

    def on_notification(self, when: float, title: str) -> None:
        """A HUD notification from Game.log; only recent ones count (not the old ones read at start)."""
        if time.time() - when > 30:
            return
        with self.lock:
            recap = self.deathwatch.notice(self.clock(), title)
        if recap:
            self._to_dash({"bridge_recap": dict(recap)}, once=True)

    def check_respawn(self) -> None:
        """A new loadout in Game.log after going down: you respawned."""
        t = self.loadout.spawn_t
        if not t or t == self._spawn_seen:
            return
        self._spawn_seen = t
        if time.time() - t > 120 and not self.demo:
            return
        with self.lock:
            recap = self.deathwatch.respawned(self.clock(), str(self.engine.last.get("sc_location") or ""))
        if recap:
            self._to_dash({"bridge_recap": dict(recap)}, once=True)

    def check_gear(self) -> None:
        """The gear from Game.log (bridge/loadout.py) to the panel; a helmet that went on or off counts at once."""
        if self.demo:
            from .demo import gear_lines

            if not hasattr(self.source, "loop_time"):
                return
            now = self.source.loop_time()
            for line in gear_lines(self._demo_t if self._demo_t is not None else -1.0, now):
                self.loadout.feed(line)
            self._demo_t = now
        self.check_respawn()
        v = self.loadout.values()
        if v == self._gear_last:
            return
        self._gear_last = v
        state = v["gear_helmet_state"]
        if state != self._helmet_seen and state in ("on", "hand", "off"):
            if self._helmet_seen is not None or state == "on":
                log.info("Helmet: %s (Game.log)", {"on": "on your head", "hand": "in your hand", "off": "off"}[state])
            with self.lock:
                values = self.engine.helmet_from_log(state == "on")
            self.companion.update(values)
            self._to_dash(values)
        self._helmet_seen = state
        self._to_dash(v)

    def check_game_log(self) -> None:
        """Gear from Game.log, and while there is no telemetry: does Game.log say why? Logged once per change."""
        if self.game_log is None:
            return
        st = self.game_log.poll()
        self.check_gear()
        if self.engine.link_up:
            return
        seen = (st["state"], st["closed"], st["spawned"], st["build"])
        if seen == self._glog_seen:
            return
        self._glog_seen = seen
        msg = gamefiles.explain(st, self.cfg["channel"])
        if msg:
            (log.warning if st["state"] == "off" else log.info)(msg)
        self._to_dash({"bridge_telemetry": "closed" if st["closed"] else st["state"], "bridge_build": st["build"] or ""})

    # -------------------------------------------------- running
    def ticker(self) -> None:
        mem_next, mem_first = time.monotonic() + 60, None
        glog_next = time.monotonic() + 3
        while not self.stop_event.wait(0.1):
            if time.monotonic() >= glog_next:
                glog_next = time.monotonic() + 2
                try:
                    if self.demo:
                        self.check_gear()
                    else:
                        self.check_game_log()
                except Exception:  # never let a log file stop the bridge
                    log.debug("Game.log could not be read", exc_info=True)
            if self.with_game is not None:
                try:
                    done = self.with_game.tick(time.monotonic())
                    if done:
                        log.info("Star Citizen %s: panel %s", "started" if done == "show" else "stopped",
                                 "shown" if done == "show" else "hidden")
                except Exception:  # never let this stop the bridge
                    log.debug("Showing the panel with the game failed", exc_info=True)
            if self.keybinds_watch is not None:   # a backup of the key bindings after every change
                try:
                    for made in self.keybinds_watch.tick(time.monotonic()):
                        log.info("Key bindings changed: backup %s", made)
                except Exception:  # never let a backup stop the bridge
                    log.debug("Key binding backup failed", exc_info=True)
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
                self.companion.update(up.values)
                self._to_dash(up.values)

    def run(self) -> int:
        self.companion.start()
        if self.poller:
            self.poller.start()
        if self.api:
            try:
                self.api.start()
            except OSError as err:
                log.error("Cannot open port %s for the endpoints: %s", self.cfg["api"]["port"], err)
                self.api = None
        if self.remote:
            try:
                self.remote.start()
            except OSError as err:
                log.error("Cannot open port %s for the panel in the home network: %s", self.cfg["remote"]["port"], err)
                self.remote = None
        threading.Thread(target=self.ticker, name="ticker", daemon=True).start()
        if self.sticks:
            self.sticks.start()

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
        if self.sticks:
            self.sticks.stop()
        if self.source:
            self.source.stop()
        self.runner.release_all()
        with self.lock:
            self.companion.update({"sc_connected": 0})
        time.sleep(0.15)
        if self.poller:
            self.poller.stop()
        if self.blackbox is not None:
            self.blackbox.flush()
        if self.remote:
            self.remote.stop()
        if self.api:
            self.api.stop()
        self.companion.stop()
        self.joystick.close()
        self.keyboard.close()
        log.info("Bridge stopped")


# ------------------------------------------------------------------ helper commands
def list_variables(cfg: dict) -> int:
    engine = build_engine(cfg, load_schema(cfg))
    print("# Set by the bridge (create them in Companion under Variables → Custom Variables)")
    for name in engine.variable_names():
        desc = ENGINE_VARIABLES.get(name)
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


def companion_vars(cfg: dict, out: str, merge_path: str | None) -> int:
    from . import companion_vars as cv

    engine = build_engine(cfg, None)  # without a schema: create the 5.0 variables already
    merge = None
    build = None
    if merge_path:
        merge = cv.read_companion_file(merge_path)
        if merge.get("type") != "full":
            print(f"{merge_path} is not a full export (type {merge.get('type')!r}); export 'Full' in Companion")
            return 2
        build = merge.get("companionBuild")
    data = cv.build_export(engine, build=build, merge=merge)
    cv.write_companion_file(data, out)
    own = sum(1 for v in data["custom_variables"].values() if str(v.get("collectionId", "")).startswith("scb-"))
    kept = len(data["custom_variables"]) - own
    print(f"{out}: {own} variables of the bridge" + (f", {kept} own variables kept" if kept else ""))
    print("Companion: Import/Export → Import → this file → only 'Custom Variables' on → "
          "'Import Preserving Unselected'. NOT 'Full Reset & Import'.")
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

    print("\nCompanion")
    c = cfg["companion"]
    client = CompanionClient(c["host"], int(c["port"]), timeout_s=1.0)
    import httpx

    try:
        httpx.get(f"http://{c['host']}:{c['port']}/", timeout=1.0)
        ok(f"reachable on {c['host']}:{c['port']}")
        from .companion_module import connection_state

        try:
            r = httpx.get(f"http://{c['host']}:{c['port']}/api/connections", timeout=1.0)
            conns = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            conns = None
        good, text = connection_state(conns)
        (ok if good else warn)(text)
        # only what Companion keeps itself is a custom variable now; the module has the rest
        names = list(COMPANION_VARIABLES)
        missing = [n for n in names if client.get(n) is None]
        if missing:
            warn(f"{len(missing)} of {len(names)} custom variables do not exist in Companion yet: "
                 + "  ".join(missing))
            print("         make them with --companion-all (Custom Variables on when importing)")
        else:
            ok(f"the {len(names)} custom variables Companion keeps exist")
    except httpx.HTTPError:
        warn(f"not reachable on {c['host']}:{c['port']} (is Companion running?)")
    client.stop()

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
    if shutil.which("wpctl"):
        ok("wpctl found (volume endpoints)")
    else:
        warn("wpctl not found: /audio/... does not work")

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
    ap.add_argument("--companion-vars", metavar="OUT",
                    help="make an import file (.companionconfig) with all custom variables and stop")
    ap.add_argument("--companion-page", nargs=2, metavar=("PAGE", "OUT"),
                    help="make an import file for one Razer page (on_foot, scm, nav, turret, salvage, mining, "
                         "missile, refuel, work) and stop")
    ap.add_argument("--companion-all", metavar="OUT",
                    help="make a full export with all pages, the page trigger and the variables, and stop")
    ap.add_argument("--merge", metavar="EXPORT",
                    help="with --companion-vars: keep existing custom variables from a full Companion export")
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
    if args.companion_page:
        from . import companion_pages as cp

        name, out = args.companion_page
        if name not in cp.PAGES:
            print(f"Unknown page '{name}'. Available: {', '.join(cp.PAGES)}")
            return 2
        data = cp.build_page_export(name)
        cp.write(data, out)
        n = sum(len(r) for r in data["page"]["controls"].values())
        print(f"{out}: page '{data['page']['name']}' with {n} buttons")
        print("Companion: Import/Export → Import → this file → choose the target page (or 'new page') → "
              "link 'scbridge' to your Generic HTTP connection (or create a new one) → import.")
        return 0
    if args.companion_all:
        from . import companion_pages as cp
        from . import companion_vars as cv

        surface = cfg["companion"].get("surface") or ""
        if not surface:
            print("Set companion.surface in config.yaml (the id of your Razer, see Surfaces in Companion)")
            return 2
        merge = cv.read_companion_file(args.merge) if args.merge else None
        data = cp.build_full_export(surface, cv.build_export(build_engine(cfg, None), merge=merge, kept_only=True))
        cp.write(data, args.companion_all)
        print(f"{args.companion_all}: {len(data['pages'])} pages, page trigger, "
              f"{len(data['custom_variables'])} custom variables (the rest comes from the Companion module)")
        print("First: the Companion module (companion-module/README.md), connection named 'scb'.")
        print("Companion: Import/Export → Import → this file → switch on Buttons and Triggers → "
              "'Import Preserving Unselected'. NOT 'Full Reset & Import'. Custom Variables only when "
              "--check says some are missing: it replaces all your custom variables.")
        return 0
    if args.companion_vars:
        logging.basicConfig(level=logging.ERROR)
        return companion_vars(cfg, args.companion_vars, args.merge)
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
