"""What your contracts gave and took, counted on your lots: the box From your contracts on the inventory page.

Game.log and the logs in logbackups/ (bridge/gamefiles.py, the one place that reads the game's logs) say which
contracts you completed ("Contract Complete: Ship In Distress: "), and nothing of what they paid: no item, no
amount, no purchase. What a contract gives and asks is in the game data, as the data kind contract.effects
(bridge/plugins/catalogue.py) of the plugins that are on: missions (missions.json: what every contract gives)
and wikelo (wikelo.json: what his contracts ask and give). Loot, mining, buying, selling and trading are not in
the logs at all: those you change by hand on the page.

How a completed contract counts:
  - its title fits contracts as the missions window finds them: the same title, else a title with its
    ~mission(…) parts filled in that keeps the most of its own words (Titles; one that is hardly more than a
    ~mission(Title) fits anything and does not count);
  - when two plugins know it, the one that says what it asks counts (wikelo for his, before missions);
  - nothing: a contract that gives nothing and asks nothing (most of them pay aUEC and reputation only);
  - first time only: when the title also fits a contract that gives nothing (Recco Battaglia's Ship In
    Distress gives the jumpsuit and the hat the first time, later nothing), the first completion counts;
  - not counted (unsure): its contracts give different things ("Yellow Lvl. Contract: Protect … and Escort
    Employees": 2 or 3 MG Scrip); not counted (random): the game picks one of several bundles;
  - not yet: no plugin knows the title (the game data may be from before the patch): it is tried again
    each time, and counts once the game data knows it.
Ships and blueprints are not in contract.effects: a ship goes to your hangar, a blueprint to the missions page.

Nothing counts before you press Count my past contracts: the page shows first what all the contracts in your
logs gave together (preview), and that button puts it on your lots at once (one entry, one Undo). From then on
a contract that is new in the logs counts when the page opens (an entry each). Undo takes back what that entry
changed, per lot (StockStore.undo), so what you changed by hand since stays.

Kept in cache/stock-contracts.json (stock-contracts-PTU.json for PTU …; not in git):
  {"version": 1,
   "started": "2026-12-28T01:10:00Z",       # Count my past contracts was pressed then; "" before
   "seen":    ["9f2c…", …],                 # completions dealt with: a hash of their time and title
   "first":   ["ship in distress"],         # first-time titles that gave their items (the game data's title)
   "entries": [{"id", "kind": "past" | "contract", "t": the log's time, "at": when counted, "title", "n",
                "first", "gives", "took", "short", "skipped", "changes", "undone"}],
   "backup":  "backups/stock/stock-20261228-011000.json"}   # your lots before the first change ("none": no
                                                            # list yet; "": nothing changed yet)
Nothing of the logs' own text is kept: a completion only as a hash, a title as the game data writes it.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

VERSION = 1
MAX_ENTRIES = 300
PLACEHOLDER = re.compile(r"~\w+\(([^)|]*)(?:\|[^)]*)?\)")       # as the plugin missions reads a title
MIN_LETTERS = 6


def journal_path(project: Path, channel: str | None) -> Path:
    from ....config import per_channel

    return Path(project) / per_channel("cache/stock-contracts.json", channel)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _key(title: str) -> str:
    return re.sub(r"\s+", " ", str(title or "")).strip().lower()


def title_pattern(title: str) -> re.Pattern:
    """A title as the game writes it in Game.log, its ~mission(Location) parts filled in."""
    parts = PLACEHOLDER.split(title)
    out = [re.escape(p.strip()) if i % 2 == 0 else ".+?" for i, p in enumerate(parts)]
    return re.compile(r"\s*".join(x for x in out if x) + r"$", re.I)


def show_title(title: str) -> str:
    """~mission(Location) → [Location]: a title as the game data has it, without anything of the log."""
    from ....gamedb import words

    return PLACEHOLDER.sub(lambda m: f"[{words(m.group(1)) or '…'}]", str(title or "")).strip()


class Titles:
    """Which records a title from Game.log fits (as the plugin missions finds them, data.py there: Titles)."""

    def __init__(self, records: list[dict]):
        self.exact: dict[str, list[int]] = {}
        self.patterns: list[tuple[re.Pattern, int, int]] = []
        for i, r in enumerate(records):
            for raw in r.get("titles") or []:
                raw = str(raw or "")
                if not raw.strip():
                    continue
                if PLACEHOLDER.search(raw):
                    letters = len(re.sub(r"\W", "", PLACEHOLDER.sub("", raw)))
                    if letters >= MIN_LETTERS:
                        self.patterns.append((title_pattern(raw), letters, i))
                else:
                    self.exact.setdefault(_key(raw), []).append(i)

    def find(self, title: str) -> list[int]:
        k = _key(title)
        if k in self.exact:
            return list(self.exact[k])
        text = " ".join(str(title).split())
        hits = [(n, i) for p, n, i in self.patterns if p.match(text)]
        if not hits:
            return []
        best = max(n for n, _ in hits)
        return sorted({i for n, i in hits if n == best})


def _sig(r: dict) -> str:
    def rows(xs):
        return sorted((str(x.get("name")), float(x.get("amount") or 0), str(x.get("unit") or "")) for x in xs or [])
    return json.dumps([rows(r.get("gives")), rows(r.get("asks"))])


class Resolver:
    """What a completed contract's title means for your lots, from contract.effects of every plugin that has it
    ([(plugin, records)], plugins.provided_all)."""

    def __init__(self, sources: list[tuple[str, list[dict]]]):
        self.sources = [(name, recs, Titles(recs)) for name, recs in sources if recs]
        self.memo: dict[str, dict | None] = {}

    def __bool__(self) -> bool:
        return bool(self.sources)

    def effect(self, title: str) -> dict | None:
        """{"title": as the game data has it, "how": "gives" | "none" | "unsure" | "random", "gives", "asks",
        "first": first time only, "key": the title to remember for that, "options": what "unsure" could be};
        None when no plugin knows the title."""
        k = _key(title)
        if k not in self.memo:
            self.memo[k] = self._effect(title)
        return self.memo[k]

    def _effect(self, title: str) -> dict | None:
        best = None
        for _name, recs, titles in self.sources:
            hit = [recs[i] for i in titles.find(title)]
            if not hit:
                continue
            asks = any(r.get("asks") for r in hit)
            if best is None or (asks and not best[1]):
                best = (hit, asks)
        if best is None:
            return None
        hit = best[0]
        doing = [r for r in hit if r.get("gives") or r.get("asks") or r.get("random")]
        shown = show_title(((doing or hit)[0].get("titles") or [""])[0])
        if not doing:
            return {"title": shown, "how": "none"}
        if any(r.get("random") for r in doing):
            return {"title": shown, "how": "random"}
        sigs = {}
        for r in doing:
            sigs.setdefault(_sig(r), r)
        if len(sigs) > 1:
            return {"title": shown, "how": "unsure", "options": [list(r.get("gives") or []) for r in sigs.values()]}
        r = doing[0]
        return {"title": shown, "how": "gives", "gives": list(r.get("gives") or []), "asks": list(r.get("asks") or []),
                "first": len(doing) < len(hit), "key": _key((r.get("titles") or [""])[0])}


class Logs:
    """The contracts you completed, per log: Game.log and logbackups/ of a channel's folder, each log read again
    only when it changed (kept in memory only, so nothing of the logs is written)."""

    def __init__(self):
        self.files: dict[str, tuple[int, int, list[tuple[str, str]]]] = {}

    def completed(self, channel_dir: Path) -> tuple[list[tuple[str, str, str]], int, int]:
        """([(key, time, title)] oldest first, how many logs were read now, how many logs there are). A log the
        game moved to logbackups/ has the same lines as Game.log had: a completion counts once (per time and
        title: as often as one log has it)."""
        from .... import gamefiles

        read = 0
        most: dict[tuple[str, str], int] = {}
        found = gamefiles.old_logs(Path(channel_dir))
        for p in found:
            try:
                st = p.stat()
            except OSError:
                continue
            old = self.files.get(str(p))
            if old is None or old[:2] != (st.st_size, st.st_mtime_ns):
                try:
                    rows = [(t, text) for t, _k, text in gamefiles.notes_in(p, ("Contract Complete",)) if text]
                except OSError:
                    continue
                self.files[str(p)] = (st.st_size, st.st_mtime_ns, rows)
                read += 1
            for k, n in Counter(self.files[str(p)][2]).items():
                most[k] = max(most.get(k, 0), n)
        out = []
        for (t, text), n in sorted(most.items()):
            for i in range(n):
                h = hashlib.sha256(f"{t}|{_key(text)}|{i}".encode("utf-8")).hexdigest()[:20]
                out.append((h, t, text))
        return out, read, len(found)


def _add(totals: dict, things: list[dict]) -> None:
    """Things ([{name, cls, amount, unit}]) added up per name and unit."""
    for x in things or []:
        unit = "scu" if x.get("unit") == "scu" else ""
        t = totals.setdefault((str(x.get("name") or ""), unit), {"name": str(x.get("name") or ""),
                                                                 "cls": str(x.get("cls") or ""), "unit": unit,
                                                                 "amount": 0.0})
        t["amount"] = round(t["amount"] + float(x.get("amount") or 0), 4)


def _rows(totals: dict) -> list[dict]:
    return [t for _k, t in sorted(totals.items(), key=lambda kv: kv[0][0].lower()) if t["amount"]]


def _sum(changes: list[dict], sign: int) -> list[dict]:
    """What the changes added (sign 1) or took (sign -1), per thing: [{name, cls, unit, amount}]."""
    totals: dict = {}
    _add(totals, [{"name": c.get("name"), "unit": "scu" if c.get("kind") == "material" else "",
                   "amount": abs(float(c.get("delta") or 0))} for c in changes if float(c.get("delta") or 0) * sign > 0])
    return _rows(totals)


def plan(done: list[tuple[str, str, str]], res: Resolver, first: set[str]) -> dict:
    """What these completions give and ask together (the past contracts), as they would be counted now:
    {"completed", "since", "contracts": how many give or ask something, "gives", "asks" ([{name, unit, amount}]),
    "skipped": [{title, how, n, options}], "waiting": how many no plugin knows, "seen": their keys,
    "first": first-time titles counted, "first_titles": their game-data titles}."""
    gives: dict = {}
    asks: dict = {}
    skipped: dict[tuple, dict] = {}
    seen, waiting, n = [], 0, 0
    first = set(first)
    took_first: list[str] = []
    for key, _t, text in done:
        e = res.effect(text)
        if e is None:
            waiting += 1
            continue
        seen.append(key)
        if e["how"] in ("unsure", "random"):
            s = skipped.setdefault((e["title"], e["how"]), {"title": e["title"], "how": e["how"], "n": 0,
                                                            **({"options": e["options"]} if "options" in e else {})})
            s["n"] += 1
        elif e["how"] == "gives":
            if e["first"]:
                if e["key"] in first:
                    continue
                first.add(e["key"])
                took_first.append(e["title"])
            _add(gives, e["gives"])
            _add(asks, e["asks"])
            n += 1
    return {"completed": len(done), "since": done[0][1] if done else "", "contracts": n, "gives": _rows(gives),
            "asks": _rows(asks), "skipped": list(skipped.values()), "waiting": waiting, "seen": seen,
            "first": sorted(first), "first_titles": took_first}


def things(rows: list[dict], sign: str = "+", most: int = 12) -> str:
    """+270 MG Scrip, +1 People's Alliance Hat … (for a log line)."""
    def one(r):
        a = r["amount"]
        n = f"{a:g} SCU" if r.get("unit") == "scu" else f"{int(a) if float(a).is_integer() else a}"
        return f"{sign}{n} {r['name']}"
    shown = [one(r) for r in rows[:most]]
    rest = len(rows) - len(shown)
    return ", ".join(shown) + (f" and {rest} more" if rest > 0 else "")


