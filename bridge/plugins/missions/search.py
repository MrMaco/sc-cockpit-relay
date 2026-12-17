"""The panel's missions block: search blueprints or missions (GET /dash/missions, also on the home-network panel).

    GET /dash/missions?q=corbel&show=blueprints&list=missing&kind=armor&system=pyro&rows=5

q          words that must all be in the name (a blueprint: its name and kind; a mission: its title, giver,
           tab, places and the names of the blueprints it gives); empty: the best ones (see below)
show       blueprints (default) or missions
list       missing (not yours yet, default), all or owned
kind       any, armor, fps, ship_weapon, component, mining or other (blueprints)
system     any, stanton, pyro, nyx, or here: the system you are in (5.0 telemetry), else any
rows       how many to send (1 … 50)

Without words: the blueprints you miss that you have the best chance of, and the missions with the most
blueprints that are not yours yet. A mission here is every contract with the same title and giver.
"""
from __future__ import annotations

import re
import unicodedata

KIND_GROUPS = {
    "armor": {"Armor", "Undersuit", "Clothing"},
    "fps": {"FPS weapon", "FPS attachment"},
    "ship_weapon": {"Ship weapon"},
    "component": {"Ship component"},
    "mining": {"Mining", "Salvage"},
}
SHOWS = ("blueprints", "missions")
LISTS = ("missing", "all", "owned")
SYSTEMS = ("stanton", "pyro", "nyx")
MAX_ROWS = 50
PER_BLUEPRINT = 3                # the missions under a blueprint


def fold(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[\"“”„']", "", s).lower()


def kind_of(kind: str) -> str:
    return next((k for k, kinds in KIND_GROUPS.items() if kind in kinds), "other")


class Index:
    """Missions (contracts with the same title and giver) and which blueprints each can give."""

    def __init__(self, reward) -> None:
        self.r = reward
        groups: dict[tuple, dict] = {}
        for i, c in enumerate(reward.contracts):
            if not c.get("blueprints"):
                continue
            key = (c.get("faction") or "", c.get("title") or "")
            g = groups.setdefault(key, {"title": key[1], "giver": key[0], "tab": c.get("tab") or "",
                                        "where": [], "systems": set(), "idx": [], "rep": None})
            g["idx"].append(i)
            g["where"] += [w for w in c.get("where") or [] if w not in g["where"]]
            g["systems"] |= {s.lower() for s in c.get("systems") or []}
            m = c.get("min") or {}
            if m.get("rep") is not None and (g["rep"] is None or (m.get("rep") or 0) < (g["rep"].get("rep") or 0)):
                g["rep"] = m
        self.groups = list(groups.values())
        self.by_bp: dict[str, list[dict]] = {}
        for g in self.groups:
            names = []
            for rec in {rec for i in g["idx"] for b in reward.contracts[i]["blueprints"]
                        for rec, _ in reward.pools.get(b.get("pool"), [])}:
                self.by_bp.setdefault(rec, []).append(g)
                names.append((reward.blueprints.get(rec) or {}).get("name") or "")
            g["text"] = fold(" ".join([g["title"], g["giver"], g["tab"], " ".join(g["where"])] + names))
        self.bp_text = {rec: fold(f"{b.get('name')} {b.get('kind')}") for rec, b in reward.blueprints.items()}

    def chance(self, rec: str, g: dict) -> float:
        """The chance that one of the group's contracts gives this blueprint (the best of them)."""
        best = 0.0
        for i in g["idx"]:
            none = 1.0
            for b in self.r.contracts[i].get("blueprints") or []:
                entries = self.r.pools.get(b.get("pool"), [])
                w = sum(x for r_, x in entries if r_ == rec)
                if w:
                    none *= 1.0 - float(b.get("chance", 1.0)) * w / (sum(x for _, x in entries) or 1.0)
            best = max(best, 1.0 - none)
        return best

    @staticmethod
    def rep_name(g: dict) -> str:
        rep = g.get("rep") or {}
        return rep.get("name") or "" if (rep.get("rep") or 0) > 0 else ""

    def mission_line(self, g: dict, chance: float | None = None) -> dict:
        out = {"title": g["title"], "giver": g["giver"], "tab": g["tab"], "where": ", ".join(g["where"][:3]),
               "rep": self.rep_name(g)}
        if chance is not None:
            out["chance"] = round(chance, 4)
        return out


def search(index: Index, owned: set[str], q: str = "", show: str = "blueprints", have: str = "missing",
           kind: str = "any", system: str = "any", rows: int = 5) -> dict:
    words = fold(q).split()
    rows = max(1, min(MAX_ROWS, int(rows or 5)))
    system = system if system in SYSTEMS else ""
    in_system = (lambda g: not system or system in g["systems"] or not g["systems"])
    r = index.r
    if show == "missions":
        found = []
        for g in index.groups:
            if not in_system(g) or (words and not all(w in g["text"] for w in words)):
                continue
            gv = r.gives(g["idx"], owned)
            new, every = len(gv["new"]), len(gv["all"])
            if not every or (have == "missing" and not new) or (have == "owned" and new == every):
                continue
            found.append({**index.mission_line(g), "new": new, "all": every, "chance": round(gv["chance"], 4),
                          "names": r.names(gv["new"]) if new else ""})
        found.sort(key=lambda x: (-x["new"], -x["chance"], x["title"]))
        return {"ready": True, "show": "missions", "total": len(found), "results": found[:rows]}
    found = []
    for rec, b in r.blueprints.items():
        mine = rec in owned
        if (have == "missing" and mine) or (have == "owned" and not mine):
            continue
        if kind not in ("", "any") and kind_of(b.get("kind") or "") != kind:
            continue
        if words and not all(w in index.bp_text.get(rec, "") for w in words):
            continue
        groups = [g for g in index.by_bp.get(rec, []) if in_system(g)]
        if not groups:
            continue                                     # only what missions give (here)
        best = sorted(((index.chance(rec, g), g) for g in groups), key=lambda x: -x[0])
        found.append({"id": rec, "name": b.get("name") or rec, "kind": b.get("kind") or "", "size": b.get("size"),
                      "owned": mine, "count": len(groups), "best": round(best[0][0], 4),
                      "missions": [index.mission_line(g, c) for c, g in best[:PER_BLUEPRINT]]})
    if words:
        found.sort(key=lambda x: (x["owned"], x["name"].lower()))
    else:
        found.sort(key=lambda x: (x["owned"], -x["best"], x["name"].lower()))
    return {"ready": True, "show": "blueprints", "total": len(found), "results": found[:rows]}
