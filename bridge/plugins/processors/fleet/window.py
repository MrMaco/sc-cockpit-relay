"""The fleet page: the setup window's side of it (/fleet, dash/fleet.*).

The setup window (bridge/setup.py) serves the page while this plugin is on and passes /api/fleet/... to
Window, made once per window: also while the bridge is stopped. What it reads: cache/fleet.json (its own),
cache/fleet-seen.json (what the plugin saw while the bridge ran), the game's vehicle names (global.ini
from python -m bridge.scdata) and which vehicles are in the game at all (vehicles.json, the same run). What it writes: cache/fleet.json and cache/fleet-loaners.json (RSI's loaner list), and when you press
Export for myfleet.gg exports/fleet-myfleet.json (export_rows: your fleet as a HangarXPLOR shiplist).
An import goes through the source plugins that are on (Plugin.imports, read_file): the file itself is not
kept. The loaner list comes from a source plugin that is on, only when you press its button (Plugin.fetches,
fetch: the plugin loaners asks RSI's support site), or from a saved copy of that page you import.
"""
from __future__ import annotations

import logging
from pathlib import Path

from . import store

log = logging.getLogger("bridge.fleet")

EXPORT_FILE = "fleet-myfleet.json"
EXPORT_KINDS = ("pledged", "loaner", "bought", "earned")     # pledged always; the rest when ticked


def plain(text: str) -> str:
    """A name without accents, the rest as it is: Hyūn is Hyun, Golem Teach's stays."""
    import unicodedata

    t = unicodedata.normalize("NFKD", str(text or "").strip())
    return unicodedata.normalize("NFC", "".join(c for c in t if not unicodedata.combining(c)))


def export_rows(state: dict, want: dict, match=None) -> tuple[list[dict], dict[str, int]]:
    """Your fleet as a HangarXPLOR shiplist (shiplist.json: a list of ships with name, ship_code, ship_name,
    pledge_name, entity_type), the file myfleet.gg imports: it finds a ship by ship_code, else by name, and
    takes ship_name as your own name for it when that differs (read from its page's code, 02-01-2027).
    want: the kinds to take beside pledged (loaner, bought, earned); rented and others never. Loaners are the
    ships of kind loaner and the ones your pledges give that you do not own. match(code, name): the game's
    class for a name, for a loaner from RSI's list. Nothing else goes in: no prices, dates or numbers.
    The ship's name goes without accents (myfleet.gg knows Hyun, not Hyūn); your own name stays as it is."""
    rows: list[dict] = []
    counts = dict.fromkeys(EXPORT_KINDS, 0)

    def add(kind: str, name: str, code: str, custom: str = "", pledge: str = "") -> None:
        name, code = plain(name), (code or "").strip()
        if not name and not code:
            return
        name = name or code.split("_", 1)[-1].replace("_", " ")
        row = {"name": name, "ship_code": code, "ship_name": (custom or "").strip() or name,
               "entity_type": "ship", "pledge_name": pledge or ""}     # HangarXPLOR always has both keys
        if code and "_" in code:
            row["manufacturer_code"] = code.split("_", 1)[0].upper()
        rows.append(row)
        counts[kind] += 1

    for s in state.get("ships") or []:
        kind = s.get("kind")
        if kind in EXPORT_KINDS and (kind == "pledged" or want.get(kind)):
            add(kind, s.get("name", ""), s.get("code") or "", s.get("custom", ""),
                s.get("pledge", "") if kind == "pledged" else "")
    if want.get("loaner"):
        for r in (state.get("loaners") or {}).get("ships") or []:
            if not r.get("owned"):
                add("loaner", r.get("name", ""), (match("", r.get("name", "")) if match else "") or "")
    return rows, counts


