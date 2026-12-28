"""Missions and what they pay, above all blueprints, from the game's own data.

In the game database (Data/Game2.dcb) the contracts of a mission giver are a ContractGenerator record:
  ContractGenerator → generators (handlers: Career, List, Legacy, …) → their contracts (contracts,
  introContracts, legacyContracts, …, and the subContracts in those) → each contract's results:
    BlueprintRewards              a chance and a BlueprintPoolRecord: blueprints, each with a weight
    ContractResult_Item           an item and how many
    ContractResult_ItemsWeighting items, one group of them chosen by weight
    ContractResult_Reward         a fixed amount of aUEC (most contracts pay an amount the game works out)
    ContractResult_LegacyReputation  reputation with a faction (an SReputationRewardAmount)
  Only results for a completed contract count (the first of missionResults).
Per contract also: its title (Title in its paramOverrides, else in its handler's), the standing you need
with the faction (minStanding … maxStanding), where it is offered (MissionLocality), the faction (the
handler's factionReputation, else the one its reputation goes to), whether it only runs during an event
(required_active_scenarios) and its template (the kind of mission: ShipAmbush, Delivery …).
The steps inside a contract (SubContract) can have titles of their own; those are kept as "alt", so a title
in Game.log finds the contract too (Titles).
Reputation: a contract needs a standing with a faction in a scope (the handler's factionReputation and
reputationScope, its minStanding … maxStanding) and pays reputation in one (LegacyReputation); "reps" keeps
per "faction|scope" its names and the scope's standings (its ladder), for rep.py.
A blueprint (CraftingBlueprintRecord) makes an item (CraftingProcess_Creation.entityClass); its name,
kind and size are that item's (SAttachableComponentParams.AttachDef). Everyone starts with the blueprints
of CraftingGlobalParams.defaultBlueprintSelection.

python -m bridge.scdata asks this plugin for its part of the game data (Missions.game_data) and this
writes cache/sc/missions.json (not in git); the missions window (window.py) shows it, with the blueprints
you have (owned.py), and the plugin uses it while you play.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

from ....gamedb import GameDB, ref as _is_ref, text_of, words  # noqa: F401  (text_of: missions.text_of)

log = logging.getLogger("bridge.missions")

FILE = "missions.json"
VERSION = 2                      # 2: reputation (reps, need, rep[].key)
CONTRACT_TYPES = ("CareerContract", "Contract", "ContractLegacy")
DIFFICULTIES = ("VeryEasy", "Easy", "Medium", "Hard", "VeryHard", "Super", "Extreme", "Intro")
PLACEHOLDER = re.compile(r"~\w+\(([^)|]*)(?:\|[^)]*)?\)")
SYSTEMS = ("Stanton", "Pyro", "Nyx", "Castra", "Terra", "Magnus")
# AttachDef.Type -> what it is, for the page's filter
KINDS = {
    "WeaponPersonal": "FPS weapon", "WeaponAttachment": "FPS attachment", "Grenade": "FPS weapon",
    "Char_Armor_Helmet": "Armor", "Char_Armor_Torso": "Armor", "Char_Armor_Arms": "Armor",
    "Char_Armor_Legs": "Armor", "Char_Armor_Backpack": "Armor", "Char_Armor_Undersuit": "Undersuit",
    "Char_Clothing_Torso_0": "Clothing", "Char_Clothing_Torso_1": "Clothing", "Char_Clothing_Torso_2": "Clothing",
    "Char_Clothing_Legs": "Clothing", "Char_Clothing_Feet": "Clothing", "Char_Clothing_Hat": "Clothing",
    "Char_Clothing_Hands": "Clothing", "Char_Clothing_Backpack": "Clothing",
    "WeaponGun": "Ship weapon", "Turret": "Ship weapon", "MissileLauncher": "Ship weapon", "Missile": "Ship weapon",
    "PowerPlant": "Ship component", "Cooler": "Ship component", "Shield": "Ship component",
    "QuantumDrive": "Ship component", "Radar": "Ship component", "LifeSupportGenerator": "Ship component",
    "FuelNozzle": "Ship component", "QuantumInterdictionGenerator": "Ship component",
    "WeaponMining": "Mining", "MiningModifier": "Mining", "Container": "Mining", "SalvageModifier": "Salvage",
    "SalvageHead": "Salvage", "TractorBeam": "Tool", "FPS_Consumable": "Consumable", "Food": "Consumable",
    "Drink": "Consumable", "Gadget": "Tool", "Paints": "Paint",
}


def title_pattern(title: str) -> re.Pattern:
    """A contract title as the game writes it in Game.log, its ~mission(Location) parts filled in."""
    parts = PLACEHOLDER.split(title)
    out = []
    for i, p in enumerate(parts):
        out.append(re.escape(p.strip()) if i % 2 == 0 else ".+?")
    return re.compile(r"\s*".join(x for x in out if x) + r"$", re.I)


def show_title(title: str) -> str:
    """~mission(Location) → [Location], as the page shows it."""
    return PLACEHOLDER.sub(lambda m: f"[{words(m.group(1)) or '…'}]", title).strip()


def _key(title: str) -> str:
    return re.sub(r"\s+", " ", str(title or "")).strip().lower()


class Titles:
    """Which contracts a title from Game.log belongs to ("Contract Accepted: Claim #15719: Origin 890 Jump
    Salvage Rights"): the same title, else the title with its ~mission(…) parts filled in that keeps the most
    of its own words (one that is hardly more than a ~mission(Title) would fit anything and does not count)."""

    MIN_LETTERS = 6

    def __init__(self, contracts: list[dict]):
        self.exact: dict[str, list[int]] = {}
        self.patterns: list[tuple[re.Pattern, int, int]] = []
        for i, c in enumerate(contracts):
            for raw in [str(c.get("raw") or "")] + [str(a) for a in c.get("alt") or []]:
                if not raw:
                    continue
                if PLACEHOLDER.search(raw):
                    letters = len(re.sub(r"\W", "", PLACEHOLDER.sub("", raw)))
                    if letters >= self.MIN_LETTERS:
                        self.patterns.append((title_pattern(raw), letters, i))
                else:
                    self.exact.setdefault(_key(raw), []).append(i)

    def find(self, title: str) -> list[int]:
        """The contracts (indexes) the title can be; [] for none."""
        k = _key(title)
        if k in self.exact:
            return list(self.exact[k])
        hits = [(n, i) for p, n, i in self.patterns if p.match(" ".join(str(title).split()))]
        if not hits:
            return []
        best = max(n for n, _ in hits)
        return [i for n, i in hits if n == best]


class Reader:
    """Reads contracts and blueprints through the run's reader of the game database (bridge/gamedb.py), keeping
    what it made of them."""

    def __init__(self, dc, labels: dict[str, str], db: GameDB | None = None):
        self.dc, self.labels = dc, labels
        self.db = db or GameDB(dc, labels)
        self.items: dict[str, dict | None] = {}
        self.blueprints: dict[str, dict] = {}       # record name -> info
        self.bp_names: dict[str, str] = {}          # record id -> record name
        self.pools: dict[str, list] = {}            # pool name -> [[blueprint, weight], …]
        self.pool_names: dict[str, str] = {}        # record id -> pool name
        self.reps: dict[str, dict] = {}             # "faction|scope" -> faction, scope, ladder (rep.py)
        self.memo: dict[tuple, Any] = {}

    def text(self, key) -> str:
        return self.db.text(key)

    def _name(self, ref) -> str:
        """A record's name without its type: MissionLocality.Nyx → Nyx."""
        return self.db.name_of(ref) if _is_ref(ref) else ""

    def record(self, ref, depth: int = 1) -> dict:
        return (self.db.record(ref, depth) or {}) if _is_ref(ref) else {}

    # ------------------------------------------------------------ items and blueprints
    def item(self, ref) -> dict | None:
        """An item's name, kind, size and grade: {name, cls, type, kind, size, grade}."""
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
        out = {"cls": cls, "name": "", "type": "", "kind": "", "size": None, "grade": None}
        d = self.db.attach(rec)
        if d:
            out["type"] = str(d.get("Type") or "")
            out["name"] = self.text((d.get("Localization") or {}).get("Name"))
            for k in ("size", "grade"):
                v = d.get(k.capitalize())
                out[k] = v if isinstance(v, int) and not isinstance(v, bool) else None
        if not out["name"]:
            out["name"] = (self.labels.get(f"item_name_{cls.lower()}") or self.labels.get(f"item_name{cls.lower()}")
                           or words(cls))
        out["kind"] = KINDS.get(out["type"]) or (words(out["type"]) if out["type"] else "Other")
        return out

    def blueprint(self, ref) -> str | None:
        """The record name of a blueprint (kept in self.blueprints); None if it makes no item."""
        rid = _is_ref(ref)
        if not rid:
            return None
        if rid not in self.bp_names:
            self.bp_names[rid] = self.add_blueprint(self.db.record(rid, 3) or {})
        return self.bp_names[rid] or None

    def add_blueprint(self, rec: dict) -> str:
        """A CraftingBlueprintRecord into self.blueprints: its record name, '' when it makes no item."""
        name = str(rec.get("_record") or "").split(".", 1)[-1]
        if not name or name in self.blueprints:
            return name
        proc = ((rec.get("blueprint") or {}).get("processSpecificData") or {})
        item = self.item(proc.get("entityClass")) if proc.get("_type") == "CraftingProcess_Creation" else None
        if item is None:
            return ""
        self.blueprints[name] = {**item, "missions": 0}
        return name

    def pool(self, ref) -> str | None:
        rid = _is_ref(ref)
        if not rid:
            return None
        if rid not in self.pool_names:
            rec = self.db.record(rid, 2) or {}
            name = str(rec.get("_record") or "").split(".", 1)[-1] or rid
            entries = []
            for r in rec.get("blueprintRewards") or []:
                bp = self.blueprint((r or {}).get("blueprintRecord"))
                if bp:
                    entries.append([bp, float(r.get("weight") or 1.0)])
            self.pool_names[rid] = name
            self.pools[name] = entries
        return self.pool_names[rid]

    # ------------------------------------------------------------ contracts
    def faction(self, ref) -> str:
        rec = self.record(ref, depth=0)
        return self.text(rec.get("displayName")) or words(self._name(ref).replace("FactionReputation_", ""))

    def ladder(self, scope: dict) -> list[list]:
        """A reputation scope's standings, lowest first: [[name, the reputation it starts at], …]; the ones the
        game has no name for (placeholders) and those below 0 (Not Eligible) left out."""
        out = []
        for ref in (scope.get("standingMap") or {}).get("standings") or []:
            st = self.record(ref, depth=0)
            name, rep = self.text(st.get("displayName")), st.get("minReputation")
            if name and isinstance(rep, (int, float)) and not isinstance(rep, bool) and rep >= 0:
                out.append([name, int(rep)])
        return sorted(out, key=lambda x: x[1])

    def scope_of(self, standing_ref) -> dict:
        """The reputation scope (record) a standing belongs to, from every SReputationScopeParams; {} if none."""
        if "scope_of" not in self.memo:
            found = {}
            for _name, r in self.db.records("SReputationScopeParams", 2):
                for ref in (r.get("standingMap") or {}).get("standings") or []:
                    if _is_ref(ref):
                        found[_is_ref(ref)] = r
            self.memo["scope_of"] = found
        return self.memo["scope_of"].get(_is_ref(standing_ref) or "", {})

    def rep_key(self, faction_ref, scope) -> str:
        """The reputation a contract needs or pays: "faction record|scope record", kept with its names and
        ladder in self.reps; scope: a reference or the scope's record. '' when either is missing."""
        scope = scope if isinstance(scope, dict) and "_record" in scope else self.record(scope, depth=2)
        if not (_is_ref(faction_ref) and scope):
            return ""
        sname = str(scope.get("_record") or "").split(".", 1)[-1]
        key = f"{self._name(faction_ref)}|{sname}"
        if key not in self.reps:
            self.reps[key] = {"faction": self.faction(faction_ref),
                              "scope": self.text(scope.get("displayName")) or words(
                                  sname.replace("ReputationScope_", "").replace("ReputationScope", "")),
                              "ladder": self.ladder(scope)}
        return key

    def standing(self, ref) -> dict | None:
        rec = self.record(ref, depth=0)
        if not rec:
            return None
        return {"name": self.text(rec.get("displayName")) or words(self._name(ref).replace("ReputationStanding_", "")),
                "rep": rec.get("minReputation")}

    def places(self, ref) -> tuple[list[str], list[str]]:
        """Where a MissionLocality (or a single place) is: (place names, star systems).
        A locality around a star is that whole system; else its planets (and moons, when few)."""
        key = ("places", _is_ref(ref))
        if key in self.memo:
            return self.memo[key]
        rec = self.record(ref, depth=1)
        objs = rec.get("availableLocations") if rec.get("_type") == "MissionLocality" else [ref]
        systems, stars, planets, moons, other = [], [], [], [], []
        for o in objs or []:
            r = self.record(o, depth=0)
            rn = str(r.get("_record") or "").split(".", 1)[-1]
            if not rn or re.search(r"_L\d+$", rn):
                continue
            system = next((s_ for s_ in SYSTEMS if rn.lower().startswith(s_.lower())), "")
            if system and system not in systems:
                systems.append(system)
            icon = str(r.get("navIcon") or "")
            n = self.text(r.get("name")) or words(rn)
            group = (stars if icon == "Star" or rn.endswith("Star") or "SolarSystem" in rn else
                     planets if icon == "Planet" else moons if icon == "Moon" else other)
            if group is stars:
                n = system or n
            if n and n not in group:
                group.append(n)
        names = (stars or (planets + moons if len(planets + moons) <= 4 else planets) or other[:3]
                 or [words(str(rec.get("_record") or "").split(".", 1)[-1])] if rec else [])
        self.memo[key] = (names, systems)
        return self.memo[key]

    def where(self, prereqs: list) -> tuple[list[str], list[str]]:
        names, systems = [], []
        for p in prereqs or []:
            if not isinstance(p, dict):
                continue
            if p.get("_type") == "ContractPrerequisite_Locality":
                n, s_ = self.places(p.get("localityAvailable"))
            elif p.get("_type") == "ContractPrerequisite_Location":
                n, s_ = self.places(p.get("locationAvailable"))
            else:
                continue
            names += [x for x in n if x not in names]
            systems += [x for x in s_ if x not in systems]
        return names, systems

    def tab(self, mission_type_ref) -> str:
        """The mobiGlas tab of a MissionType record: Mercenary, Delivery …"""
        mt = self.record(mission_type_ref, depth=0)
        return self.text(mt.get("LocalisedTypeName")) or words(str(mt.get("_record") or "").split(".", 1)[-1])

    def mission_type(self, template_ref) -> tuple[str, str, str]:
        """(the mobiGlas tab, e.g. Mercenary; the kind of mission, e.g. Ship Ambush; the template's own title)
        of a ContractTemplate."""
        key = ("type", _is_ref(template_ref))
        if key not in self.memo:
            t = self.record(template_ref, depth=2)
            info = t.get("contractDisplayInfo") or {}
            kind = words(str(t.get("_record") or "").split(".", 1)[-1])
            kind = re.sub(r"\b(Generic|Override|Non Training|Career)\b", "", kind).replace("Ato B", "A to B")
            shown = next((x for x in info.get("displayString") or [] if self.text(x)), "")
            self.memo[key] = (self.tab(info.get("type")), re.sub(r"\s+", " ", kind).strip(), shown)
        return self.memo[key]

    def broker(self, ref) -> dict:
        """What an older contract (ContractLegacy) keeps in its MissionBrokerEntry: title, giver, tab, where,
        a fixed reward."""
        e = self.record(ref, depth=2)
        if not e:
            return {}
        out = {"title": e.get("title") or e.get("titleHUD") or "", "giver": self.text(e.get("missionGiver")),
               "tab": self.tab(e.get("type")) if _is_ref(e.get("type")) else "", "once": bool(e.get("onceOnly"))}
        where, systems = self.places(e.get("localityAvailable")) if _is_ref(e.get("localityAvailable")) else ([], [])
        out["where"], out["systems"] = where, systems
        reward = e.get("missionReward") or {}
        if isinstance(reward, dict) and str(reward.get("currencyType") or "UEC").upper() == "UEC" and reward.get("reward"):
            out["auec"] = int(reward["reward"])
        return out

    def rewards(self, results: list) -> dict:
        out: dict[str, Any] = {"blueprints": [], "items": [], "auec": None, "rep": [], "rep_faction": ""}
        for x in results or []:
            if not isinstance(x, dict):
                continue
            done = x.get("missionResults")
            if isinstance(done, list) and done and not done[0]:
                continue                          # paid when it fails or is abandoned, not when completed
            t = x.get("_type")
            if t == "BlueprintRewards":
                p = self.pool(x.get("blueprintPool"))
                if p and self.pools.get(p):
                    out["blueprints"].append({"pool": p, "chance": float(x.get("chance") if x.get("chance")
                                                                            is not None else 1.0)})
            elif t == "ContractResult_Item":
                it = self.item(x.get("entityClass"))
                if it:
                    out["items"].append({"name": it["name"], "kind": it["kind"], "amount": int(x.get("amount") or 1)})
            elif t == "ContractResult_ItemsWeighting":
                for group in x.get("itemAwardStructure") or []:
                    names = []
                    for a in (group or {}).get("awards") or []:
                        it = self.item((a or {}).get("entityClass"))
                        if it:
                            names.append(f"{int(a.get('amountToAward') or 1)}× {it['name']}")
                    if names:
                        out["items"].append({"name": " / ".join(names), "kind": "one of", "amount": 1})
            elif t == "ContractResult_Reward":
                r = x.get("contractReward") or {}
                if str(r.get("currencyType") or "UEC").upper() == "UEC" and r.get("reward"):
                    out["auec"] = (out["auec"] or 0) + int(r["reward"])
            elif t == "ContractResult_LegacyReputation":
                amounts = x.get("contractResultReputationAmounts") or {}
                amount = self.record(amounts.get("reward"), depth=0).get("reputationAmount")
                fac = self.faction(amounts.get("factionReputation")) if _is_ref(amounts.get("factionReputation")) else ""
                if isinstance(amount, (int, float)) and amount:
                    key = self.rep_key(amounts.get("factionReputation"), amounts.get("reputationScope"))
                    out["rep"].append({"faction": fac, "amount": int(amount), **({"key": key} if key else {})})
                out["rep_faction"] = out["rep_faction"] or fac
                out["rep_ref"] = out.get("rep_ref") or amounts.get("factionReputation")
        return out


def _title(params: dict | None) -> str:
    for p in (params or {}).get("stringParamOverrides") or []:
        if isinstance(p, dict) and str(p.get("param") or "").lower() == "title":
            return str(p.get("value") or "")
    return ""


def _difficulty(debug: str) -> str:
    tokens = [t.lower() for t in re.split(r"[_\W]+", debug or "") if t]
    for d in sorted(DIFFICULTIES, key=len, reverse=True):
        if d.lower() in tokens:
            return words(d)
    return ""


def _contracts(obj, inherited: dict):
    """The contracts in a handler: its lists of contracts and the subContracts in those."""
    if isinstance(obj, dict):
        if obj.get("_type") in CONTRACT_TYPES:
            yield obj, inherited
            for sub in obj.get("subContracts") or []:
                yield from _contracts(sub, inherited)
            return
        for k, v in obj.items():
            if isinstance(v, (list, dict)) and k not in ("defaultAvailability", "contractParams"):
                yield from _contracts(v, inherited)
    elif isinstance(obj, list):
        for v in obj:
            yield from _contracts(v, inherited)


def _released(o: dict) -> bool:
    return not (o.get("notForRelease") or o.get("workInProgress"))


def extract(dc, labels: dict[str, str], build: str = "", db: GameDB | None = None) -> dict:
    """Every released contract with what it pays, and every blueprint. The contracts the game marks not for
    release (notForRelease, workInProgress: on the contract or its whole handler) go apart, in "off_contracts"
    with their own "off_pools": the game does not offer them, so nothing counts them; the missions window shows
    them only when asked (24-12-2026: the Mirage shield is only in EckhartSecurity_EscortShips_Nyx(NFR))."""
    rd = Reader(dc, labels, db)
    contracts, off_contracts = [], []
    seen, seen_off = set(), set()
    for giver, rec in rd.db.generators():
        for h in rec.get("generators") or []:
            if not isinstance(h, dict):
                continue
            handler_off = not _released(h)
            avail = (h.get("defaultAvailability") or {})
            where, systems = rd.where(avail.get("prerequisites"))
            base = {"faction": rd.faction(h.get("factionReputation")) if _is_ref(h.get("factionReputation")) else "",
                    "need": rd.rep_key(h.get("factionReputation"), h.get("reputationScope")),
                    "faction_ref": h.get("factionReputation") if _is_ref(h.get("factionReputation")) else None,
                    "where": where, "systems": systems,
                    "title": _title(h.get("contractParams")),
                    "event": bool(h.get("required_active_scenarios")),
                    "once": bool(avail.get("onceOnly")),
                    "series": str(h.get("debugName") or giver)}
            for c, inh in _contracts(h, base):
                off = handler_off or not _released(c)
                cid = str(c.get("id") or "") or f"{giver}/{c.get('debugName')}"
                if cid in (seen_off if off else seen):
                    continue
                (seen_off if off else seen).add(cid)
                results = (c.get("contractResults") or {}).get("contractResults") or []
                pay = rd.rewards(results)
                debug = str(c.get("debugName") or "")
                more, more_sys = rd.where(c.get("additionalPrerequisites"))
                tab, kind, shown = rd.mission_type(c.get("template")) if _is_ref(c.get("template")) else ("", "", "")
                old = rd.broker(c.get("missionBrokerEntry")) if _is_ref(c.get("missionBrokerEntry")) else {}
                raw = (rd.text(_title(c.get("paramOverrides"))) or rd.text(inh["title"]) or rd.text(old.get("title"))
                       or rd.text(shown))
                # the steps inside it can show titles of their own when you accept it
                alt = [t for t in (rd.text(_title(sub)) for sub in c.get("subContracts") or []
                                   if isinstance(sub, dict) and sub.get("_type") not in CONTRACT_TYPES) if t and t != raw]
                # the reputation it needs: the handler's faction and scope, else the scope of its least standing
                need = inh["need"]
                if not need and _is_ref(c.get("minStanding")):
                    need = rd.rep_key(inh["faction_ref"] or pay.get("rep_ref"), rd.scope_of(c.get("minStanding")))
                where = inh["where"] + [w for w in more + old.get("where", []) if w not in inh["where"]]
                systems = inh["systems"] + [w for w in more_sys + old.get("systems", []) if w not in inh["systems"]]
                entry = {
                    "id": cid, "title": show_title(raw) if raw else words(debug), "raw": raw,
                    **({"alt": list(dict.fromkeys(alt))} if alt else {}),
                    "tab": tab or old.get("tab", ""), "type": kind or words(inh["series"]),
                    "faction": inh["faction"] or pay["rep_faction"] or old.get("giver", ""), "series": inh["series"],
                    "where": list(dict.fromkeys(where)), "systems": list(dict.fromkeys(systems)),
                    "difficulty": _difficulty(debug),
                    "min": rd.standing(c.get("minStanding")), "max": rd.standing(c.get("maxStanding")),
                    **({"need": need} if need else {}),
                    "event": inh["event"] or bool(c.get("required_active_scenarios")),
                    "once": inh["once"] or old.get("once", False),
                    "blueprints": pay["blueprints"], "items": pay["items"],
                    "auec": pay["auec"] if pay["auec"] is not None else old.get("auec"), "rep": pay["rep"],
                }
                (off_contracts if off else contracts).append(entry)
    off_contracts = [c for c in off_contracts if c["id"] not in seen]      # released elsewhere: that one counts
    # every blueprint that makes an item, also those no mission gives
    for _name, rec in rd.db.records("CraftingBlueprintRecord", 3):
        rd.add_blueprint(rec)
    for c in contracts:
        for b in c["blueprints"]:
            for name, _w in rd.pools.get(b["pool"], []):
                rd.blueprints[name]["missions"] += 1
    defaults = []
    for _name, rec in rd.db.records("CraftingGlobalParams", 3):
        sel = (rec.get("defaultBlueprintSelection") or {})
        for r in sel.get("blueprintRecords") or []:
            n = rd.blueprint(r)
            if n and n not in defaults:
                defaults.append(n)
    used = {b["pool"] for c in contracts for b in c["blueprints"]}
    used_off = {b["pool"] for c in off_contracts for b in c["blueprints"]} - used
    return {"version": VERSION, "build": build, "made": int(time.time()),
            "contracts": contracts, "pools": {k: v for k, v in rd.pools.items() if k in used},
            "off_contracts": off_contracts, "off_pools": {k: v for k, v in rd.pools.items() if k in used_off},
            "blueprints": rd.blueprints, "defaults": defaults, "reps": rd.reps}


ONE_OF = re.compile(r"^(\d+)× (.+)$")


def effects(game: dict) -> list[dict]:
    """contract.effects (bridge/plugins/catalogue.py) for every contract, also the ones that give nothing (so a
    title that fits both says so): its titles as Game.log writes them (raw, alt), the items it gives, no ships
    (NOITEM_Vehicle) and no blueprints. A group of items (kind "one of", ContractResult_ItemsWeighting) is a
    bundle you get whole when it is the only one (the game picks one group by weight); with more, or one it
    cannot read again, nobody can say which (random). It knows nothing of what a contract asks."""
    out = []
    for c in game.get("contracts") or []:
        titles = [t for t in [str(c.get("raw") or "")] + [str(a) for a in c.get("alt") or []] if t.strip()]
        if not titles:
            continue
        gives: list[dict] = []
        groups: list[list[dict] | None] = []
        for it in c.get("items") or []:
            kind = str(it.get("kind") or "")
            if kind == "one of":
                group = []
                for part in str(it.get("name") or "").split(" / "):
                    m = ONE_OF.match(part.strip())
                    if not m:
                        group = None
                        break
                    group.append({"name": m.group(2).strip(), "cls": "", "amount": int(m.group(1)), "unit": ""})
                groups.append(group)
            elif not kind.upper().startswith("NOITEM VEHICLE") and it.get("name"):
                gives.append({"name": str(it["name"]), "cls": "", "amount": int(it.get("amount") or 1), "unit": ""})
        random = len(groups) > 1 or (len(groups) == 1 and not groups[0])
        if len(groups) == 1 and groups[0]:
            gives += groups[0]
        out.append({"titles": titles, "gives": gives, "asks": [], "random": random})
    return out


def file_for(project: Path, channel: str | None) -> Path:
    """missions.json of a channel (cache/sc-PTU/ …), else LIVE's."""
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
    with_bp = [c for c in data["contracts"] if c["blueprints"]]
    reach = {n for p in data["pools"].values() for n, _w in p}
    return (f"{len(data['contracts'])} contracts, {len(with_bp)} of them with blueprints "
            f"({len(reach)} different, of {len(data['blueprints'])} blueprints in the game)")
