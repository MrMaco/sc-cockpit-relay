"""The inventory page (/stock, dash/stock.*): what you hold, as you fill it in.

    GET  /api/stock/state[?opened=1]        your lots (each with its place in the game's places: at, or pick: why
                                            it has none), and the materials and items the recipes use and
                                            contracts give or ask for (for the form); opened: the page opened (ST08)
    GET  /api/stock/places                  the game's places for choosing where a lot is (places.json: system ->
                                            station, planet or moon -> place), or places: null without it
    POST /api/stock/lot   {op: add|change|remove, id, kind, what, name, amount, quality, where, place}
    POST /api/stock/use   {used: [{id, amount}], made, name, chosen, channel}   Made one in the crafting window:
                                            what one craft took off, and what it made onto your lots
    POST /api/stock/uncraft {id, channel}   take a Made one back (when you did not make it after all)
    POST /api/stock/line  {op: put|remove, id, what, name, quality, amount, where}   a line of the materials list
    POST /api/stock/home  {where, only, sure} | {op: cancel}   your home: remembered, or everything moved there
Every change to your lots is also an entry of the History (history.py; the state has the newest).
    GET  /api/stock/contracts?opened=1      From your contracts (contracts.py): what the contracts in your logs
                                            give, before you count them; after that the new ones are counted now
    POST /api/stock/contracts {op: past}    Count my past contracts
    POST /api/stock/contracts {op: undo, id}  take an entry back

Reads crafting.json for the names of the materials and items (from the plugin crafting, when it is there), the
game's logs (bridge/gamefiles.py) and what contracts give (contract.effects, from the plugins missions and wikelo
when they are on); writes cache/stock.json, cache/stock-contracts.json and, once, a backup of your lots
(backups/stock/). Log lines in logs/setup.log (docs/log-codes.md): ST01 what the logs say and what was counted,
ST02 Count my past contracts and Undo, ST03 a line of the materials list saved or removed, ST04 everything to
your home, ST05 the crafting window's Made one: what one craft took off and what it made (a backup of your lots
before the first one while the setup window is open), ST06 a lot added, changed or removed with the form, ST08
the places of your lots when the page opens.

Where a lot is: a place the page sends (place, its id in cache/sc/places.json) is checked against the game's
places; else the place you typed (where) gets its id when exactly one station or place has that name (places.py
Finder), in the game's spelling. Without places.json (the game files not read for that channel) nothing is
found and nothing is marked. ST03 to ST06 write the place's path after it ("at Levski (Nyx › Levski)") or
"(choose a place)".
"""
from __future__ import annotations

import json
import logging
import threading
import uuid
from pathlib import Path

from contextlib import contextmanager

from . import contracts, history, places, store

log = logging.getLogger("bridge.stock")
SHOWN = 40                              # entries the page gets, the latest first