class Window:
    def __init__(self, setup) -> None:
        self.setup = setup                  # bridge/setup.py Setup: config, language, project
        self._store: store.FleetStore | None = None
        self._names: tuple | None = None
        self._game = None                   # scgeom.GameModels on vehicles.json, for which ships are in the game
        self._models = None                 # bridge.models.ModelCache for a ship's model (the plugin models on)

    # ------------------------------------------------------------ /api/fleet/...
    def get(self, path: str, query: dict) -> dict:
        if path == "":
            return self.state()
        if path == "model":
            return self.model(str(query.get("ship") or ""))
        if path == "ship":
            return self.ship(str(query.get("ship") or ""))
        raise LookupError(path)

    def post(self, path: str, body: dict) -> dict:
        if path == "import":
            return self.import_loaners(body) if body.get("kind") == "fleet.loaner" else self.import_file(body)
        if path == "loaners":
            return self.fetch_loaners()
        if path == "ship":
            return self.change_ship(body)
        if path == "answer":
            return self.answer(body)
        if path == "fit":
            return self.save_fit(body)
        if path == "export":
            return self.export(body)
        raise LookupError(path)

    # ------------------------------------------------------------ files
    def store(self) -> store.FleetStore:
        if self._store is None:
            self._store = store.FleetStore(store.fleet_path(self.setup.project))
        return self._store

    def names(self) -> store.Names:
        """The game's vehicle names (global.ini of the channel, else LIVE's); read again when it changed."""
        from ....config import per_channel
        from ....ships import load_vehicle_names

        project = Path(self.setup.project)
        ini = project / per_channel("cache/sc", self.setup.cfg().get("channel")) / "global.ini"
        if not ini.exists():
            ini = project / "cache" / "sc" / "global.ini"
        try:
            key = (str(ini), ini.stat().st_mtime_ns)
        except OSError:
            key = (str(ini), 0)
        if self._names is None or self._names[0] != key:
            self._names = (key, store.Names(load_vehicle_names(ini) if key[1] else {}))
        return self._names[1]

    def in_game(self) -> set[str] | None:
        """The vehicle classes in your game files (vehicles.json from python -m bridge.scdata, of the channel,
        else LIVE's), or None when there is none: then no ship is called not in the game."""
        from ....config import per_channel
        from ....scgeom import FILE, GameModels

        project = Path(self.setup.project)
        index = project / per_channel("cache/sc", self.setup.cfg().get("channel")) / FILE
        if not index.exists():
            index = project / "cache" / "sc" / FILE
        if self._game is None or self._game.index_file != index:
            self._game = GameModels(index, lambda: None)
        return self._game.classes()

    def _cache_file(self, name: str) -> Path:
        """A file in cache/sc of the channel, else LIVE's."""
        from ....config import per_channel

        project = Path(self.setup.project)
        own = project / per_channel("cache/sc", self.setup.cfg().get("channel")) / name
        return own if own.exists() else project / "cache" / "sc" / name

    # ------------------------------------------------------------ a ship's model and what is known of it
    def model(self, ship: str) -> dict:
        """GET /api/fleet/model?ship=<class>: the ship's model as the panel's model block gets it (dash/model.js
        asks it here when the fleet page sets ShipModel's base), from the same files (bridge/models.py: your own
        in models/, else the game's own through vehicles.json, kept in cache/models/). Only while the plugin
        models is on: off, nothing opens Data.p4k for a model. No model: LookupError (a 404)."""
        from .... import config, plugins
        from ....models import ModelCache
        from ....scgeom import FILE, GameModels

        cfg = self.setup.cfg()
        if not ship or not plugins.is_on(cfg, "models"):
            raise LookupError(ship)
        if self._models is None:
            project = Path(self.setup.project)

            def data_p4k():
                gdir = config.game_dir(cfg)
                return config.find_ci(gdir, "Data.p4k") if gdir else None

            own = project / ((cfg.get("dash") or {}).get("models") or "models")
            self._models = ModelCache(own, project / "cache" / "models",
                                      game=GameModels(self._cache_file(FILE), data_p4k))
        try:
            m = self._models.get(ship)
        except Exception as err:  # noqa: BLE001 - a bad file must not break the page
            raise LookupError(f"{ship}: {err}") from None
        if m is None:
            raise LookupError(ship)
        return {"file": m["file"], "edges": m["edges"],
                **{k: m[k] for k in ("source", "name", "faces", "parts", "part_faces", "nozzles", "poses") if m.get(k)}}

    def ship(self, ship: str) -> dict:
        """GET /api/fleet/ship?ship=<class>: what is known of a vehicle class: the game's name, kind and size
        (vehicles.json), when you last sat in one and the weapons the telemetry named then (cache/fleet-seen.json),
        and its factory loadout (cache/sc/loadouts.json; not what is on your own ship). Logs FL02 in
        logs/setup.log: whether there was a model and a factory loadout, and from when."""
        from .... import plugins
        from ....loadout import load_names
        from ....weapons import weapon_label, weapon_size
        from . import loadouts

        if not ship:
            raise ValueError("Which ship?")
        self.in_game()                                   # self._game on the vehicles.json of the channel
        found = self._game.find(ship) if self._game is not None else None
        cls, vehicle = (found[0], found[1]) if found else (ship, {})
        seen = store.read_seen(store.seen_path(self.setup.project))["seen"]
        entry = seen.get(cls.lower()) or seen.get(ship.lower()) or next(
            (v for k, v in seen.items() if store.same_class(k, cls.lower())), {})
        names = load_names(self._cache_file("global.ini"))
        weapons = [{"name": weapon_label(w, names), "size": weapon_size(w), "count": int(n)}
                   for w, n in entry.get("weapons") or [] if isinstance(w, str)]
        lo = loadouts.load(self._cache_file(loadouts.FILE)) or {}
        fitted = lo.get("vehicles") or {}           # the page asks by the fleet's class, in lower case
        loadout = fitted.get(cls) or next((v for k, v in fitted.items() if k.lower() == cls.lower()), None)
        models_on = plugins.is_on(self.setup.cfg(), "models")
        self._log_window(cls, models_on, lo, loadout, entry.get("armed") or "")
        return {"class": cls, "name": self.names().label_of(cls) or vehicle.get("name") or ship,
                "kind": vehicle.get("kind") or "", "box": vehicle.get("box") or None,
                "known": bool(found), "first": entry.get("first") or "", "last": entry.get("last") or "",
                "weapons": weapons, "armed": entry.get("armed") or "",
                "loadout": loadout, "loadouts": bool(lo), "build": lo.get("build") or "",
                "model": models_on, **self.fit_of(cls)}

    # ------------------------------------------------------------ the parts you choose (power-fit.json)
    def _parts(self) -> dict:
        from . import parts

        return parts.load(self._cache_file(parts.FILE)) or {}

    def _vehicle_parts(self, data: dict, cls: str) -> tuple[str, dict] | None:
        vehicles = data.get("vehicles") or {}
        key = cls if cls in vehicles else next((k for k in vehicles if k.lower() == cls.lower()), None)
        return (key, vehicles[key]) if key else None

    def fit_path(self) -> Path:
        from ....shippower import FIT_FILE

        return Path(self.setup.project) / FIT_FILE

    def fit_of(self, cls: str) -> dict:
        """For the model window: the ship's component slots, each with the components that fit it and the one
        chosen (your saved fit, else the factory's), and your saved fit's numbers. Nothing without parts.json."""
        from ....shippower import read_fit
        from . import parts

        data = self._parts()
        found = self._vehicle_parts(data, cls) if data else None
        if not found:
            return {"parts": None, "parts_file": bool(data)}
        key, vehicle = found
        catalogue = data.get("parts") or {}
        saved = read_fit(self.fit_path())["ships"].get(key) or next(
            (v for k, v in read_fit(self.fit_path())["ships"].items() if k.lower() == key.lower()), None)
        chosen = (saved or {}).get("parts") or {}
        slots = []
        order = {k: i for i, k in enumerate(parts.KINDS)}            # the power plant first
        for slot in sorted(vehicle.get("slots") or [], key=lambda s: (order.get(s.get("type"), 99), s["port"])):
            opts = parts.options(slot, catalogue)
            slots.append({**slot, "chosen": chosen.get(slot["port"], slot.get("factory") or ""),
                          "options": [{"class": c, **{k: catalogue[c].get(k) for k in
                                                      ("name", "size", "grade", "made", "used", "least")}}
                                      for c in opts]})
        factory = parts.fit_numbers(vehicle, catalogue, {})
        return {"parts": {"class": key, "slots": slots, "factory": factory,
                          "fit": {k: v for k, v in saved.items() if k != "parts"} if saved else None}}

    def export(self, body: dict) -> dict:
        """POST /api/fleet/export {loaner, bought, earned: true to take them}: your fleet for myfleet.gg →
        exports/fleet-myfleet.json (export_rows), written anew each time. Logs FL04 in logs/setup.log."""
        import json

        want = {k: body.get(k) is True for k in EXPORT_KINDS[1:]}
        path = Path(self.setup.project) / "exports" / EXPORT_FILE
        try:
            names = self.names()
            rows, counts = export_rows(self.state(), want, lambda code, name: names.match(code, name))
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except (OSError, ValueError) as err:
            log.warning("FL04 FAIL - fleet export not written: %s", err)
            raise ValueError(f"The export could not be written: {err}") from None
        said = ", ".join(f"{k} {n}" for k, n in counts.items() if k == "pledged" or want.get(k))
        log.info("FL04 OK - fleet export for myfleet.gg: %d ships (%s), in exports/%s", len(rows), said, EXPORT_FILE)
        return {"file": str(path), "ships": len(rows), "counts": counts}

    def save_fit(self, body: dict) -> dict:
        """POST /api/fleet/fit {ship, parts: {port: class or ''}, total: what your MFD shows or null}: the power
        with those parts → cache/power-fit.json (the old file first to backups/power-fit/ with date and time).
        Logs FL03 in logs/setup.log; the bridge uses it from the next time you board that ship."""
        import datetime as dt
        import json
        import shutil

        from ....shippower import FIT_VERSION, read_fit
        from . import parts

        cls = str(body.get("ship") or "")
        try:
            data = self._parts()
            found = self._vehicle_parts(data, cls) if data else None
            if not found:
                raise ValueError("No component slots for this ship: press Read the game files in the setup window.")
            key, vehicle = found
            catalogue = data.get("parts") or {}
            wanted = body.get("parts") if isinstance(body.get("parts"), dict) else {}
            choices: dict[str, str] = {}
            for slot in vehicle.get("slots") or []:
                c = wanted.get(slot["port"], slot.get("factory") or "")
                c = str(c or "")
                if c and c not in parts.options(slot, catalogue):
                    raise ValueError(f"{c} does not fit {slot['port']}.")
                choices[slot["port"]] = c
            total = body.get("total")
            if total in (None, ""):
                total = None
            elif isinstance(total, bool) or not isinstance(total, (int, float, str)) or not str(total).isdigit() \
                    or not 0 < int(total) <= 999:
                raise ValueError("The total is a whole number of segments, as your MFD shows it (1 to 999).")
            else:
                total = int(total)
            numbers = parts.fit_numbers(vehicle, catalogue, choices, total)
            path = self.fit_path()
            if path.exists():
                stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                back = Path(self.setup.project) / "backups" / "power-fit" / f"power-fit-{stamp}.json"
                back.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, back)
            fit = read_fit(path)
            saved = dt.datetime.now().astimezone().isoformat(timespec="seconds")
            fit["ships"] = {k: v for k, v in fit["ships"].items() if k.lower() != key.lower()}
            fit["ships"][key] = {**numbers, "parts": choices, "mfd_total": total, "saved": saved}
            fit["version"] = FIT_VERSION
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(fit, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except (ValueError, OSError) as err:
            log.warning("FL03 FAIL - fit not saved for %s: %s", cls or "?", err)
            raise ValueError(str(err)) from None
        plants = [catalogue[c]["name"] for p, c in choices.items() if c and catalogue.get(c, {}).get("type") == "PowerPlant"]
        changed = sum(1 for s in vehicle.get("slots") or [] if choices[s["port"]] != (s.get("factory") or ""))
        said = ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in numbers.items() if isinstance(v, list))
        log.info("FL03 OK - fit saved: %s total %d%s (%s), %s; %d of %d slots not the factory part", key,
                 numbers["total"], " (your MFD)" if total else "", ", ".join(plants) or "no power plant", said,
                 changed, len(vehicle.get("slots") or []))
        return {"saved": fit["ships"][key], **self.fit_of(key)}

    def _log_window(self, cls: str, models_on: bool, lo: dict, loadout, armed: str) -> None:
        """FL02: the model window was asked; FAIL when it has no model or no factory loadout (with why).
        The model is made here already (the page asks it right after, from the cache). Class names only."""
        import datetime as dt

        model, ok = "no model (plugin Ship models off)", False
        if models_on:
            try:
                m = self.model(cls)
                model, ok = ("model from the game files" if m.get("source") == "game" else "own model file"), True
                hull = len(m.get("faces") or ()) // 9
                parts = sum(len(f) for f in (m.get("part_faces") or {}).values()) // 9
                model += f" (filled: {hull} triangles for the hull, {parts} for its parts)" if hull else " (lines only)"
            except LookupError:
                model = "no model (no own file and none from the game files: a generic shape)"
        if not lo:
            factory = "no factory loadout (Read the game files)"
            ok = False
        elif loadout is None:
            factory = "the game files have no factory loadout for it"
            ok = False
        else:
            made = lo.get("made")
            when = dt.datetime.fromtimestamp(made).strftime("%Y-%m-%d %H:%M") if isinstance(made, (int, float)) else "?"
            factory = f"factory loadout of {when}"
        try:
            seen = dt.datetime.fromisoformat(armed.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
            weapons = f"weapons seen {seen}"
        except ValueError:
            weapons = "weapons not seen yet"
        if ok:
            log.info("FL02 OK - model window %s: %s, %s, %s", cls, model, factory, weapons)
        else:
            log.warning("FL02 FAIL - model window %s: %s, %s, %s", cls, model, factory, weapons)

    # ------------------------------------------------------------ what the page asks
    def state(self) -> dict:
        """Every ship with its kind and where it came from, the ships seen in the game that are not in your
        fleet yet, and how many the game lists for you."""
        from .... import plugins

        mine = self.store().snapshot()
        seen = store.read_seen(store.seen_path(self.setup.project))
        names = self.names()
        flown = set(seen["seen"])
        # a class you sat in goes by its game name and by its code without the maker (anvl_c8r_pisces:
        # C8R Pisces), so a ship without a code is known by its name
        called = {k: {store.norm(self.label(k, seen)), store.norm(k.split("_", 1)[-1])} - {""} for k in flown}

        def same(key: str, game: str, own: set[str]) -> bool:
            return store.same_class(key, game) or bool(called.get(key, set()) & own)

        vehicles = self.in_game()

        def in_game(flew: bool, *classes: str) -> bool | None:
            """In your game files: flown, or its class (or a variant of it) is there. None: cannot tell."""
            if flew:
                return True
            found = {c for c in classes if c}
            if vehicles is None or not found:
                return None
            return any(c in vehicles or any(k.startswith(c + "_") for k in vehicles) for c in found)

        lent = store.read_loaners(store.loaners_path(self.setup.project))
        rows = (lent or {}).get("rows") or []
        ships = []
        mine_all: list[tuple[str, set[str]]] = []   # (game class, names) of your ships
        for s in mine["ships"]:
            # the game's class, else HangarXPLOR's code: the telemetry often sends that one (ANVL_C8R_Pisces)
            game = names.match(s["code"], s["name"]) or s["code"].strip().lower()
            own = {store.norm(s["name"]), store.norm(s["custom"])} - {""}
            mine_all.append((game, own))
            flew = any(same(k, game, own) for k in flown)
            ship = {**s, "game": game, "flown": flew,
                    "in_game": in_game(flew, game, s["code"].strip().lower(), names.match("", s["name"]))}
            if rows and s["kind"] == "pledged":          # a pledge the list names: what you fly for it
                row = store.loaner_row(rows, [s["name"], s["custom"], (names.label_of(game) if game else "") or ""])
                if row:
                    ship["loaners"] = row["loaners"]
            ships.append(ship)

        def in_fleet(key: str, label: str) -> bool:
            names_of = called.get(key) or ({store.norm(label)} - {""})
            return any(store.same_class(key, g) or bool(names_of & own) for g, own in mine_all)

        for key, kind in mine["answers"].items():
            if kind == "ignore" or in_fleet(key, self.label(key, seen)):        # an import has it now
                continue
            ships.append({"id": "g:" + key, "name": self.label(key, seen), "code": key, "kind": kind,
                          "custom": "", "pledge": "", "source": "game", "game": key, "flown": key in flown,
                          "in_game": True})
        # the loaners your pledges give (they do not stack: one of each), and which pledges give them
        lent_ships: dict[str, dict] = {}
        owned_words = {store.ship_words(s["name"]) for s in ships if s["kind"] != "others"}
        for s in ships:
            for name in s.get("loaners") or []:
                row = lent_ships.setdefault(store.norm(name), {"name": name, "from": [], "owned": False})
                row["from"].append(s["custom"] or s["name"])
                row["owned"] = row["owned"] or store.ship_words(name) in owned_words
        loaner_ships = sorted(lent_ships.values(), key=lambda r: r["name"].lower())
        lent_words = {store.ship_words(r["name"]) for r in loaner_ships}
        ask = []
        for key, v in sorted(seen["seen"].items()):
            label = self.label(key, seen)
            if key in mine["answers"] or in_fleet(key, label):
                continue
            hint = "loaner" if store.ship_words(label) in lent_words else ""
            ask.append({"key": key, "name": label, "first": v.get("first") or "", "last": v.get("last") or "",
                        "hint": hint})
        # what the game lists for you: the vehicles that are in it (not a concept you pledged for), and the
        # loaners your pledges give that you do not own as well
        counted = sum(1 for s in ships if s["kind"] in store.COUNTED and s["in_game"] is not False)
        counted += sum(1 for r in loaner_ships if not r["owned"])
        concepts = sum(1 for s in ships if s["in_game"] is False)
        sources = [{"id": c.name, "title": c.title, "file": c.imports["fleet.ship"]}
                   for c in plugins.importers("fleet.ship", self.setup.cfg())]
        off = [{"id": c.name, "title": c.title} for c in plugins.importers("fleet.ship")
               if c.name not in {s["id"] for s in sources}]
        fetchers = [{"id": c.name, "title": c.title, "from": c.fetches["fleet.loaner"]}
                    for c in plugins.fetchers("fleet.loaner", self.setup.cfg())]
        loaners = {"can": bool(fetchers), "sources": fetchers,
                   "off": [{"id": c.name, "title": c.title} for c in plugins.fetchers("fleet.loaner")
                           if c.name not in {f["id"] for f in fetchers}],
                   "fetched": (lent or {}).get("fetched") or "", "updated": (lent or {}).get("updated") or "",
                   "build": (lent or {}).get("build") or "", "rows": len(rows),
                   "ships": loaner_ships}
        return {"language": self.setup.language(), "ships": ships, "ask": ask, "listed": seen["listed"],
                "loaners": loaners,
                "counted": counted, "concepts": concepts, "vehicles": vehicles is not None, "imported": mine["imported"], "sources": sources, "sources_off": off,
                "kinds": list(store.KINDS), "stays": list(store.STAYS), "names": bool(names.classes)}

    def label(self, key: str, seen: dict) -> str:
        """The game's name for a vehicle class you sat in."""
        cls = (seen["seen"].get(key) or {}).get("class") or key
        return self.names().label_of(cls) or cls

    def import_file(self, body: dict) -> dict:
        """A file from a hangar export: the plugin that reads it hands over the ships; they replace that
        plugin's ships from before."""
        from .... import plugins

        text, name = body.get("text"), str(body.get("name") or "")[:200]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("That file is empty.")
        source, records = plugins.import_file("fleet.ship", name, text, self.setup.cfg())
        if not records:
            raise ValueError("That file has no ships.")
        before = [s for s in self.store().snapshot()["ships"] if s["source"] == source]
        records = store.resolve(store.remember(records, before), self.names())    # ships without a code
        unknown = sum(1 for r in records if not r.get("code"))
        added = self.store().replace(source, records)
        return {"source": source, "added": added, "unknown": unknown, **self.state()}

    def fetch_loaners(self) -> dict:
        """Get the loaner list button: a source plugin that is on fetches it now (the plugin loaners asks RSI's
        support site); it replaces the list from before."""
        from .... import plugins

        source, records = plugins.fetch_data("fleet.loaner", self.setup.cfg())
        data = store.write_loaners(store.loaners_path(self.setup.project), source, records)
        state = self.state()
        return {"loaned": len(data["rows"]), **self.loaner_check(state), **state}

    def loaner_check(self, state: dict) -> dict:
        """With the plugin checks on (a test set-up): LN02 in logs/setup.log, how many of your pledges the list
        gives a loaner, and the same for the message on the page. Without it: nothing."""
        from .... import plugins

        known = plugins.known().get("checks")
        if known is None or not plugins.on(self.setup.cfg(), known):
            return {}
        pledges = [s for s in state["ships"] if s["kind"] == "pledged"]
        given = sum(1 for s in pledges if s.get("loaners"))
        ships = len(state["loaners"]["ships"])
        if given:
            log.info("LN02 OK - loaner list saved: %d of your %d pledges have loaners (%d ships)",
                     given, len(pledges), ships)
        else:
            log.warning("LN02 FAIL - loaner list saved, but none of your %d pledges is on it", len(pledges))
        return {"check": {"pledges": given, "of": len(pledges), "ships": ships}}

    def import_loaners(self, body: dict) -> dict:
        """A saved copy of the loaner list's page, read by a source plugin that is on."""
        from .... import plugins

        text, name = body.get("text"), str(body.get("name") or "")[:200]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("That file is empty.")
        source, records = plugins.import_file("fleet.loaner", name, text, self.setup.cfg())
        data = store.write_loaners(store.loaners_path(self.setup.project), source, records)
        return {"loaned": len(data["rows"]), **self.state()}

    def change_ship(self, body: dict) -> dict:
        """op add (name, kind), kind (id, kind), remove (id; only ships you added)."""
        st, op = self.store(), body.get("op")
        if op == "add":
            st.add(str(body.get("name") or ""), str(body.get("kind") or ""))
        elif op == "kind":
            sid = str(body.get("id") or "")
            if sid.startswith("g:"):
                st.answer(sid[2:], str(body.get("kind") or ""))
            else:
                st.set_kind(sid, str(body.get("kind") or ""))
        elif op == "remove":
            sid = str(body.get("id") or "")
            if sid.startswith("g:"):
                st.answer(sid[2:], None)
            else:
                st.remove(sid)
        else:
            raise ValueError("op must be add, kind or remove.")
        return self.state()

    def answer(self, body: dict) -> dict:
        """A ship seen in the game that is not in your fleet: one of the kinds, or ignore (or null: ask again)."""
        kind = body.get("kind")
        self.store().answer(str(body.get("key") or ""), None if kind is None else str(kind))
        return self.state()
