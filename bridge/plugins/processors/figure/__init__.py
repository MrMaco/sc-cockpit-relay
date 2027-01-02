"""Plugin "figure": the panel's block "Body status" (on foot).

A silhouette that lights up with the gear you wear (helmet, core, arms, legs, backpack and undersuit: the
gear_* values from Game.log, which the plugin gamelog reads), its outline in the colour of your health, and
next to it health, oxygen, body temperature, radiation and intoxication (the telemetry). The game sends one
health for the whole body (actor.vitals.health), nothing per arm or leg: the outline is that one value.
Health counts against 100: an injury lowers its top (actor.vitals.health.max, 5.0), and then the block says
you are probably injured (the game names no limb or tier; a top under 100 was only seen with injuries).
The block itself is dash/mod-figure.js; this plugin brings it to the panel (Plugin.blocks).

The figure's shapes come from the game's own models where it can (shapes.py): the body's parts and the
armour you wear (log.gear from the plugin gamelog: classes per slot) as silhouettes seen from the front,
GET /dash/figure?body=male|female, made in a thread of their own and kept in cache/figure/; the block asks
again when figure_rev changes. Without them (no Read the game files yet, a model the reader does not know)
the block draws its own figure for that part.

Log lines (docs/log-codes.md):
  FG01  the lit zones changed (zone names only, never an item's name)
  FG02  once per run, after FG02_S on foot: which of the values came; FAIL without health, oxygen or
        temperature
  FG03  the shapes were made again for what you wear: which came from the game files; FAIL with why not
  FG04  the top of your health went under 100 or changed there (probably injured), or came back to 100

Off: no block on any screen, no shapes and no lines. On by default.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs

from ... import Plugin

log = logging.getLogger("bridge.figure")
ZONES = ("core", "arms", "legs", "undersuit", "backpack")          # the helmet has its own states
VITALS = (("health", "sc_health"), ("oxygen", "sc_o2"), ("temperature", "sc_suit_temp"),
          ("radiation", "sc_radiation"), ("intoxication", "sc_drugs"))
NEEDED = ("health", "oxygen", "temperature")
FG02_S = 20.0
HURT_BELOW = 99.5                     # the top of health under this: probably injured (dash/mod-figure.js the same)
HELMET = {"on": "helmet on", "hand": "helmet in hand", "off": "helmet off", "none": "no helmet"}
SEXES = ("male", "female")
ARMOUR_SLOTS = ("core", "arms", "legs", "helmet")         # the slots that get a shape of their own


def helmet_state(sc_helmet, log_state: str) -> str:
    """on, hand, off or none: the same rule as the gear block (dash/mod-gear.js): sc_helmet says on or not,
    the log where it is when it is not on."""
    log_state = log_state if log_state in HELMET else ""
    if sc_helmet is None or sc_helmet == "":
        return log_state or "none"
    if str(sc_helmet) == "1":
        return "on"
    return log_state if log_state in ("hand", "none") else "off"


def zones_text(gear: dict, sc_helmet) -> str:
    """The lit zones as FG01 says them: 'helmet on, core, arms, legs, undersuit; empty: backpack'."""
    lit = [z for z in ZONES if gear.get(f"gear_{z}")]
    empty = [z for z in ZONES if not gear.get(f"gear_{z}")]
    text = ", ".join([HELMET[helmet_state(sc_helmet, str(gear.get("gear_helmet_state") or ""))], *lit])
    return text + (f"; empty: {', '.join(empty)}" if empty else "")


class Figure(Plugin):
    name = "figure"
    title = "Body status"
    about = ("The panel's block Body status: a figure that lights up with the gear you wear, its outline in the "
             "colour of your health, with oxygen, temperature, radiation and intoxication.")
    blocks = ("figure",)
    block_options = {"figure": {"body": SEXES}}              # a man's or a woman's figure, per screen (edit mode)
    dash_paths = ("figure",)
    wants = {"log.gear": 1}                                  # the classes you wear (plugin gamelog)

    def __init__(self, host) -> None:
        super().__init__(host)
        from .... import config
        from . import shapes

        self.logging = not (host.replay or host.demo)
        cfg = getattr(host, "cfg", None) or {}
        base = Path(config.PROJECT_DIR)
        self._index_file = config.resolve(config.per_channel("cache/sc", cfg.get("channel")), base) / shapes.FILE
        self._cfg = cfg
        self.shapes = shapes.Shapes(config.resolve("cache/figure", base))
        self._started = False                  # the body's shapes once at the start, before any gear is known
        self._classes: dict[str, str] = {}
        self._made: dict = {}                  # {sex: {"body": {part: d}, "armour": {slot: d}}}
        self._rev = 0
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._gear: dict = {}
        self._helmet = None                  # sc_helmet as the core sends it
        self._said = ""                      # the zones FG01 said last
        self._seen: set[str] = set()         # the values that came in this run
        self._foot = False
        self._foot_since: float | None = None
        self._fg02 = False
        self._top: float | None = None       # the top of your health as it came last (sc_health_max)

    def panel(self, values: dict, once: bool) -> None:
        """The gear from Game.log (plugin gamelog sends it to the panel only)."""
        gear = {k: v for k, v in values.items() if k.startswith("gear_")}
        if gear:
            self._gear.update(gear)
            self._zones()

    def values(self, values: dict, once: bool) -> None:
        """The helmet (sc_helmet), on foot or not, and which of the values came."""
        if "sc_helmet" in values:
            self._helmet = values.get("sc_helmet")
            self._zones()
        if "sc_on_foot" in values:
            self._foot = str(values.get("sc_on_foot")) == "1"
        for name, key in VITALS:
            if values.get(key) not in (None, ""):
                self._seen.add(name)
        if "sc_health_max" in values:
            self._health_top(values.get("sc_health_max"))

    def _health_top(self, value) -> None:
        """FG04 when the top of your health goes under 100 or changes there (probably injured: an injury lowers
        it), and when it is back at 100. Nothing when it is not known (4.x sends no top)."""
        try:
            top = float(value)
        except (TypeError, ValueError):
            return
        if top <= 0:
            return
        before, self._top = self._top, top
        if not self.logging:
            return
        if top < HURT_BELOW and (before is None or round(before) != round(top)):
            log.info("FG04 OK - probably injured: your maximum health is %d of 100 (-%d %%)", round(top), round(100 - top))
        elif top >= HURT_BELOW and before is not None and before < HURT_BELOW:
            log.info("FG04 OK - maximum health back to %d: no injury any more", round(top))

    # ------------------------------------------------------------ the shapes from the game's models
    def on_data(self, kind: str, records: list[dict], source: str) -> None:
        """log.gear: the classes per slot; new ones: the shapes are made again (in their own thread)."""
        if kind != "log.gear":
            return
        classes = {str(r.get("slot") or ""): str(r.get("class") or "") for r in records if isinstance(r, dict)}
        with self._lock:
            if classes == self._classes and self._made:
                return
            self._classes = classes
        self._start()

    def _start(self) -> None:
        self._wake.set()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._work, name="figure-shapes", daemon=True)
            self._thread.start()

    def _work(self) -> None:
        while self._wake.is_set():
            self._wake.clear()
            try:
                self._make()
            except Exception:  # noqa: BLE001 - the shapes must never stop the bridge: the drawn figure stays
                log.exception("Body status shapes could not be made")

    def _p4k(self) -> Path | None:
        from .... import config

        gdir = config.game_dir(self._cfg) if self._cfg.get("paths") else None
        return config.find_ci(gdir, "Data.p4k") if gdir else None

    def _make(self) -> None:
        """The silhouettes for what you wear now, for both figures; FG03 says how it went."""
        from . import shapes

        t0 = time.monotonic()
        with self._lock:
            classes = dict(self._classes)
        data = shapes.load(self._index_file)
        p4k = self._p4k()
        why = ""
        if data is None:
            why = "no figure.json (Read the game files)"
        elif p4k is None or not p4k.is_file():
            why = "Data.p4k not found"
        elif p4k.stat().st_size != data.get("p4k_size"):
            why = "Data.p4k changed since the game files were read (a patch?): Read the game files"
        if why:
            with self._lock:
                self._made = {}
                self._rev += 1
            self._tell()
            self._log03(False, why)
            return
        meshes = data.get("meshes") or {}
        armour_index = data.get("armour") or {}
        made: dict = {}
        came, missed = [], []
        for sex in SEXES:
            body = {}
            for part, model in (data.get("body") or {}).get(sex, {}).items():
                d = self.shapes.get(p4k, model, meshes.get(model) or [])
                if d:
                    body[part] = d
            armour = {}
            for slot in ARMOUR_SLOTS:
                cls = classes.get(slot) or ""
                if not cls:
                    continue
                model = (armour_index.get(cls.lower()) or {}).get(sex) or ""
                d = self.shapes.get(p4k, model, meshes.get(model) or []) if model else None
                why = "" if d else "not read" if model else "no model known"
                if d and not shapes.placed(slot, d):
                    d, why = None, "not in place"
                if d:
                    armour[slot] = d
                if sex == "male":
                    (came if d else missed).append(slot if d else f"{slot} ({why})")
            made[sex] = {"body": body, "armour": armour}
        with self._lock:
            self._made = made
            self._rev += 1
        self._tell()
        parts = len(made.get("male", {}).get("body", {}))
        text = (f"body {parts} of {len(shapes.PARTS)} parts; armour from the game files: {', '.join(came) or 'none'}"
                + (f"; drawn: {', '.join(missed)}" if missed else "") + f" ({time.monotonic() - t0:.1f} s)")
        self._log03(parts == len(shapes.PARTS) and not missed, text)

    def _tell(self) -> None:
        """figure_rev to the panel: the block asks for the shapes again."""
        try:
            self.host.to_panel({"figure_rev": self._rev})
        except Exception:  # noqa: BLE001
            pass

    def _log03(self, ok: bool, text: str) -> None:
        if not self.logging:
            return
        if ok:
            log.info("FG03 OK - body status shapes: %s", text)
        else:
            log.warning("FG03 FAIL - body status shapes: %s", text)

    def dash_get(self, name: str, query: str):
        """GET /dash/figure?body=male|female: the silhouettes (SVG paths in mm, viewBox `view`), or 404 (the
        block draws its own figure)."""
        from . import shapes

        sex = (parse_qs(query).get("body") or ["male"])[0]
        sex = sex if sex in SEXES else "male"
        with self._lock:
            made = self._made.get(sex)
            rev = self._rev
        if not made or not made.get("body"):
            return 404, {"error": "no shapes from the game files", "rev": rev}
        return 200, {"view": list(shapes.VIEW), "rev": rev, **made}

    @classmethod
    def game_data(cls, game) -> list[str]:
        """python -m bridge.scdata: where the body's parts and every armour item's models are → figure.json."""
        from . import shapes

        data = shapes.index(game.dc, game.read, game.entry, game.p4k_size, game.build,
                            getattr(game, "db", None))
        body = {sex: len(parts) for sex, parts in data["body"].items()}
        return [f"body status shapes: {body.get('male', 0)} + {body.get('female', 0)} body parts, "
                f"{len(data['armour'])} armour items → {shapes.write(data, game.out_dir)}"]

    def tick(self, now: float) -> None:
        """The first time: the body's shapes (they need no gear). FG02: once per run, after FG02_S on foot."""
        if not self._started:
            self._started = True
            if self._cfg.get("paths"):          # a real bridge (not a test's stand-in host)
                self._start()
        if self._fg02 or not self.logging:
            return
        if not self._foot:
            self._foot_since = None
            return
        if self._foot_since is None:
            self._foot_since = now
        if now - self._foot_since < FG02_S:
            return
        self._fg02 = True
        came = [n for n, _k in VITALS if n in self._seen]
        missing = [n for n, _k in VITALS if n not in self._seen]
        text = f"came: {', '.join(came) or 'none'}" + (f"; not yet: {', '.join(missing)}" if missing else "")
        if any(n in missing for n in NEEDED):
            log.warning("FG02 FAIL - body status values after %d s on foot: %s", FG02_S, text)
        else:
            log.info("FG02 OK - body status values after %d s on foot: %s", FG02_S, text)

    def _zones(self) -> None:
        """FG01 when the lit zones changed, once the log knows your gear."""
        if not self.logging or str(self._gear.get("gear_known")) != "1":
            return
        text = zones_text(self._gear, self._helmet)
        if text != self._said:
            self._said = text
            log.info("FG01 OK - body status: %s", text)


PLUGIN = Figure
