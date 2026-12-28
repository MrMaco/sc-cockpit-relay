"""Wikelo's collection contracts from the game's own data: what each asks, what it gives, the rank it needs.

In the game database (Data/Game2.dcb) Wikelo's contracts are in the handlers of the ContractGenerator
TheCollector (handlers TheCollector_Vehicles, TheCollector_Small_Items, TheCollector_Standard), as every
contract is in a ContractGenerator (the plugin missions reads them the same way, data.py there). In build 5.0
no handler names Wikelo's faction itself, and not every contract pays reputation with it (Turn Things to
Favor pays none), so a contract is his when it is in such a generator or handler, or pays or needs
reputation with FactionReputation_Wikelo. The contracts the game marks not for release (DO_NOT_USE …) are
left out.
What a contract asks is a delivery, a hauling objective:
  - the contract's own template (ContractTemplate.TheCollector_…) can list the items itself:
    objectiveTokens → objectiveHandler (ObjectiveHandler_Hauling) → haulingOrders → HaulingOrder_EntityClass
    {entityClass, minAmount, maxAmount};
  - or the template takes them from a property (HaulingOrder_Property), which the contract sets in its
    paramOverrides: a MissionProperty "HaulingOverride" whose value is MissionPropertyValue_HaulingOrders
    → haulingOrderContent → HaulingOrderContent_EntityClass {entityClass, minAmount, maxAmount}.
  minAmount is what you must bring; maxAmount 0 means no more than that is asked. A commodity is asked in SCU:
  HaulingOrder_Resource {resource (ResourceType.Quantanium …), minSCU, maxSCU}.
Checked against starcitizen.tools on 27-12-2026 (game data of build 5.0): F8 War Mod asks 40 Wikelo Favor,
4 Carinite (Pure), 4 Irradiated Valakkar Pearl (Grade AAA) and 4 Tevarin War Service Marker (Pristine); Turn
Things to Favor 50 Carinite; Most Special Wolf 5 Wikelo Favor.
What it gives: its results for a completed contract (ContractResult_Item, ContractResult_ItemsWeighting: one
group of items chosen by weight, BlueprintRewards: a blueprint pool, ContractResult_LegacyReputation). The rank
it needs: minStanding … maxStanding, on the contract or in a ContractPrerequisite_Reputation of its
additionalPrerequisites.

python -m bridge.scdata asks this plugin for its part (Wikelo.game_data) and this writes cache/sc/wikelo.json
(not in git). Nothing of you is in it: only the game's own records.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from ....gamedb import GameDB, ref as _is_ref, words

FILE = "wikelo.json"
VERSION = 1
CONTRACT_TYPES = ("CareerContract", "Contract", "ContractLegacy")
FACTION = "wikelo"                          # in the faction's record name: FactionReputation_Wikelo
GIVER = "collector"                         # in the generator's and the handlers' names: TheCollector
# the handler's debugName (TheCollector_Vehicles …) -> the kind the page filters on
KINDS = (("vehicle", "vehicle"), ("ship", "vehicle"), ("item", "item"))
ORDER = ("vehicle", "item", "other")        # how the page lists them: his ships first


def norm(text: str) -> str:
    """How a title or a name is compared: case, quotes and spaces left out."""
    s = re.sub(r"[\"“”„']", "", str(text or ""))
    return re.sub(r"\s+", " ", s).strip().lower()


def kind_of(series: str) -> str:
    low = str(series or "").lower()
    return next((k for word, k in KINDS if word in low), "other")


class Reader:
    """Reads Wikelo's contracts through the run's reader of the game database (bridge/gamedb.py), keeping what
    it made of them."""

    def __init__(self, dc, labels: dict[str, str], db: GameDB | None = None):
        self.dc, self.labels = dc, labels
        self.db = db or GameDB(dc, labels)
        self.items: dict[str, dict | None] = {}     # record id -> {cls, name}
        self.memo: dict[tuple, Any] = {}
        self.unknown: dict[str, int] = {}           # kinds of orders or results it does not read: how often

    def text(self, key) -> str:
        return self.db.text(key)

    def record(self, ref, depth: int = 0) -> dict:
        return (self.db.record(ref, depth) or {}) if _is_ref(ref) else {}

    def name_of(self, ref) -> str:
        """A record's name without its type: FactionReputation_Wikelo."""
        return str(self.record(ref).get("_record") or "").split(".", 1)[-1]

    def item(self, ref) -> dict | None:
        """An item (or vehicle): {cls, name}, with vehicle: true for a ship or ground vehicle (its AttachDef's Type
        NOITEM_Vehicle); None for an empty reference."""
        rid = _is_ref(ref)
        if not rid:
            return None
        if rid not in self.items:
            self.items[rid] = self._item(rid)
        return self.items[rid]

    def _item(self, rid: str) -> dict | None:
        rec = self.db.record(rid, 0)
        if rec is None:
            return None
        cls = str(rec.get("_record") or "").split(".", 1)[-1]
        d = self.db.attach(rec)
        name = self.text((d.get("Localization") or {}).get("Name"))
        if not name:
            name = self.text((self.db.part(rec, "VehicleComponentParams", 1) or {}).get("vehicleName"))
        if not name:
            name = (self.labels.get(f"item_name_{cls.lower()}") or self.labels.get(f"item_name{cls.lower()}")
                    or words(cls))
        ship = str(d.get("Type") or "").lower().startswith("noitem_vehicle")     # as the plugin missions calls it
        return {"cls": cls, "name": name, **({"vehicle": True} if ship else {})}

    def standing(self, ref) -> str:
        rec = self.record(ref)
        return (self.text(rec.get("displayName")) or words(self.name_of(ref).replace("ReputationStanding_", ""))
                if rec else "")

    def rank(self, contract: dict) -> tuple[str, str]:
        """The standing with Wikelo a contract needs: (least, most); '' where it sets none."""
        lo, hi = contract.get("minStanding"), contract.get("maxStanding")
        for p in contract.get("additionalPrerequisites") or []:
            if isinstance(p, dict) and p.get("_type") == "ContractPrerequisite_Reputation" and not p.get("exclude"):
                lo = lo if _is_ref(lo) else p.get("minStanding")
                hi = hi if _is_ref(hi) else p.get("maxStanding")
        return self.standing(lo), self.standing(hi)

    def resource(self, ref) -> dict | None:
        """A commodity (ResourceType): {cls: "res:Quantanium", name}."""
        rec = self.record(ref)
        if not rec:
            return None
        cls = self.name_of(ref)
        return {"cls": f"res:{cls}", "name": self.text(rec.get("displayName")) or words(cls)}

    def blueprints(self, ref) -> list[str]:
        """The names of the items a blueprint pool's blueprints make."""
        out = []
        for r in self.record(ref, depth=2).get("blueprintRewards") or []:
            bp = self.record((r or {}).get("blueprintRecord"), depth=3)
            proc = (bp.get("blueprint") or {}).get("processSpecificData") or {}
            it = self.item(proc.get("entityClass")) if proc.get("_type") == "CraftingProcess_Creation" else None
            if it and it["name"] not in out:
                out.append(it["name"])
        return out

    # ------------------------------------------------------------ what a contract asks
    def order(self, o: dict) -> dict | None:
        """One item to bring: {cls, name, min, max}; None for another kind of order (counted in unknown)."""
        if not isinstance(o, dict):
            return None
        t = str(o.get("_type") or "")
        if t in ("HaulingOrder_Property",):
            return None                            # the list is in a property: the contract's override
        if "resource" in o and "minSCU" in o:      # a commodity, in SCU
            res = self.resource(o.get("resource"))
            lo, hi = o.get("minSCU"), o.get("maxSCU")
            if res is None or not isinstance(lo, (int, float)) or lo <= 0:
                return None
            hi = hi if isinstance(hi, (int, float)) and hi > lo else 0
            return {**res, "min": round(float(lo), 2), **({"max": round(float(hi), 2)} if hi else {}), "unit": "scu"}
        if "entityClass" not in o:
            self.unknown[t] = self.unknown.get(t, 0) + 1
            return None
        it = self.item(o.get("entityClass"))
        if it is None:
            return None
        lo, hi = o.get("minAmount"), o.get("maxAmount")
        lo = int(lo) if isinstance(lo, (int, float)) and not isinstance(lo, bool) and lo > 0 else 1
        hi = int(hi) if isinstance(hi, (int, float)) and not isinstance(hi, bool) and hi > lo else 0
        return {"cls": it["cls"], "name": it["name"], "min": lo, **({"max": hi} if hi else {})}

    def asks(self, contract: dict, template: dict) -> list[dict]:
        """What you must bring for a contract: its template's own orders, then the hauling orders it sets in
        its paramOverrides (or the template's own value of that property, when it does not set it)."""
        out: list[dict] = []
        for token in template.get("objectiveTokens") or []:
            handler = (token or {}).get("objectiveHandler") or {}
            for o in handler.get("haulingOrders") or []:
                got = self.order(o)
                if got:
                    out.append(got)
        own = {}
        for p in ((contract.get("paramOverrides") or {}).get("propertyOverrides") or []):
            v = (p or {}).get("value") or {}
            if v.get("_type") == "MissionPropertyValue_HaulingOrders":
                own[str(p.get("missionVariableName") or "")] = v
        for p in template.get("contractProperties") or []:
            v = (p or {}).get("value") or {}
            name = str((p or {}).get("missionVariableName") or "")
            if v.get("_type") == "MissionPropertyValue_HaulingOrders" and name not in own:
                own[name] = v
        for v in own.values():
            for o in v.get("haulingOrderContent") or []:
                got = self.order(o)
                if got:
                    out.append(got)
        merged: dict[str, dict] = {}                # the same item twice: one line
        for o in out:
            if o["cls"] in merged:
                merged[o["cls"]]["min"] += o["min"]
            else:
                merged[o["cls"]] = dict(o)
        return list(merged.values())

    # ------------------------------------------------------------ what a contract gives
    def gives(self, results: list) -> tuple[list[dict], int | None, int | None]:
        """(items: [{cls, name, amount}], [{one_of: [{cls, name, amount}, …]}] or [{blueprints: [names],
        chance}], aUEC, reputation)."""
        items: list[dict] = []
        auec = rep = None
        for x in results or []:
            if not isinstance(x, dict):
                continue
            done = x.get("missionResults")
            if isinstance(done, list) and done and not done[0]:
                continue                           # paid when it fails or is abandoned, not when completed
            t = x.get("_type")
            if t == "ContractResult_Item":
                it = self.item(x.get("entityClass"))
                if it:
                    items.append({**it, "amount": int(x.get("amount") or 1)})
            elif t == "ContractResult_ItemsWeighting":
                for group in x.get("itemAwardStructure") or []:
                    one = []
                    for a in (group or {}).get("awards") or []:
                        it = self.item((a or {}).get("entityClass"))
                        if it:
                            one.append({**it, "amount": int(a.get("amountToAward") or 1)})
                    if one:
                        items.append({"one_of": one})
            elif t == "BlueprintRewards":
                names = self.blueprints(x.get("blueprintPool"))
                if names:
                    chance = x.get("chance")
                    items.append({"blueprints": names,
                                  "chance": float(chance) if isinstance(chance, (int, float)) else 1.0})
            elif t == "ContractResult_CompletionTags":
                pass                               # tags the game sets for itself
            elif t == "ContractResult_Reward":
                r = x.get("contractReward") or {}
                if str(r.get("currencyType") or "UEC").upper() == "UEC" and r.get("reward"):
                    auec = (auec or 0) + int(r["reward"])
            elif t == "ContractResult_LegacyReputation":
                amounts = x.get("contractResultReputationAmounts") or {}
                amount = self.record(amounts.get("reward")).get("reputationAmount")
                if isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount:
                    rep = (rep or 0) + int(amount)
            elif t:
                self.unknown[t] = self.unknown.get(t, 0) + 1
        return items, auec, rep