class Journal:
    """cache/stock-contracts[-CHANNEL].json: when counting started, the completions dealt with, the entries."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        out = {"version": VERSION, "started": "", "seen": [], "first": [], "entries": [], "backup": ""}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return out
        if not isinstance(d, dict) or d.get("version") != VERSION:
            return out
        out["started"] = str(d.get("started") or "")[:25]
        out["seen"] = [str(x)[:40] for x in d.get("seen") or [] if isinstance(x, str)]
        out["first"] = [str(x)[:200] for x in d.get("first") or [] if isinstance(x, str)]
        out["entries"] = [e for e in d.get("entries") or [] if isinstance(e, dict) and e.get("id")][-MAX_ENTRIES:]
        out["backup"] = str(d.get("backup") or "")[:200]
        return out

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def entry(self, **fields) -> dict:
        e = {"id": uuid.uuid4().hex[:12], "at": now_iso(), "undone": "", **fields}
        self.data["entries"] = (self.data["entries"] + [e])[-MAX_ENTRIES:]
        return e

    def find(self, entry_id: str) -> dict | None:
        return next((e for e in self.data["entries"] if e.get("id") == entry_id), None)


def backup(project: Path, stock_file: Path, journal: Journal) -> str:
    """Your lots as they were, before the first change this makes: backups/stock/stock[-PTU]-<date-time>.json
    ("none" when there was no list yet). Once per journal."""
    if journal.data["backup"]:
        return journal.data["backup"]
    if not stock_file.exists():
        journal.data["backup"] = "none"
        return "none"
    out = Path(project) / "backups" / "stock" / f"{stock_file.stem}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(stock_file, out)
    journal.data["backup"] = out.relative_to(project).as_posix()
    return journal.data["backup"]