class Window:
    def __init__(self, setup):
        self.setup = setup
        self._stores: dict[str, store.StockStore] = {}
        self._names = (None, None)
        self.logs = contracts.Logs()
        self._journals: dict[str, contracts.Journal] = {}
        self.counting = threading.Lock()        # one count at a time: the page can ask twice at once
        self._backed: set[str] = set()          # channels whose lots were copied before the first change by hand
        self._backed_craft: set[str] = set()    # … before the first Made one (the crafting window)
        self._histories: dict[str, history.History] = {}
        self._places: dict[str, tuple] = {}     # channel -> (places.json and its time, its Finder or None)

    def channel(self, asked=None) -> str:
        """The channel of the setup, or the one asked for when it is LIVE or PTU (the crafting window's)."""
        ch = str(asked or "").strip().upper()
        return ch if ch in ("LIVE", "PTU") else str(self.setup.cfg().get("channel") or "LIVE").upper()

    def store(self, ch: str | None = None) -> store.StockStore:
        p = store.store_path(self.setup.project, ch or self.channel())
        if str(p) not in self._stores:
            self._stores[str(p)] = store.StockStore(p)
        return self._stores[str(p)]

    def finder(self, ch: str) -> places.Finder | None:
        """The game's places for the channel (cache/sc/places.json, cache/sc-PTU/ … for PTU; read again when it
        changed), or None when the game files were not read for it."""
        from ....config import per_channel

        f = Path(self.setup.project) / per_channel("cache/sc", ch) / places.FILE
        try:
            key = (str(f), f.stat().st_mtime_ns)
        except OSError:
            self._places.pop(ch, None)
            return None
        if self._places.get(ch, (None,))[0] != key:
            data = places.load(f)
            self._places[ch] = (key, places.Finder(data) if data else None)
        return self._places[ch][1]

    def placed(self, ch: str, body: dict) -> dict:
        """body with where and place from the game's places: the place the page sent (its id, checked; ValueError
        when places.json does not have it), else the one place named as you typed it, else no id. A body without
        where or place stays as it is."""
        if "where" not in body and "place" not in body:
            return body
        f = self.finder(ch)
        key = store._text(body.get("place"), 60)
        if key and (f is None or key not in f.by_id):
            raise ValueError("That place is not in the game's places: Read the game files again.")
        if not key and f is not None:
            key = f.find(body.get("where"))[0]
        if key:
            return {**body, "where": f.by_id[key]["name"], "place": key}
        return {**body, "place": ""}

    def _spot(self, ch: str | None, r: dict) -> str:
        """After a place in a log line: " (Nyx › Levski)", " (choose a place)", or "" without places.json."""
        f = self.finder(ch) if ch else None
        if f is None:
            return ""
        key = f.of(r)[0]
        return f" ({f.path(key)})" if key else " (choose a place)"

    def names(self, ch: str | None = None) -> dict:
        """The materials and items the recipes use, from crafting.json: {"materials": [{id, name, used}],
        "items": [{id, name, used}]} (used: in how many recipes); empty without the game data."""
        from ....config import per_channel

        own = Path(self.setup.project) / per_channel("cache/sc", ch or self.channel()) / "crafting.json"
        f = own if own.exists() else Path(self.setup.project) / "cache" / "sc" / "crafting.json"
        try:
            key = (str(f), f.stat().st_mtime_ns)
        except OSError:
            return {"materials": [], "items": []}
        if self._names[0] != key:
            try:
                game = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                game = {}
            used: dict[str, set] = {}               # "m:Copper" / "i:salvage_part_01" -> the recipes that take it
            items: dict[str, str] = {}
            for bp, b in (game.get("blueprints") or {}).items():
                for s in b.get("slots") or []:
                    if s.get("material"):
                        used.setdefault(f"m:{s['material']}", set()).add(bp)
                    elif s.get("item"):
                        items.setdefault(s["item"], s.get("item_name") or s["item"])
                        used.setdefault(f"i:{s['item']}", set()).add(bp)
            mats = sorted(({"id": k, "name": (v or {}).get("name") or k, "used": len(used.get(f"m:{k}", ()))}
                           for k, v in (game.get("materials") or {}).items()), key=lambda r: r["name"].lower())
            self._names = (key, {"materials": mats, "items": sorted(
                ({"id": k, "name": v, "used": len(used.get(f"i:{k}", ()))} for k, v in items.items()),
                key=lambda r: r["name"].lower())})
        return self._names[1]

    def get(self, path: str, query: dict) -> dict:
        if path == "state":
            return self.state(self.channel(query.get("channel")) if query.get("channel") else None,
                              str(query.get("opened") or "") == "1")
        if path == "contracts":
            return self.contracts(self.channel(query.get("channel")), str(query.get("opened") or "") == "1")
        if path == "places":
            return self.places(self.channel(query.get("channel")))
        raise LookupError(path)

    def places(self, ch: str) -> dict:
        """The game's places for the page's three lists (once per visit: about 70 kB), as places.json has them;
        places: None when the game files were not read for the channel."""
        from ....config import per_channel

        data = places.load(Path(self.setup.project) / per_channel("cache/sc", ch) / places.FILE)
        if data is None:
            return {"channel": ch, "places": None}
        return {"channel": ch, "places": {"build": data.get("build", ""), "made": data.get("made", ""),
                                          "systems": data.get("systems") or []}}

    # ---------------------------------------------------------------- History (history.py)
    def history(self, ch: str) -> history.History:
        p = history.history_path(self.setup.project, ch)
        if str(p) not in self._histories:
            self._histories[str(p)] = history.History(p)
        return self._histories[str(p)]

    @contextmanager
    def tracked(self, ch: str, how: str, title: str = "", n: int = 0, extra: dict | None = None):
        """What the block changes on your lots becomes one entry of the History (nothing when it changed
        nothing; also when it raised half-way, what it did change); extra (filled by the block): a Made one's
        id and changes."""
        st = self.store(ch)
        before = st.lots()
        try:
            yield
        finally:
            self.history(ch).add(how, history.diff(before, st.lots()), title, n, extra)

    def post(self, path: str, body: dict) -> dict:
        ch = self.channel(body.get("channel"))
        st = self.store(ch)
        if path in ("line", "home"):
            with self.tracked(ch, "hand" if path == "line" else "home", store._text(body.get("where"), 60)
                              if path == "home" else ""):
                out = self.line(ch, st, body) if path == "line" else self.home(ch, st, body)
            return {**out, "history": self.history(ch).recent()}           # with this change in it
        if path == "lot":
            done = self.lot(ch, st, body)
            return {**self.state(ch), **done}
        if path == "contracts":
            if body.get("op") == "past":
                return self.count_past(ch)
            if body.get("op") == "undo":
                return self.undo(ch, str(body.get("id") or ""))
            raise ValueError("past or undo")
        if path == "use":
            return {**self.use(ch, st, body), **self.state(ch)}
        if path == "uncraft":
            return {**self.uncraft(ch, st, str(body.get("id") or "")), **self.state(ch)}
        raise LookupError(path)

    def _rows_text(self, rows: list[dict], ch: str | None = None) -> str:
        """What changed per material or item, quality and place (history.diff, or a Made one's changes):
        "Copper q500 -0.03 SCU at Area18 (Stanton › ArcCorp › Area18)"."""
        out = []
        for r in rows:
            unit = "SCU" if r["kind"] == "material" else "pieces"
            q = "" if r.get("quality") is None or (r["kind"] != "material" and not r["quality"]) else f" q{r['quality']}"
            out.append(f"{r['name']}{q} {r['delta']:+g} {unit}" + (f" at {r['where']}" if r.get("where") else "")
                       + self._spot(ch, r))
        return ", ".join(out)

    def use(self, ch: str, st: store.StockStore, body: dict) -> dict:
        """The crafting window's Made one: what one craft used comes off your lots (used: [{id, amount}], the
        lots you chose or the bridge's pick: chosen), and what it made goes on (made: {kind, what, name, amount,
        quality, where}, or none). name: the recipe. A copy of your lots to backups/stock/ before the first one
        while the setup window is open. ST05 in setup.log, also when it is refused."""
        used, made = body.get("used"), body.get("made")
        title = store._text(body.get("name"), 120) or "a recipe"
        if not isinstance(used, list) or len(used) > 100 or (made is not None and not isinstance(made, dict)):
            log.warning("ST05 FAIL - made one (%s): %s: the request names nothing that was used", ch, title)
            raise ValueError("What was used?")
        bk = ""
        if ch not in self._backed_craft:
            bk = self._backup(st)
            self._backed_craft.add(ch)
        extra: dict = {}
        try:
            made = self.placed(ch, made) if made else None
            with self.tracked(ch, "craft", title if body.get("name") else "", 1, extra):
                changes = st.craft(used, made)
                extra.update(id=uuid.uuid4().hex[:12], changes=changes)
        except ValueError as err:
            log.warning("ST05 FAIL - made one (%s): %s: %s", ch, title, err)
            raise
        on = [c for c in changes if c["delta"] > 0]
        log.info("ST05 OK - made one (%s): %s: took off %s; added %s; %s; %d lot%s changed%s", ch, title,
                 self._rows_text([c for c in changes if c["delta"] < 0], ch), self._rows_text(on, ch) if on else "nothing",
                 "lots chosen by you" if body.get("chosen") is True else "the best lots (the bridge's pick)",
                 len(changes), "s" if len(changes) != 1 else "", f"; backup: {bk}" if bk else "")
        return {"changed": len(changes), "entry": extra["id"]}

    def uncraft(self, ch: str, st: store.StockStore, entry_id: str) -> dict:
        """Take a Made one back (only when you did not make it after all): what it took goes back on (a lot that
        ran out comes back), what it made comes off again; once. The same backup rule as Made one. ST05."""
        h = self.history(ch)
        e = h.get(entry_id)
        title = (e or {}).get("title") or "a recipe"
        why = ("no such entry" if e is None or e.get("how") != "craft" else
               f"undone already on {e['undone']}" if e.get("undone") else
               "made before Made one could be undone" if not e.get("changes") else "")
        if why:
            log.warning("ST05 FAIL - made one undone (%s): %s: %s", ch, title, why)
            raise ValueError({"no such entry": "That entry is not there any more.",
                              "made before Made one could be undone":
                                  "This one was made before Made one could be undone: change your lots by hand."}
                             .get(why, "That one is undone already."))
        bk = ""
        if ch not in self._backed_craft:
            bk = self._backup(st)
            self._backed_craft.add(ch)
        with self.tracked(ch, "uncraft", e.get("title") or "", 1):
            n = st.undo(e["changes"])
        h.mark_undone(entry_id)
        back = [{**c, "delta": -c["delta"]} for c in e["changes"]]
        on, off = [c for c in back if c["delta"] > 0], [c for c in back if c["delta"] < 0]
        log.info("ST05 OK - made one undone (%s): %s: put back %s; took off %s; %d lot%s changed%s", ch, title,
                 self._rows_text(on, ch) if on else "nothing", self._rows_text(off, ch) if off else "nothing", n,
                 "s" if n != 1 else "", f"; backup: {bk}" if bk else "")
        return {"done": "undone", "changed": n}

    # ---------------------------------------------------------------- the materials list (lines), your home
    def _line_text(self, r: dict, ch: str | None = None) -> str:
        unit = "SCU" if r["kind"] == "material" else "pieces"
        return (f"{r['name']} q{r['quality']} {r['amount']:g} {unit}" + (f" at {r['where']}" if r["where"] else "")
                + self._spot(ch, r))

    def lot(self, ch: str, st: store.StockStore, body: dict) -> dict:
        """The form: a lot added (a material stacks onto the lot of the same quality and place, as the game stacks
        them), changed, or removed (x). The first change by hand while the setup window is open (here or in the
        materials list) copies your lots to backups/stock/ first. ST06 in setup.log, also when it is refused;
        done: what happened, for the page's message."""
        op = body.get("op")
        what = {"add": "lot added", "change": "lot changed", "remove": "lot removed"}.get(op)
        if what is None:
            log.warning("ST06 FAIL - a lot (%s): not add, change or remove", ch)
            raise ValueError("add, change or remove")
        lot_id = str(body.get("id") or "")
        was = next((r for r in st.lots() if r["id"] == lot_id), None) if op != "add" else None
        named = self._line_text(was, ch) if was else store._text(body.get("name") or body.get("what")) or "?"
        bk = ""
        if ch not in self._backed:
            bk = self._backup(st)
            self._backed.add(ch)
        bk = f"; backup: {bk}" if bk else ""
        try:
            if op != "remove":
                body = self.placed(ch, body)
            with self.tracked(ch, "hand"):
                if op == "add" and body.get("kind", "material") == "material":
                    now, _, into = st.put({k: v for k, v in body.items() if k != "id"})   # stacks, as the game does
                    added = store.lot(body)
                    done = {"how": "merged" if into else "added", "lot": now, "added": added}
                elif op == "add":
                    now = st.add(body)
                    done = {"how": "added", "lot": now, "added": now}
                elif op == "change":
                    now = st.change(lot_id, body)
                    done = {"how": "saved", "lot": now, "was": was}
                else:
                    st.remove(lot_id)
                    done = {"how": "removed", "lot": was}
        except ValueError as err:
            log.warning("ST06 FAIL - %s (%s): %s: %s", what, ch, named, err)
            raise
        if done["how"] == "merged":
            said = (f"{self._line_text(done['added'], ch)} (onto the lot of the same quality and place: now "
                    f"{done['lot']['amount']:g} SCU)")
        elif done["how"] == "added":
            said = f"{self._line_text(done['lot'], ch)} (new)"
        elif done["how"] == "saved":
            said = f"{self._line_text(was, ch)} -> {self._line_text(done['lot'], ch)}"
        else:
            said = self._line_text(was, ch)
        log.info("ST06 OK - %s (%s): %s%s", what, ch, said, bk)
        return {"done": done}

    def _backup(self, st: store.StockStore) -> str:
        """Your lots as they are now, to backups/stock/stock[-PTU]-<date-time>.json ("" when there is no list)."""
        if not st.path.exists():
            return ""
        import shutil
        import time

        out = Path(self.setup.project) / "backups" / "stock" / f"{st.path.stem}-{time.strftime('%Y%m%d-%H%M%S')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(st.path, out)
        return out.relative_to(self.setup.project).as_posix()

    def line(self, ch: str, st: store.StockStore, body: dict) -> dict:
        """A line of the materials list saved (op put: new or changed; it stacks onto a line of the same quality
        and place) or removed (op remove). The first change while the setup window is open copies your lots to
        backups/stock/ first. ST03 in setup.log; the page shows a message."""
        op = body.get("op")
        bk = ""
        if op in ("put", "remove") and ch not in self._backed:
            bk = self._backup(st)
            self._backed.add(ch)
        bk = f"; backup: {bk}" if bk else ""
        if op == "remove":
            lot_id = str(body.get("id") or "")
            was = next((r for r in st.lots() if r["id"] == lot_id), None)
            try:
                st.remove(lot_id)
            except ValueError as err:
                log.warning("ST03 FAIL - line removed (%s): %s", ch, err)
                raise
            log.info("ST03 OK - line removed (%s): %s%s", ch, self._line_text(was, ch) if was else lot_id, bk)
            return {"done": "removed", **self.state(ch)}
        if op != "put":
            raise ValueError("put or remove")
        try:
            now, was, into = st.put(self.placed(ch, {**body, "kind": "material"}))
        except ValueError as err:
            log.warning("ST03 FAIL - line saved (%s): %s: %s", ch, store._text(body.get("name") or body.get("what")), err)
            raise
        how = ("merged" if into else "changed" if was else "new")
        log.info("ST03 OK - line saved (%s): %s (%s%s)%s", ch, self._line_text(now, ch), how,
                 f"; was {self._line_text(was, ch)}" if was and not into else
                 "; went into the line of the same quality and place" if into else "", bk)
        return {"done": how, "lot": now, **self.state(ch)}

    def home(self, ch: str, st: store.StockStore, body: dict) -> dict:
        """Your home: remembered (only: true) or everything moved there too (after a major patch: every lot
        gets that place, the same ones become one; your lots are copied to backups/stock/ first). Another home
        than the one you set asks first (you pick it once per patch): {ask: true} until the page says sure: true,
        or op: cancel. ST04 in setup.log for each step."""
        old = st.home_of()
        if body.get("op") == "cancel":
            log.info("ST04 OK - home change cancelled (%s): stays %s", ch, old or "none")
            return {"done": "cancelled", **self.state(ch)}
        where = store._text(body.get("where"), 60)
        only = bool(body.get("only"))
        what = "home set" if only else "everything to your home"
        if not where:
            log.warning("ST04 FAIL - %s (%s): no place given", what, ch)
            raise ValueError("Type your new home first.")
        try:
            here = self.placed(ch, {"where": where, "place": body.get("place")})
        except ValueError as err:
            log.warning("ST04 FAIL - %s (%s): %s: %s", what, ch, where, err)
            raise
        where, key = here["where"], here["place"]
        spot = self._spot(ch, here)
        changing = bool(old) and store.fold(old) != store.fold(where)
        if changing and not body.get("sure"):
            log.info("ST04 OK - home change asked (%s): from %s to %s; waiting for yes or cancel", ch, old, where)
            return {"ask": True, "home": old, "where": where, "only": only, **self.state(ch)}
        was = f"; home changed from {old}" if changing else ""
        if only:
            st.set_home(where, key)
            log.info("ST04 OK - home set (%s): %s%s%s", ch, where, spot, was)
            return {"done": "set", "where": where, **self.state(ch)}
        bk = self._backup(st) or "none (no list yet)"
        moved, merged = st.home(where, key)
        st.set_home(where, key)
        log.info("ST04 OK - everything to your home (%s): %d lots to %s%s, %d went into another of the same quality%s; "
                 "backup: %s", ch, moved, where, spot, merged, was, bk)
        return {"done": "moved", "moved": moved, "merged": merged, "where": where, "backup": bk, **self.state(ch)}

    def contract_names(self, ch: str) -> tuple[list[str], list[str]]:
        """(materials, items) that contracts give or Wikelo asks for (contract.effects: MG Scrip, Wikelo Favor,
        Carinite …), for the names the form offers besides the recipes' own."""
        from ... import provided_all

        mats: dict[str, str] = {}
        items: dict[str, str] = {}
        for _name, recs in provided_all("contract.effects", self.setup, ch):
            for r in recs:
                for x in list(r.get("gives") or []) + list(r.get("asks") or []):
                    n = store._text(x.get("name"))
                    if n:
                        (mats if x.get("unit") == "scu" else items).setdefault(store.fold(n), n)
        return sorted(mats.values(), key=str.lower), sorted(items.values(), key=str.lower)

    def state(self, ch: str | None = None, opened: bool = False) -> dict:
        """What the page shows. Every lot with its place in the game's places: at (its path, "Nyx › Levski") or
        pick (why it has none: none, unknown, twice, area; "" without places.json). opened: ST08."""
        ch = ch or self.channel()
        f = self.finder(ch)
        lots = []
        for r in self.store(ch).lots():
            key, why = f.of(r) if f is not None else ("", "")
            lots.append({**r, "at": f.path(key) if key else "", "pick": why})
        if opened:
            self._log_places(ch, f, lots)
        totals: dict[tuple, dict] = {}
        for r in lots:
            t = totals.setdefault((r["kind"], r["what"]), {"kind": r["kind"], "what": r["what"], "name": r["name"],
                                                           "amount": 0.0, "best": 0, "lots": 0, "avg": 0, "_qa": 0.0})
            t["amount"] = round(t["amount"] + r["amount"], 4)
            t["best"] = max(t["best"], r["quality"])
            t["lots"] += 1
            t["_qa"] += r["quality"] * r["amount"]
        for t in totals.values():
            t["avg"] = int(round(t.pop("_qa") / t["amount"])) if t["amount"] else 0       # weighted by how much
        names = {k: list(v) for k, v in self.names(ch).items()}
        mats, items = self.contract_names(ch)
        for key, extra in (("materials", mats), ("items", items)):
            known = {store.fold(m["name"]) for m in names[key]} | {store.fold(m["id"]) for m in names[key]}
            names[key] = sorted(names[key] + [{"id": n, "name": n, "used": 0} for n in extra if store.fold(n) not in known],
                                key=lambda m: m["name"].lower())
        return {"language": self.setup.language(), "channel": ch, "lots": lots, "home": self.store(ch).home_of(),
                "home_place": self.store(ch).home_place_of(), "places": f is not None,
                "history": self.history(ch).recent(),
                "totals": sorted(totals.values(), key=lambda t: (t["kind"] != "material", t["name"].lower())), **names}

    @staticmethod
    def _log_places(ch: str, f: places.Finder | None, lots: list[dict]) -> None:
        """ST08: the places of your lots when the page opens."""
        if f is None:
            log.warning("ST08 FAIL - places of your lots (%s): no places.json yet: Read the game files first (%d lot%s)",
                        ch, len(lots), "" if len(lots) == 1 else "s")
            return
        if not lots:
            log.info("ST08 OK - places of your lots (%s): no lots yet", ch)
            return
        why = {w: sum(1 for r in lots if r["pick"] == w) for w in places.WHY}
        log.info("ST08 OK - places of your lots (%s): %d of %d in the game's places, %d to choose (%d without a place, "
                 "%d not in the game's places, %d with a name that is there more than once, %d only a planet, moon "
                 "or system)", ch, len(lots) - sum(why.values()), len(lots), sum(why.values()), why["none"],
                 why["unknown"], why["twice"], why["area"])

    # ---------------------------------------------------------------- From your contracts (contracts.py)
    def channel_dir(self, ch: str) -> Path | None:
        found = next((c for c in self.setup.channels(self.setup.cfg()) if c["name"] == ch), None)
        return found["dir"] if found else None

    def journal(self, ch: str) -> contracts.Journal:
        p = contracts.journal_path(self.setup.project, ch)
        if str(p) not in self._journals:
            self._journals[str(p)] = contracts.Journal(p)
        return self._journals[str(p)]

    def _read(self, ch: str):
        """(the completions in the logs, logs read now, logs, the resolver; None for the first when there is no
        game folder for the channel)."""
        from ... import provided_all

        folder = self.channel_dir(ch)
        if folder is None:
            return None, 0, 0, None
        done, read, total = self.logs.completed(folder)
        return done, read, total, contracts.Resolver(provided_all("contract.effects", self.setup, ch))

    def _out(self, ch: str, j: contracts.Journal, **extra) -> dict:
        shown = []
        for e in reversed(j.data["entries"][-SHOWN:]):
            shown.append({k: v for k, v in e.items() if k != "changes"} | {"undo": bool(e.get("changes")) and not e.get("undone")})
        total = sum(int(e.get("n") or 0) for e in j.data["entries"] if not e.get("undone")      # counted contracts
                    and (e.get("kind") == "past" or (e.get("kind") == "contract" and not e.get("skipped"))))
        return {"channel": ch, "started": j.data["started"], "entries": shown, "total": total, **extra}

    def _count(self, ch: str, j: contracts.Journal, st: store.StockStore, gives, asks) -> tuple[list, list, str]:
        bk = contracts.backup(Path(self.setup.project), st.path, j)
        changes, short = st.apply(gives, asks, home=st.home_of(), home_place=st.home_place_of())
        return changes, short, bk

    def contracts(self, ch: str, opened: bool = False) -> dict:
        """From your contracts: before Count my past contracts what the contracts in your logs give together
        (past); after it the contracts that are new in the logs, counted now (counted). ST01 in setup.log when
        the page opened (opened) and for every contract counted."""
        with self.counting:
            j = self.journal(ch)
            done, read, total, res = self._read(ch)
            if done is None:
                if opened:
                    log.warning("ST01 FAIL - contracts read (%s): no game folder for %s, so no Game.log; set the game "
                                "folder in the setup window", ch, ch)
                return self._out(ch, j, log=False, data=False)
            base = {"log": True, "logs": total, "read": read, "completed": len(done)}
            if not res:
                if opened:
                    log.warning("ST01 FAIL - contracts read (%s): %d completed contracts in %d logs (%d read now), but "
                                "no contract data: read the game files (plugins Missions or Wikelo collector)",
                                ch, len(done), total, read)
                return self._out(ch, j, data=False, **base)
            if not j.data["started"]:
                p = contracts.plan(done, res, set(j.data["first"]))
                if opened:
                    log.info("ST01 OK - contracts read (%s): %d completed in %d logs (%d read now); before Count my past "
                             "contracts: %d of them give or take something: %s; %d not counted; %d not in the game data",
                             ch, len(done), total, read, p["contracts"],
                             "; ".join(x for x in (contracts.things(p["gives"]), contracts.things(p["asks"], "-")) if x)
                             or "nothing", sum(s["n"] for s in p["skipped"]), p["waiting"])
                past = {k: p[k] for k in ("completed", "since", "contracts", "gives", "asks", "skipped", "waiting",
                                          "first_titles")}
                return self._out(ch, j, data=True, past=past, **base)
            counted, waiting = self._count_new(ch, j, done, res)
            if opened:
                log.info("ST01 OK - contracts read (%s): %d completed in %d logs (%d read now); counting since %s: %d new "
                         "counted now; %d not in the game data", ch, len(done), total, read, j.data["started"],
                         len(counted), waiting)
            extra = {"counted": counted, "waiting": waiting, "data": True, **base}
            if any(e.get("changes") for e in counted):
                extra["state"] = self.state(ch)
            return self._out(ch, j, **extra)

    def _count_new(self, ch: str, j: contracts.Journal, done: list, res: contracts.Resolver) -> tuple[list, int]:
        """Count the completions the journal has not dealt with yet, the oldest first: an entry each that gives,
        asks or is not counted. Returns (those entries, how many no plugin knows yet)."""
        st = self.store(ch)
        seen = set(j.data["seen"])
        first = set(j.data["first"])
        made, waiting = [], 0
        before = len(j.data["seen"])
        for key, t, text in done:
            if key in seen:
                continue
            e = res.effect(text)
            if e is None:
                waiting += 1
                continue
            seen.add(key)
            j.data["seen"].append(key)
            if e["how"] == "none" or (e["how"] == "gives" and e["first"] and e["key"] in first):
                continue
            if e["how"] in ("unsure", "random"):
                made.append(j.entry(kind="contract", t=t, title=e["title"], n=1, first=False, gives=[], took=[],
                                    short=[], changes=[], skipped=[{"title": e["title"], "how": e["how"], "n": 1,
                                                                   **({"options": e["options"]} if "options" in e else {})}]))
                log.info("ST01 OK - not counted (%s): %s: %s", ch, e["title"],
                         "the game data has more than one reward for it" if e["how"] == "unsure"
                         else "the game picks one of several rewards")
                continue
            if e["first"]:
                first.add(e["key"])
                j.data["first"] = sorted(first)
            with self.tracked(ch, "contract", e["title"], 1):
                changes, short, _bk = self._count(ch, j, st, e["gives"], e["asks"])
            entry = j.entry(kind="contract", t=t, title=e["title"], n=1, first=bool(e["first"]),
                            gives=contracts._sum(changes, 1), took=contracts._sum(changes, -1), short=short,
                            skipped=[], changes=changes)
            made.append(entry)
            log.info("ST01 OK - counted (%s): %s%s: %s%s", ch, e["title"], " (first time)" if e["first"] else "",
                     "; ".join(x for x in (contracts.things(entry["gives"]), contracts.things(entry["took"], "-")) if x)
                     or "nothing changed", f"; not on your lots: {contracts.things(short, '')}" if short else "")
        if made or len(j.data["seen"]) > before:
            j.save()
        return made, waiting

    def count_past(self, ch: str) -> dict:
        """Count my past contracts: everything the contracts in your logs gave and took goes on your lots at once
        (one entry), and from now on the new ones are counted. ST02 in setup.log."""
        with self.counting:
            j = self.journal(ch)
            if j.data["started"]:
                log.warning("ST02 FAIL - past contracts (%s): already counted on %s", ch, j.data["started"])
                raise ValueError("Your past contracts are counted already.")
            done, _read, _total, res = self._read(ch)
            if done is None or not res:
                log.warning("ST02 FAIL - past contracts (%s): %s", ch, "no game folder, so no Game.log" if done is None
                            else "no contract data: read the game files (plugins Missions or Wikelo collector)")
                raise ValueError("No Game.log or no contract data: see the box.")
            p = contracts.plan(done, res, set(j.data["first"]))
            st = self.store(ch)
            with self.tracked(ch, "past", "", p["contracts"]):
                changes, short, bk = self._count(ch, j, st, p["gives"], p["asks"]) if p["contracts"] else ([], [], "")
            entry = j.entry(kind="past", t=p["since"], title="", n=p["contracts"], completed=p["completed"],
                            first=False, first_titles=p["first_titles"], gives=contracts._sum(changes, 1),
                            took=contracts._sum(changes, -1), short=short, skipped=p["skipped"], changes=changes)
            j.data["seen"] = sorted(set(j.data["seen"]) | set(p["seen"]))
            j.data["first"] = p["first"]
            j.data["started"] = contracts.now_iso()
            j.save()
            log.info("ST02 OK - past contracts counted (%s): %d of %d completed contracts: %s%s; %d not counted; %d not "
                     "in the game data; backup: %s", ch, p["contracts"], p["completed"],
                     "; ".join(x for x in (contracts.things(entry["gives"]), contracts.things(entry["took"], "-")) if x)
                     or "nothing changed", f"; not on your lots: {contracts.things(short, '')}" if short else "",
                     sum(s["n"] for s in p["skipped"]), p["waiting"], bk or "none")
            return self._out(ch, j, counted=[entry], data=True, state=self.state(ch))

    def undo(self, ch: str, entry_id: str) -> dict:
        """Take an entry back: what it added comes off, what it took goes back (StockStore.undo). ST02."""
        with self.counting:
            j = self.journal(ch)
            e = j.find(entry_id)
            if e is None or e.get("undone") or not e.get("changes"):
                log.warning("ST02 FAIL - undo (%s): %s", ch, "no such entry" if e is None else
                            "undone already" if e.get("undone") else "it changed nothing")
                raise ValueError("That entry cannot be undone.")
            with self.tracked(ch, "undo", e["title"], e.get("n", 0)):
                n = self.store(ch).undo(e["changes"])
            e["undone"] = contracts.now_iso()
            j.save()
            what = e["title"] or f"past contracts ({e.get('n', 0)})"
            log.info("ST02 OK - undone (%s): %s: %s; %d lots changed", ch, what,
                     "; ".join(x for x in (contracts.things(e.get("gives") or [], "-"),
                                           contracts.things(e.get("took") or [], "+")) if x) or "nothing", n)
            return self._out(ch, j, undone=e["id"], data=True, state=self.state(ch))