def _title(params: dict | None) -> str:
    for p in (params or {}).get("stringParamOverrides") or []:
        if isinstance(p, dict) and str(p.get("param") or "").lower() == "title":
            return str(p.get("value") or "")
    return ""


def _contracts(obj):
    """The contracts in a handler: its lists of contracts and the subContracts in those."""
    if isinstance(obj, dict):
        if obj.get("_type") in CONTRACT_TYPES:
            yield obj
            for sub in obj.get("subContracts") or []:
                yield from _contracts(sub)
            return
        for k, v in obj.items():
            if isinstance(v, (list, dict)) and k not in ("defaultAvailability", "contractParams"):
                yield from _contracts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _contracts(v)


def _released(o: dict) -> bool:
    return not (o.get("notForRelease") or o.get("workInProgress"))


def _is_wikelo(rd: Reader, ref) -> bool:
    return FACTION in rd.name_of(ref).lower() if _is_ref(ref) else False


def extract(dc, labels: dict[str, str], build: str = "", db: GameDB | None = None) -> dict:
    """Every released Wikelo contract: what it asks, what it gives, the rank it needs; and per item the
    contracts that give it ("from"), so a shopping list can say where to get a Wikelo Favor."""
    rd = Reader(dc, labels, db)
    contracts: list[dict] = []
    seen: set[str] = set()
    for giver, rec in rd.db.generators():
        for h in rec.get("generators") or []:
            if not isinstance(h, dict) or not _released(h):
                continue
            series = str(h.get("debugName") or giver)
            handler_title = _title(h.get("contractParams"))
            for c in _contracts(h):
                if not _released(c):
                    continue
                results = (c.get("contractResults") or {}).get("contractResults") or []
                if not (GIVER in giver.lower() or GIVER in series.lower() or _is_wikelo(rd, h.get("factionReputation"))
                        or any(_is_wikelo(rd, ((x or {}).get("contractResultReputationAmounts") or {})
                                          .get("factionReputation")) for x in results if isinstance(x, dict))
                        or any(_is_wikelo(rd, (p or {}).get("factionReputation"))
                               for p in c.get("additionalPrerequisites") or [] if isinstance(p, dict))):
                    continue
                cid = str(c.get("id") or "") or f"{giver}/{c.get('debugName')}"
                if cid in seen:
                    continue
                seen.add(cid)
                tid = _is_ref(c.get("template"))
                template = (rd.db.record(tid, 8) or {}) if tid else {}
                items, auec, rep = rd.gives(results)
                title = rd.text(_title(c.get("paramOverrides"))) or rd.text(handler_title)
                debug = str(c.get("debugName") or "")
                least, most = rd.rank(c)
                contracts.append({
                    "id": cid, "title": title or words(debug), "series": series, "kind": kind_of(series),
                    "asks": rd.asks(c, template), "gives": items,
                    **({"auec": auec} if auec else {}), **({"rep": rep} if rep else {}),
                    "min": least, "max": most,
                })
    contracts.sort(key=lambda c: (ORDER.index(c["kind"]), norm(c["title"])))
    sources: dict[str, list[str]] = {}               # item class -> the contracts that give it
    names: dict[str, str] = {}
    units: dict[str, str] = {}
    for c in contracts:
        for g in c["gives"]:
            for it in g.get("one_of") or ([] if "blueprints" in g else [g]):
                names[it["cls"]] = it["name"]
                if c["id"] not in sources.setdefault(it["cls"], []):
                    sources[it["cls"]].append(c["id"])
        for a in c["asks"]:
            names[a["cls"]] = a["name"]
            if a.get("unit"):
                units[a["cls"]] = a["unit"]
    return {"version": VERSION, "build": build, "made": int(time.time()), "vehicles": True, "contracts": contracts,
            "items": {cls: {"name": n, **({"unit": units[cls]} if cls in units else {}),
                            **({"from": sources[cls]} if cls in sources else {})}
                      for cls, n in sorted(names.items(), key=lambda kv: norm(kv[1]))},
            "unknown": dict(sorted(rd.unknown.items()))}


def effects(game: dict) -> list[dict]:
    """contract.effects (bridge/plugins/catalogue.py) for every contract of his: what you hand in (asks, at least
    what each asks), what you get (gives, without ships and blueprints). A group of items (ContractResult_
    ItemsWeighting) is a bundle you get whole: the game picks one group by weight, so with one group that one
    (Snow Snipe: the rifle and 20 batteries, as starcitizen.tools lists it); with more, nobody can say which
    (random). A file from before "vehicles" (the ships marked) leaves out all a ship contract gives."""
    marked = bool(game.get("vehicles"))
    out = []
    for c in game.get("contracts") or []:
        if not c.get("title"):
            continue
        groups = [g["one_of"] for g in c.get("gives") or [] if g.get("one_of")]
        plain = [g for g in c.get("gives") or [] if g.get("cls") and "one_of" not in g and "blueprints" not in g]
        got = plain + (groups[0] if len(groups) == 1 else [])
        if not marked and c.get("kind") == "vehicle":
            got = []
        gives = [{"name": g["name"], "cls": g["cls"], "amount": int(g.get("amount") or 1), "unit": ""}
                 for g in got if not g.get("vehicle")]
        asks = [{"name": a["name"], "cls": a["cls"], "amount": a.get("min") or 1,
                 "unit": "scu" if a.get("unit") == "scu" else ""} for a in c.get("asks") or [] if a.get("cls")]
        out.append({"titles": [c["title"]], "gives": gives, "asks": asks, "random": len(groups) > 1})
    return out


def file_for(project: Path, channel: str | None) -> Path:
    """wikelo.json of a channel (cache/sc-PTU/ …), else LIVE's."""
    from ....config import per_channel

    own = Path(project) / per_channel("cache/sc", channel) / FILE
    return own if own.exists() else Path(project) / "cache" / "sc" / FILE


def write(data: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


def load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("version") == VERSION else None


def summary(data: dict) -> str:
    cs = data.get("contracts") or []
    asks = sum(1 for c in cs if c.get("asks"))
    return (f"{len(cs)} Wikelo contracts, {asks} of them with what they ask "
            f"({len(data.get('items') or {})} different items)")
